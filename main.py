#!/usr/bin/env python3
"""
PDF Converter Site — freemium online tool
PDF ↔ Word + OCR + merge etc.
Auth + free tier (3/day) + unlimited paid (mock)
Deploy-ready for Render/Railway via GitHub.
"""

import os
import uuid
import json
import subprocess
from pathlib import Path
from datetime import datetime, timedelta
from fastapi import FastAPI, Request, UploadFile, File, Form, Depends, HTTPException
from fastapi.responses import HTMLResponse, FileResponse, RedirectResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from jose import JWTError, jwt
from passlib.context import CryptContext
from pdf2docx import Converter
from docx import Document
from pypdf import PdfReader, PdfWriter
from PIL import Image
import pytesseract
from pdf2image import convert_from_path

# === Config ===
SECRET_KEY = os.getenv("SECRET_KEY", "change-me-in-production-pdf-converter-2026")
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_DAYS = 30
FREE_DAILY_LIMIT = 15  # очень щедрый free-тариф

BASE_DIR = Path(__file__).parent
UPLOAD_DIR = BASE_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
USERS_FILE = BASE_DIR / "users.json"

app = FastAPI(title="PDF Converter — PDF в Word и обратно")
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

# OCR langs
try:
    available_langs = pytesseract.get_languages(config="")
    OCR_LANG = "ukr+eng" if "ukr" in available_langs else ("rus+eng" if "rus" in available_langs else "eng")
except Exception:
    OCR_LANG = "eng"


# === Helpers ===
def load_users():
    if USERS_FILE.exists():
        return json.loads(USERS_FILE.read_text())
    return {}


def save_users(users):
    USERS_FILE.write_text(json.dumps(users, indent=2, ensure_ascii=False))


def get_password_hash(password):
    return pwd_context.hash(password)


def verify_password(plain, hashed):
    return pwd_context.verify(plain, hashed)


