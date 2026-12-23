import re
import time
from datetime import datetime

import cv2
import numpy as np
from flask import jsonify, request

import app as main
from app import app, clean, ocr, query


def has_id(lines, college_id):
    """Match the whole number, even if the label before it is misread."""
    for line in lines:
        parts = re.split(r"[:;.\s]+", line) + [line]
        if any(clean(part) == college_id for part in parts):
            return True
    return False


main.has_id = has_id  # use the same matching on Register and Verify
last = {}  # stops the same card being recorded again and again

PAGE = """<!doctype html><title>Live ID Verification</title>
<body style="font-family:sans-serif;text-align:center">
<h2>Live ID Verification</h2>
<video id="v" autoplay playsinline muted style="width:640px;max-width:100%"></video>
<h1 id="r">Starting camera...</h1><a href="/">Dashboard</a>
<script>
const v = document.getElementById("v"), r = document.getElementById("r");
async function scan() {
  if (v.videoWidth) {
    const c = document.createElement("canvas");
    c.width = v.videoWidth; c.height = v.videoHeight;
    c.getContext("2d").drawImage(v, 0, 0);
    const blob = await new Promise(done => c.toBlob(done, "image/jpeg", 0.95));
    try {
      const res = await fetch("/live", {method: "POST", body: blob});
      const data = await res.json();
      r.textContent = data.message; r.style.color = data.color;
    } catch (e) { r.textContent = "App not responding"; }
  }
  setTimeout(scan, 1000);
}
navigator.mediaDevices.getUserMedia({video: {width: {ideal: 1280}, height: {ideal: 720}}})
  .then(s => { v.srcObject = s; r.textContent = "Show your ID card"; scan(); })
  .catch(e => r.textContent = "Camera error: " + e.name);
</script>"""


@app.route("/live", methods=["GET", "POST"])
def live():
    if request.method == "GET":
        return PAGE
    image = cv2.imdecode(np.frombuffer(request.data, np.uint8), cv2.IMREAD_COLOR)
    result = ocr(image)[0] if image is not None else None
    lines = [item[1] for item in result] if result else []
    found = next((s for s in query("SELECT * FROM students")
                  if has_id(lines, s["college_id"])), None)
    if found:
        college_id, name, status = found["college_id"], found["name"], "Verified"
    elif "COLLEGE" in clean(" ".join(lines)) and any(re.search(r"\d{6,}", x) for x in lines):
        college_id, name, status = "-", "Unknown", "Pending"
    else:
        return jsonify(message="Show your ID card", color="black")
    if time.time() - last.get(college_id, 0) > 30:
        query("INSERT INTO entries(time,college_id,name,status) VALUES(?,?,?,?)",
              (datetime.now().strftime("%d-%m-%Y %H:%M"), college_id, name, status))
        last[college_id] = time.time()
    return jsonify(message=f"{name}: {status}", color="green" if found else "red")


if __name__ == "__main__":
    print("Open http://127.0.0.1:5000/live")
    app.run(port=5000)