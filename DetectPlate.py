"""
DetectPlate.py

Finds a license plate in a photo with a YOLO model and crops it out.

Needs a YOLO model trained on license plates (a .pt file). A standard
YOLO model such as yolov8n.pt does NOT know what a license plate is.
Put the model file in this folder and set MODEL_PATH below to its name.

Test on a saved photo:
    python3 DetectPlate.py Captures/capture_20261130_221500_123.jpg
"""

import os
import sys
from ultralytics import YOLO
import cv2

MODEL_PATH = "plateDetectModel.pt"  # YOLO weights trained to detect license plates
MIN_CONFIDENCE = 0.4  # ignore detections the model is less than 40% sure about
PADDING = 0.05        # add 5% around the plate so its edges aren't cut off

_model = None  # loaded once, the first time detect_plate() is called


def load_model():
    global _model
    if _model is None:
        if not os.path.exists(MODEL_PATH):
            raise FileNotFoundError(
                f"Plate model '{MODEL_PATH}' not found. Put a YOLO model trained on "
                "license plates in this folder and set MODEL_PATH in DetectPlate.py."
            )
        _model = YOLO(MODEL_PATH)
    return _model


def detect_plate(frame):
    """
    Find the license plate in a frame (an OpenCV/BGR image) and return it cropped.

    Returns (crop, confidence) for the most confident plate,
    or (None, 0.0) if no plate was found.
    """
    model = load_model()
    results = model(frame, conf=MIN_CONFIDENCE, verbose=False)[0]

    if len(results.boxes) == 0:
        return None, 0.0

    # If several plates were found, keep the one the model is most sure about.
    best = int(results.boxes.conf.argmax())
    confidence = float(results.boxes.conf[best])
    x1, y1, x2, y2 = results.boxes.xyxy[best].tolist()

    # Grow the box slightly, without going outside the image.
    h, w = frame.shape[:2]
    pad_x = (x2 - x1) * PADDING
    pad_y = (y2 - y1) * PADDING
    x1 = max(0, int(x1 - pad_x))
    y1 = max(0, int(y1 - pad_y))
    x2 = min(w, int(x2 + pad_x))
    y2 = min(h, int(y2 + pad_y))

    crop = frame[y1:y2, x1:x2]
    return crop, confidence