def create_token(email: str):
    expire = datetime.utcnow() + timedelta(days=ACCESS_TOKEN_EXPIRE_DAYS)
    return jwt.encode({"sub": email, "exp": expire}, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(request: Request):
    token = request.cookies.get("access_token")
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        email = payload.get("sub")
        users = load_users()
        return users.get(email)
    except JWTError:
        return None


def check_limit(user):
    if not user:
        return False, "Увійдіть або зареєструйтесь"
    if user.get("plan") == "pro":
        return True, None
    today = datetime.utcnow().date().isoformat()
    if user.get("last_reset") != today:
        user["daily_count"] = 0
        user["last_reset"] = today
    if user.get("daily_count", 0) >= FREE_DAILY_LIMIT:
        return False, f"Ліміт безкоштовного плану: {FREE_DAILY_LIMIT} конвертацій на день (дуже щедро!). Перейдіть на Pro."
    return True, None


def increment_count(email):
    users = load_users()
    if email in users and users[email].get("plan") != "pro":
        users[email]["daily_count"] = users[email].get("daily_count", 0) + 1
        save_users(users)


# === Routes ===
@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    user = get_current_user(request)
    return templates.TemplateResponse("index.html", {"request": request, "user": user, "ocr_lang": OCR_LANG})


@app.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@app.post("/login")
async def login(request: Request, email: str = Form(...), password: str = Form(...)):
    users = load_users()
    user = users.get(email)
    if not user or not verify_password(password, user["password"]):
        return templates.TemplateResponse("login.html", {"request": request, "error": "Невірний email або пароль"})
    token = create_token(email)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie("access_token", token, httponly=True, max_age=ACCESS_TOKEN_EXPIRE_DAYS * 86400)
    return response


@app.get("/register", response_class=HTMLResponse)
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@app.post("/register")
async def register(request: Request, email: str = Form(...), password: str = Form(...)):
    users = load_users()
    if email in users:
        return templates.TemplateResponse("register.html", {"request": request, "error": "Email вже зареєстрований"})
    users[email] = {
        "email": email,
        "password": get_password_hash(password),
        "plan": "free",
        "daily_count": 0,
        "last_reset": datetime.utcnow().date().isoformat(),
        "created": datetime.utcnow().isoformat(),
    }
    save_users(users)
    token = create_token(email)
    response = RedirectResponse("/", status_code=303)
    response.set_cookie("access_token", token, httponly=True, max_age=ACCESS_TOKEN_EXPIRE_DAYS * 86400)
    return response


@app.get("/logout")
async def logout():
    response = RedirectResponse("/", status_code=303)
    response.delete_cookie("access_token")
    return response


@app.get("/pricing", response_class=HTMLResponse)
async def pricing(request: Request):
    user = get_current_user(request)
    return templates.TemplateResponse("pricing.html", {"request": request, "user": user})


@app.post("/upgrade")
async def upgrade(request: Request):
    user = get_current_user(request)
    if not user:
        raise HTTPException(401)
    users = load_users()
    users[user["email"]]["plan"] = "pro"
    save_users(users)
    return RedirectResponse("/", status_code=303)


@app.post("/convert")
async def convert(
    request: Request,
    file: UploadFile = File(...),
    action: str = Form("pdf2docx"),
    ocr: str = Form(None),
):
    user = get_current_user(request)
    ok, msg = check_limit(user)
    if not ok:
        return JSONResponse({"error": msg}, status_code=403)

    suffix = Path(file.filename).suffix.lower()
    input_path = UPLOAD_DIR / f"{uuid.uuid4().hex}{suffix}"
    with open(input_path, "wb") as f:
        f.write(await file.read())

    try:
        if action == "pdf2docx":
            output_path = UPLOAD_DIR / f"{uuid.uuid4().hex}.docx"
            use_ocr = ocr == "on" or _is_scanned(input_path)
            if use_ocr:
                _pdf_ocr_to_docx(input_path, output_path)
            else:
                cv = Converter(str(input_path))
                cv.convert(str(output_path))
                cv.close()
            download_name = Path(file.filename).stem + ".docx"
            media = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"

        elif action == "docx2pdf":
            output_path = UPLOAD_DIR / f"{uuid.uuid4().hex}.pdf"
            _docx_to_pdf(input_path, output_path)
            download_name = Path(file.filename).stem + ".pdf"
            media = "application/pdf"

        elif action == "pdf2txt":
            output_path = UPLOAD_DIR / f"{uuid.uuid4().hex}.txt"
            _pdf_to_txt(input_path, output_path, ocr == "on")
            download_name = Path(file.filename).stem + ".txt"
            media = "text/plain"

        else:
            return JSONResponse({"error": "Невідома дія"}, 400)

        if user:
            increment_count(user["email"])

        return FileResponse(output_path, media_type=media, filename=download_name)

    except Exception as e:
        return JSONResponse({"error": str(e)}, 500)


# === Conversion helpers (same as before) ===
def _is_scanned(pdf_path: Path) -> bool:
    try:
        reader = PdfReader(str(pdf_path))
        text = "".join((p.extract_text() or "") for p in reader.pages[:2])
        return len(text.strip()) < 40
    except Exception:
        return True


import cv2
import numpy as np
from PIL import Image, ImageEnhance, ImageFilter

def _preprocess_image(pil_img):
    """Улучшение изображения для максимального качества OCR."""
    # Конвертация в grayscale
    img = pil_img.convert("L")
    # Увеличение контраста
    enhancer = ImageEnhance.Contrast(img)
    img = enhancer.enhance(1.8)
    # Резкость
    img = img.filter(ImageFilter.SHARPEN)
    # OpenCV для бинаризации
    arr = np.array(img)
    # Adaptive threshold для лучшего распознавания
    arr = cv2.adaptiveThreshold(arr, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 10)
    return Image.fromarray(arr)

def _ocr_image(img, lang=OCR_LANG):
    """OCR с лучшими настройками Tesseract."""
    processed = _preprocess_image(img)
    config = "--oem 3 --psm 6 -c preserve_interword_spaces=1"
    return pytesseract.image_to_string(processed, lang=lang, config=config)


def _pdf_ocr_to_docx(pdf_path: Path, docx_path: Path):
    images = convert_from_path(str(pdf_path), dpi=300)  # максимальное качество
    doc = Document()
    for i, img in enumerate(images):
        text = _ocr_image(img)
        if text.strip():
            # Разбиваем на абзацы для лучшего форматирования
            for para in text.split("\n\n"):
                if para.strip():
                    doc.add_paragraph(para.strip())
        if i < len(images) - 1:
            doc.add_page_break()
    doc.save(str(docx_path))


def _docx_to_pdf(docx_path: Path, pdf_path: Path):
    out_dir = pdf_path.parent
    cmd = ["libreoffice", "--headless", "--convert-to", "pdf", "--outdir", str(out_dir), str(docx_path)]
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    if result.returncode != 0:
        raise RuntimeError(result.stderr or "LibreOffice failed")
    generated = out_dir / (docx_path.stem + ".pdf")
    if generated.exists() and generated != pdf_path:
        generated.rename(pdf_path)


def _pdf_to_txt(pdf_path: Path, txt_path: Path, force_ocr: bool):
    if force_ocr or _is_scanned(pdf_path):
        images = convert_from_path(str(pdf_path), dpi=300)
        texts = [_ocr_image(img) for img in images]
        txt_path.write_text("\n\n".join(texts), encoding="utf-8")
    else:
        reader = PdfReader(str(pdf_path))
        text = "\n\n".join((p.extract_text() or "") for p in reader.pages)
        txt_path.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
