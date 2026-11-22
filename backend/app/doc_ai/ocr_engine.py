from __future__ import annotations

import io
from functools import lru_cache
from pathlib import Path
from typing import Literal

import pymupdf
import numpy as np
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import BaseModel
from rapidocr_onnxruntime import RapidOCR

_MAX_IMAGE_SIDE = 2400
_MAX_PDF_PAGES = 25
_IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
Image.MAX_IMAGE_PIXELS = 40_000_000


class OCRLine(BaseModel):
    text: str
    confidence: float


class OCRResult(BaseModel):
    full_text: str
    lines: list[OCRLine]
    method: Literal["CSV_TEXT", "PDF_NATIVE", "PDF_OCR", "IMAGE_OCR"]
    mean_confidence: float
    page_count: int


@lru_cache(maxsize=1)
def _get_rapid_ocr() -> RapidOCR:
    return RapidOCR()


def _decode_csv_text(raw_bytes: bytes) -> str:
    if b"\x00" in raw_bytes[:4096]:
        raise ValueError("Uploaded CSV contains binary NUL bytes and cannot be parsed as text.")
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            return raw_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    raise ValueError("Unable to decode CSV text encoding.")


def _run_rapidocr_on_pil(img: Image.Image) -> list[OCRLine]:
    img = ImageOps.exif_transpose(img).convert("RGB")
    w, h = img.size
    if max(w, h) > _MAX_IMAGE_SIDE:
        scale = _MAX_IMAGE_SIDE / float(max(w, h))
        img = img.resize((max(1, int(w * scale)), max(1, int(h * scale))), Image.Resampling.LANCZOS)

    arr = np.asarray(img)
    ocr = _get_rapid_ocr()
    raw_res, _ = ocr(arr)
    lines: list[OCRLine] = []
    if not raw_res:
        return lines
    for item in raw_res:
        if len(item) >= 3:
            text = str(item[1]).strip()
            conf = round(max(0.0, min(1.0, float(item[2]))), 4)
            if text:
                lines.append(OCRLine(text=text, confidence=conf))
    return lines


def extract_text_from_bytes(raw_bytes: bytes, filename: str, mime_type: str) -> OCRResult:
    """Runs local CPU text/OCR extraction on CSV, PDF (native or scanned), or image uploads."""
    if not raw_bytes:
        raise ValueError("Uploaded file is empty.")

    ext = Path(filename or "").suffix.lower()
    mime = (mime_type or "").lower().split(";")[0].strip()

    # 1. CSV Bank Statement / Structured Table
    if ext == ".csv" or mime in {"text/csv", "application/csv", "text/plain"} and ext in {".csv", ""}:
        if ext == ".csv" or mime in {"text/csv", "application/csv"}:
            text = _decode_csv_text(raw_bytes)
            lines = [OCRLine(text=ln, confidence=1.0) for ln in text.splitlines() if ln.strip()]
            return OCRResult(
                full_text=text,
                lines=lines,
                method="CSV_TEXT",
                mean_confidence=1.0,
                page_count=1,
            )

    # 2. PDF (Native text first, automatic RapidOCR rasterization fallback for scanned PDFs)
    if ext == ".pdf" or mime == "application/pdf":
        if not raw_bytes.lstrip().startswith(b"%PDF"):
            raise ValueError("Invalid PDF file signature.")
        try:
            doc = pymupdf.open(stream=raw_bytes, filetype="pdf")
        except Exception as exc:
            raise ValueError(f"Corrupt or unreadable PDF file: {exc}") from exc

        try:
            if doc.is_encrypted or doc.needs_pass:
                raise ValueError("Password-protected PDFs are not supported; please unlock before uploading.")
            page_count = len(doc)
            if page_count == 0:
                raise ValueError("PDF file contains zero pages.")
            if page_count > _MAX_PDF_PAGES:
                raise ValueError(f"PDF exceeds maximum supported page count ({_MAX_PDF_PAGES}).")

            native_pages = [page.get_text("text") for page in doc]
            native_full = "\n".join(native_pages).strip()
            non_ws = sum(1 for ch in native_full if not ch.isspace())

            if non_ws >= 40:
                lines = [
                    OCRLine(text=ln.strip(), confidence=0.98)
                    for ln in native_full.splitlines()
                    if ln.strip()
                ]
                return OCRResult(
                    full_text=native_full,
                    lines=lines,
                    method="PDF_NATIVE",
                    mean_confidence=0.98,
                    page_count=page_count,
                )

            # Scanned / image-only PDF fallback -> rasterize at 144 DPI (2x) and run RapidOCR
            ocr_lines: list[OCRLine] = []
            mat = pymupdf.Matrix(2.0, 2.0)
            for page in doc:
                pix = page.get_pixmap(matrix=mat, alpha=False)
                pil_img = Image.open(io.BytesIO(pix.tobytes("png")))
                ocr_lines.extend(_run_rapidocr_on_pil(pil_img))

            full_txt = "\n".join(ln.text for ln in ocr_lines)
            mean_c = (
                round(sum(ln.confidence for ln in ocr_lines) / len(ocr_lines), 4)
                if ocr_lines
                else 0.0
            )
            return OCRResult(
                full_text=full_txt,
                lines=ocr_lines,
                method="PDF_OCR",
                mean_confidence=mean_c,
                page_count=page_count,
            )
        finally:
            doc.close()

    # 3. Images (PNG / JPG / WEBP / BMP via PIL + RapidOCR)
    if ext in _IMAGE_EXTS or mime.startswith("image/"):
        try:
            with Image.open(io.BytesIO(raw_bytes)) as probe:
                probe.verify()
            with Image.open(io.BytesIO(raw_bytes)) as img:
                ocr_lines = _run_rapidocr_on_pil(img)
        except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError) as exc:
            raise ValueError(f"Corrupt, oversized-pixel, or unsupported image file: {exc}") from exc

        full_txt = "\n".join(ln.text for ln in ocr_lines)
        mean_c = (
            round(sum(ln.confidence for ln in ocr_lines) / len(ocr_lines), 4)
            if ocr_lines
            else 0.0
        )
        return OCRResult(
            full_text=full_txt,
            lines=ocr_lines,
            method="IMAGE_OCR",
            mean_confidence=mean_c,
            page_count=1,
        )

    raise ValueError(
        f"Unsupported document format (filename={filename!r}, mime={mime!r}). "
        "Supported: CSV, PDF, PNG, JPG, WEBP."
    )
