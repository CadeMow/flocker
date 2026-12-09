# Flocker: License Plate Reader (Ben Harteis and Cade Mowry)

Flocker detects cars with a camera, reads their license plates, and records each sighting
against a registered owner. Sightings can be searched by name or plate in a web page,
with the captured photo shown alongside.

## Architecture

```
┌────────── Edge Camera ──────────┐
│ Arduino camera                  │
│ MotionDetection.py              │
└───────────────┬─────────────────┘
                │ HTTP POST /api/capture (photo)
┌───────────────┼──────────── AWS (us-east-1) ───────────────────────┐
│               ▼                                                    │
│ ┌─────── Flocker EC2 ────────┐        ┌────── S3 bucket ───────┐   │
│ │ Flask app.py (port 5000)   │──────▶ │ flocker-images         │   │
│ │ DetectPlate.py (YOLO)      │ upload │ plate photos           │   │
│ │ TranscribePlate.py (OCR)   │        └───────────▲────────────┘   │
│ └───────────────┬────────────┘                    │                │
│                 │ SQL over private IP             │                │
│ ┌───────────────▼────────────┐                    │                │
│ │ Database EC2               │                    │                │
│ │ MariaDB (port 3306)        │                    │                │
│ │ tables: people, events     │                    │                │
│ └────────────────────────────┘                    │                │
└───────────────────────────────────────────────────┼────────────────┘
                                                    │ presigned URLs
                           Web browser ─────────────┘
                           (search page served by Flask)
```

| Component | Runs on | Role |
|---|---|---|
| `MotionDetection.py` | Arduino | Analyze 30 frames per second, check for motion, capture image when motion is detected, send image to flocker EC2 |
| `app.py` | Flocker EC2 | Flask backend: receives photos, runs detection and OCR, saves events, serves the search page |
| `DetectPlate.py` + `plateDetectModel.pt` | Flocker EC2 | YOLO model that finds plates in images and crops the the photo |
| `TranscribePlate.py` | Flocker EC2 | `fast-plate-ocr` model that reads the plate text |
| MariaDB | Database EC2 | Stores people and sighting events; reachable only from Flocker |
| S3 (`flocker-images`) | AWS | Stores plate photos privately; browsers view them through temporary presigned URLs |

## How a capture works

1. The laptop detects motion, waits 5 seconds for the car to stop, saves a photo to `Captures/`, and POSTs it to `/api/capture`.
2. Flocker finds the plate (YOLO), reads it (OCR), and normalizes it to upper-case letters and numbers (e.g. `ABC1234`).
3. If the plate matches a row in `people`, the photo is uploaded to S3 and a row is added to `events`.
4. Nothing is saved if no plate is found, the plate can't be read, or the plate isn't registered.
5. After an event is saved, photos are ignored for 30 seconds to avoid duplicate events.

## Data model

- **people**: `person_id`, `license_plate` (unique), `first_name`, `last_name`, `social_security_number`, `date_of_birth`, `gender`
- **events**: `event_id`, `person_id` (foreign key to `people`), `event_date`, `event_time`, `location`, `image_s3_uri` (`s3://bucket/key`), plus copies of the person's name and SSN

People are added by hand with SQL; events are added only by the capture pipeline.

## API

| Method | Path | Description |
|---|---|---|
| `GET` | `/` | Search page; `?q=` matches a name or part of a plate |
| `POST` | `/api/capture` | Multipart form with an `image` file (optional `location`). Returns `recorded`, `no_plate_found`, `plate_unreadable`, `unknown_plate`, or `skipped_cooldown` |
