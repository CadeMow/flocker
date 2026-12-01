import os
import re
import hmac
import boto3
import pymysql
from functools import wraps
from flask import (Flask, request, render_template_string,
                   session, redirect, url_for)

app = Flask(__name__)
app.secret_key = os.environ["SECRET_KEY"]
APP_PASSWORD = os.environ["APP_PASSWORD"]
s3 = boto3.client("s3")

def get_db():
    return pymysql.connect(
        host="localhost",
        user="flocker_user",
        password="ChangeThisPassword",
        database="flocker",
        cursorclass=pymysql.cursors.DictCursor,
    )

def presign(uri):
    m = re.match(r"s3://([^/]+)/(.+)", uri or "")
    if not m:
        return None
    return s3.generate_presigned_url(
        "get_object",
        Params={"Bucket": m.group(1), "Key": m.group(2)},
        ExpiresIn=300,
    )

def login_required(f):
    @wraps(f)
    def wrapper(*args, **kwargs):
        if not session.get("authed"):
            return redirect(url_for("login"))
        return f(*args, **kwargs)
    return wrapper

LOGIN_PAGE = """
<!doctype html>
<title>Flocker App - Login</title>
<style>
  body{font-family:sans-serif;max-width:320px;margin:6rem auto;padding:0 1rem}
  input,button{width:100%;padding:8px;margin-top:8px;box-sizing:border-box}
  .err{color:#b00}
</style>
<h2>Flocker App</h2>
<form method="post">
  <input type="password" name="password" placeholder="Password" autofocus>
  <button>Log in</button>
</form>
{% if error %}<p class="err">{{ error }}</p>{% endif %}
"""

PAGE = """
<!doctype html>
<title>Flocker App</title>
<style>
  body{font-family:sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem}
  table{border-collapse:collapse;width:100%;margin-top:1rem}
  th,td{border:1px solid #ccc;padding:6px;text-align:left}
  img{max-width:140px}
</style>
<h1>Flocker App</h1>
<a href="/logout">Log out</a>
<form method="get">
  <input name="q" value="{{ q }}" placeholder="Plate or name" size="30" autofocus>
  <select name="by">
    <option value="plate" {{ 'selected' if by=='plate' }}>Plate</option>
    <option value="name" {{ 'selected' if by=='name' }}>Name</option>
  </select>
  <button>Search</button>
</form>
{% if q %}
  {% if rows %}
  <table>
    <tr><th>Name</th><th>Plate</th><th>Date</th><th>Time</th><th>Location</th><th>Photo</th></tr>
    {% for r in rows %}
    <tr>
      <td>{{ r.first_name }} {{ r.last_name }}</td>
      <td>{{ r.license_plate }}</td>
      <td>{{ r.event_date }}</td>
      <td>{{ r.event_time }}</td>
      <td>{{ r.location }}</td>
      <td>{% if r.photo %}<a href="{{ r.photo }}" target="_blank"><img src="{{ r.photo }}"></a>{% endif %}</td>
    </tr>
    {% endfor %}
  </table>
  {% else %}<p>No results.</p>{% endif %}
{% endif %}
"""

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "POST":
        pw = request.form.get("password", "")
        if hmac.compare_digest(pw.encode(), APP_PASSWORD.encode()):
            session["authed"] = True
            return redirect(url_for("search"))
        error = "Wrong password."
    return render_template_string(LOGIN_PAGE, error=error)

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("login"))

@app.route("/")
@login_required
def search():
    q = request.args.get("q", "").strip()
    by = request.args.get("by", "plate")
    rows = []
    if q:
        base = """
            SELECT p.first_name, p.last_name, p.license_plate,
                   e.event_date, e.event_time, e.location, e.image_s3_uri
            FROM people p
            JOIN events e ON e.person_id = p.person_id
        """
        if by == "plate":
            plate = re.sub(r"[^A-Za-z0-9]", "", q).upper()
            sql, args = base + " WHERE p.license_plate = %s", (plate,)
        else:
            sql = base + " WHERE CONCAT(p.first_name,' ',p.last_name) LIKE %s"
            args = (f"%{q}%",)
        sql += " ORDER BY e.event_date DESC, e.event_time DESC LIMIT 100"
        with get_db() as conn, conn.cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        for r in rows:
            r["photo"] = presign(r["image_s3_uri"])
    return render_template_string(PAGE, q=q, by=by, rows=rows)

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
