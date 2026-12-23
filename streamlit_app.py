import re

import cv2
import numpy as np
import streamlit as st
from rapidocr_onnxruntime import RapidOCR


@st.cache_resource
def load_ocr():
    return RapidOCR()


def clean(text):
    return re.sub(r"[^A-Z0-9]", "", text.upper())


def read_card(file):
    image = cv2.imdecode(np.frombuffer(file.getvalue(), np.uint8), cv2.IMREAD_COLOR)
    result = load_ocr()(image)[0] if image is not None else None
    return [item[1] for item in result] if result else []


def has_id(lines, college_id):
    for line in lines:
        parts = re.split(r"[:;.\s]+", line) + [line]
        if any(clean(part) == college_id for part in parts):
            return True
    return False


# Kept only for this visit: nothing is saved on the server
students = st.session_state.setdefault("students", {})

st.title("College ID Verification")
st.caption("Group 06 prototype: ID verification module")
option = st.radio("Choose", ["Register", "Verify ID"], horizontal=True)
source = st.radio("Card photo from", ["Upload", "Camera"], horizontal=True)
if source == "Camera":
    photo = st.camera_input("Show the ID card")
else:
    photo = st.file_uploader("ID card photo", type=["jpg", "jpeg", "png"])

if option == "Register":
    college_id = clean(st.text_input("Roll number as printed"))
    name = st.text_input("Name")
    if st.button("Register"):
        if not photo or len(college_id) < 5 or not name:
            st.warning("Add the photo, roll number and name.")
        elif has_id(read_card(photo), college_id):
            students[college_id] = name
            st.success("Registered. Now choose Verify ID.")
        else:
            st.error("Roll number not found on the card. Try a clearer photo.")
elif st.button("Verify"):
    if not photo:
        st.warning("Add a card photo first.")
    else:
        lines = read_card(photo)
        found = next((n for i, n in students.items() if has_id(lines, i)), None)
        if found:
            st.success(f"{found}: VERIFIED")
        else:
            st.error("Not verified: pending manual review")