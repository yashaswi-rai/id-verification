import os
import re
import secrets
import sqlite3
from datetime import datetime

import cv2
import numpy as np
from flask import Flask, Response, redirect, render_template_string, request
from rapidocr_onnxruntime import RapidOCR

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 15 * 1024 * 1024
PASSWORD = os.environ.get("ADMIN_PASSWORD") or secrets.token_hex(4)
DB = "campus.db"
ocr = RapidOCR()


def query(sql, args=()):
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    with con:
        rows = con.execute(sql, args).fetchall()
    con.close()
    return rows


query("CREATE TABLE IF NOT EXISTS students(college_id TEXT PRIMARY KEY, name TEXT, department TEXT)")
query("CREATE TABLE IF NOT EXISTS entries(id INTEGER PRIMARY KEY, time TEXT, college_id TEXT, name TEXT, status TEXT)")


def clean(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def read_card(file):
    data = file.read()
    image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR) if data else None
    if image is None:
        return []
    result, _ = ocr(image)
    return [item[1] for item in result] if result else []


def has_id(lines, college_id):
    pattern = r"(?<!\d)" + re.escape(college_id) + r"(?!\d)"
    return any(re.search(pattern, clean(line)) for line in lines)


PAGE = """<!doctype html><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Campus Entry System</title>
<style>
body{font-family:sans-serif;margin:0;background:#f3f6fb;color:#1d2939}
nav{background:#172a4a;padding:14px}nav a{color:#fff;margin-right:16px;text-decoration:none}
main{padding:16px;max-width:800px;margin:auto}
input,button{padding:10px;margin:6px 0;display:block;max-width:100%}
button{background:#2563eb;color:#fff;border:0;border-radius:6px}
table{width:100%;border-collapse:collapse;background:#fff}td,th{padding:8px;border-bottom:1px solid #ddd;text-align:left}
.msg{padding:14px;background:#fff;border-left:5px solid #2563eb}
</style>
<nav><a href="/">Dashboard</a><a href="/verify">Verify</a><a href="/register">Register</a><a href="/review">Manual Review</a></nav>
<main><h2>{{ title }}</h2>
{% if message %}<p class="msg">{{ message }}</p>{% endif %}
{% if form %}<form method="post" enctype="multipart/form-data">
<label>ID card photo <input type="file" name="card" accept="image/*" required></label>
{% if form == "register" %}<input name="college_id" placeholder="ID number as printed" required>
<input name="name" placeholder="Name" required><input name="department" placeholder="Department" required>{% endif %}
<button>Submit</button></form>{% endif %}
{% if stats %}<p>Total: {{ stats.total }} | Verified or approved: {{ stats.ok }} | Pending: {{ stats.pending }}</p>{% endif %}
{% if rows %}<table><tr><th>Time</th><th>Name</th><th>ID</th><th>Status</th><th></th></tr>
{% for r in rows %}<tr><td>{{ r.time }}</td><td>{{ r.name }}</td><td>{{ r.college_id }}</td><td>{{ r.status }}</td>
<td>{% if review %}<form method="post"><input type="hidden" name="id" value="{{ r.id }}">
<button name="decision" value="Approved">Approve</button><button name="decision" value="Rejected">Reject</button></form>{% endif %}</td></tr>
{% endfor %}</table>{% endif %}</main>"""


def page(title, **values):
    return render_template_string(PAGE, title=title, **values)



def require_password():
    auth = request.authorization
    if not auth or not secrets.compare_digest((auth.password or "").encode(), PASSWORD.encode()):
        return Response("Login required", 401, {"WWW-Authenticate": 'Basic realm="Admin"'})


@app.route("/")
def dashboard():
    rows = query("SELECT * FROM entries ORDER BY id DESC")
    stats = {"total": len(rows),
             "ok": sum(r["status"] in ("Verified", "Approved") for r in rows),
             "pending": sum(r["status"] == "Pending" for r in rows)}
    return page("Admin Dashboard", stats=stats, rows=rows[:50])


@app.route("/register", methods=["GET", "POST"])
def register():
    message = ""
    if request.method == "POST":
        college_id = clean(request.form["college_id"])
        lines = read_card(request.files["card"])
        if len(college_id) < 5 or not has_id(lines, college_id):
            message = "ID number not found on the card. Text read: " + " | ".join(lines)
        elif query("SELECT 1 FROM students WHERE college_id=?", (college_id,)):
            message = "This ID is already registered."
        else:
            query("INSERT INTO students VALUES(?,?,?)",
                  (college_id, request.form["name"].strip(), request.form["department"].strip()))
            message = "Registered successfully."
    return page("Register Student", form="register", message=message)


@app.route("/verify", methods=["GET", "POST"])
def verify():
    message = ""
    if request.method == "POST":
        lines = read_card(request.files["card"])
        if not lines:
            message = "Could not read the photo. Please take it again."
        else:
            found = next((s for s in query("SELECT * FROM students") if has_id(lines, s["college_id"])), None)
            college_id, name, status = (found["college_id"], found["name"], "Verified") if found else ("-", "Unknown", "Pending")
            query("INSERT INTO entries(time,college_id,name,status) VALUES(?,?,?,?)",
                  (datetime.now().strftime("%d-%m-%Y %H:%M"), college_id, name, status))
            message = f"{name}: {status}"
    return page("ID Verification", form="verify", message=message)


@app.route("/review", methods=["GET", "POST"])
def review():
    if request.method == "POST":
        if request.form["decision"] in ("Approved", "Rejected"):
            query("UPDATE entries SET status=? WHERE id=? AND status='Pending'",
                  (request.form["decision"], request.form["id"]))
        return redirect("/review")
    return page("Manual Review", review=True, rows=query("SELECT * FROM entries WHERE status='Pending'"))


if __name__ == "__main__":
    print("\nLogin username: admin\nPassword:", PASSWORD, "\n")
    app.run(host=os.environ.get("HOST", "127.0.0.1"), port=5000)
