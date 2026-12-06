import os
import boto3
import pymysql
import time
from flask import (Flask, request, render_template_string,
                   session, redirect, url_for)
from datetime import datetime
from botocore.config import Config
import cv2
import numpy as np
from DetectPlate import detect_plate
from TranscribePlate import read_plate


app = Flask(__name__)
s3 = boto3.client("s3", region_name="us-east-1",
                  config=Config(signature_version="s3v4"))
S3_BUCKET = "flocker-images"


COOLDOWN_SECONDS = 30
last_saved_at = 0.0


def get_db():
    return pymysql.connect(
        host="172.31.24.234",
        user="flocker_user",
        password="ChangeThisPassword",
        database="flocker",
        cursorclass=pymysql.cursors.DictCursor,
        port=3306,
        autocommit=True
    )




def image_url(uri):
    """Turn s3://bucket/key into a temporary link the browser can show."""
    if not uri:
        return None
    bucket, key = uri.replace("s3://", "").split("/", 1)
    return s3.generate_presigned_url("get_object",
                                     Params={"Bucket": bucket, "Key": key},
                                     ExpiresIn=3600)

SEARCH_PAGE = """
<h2>Search</h2>
<form>
  <input name="q" placeholder="Name or license plate" value="{{ q }}">
  <button>Search</button>
</form>
{% if q %}
<table border="1" cellpadding="4">
  <tr><th>Plate</th><th>Name</th><th>Date</th><th>Time</th><th>Location</th><th>Photo</th></tr>
  {% for r in rows %}
  <tr>
    <td>{{ r.license_plate }}</td>
    <td>{{ r.first_name }} {{ r.last_name }}</td>
    <td>{{ r.event_date or '' }}</td>
    <td>{{ r.event_time or '' }}</td>
    <td>{{ r.location or '' }}</td>
    <td>{% if r.image %}<img src="{{ r.image }}" width="160">{% endif %}</td>
  </tr>
  {% else %}
  <tr><td colspan="6">No results</td></tr>
  {% endfor %}
</table>
{% endif %}
"""

@app.route("/")
def search():
    q = request.args.get("q", "").strip()
    rows = []
    if q:
        with get_db() as conn, conn.cursor() as cur:
            cur.execute("""
                SELECT p.license_plate, p.first_name, p.last_name,
                       e.event_date, e.event_time, e.location, e.image_s3_uri
                FROM people p
                LEFT JOIN events e ON e.person_id = p.person_id
                WHERE p.license_plate LIKE %s
                   OR CONCAT(p.first_name, ' ', p.last_name) LIKE %s
                ORDER BY e.event_date DESC, e.event_time DESC
                LIMIT 100
            """, (f"%{q}%", f"%{q}%"))
            rows = cur.fetchall()
        for r in rows:
            r["image"] = image_url(r["image_s3_uri"])
    return render_template_string(SEARCH_PAGE, q=q, rows=rows)



@app.post("/api/capture")
def capture():
    global last_saved_at
    if time.time() - last_saved_at < COOLDOWN_SECONDS:
        return {"status": "skipped_cooldown"}, 200

    file = request.files.get("image")
    if file is None:
        return {"error": "no image sent"}, 400
    image_bytes = file.read()
    frame = cv2.imdecode(np.frombuffer(image_bytes, np.uint8), cv2.IMREAD_COLOR)
    if frame is None:
        return {"error": "could not decode image"}, 400

    # 2. Find the plate in the photo
    plate_crop, detect_conf = detect_plate(frame)
    if plate_crop is None:
        return {"status": "no_plate_found"}, 200

    # 3. Read the text on the plate
    text, read_conf = read_plate(plate_crop)
    if text is None:
        return {"status": "plate_unreadable", "confidence": round(read_conf, 2)}, 200
    plate = "".join(c for c in text.upper() if c.isalnum())


    # 4. Save the event
    event_id = save_event(plate, image_bytes, request.form.get("location", "Unknown"))
    if event_id is None:
        return {"status": "unknown_plate", "plate": plate}, 200

    last_saved_at = time.time()
    return {"status": "recorded", "event_id": event_id, "plate": plate,
            "confidence": round(read_conf, 2)}, 201



def save_event(plate, image_bytes, location="Unknown"):
    """
    Upload the photo to S3 and add a row to events for the person with this plate.
    Returns the new event_id, or None if no one is registered with this plate.
    """
    with get_db() as conn, conn.cursor() as cur:
        # Find who owns the plate (ignores spaces/dashes in the stored plate)
        cur.execute("""
            SELECT person_id, first_name, last_name, social_security_number
            FROM people
            WHERE REPLACE(REPLACE(UPPER(license_plate), ' ', ''), '-', '') = %s
        """, (plate,))
        person = cur.fetchone()
        if person is None:
            return None

        # Upload the full photo to S3
        now = datetime.now()
        key = f"plates/{now:%Y/%m/%d}/{now:%H%M%S}_{plate}.jpg"
        s3.put_object(Bucket=S3_BUCKET, Key=key, Body=image_bytes,
                      ContentType="image/jpeg")
        image_uri = f"s3://{S3_BUCKET}/{key}"

        # Write the event row
        cur.execute("""
            INSERT INTO events (person_id, first_name, last_name, social_security_number,
                                event_date, event_time, location, image_s3_uri)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
        """, (person["person_id"], person["first_name"], person["last_name"],
              person["social_security_number"], now.date(), now.strftime("%H:%M:%S"),
              location, image_uri))
        return cur.lastrowid


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)