"""
MotionDetection.py

Watches a USB camera and saves a photo whenever the scene changes
(e.g. a car pulls into frame). The saved photos can later be fed to
the license plate reader.
"""

import os
import sys
import time
from datetime import datetime
import cv2
import requests

from DetectPlate import detect_plate
from TranscribePlate import read_plate



FLOCKER_URL = "http://54.89.0.199:5000/api/capture"

def open_camera(index):
    # AVFoundation is the native macOS backend; fall back to the default elsewhere.
    backend = cv2.CAP_AVFOUNDATION if sys.platform == "darwin" else cv2.CAP_ANY
    cap = cv2.VideoCapture(index, backend)
    if not cap.isOpened():
        return None
    return cap


def list_cameras(max_index=5):
    print("Checking camera indexes...")
    for i in range(max_index):
        cap = open_camera(i)
        if cap is None:
            continue
        ok, frame = cap.read()
        if ok:
            h, w = frame.shape[:2]
            print(f"  Camera {i}: working ({w}x{h})")
        cap.release()


def prepare(frame):
    """Grayscale + blur so sensor noise doesn't count as motion."""
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(gray, (21, 21), 0)


def save_photo(frame, out_dir):
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:-3]
    path = os.path.join(out_dir, f"capture_{timestamp}.jpg")
    cv2.imwrite(path, frame)
    print(f"Saved {path}")
    return path

def send_photo(path):
    try:
        with open(path, "rb") as f:
            r = requests.post(FLOCKER_URL,
                              files={"image": (os.path.basename(path), f, "image/jpeg")},
                              data={"location": "Indiana, PA"},
                              timeout=30)
        print(f"  Sent to Flocker: {r.status_code} {r.text[:200]}")
    except requests.RequestException as e:
        print(f"  Could not reach Flocker: {e}")


def show_window(frame, motion, motion_boxes):
    display = frame.copy()
    for (x, y, w, h) in motion_boxes:
        cv2.rectangle(display, (x, y), (x + w, y + h), (0, 255, 0), 2)
    status = "MOTION" if motion else "No motion"
    color = (0, 0, 255) if motion else (0, 200, 0)
    cv2.putText(display, status, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.9, color, 2)
    cv2.imshow("Motion Detection", display)

    key = cv2.waitKey(1) & 0xFF
    



def main():
  
    cap = open_camera(1)
    if cap is None:
        print(f"Could not open camera")
        sys.exit(1)

    os.makedirs("Captures", exist_ok=True)

    # Let auto-exposure / white balance settle so startup doesn't trigger a capture.
    for _ in range(30):
        cap.read()

    ok, frame = cap.read()
    if not ok:
        print("Camera opened but returned no frames.")
        sys.exit(1)

    # Running-average background adapts slowly to gradual lighting changes
    # (clouds, sunset) while still catching sudden changes like a car arriving.
    background = prepare(frame).astype("float")
    last_capture = 0.0
    print("Starting capture")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                print("Lost camera feed.")
                break

            gray = prepare(frame)
            threshold = 30 # pixel brightness value must change more than this to trigger
            min_area = 10000 # number of grouped pixels that must change by the threshold in order to trigger
            cooldown = 10.0 # number of seconds before another frame can be captured
            show_preview = True
            output_location = "Captures"
            diff = cv2.absdiff(gray, cv2.convertScaleAbs(background))
            _, mask = cv2.threshold(diff, threshold, 255, cv2.THRESH_BINARY)
            mask = cv2.dilate(mask, None, iterations=2)
            contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

            motion_boxes = [cv2.boundingRect(c) for c in contours
                            if cv2.contourArea(c) >= min_area]
            motion = len(motion_boxes) > 0

            
            now = time.time()
            if motion and now - last_capture >= cooldown:
                time.sleep(5) # waits 5 seconds for car to come to a stop
                _, new_frame = cap.read()
                photo_path = save_photo(new_frame, output_location)  # save the clean frame, without boxes drawn
                send_photo(photo_path)
                last_capture = now

            # FOR LOCAL TESTING ONLY
                # Look for a license plate in the photo and save the cropped plate
            #     plate, confidence = detect_plate(new_frame)
            #     if plate is None:
            #         print("  No plate found.")
            #     else:
            #         os.makedirs("Plates", exist_ok=True)
            #         plate_path = os.path.join("Plates", "plate_" + os.path.basename(photo_path))
            #         cv2.imwrite(plate_path, plate)
            #         print(f"  Plate found ({confidence:.0%} confident). Saved {plate_path}")

            #         # Read the text on the cropped plate
            #         text, text_confidence = read_plate(plate)
            #         if text is None:
            #             print(f"  Could not read the plate confidently ({text_confidence:.0%}).")
            #         else:
            #             print(f"  Plate reads: {text} ({text_confidence:.0%} confident)")

            # cv2.accumulateWeighted(gray, background, 0.05)

            # if show_preview:
            #     show_window(frame, motion, motion_boxes)

        


    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        cv2.destroyAllWindows()
        print("Stopped.")


if __name__ == "__main__":
    main()
