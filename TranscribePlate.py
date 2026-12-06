"""
TranscribePlate.py

Reads the text on a cropped license plate image using fast-plate-ocr,
an OCR library trained specifically on license plates.

The OCR model is downloaded automatically the first time it runs
(a few MB) and cached for later runs.
"""

import sys

import cv2
from fast_plate_ocr import LicensePlateRecognizer

OCR_MODEL = "cct-s-v2-global-model"  # trained on plates from many countries; the library's recommended default
MIN_CONFIDENCE = 0.5                 # ignore readings the model is less than 50% sure about

_reader = None  # loaded once, the first time read_plate() is called


def load_reader():
    global _reader
    if _reader is None:
        _reader = LicensePlateRecognizer(OCR_MODEL, device="cpu")
    return _reader


def read_plate(plate_crop):
    """
    Read the text on a cropped plate (an OpenCV/BGR image, e.g. from detect_plate()).

    Returns (text, confidence), e.g. ("ABC1234", 0.93),
    or (None, confidence) if the reading wasn't confident enough.
    """
    reader = load_reader()

    # OpenCV images are BGR; the OCR model expects either grayscale or RGB.
    if reader.config.image_color_mode == "grayscale":
        image = cv2.cvtColor(plate_crop, cv2.COLOR_BGR2GRAY)
    else:
        image = cv2.cvtColor(plate_crop, cv2.COLOR_BGR2RGB)

    result = reader.run_one(image, return_confidence=True)

    # Keep only letters and numbers, in uppercase (drops spaces, dashes, padding).
    text = "".join(ch for ch in result.plate.upper() if ch.isalnum())

    # The model gives a confidence for each character; use the average.
    probs = result.char_probs[: len(result.plate)] if result.char_probs is not None else []
    confidence = float(sum(probs) / len(probs)) if len(probs) > 0 else 0.0

    if not text or confidence < MIN_CONFIDENCE:
        print("Could not find text")
        return None, confidence

    print(text, confidence)
    return text, confidence



