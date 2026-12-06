"""OCR imports preserve full page text and offer editable question candidates."""

import io
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.deps import get_db
from app.models.ocr_import import OcrImport
from app.schemas.question import QuestionCreate, QuestionOut
from app.api.v1.questions import _save
from app.services import storage
from app.services.ocr_service import MAX_BYTES, OCR_MODES, crop_to_media, page_image, validate_upload

router = APIRouter()


def _details(row: OcrImport) -> dict:
    return {"id": row.id, "filename": row.filename, "subject": row.subject, "mode": row.mode,
            "status": row.status, "processed_pages": row.processed_pages,
            "total_pages": row.total_pages, "error": row.error,
            "pages": row.pages, "candidates": row.candidates,
            "created_at": row.created_at}


class AcceptQuestions(BaseModel):
    questions: list[QuestionCreate] = Field(..., min_length=1, max_length=200)


@router.post("/ocr/imports", status_code=202)
async def create_ocr_import(
    file: UploadFile = File(...),
    subject: str = Form(..., min_length=1, max_length=100),
    mode: str = Form("general"),
    db: Session = Depends(get_db),
):
    if mode not in OCR_MODES:
        raise HTTPException(status_code=400, detail=f"mode must be one of: {', '.join(OCR_MODES)}")
    filename = Path(file.filename or "").name
    raw = await file.read(MAX_BYTES + 1)
    try:
        total_pages = validate_upload(filename, raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    stored = f"{uuid.uuid4().hex}{Path(filename).suffix.lower()}"
    storage.save("ocr", stored, raw)
    row = OcrImport(filename=filename, subject=subject.strip(), storage_path=stored, mode=mode,
                    pages=[], candidates=[], status="queued", processed_pages=0,
                    total_pages=total_pages)
    try:
        db.add(row)
        db.commit()
        db.refresh(row)
    except Exception:
        storage.delete("ocr", stored)
        raise
    return _details(row)


@router.get("/ocr/imports")
def list_ocr_imports(db: Session = Depends(get_db)):
    rows = db.scalars(select(OcrImport).order_by(OcrImport.created_at.desc()).limit(100)).all()
    return [{"id": row.id, "filename": row.filename, "subject": row.subject, "mode": row.mode,
             "page_count": row.total_pages, "candidate_count": len(row.candidates),
             "status": row.status, "processed_pages": row.processed_pages,
             "total_pages": row.total_pages, "error": row.error,
             "created_at": row.created_at} for row in rows]


@router.get("/ocr/imports/{import_id}")
def get_ocr_import(import_id: int, db: Session = Depends(get_db)):
    row = db.get(OcrImport, import_id)
    if not row:
        raise HTTPException(status_code=404, detail="OCR import not found")
    return _details(row)


@router.get("/ocr/imports/{import_id}/file")
def get_ocr_file(import_id: int, db: Session = Depends(get_db)):
    row = db.get(OcrImport, import_id)
    if not row:
        raise HTTPException(status_code=404, detail="OCR import not found")
    try:
        raw = storage.read("ocr", row.storage_path)
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Source file is missing") from None
    media_types = {".pdf": "application/pdf", ".png": "image/png", ".jpg": "image/jpeg",
                   ".jpeg": "image/jpeg", ".webp": "image/webp", ".tif": "image/tiff", ".tiff": "image/tiff"}
    return Response(raw, media_type=media_types[Path(row.storage_path).suffix.lower()],
                    headers={"Content-Disposition": "inline"})


def _page_or_404(db: Session, import_id: int, number: int):
    row = db.get(OcrImport, import_id)
    if not row:
        raise HTTPException(status_code=404, detail="OCR import not found")
    try:
        with storage.local_file("ocr", row.storage_path) as path:
            image = page_image(path, number)
    except FileNotFoundError:
        image = None
    if image is None:
        raise HTTPException(status_code=404, detail="Page not found")
    return image


class CropBox(BaseModel):
    """A rectangle on a page, as fractions of its width and height."""

    x0: float = Field(..., ge=0, le=1)
    y0: float = Field(..., ge=0, le=1)
    x1: float = Field(..., ge=0, le=1)
    y1: float = Field(..., ge=0, le=1)


@router.get("/ocr/imports/{import_id}/pages/{number}")
def get_ocr_page(import_id: int, number: int, db: Session = Depends(get_db)):
    """A page of the scanned file as a picture, for cutting figures out by hand."""
    buffer = io.BytesIO()
    _page_or_404(db, import_id, number).save(buffer, format="JPEG", quality=90)
    return Response(content=buffer.getvalue(), media_type="image/jpeg")


@router.post("/ocr/imports/{import_id}/pages/{number}/crop", status_code=201)
def crop_ocr_page(import_id: int, number: int, box: CropBox, db: Session = Depends(get_db)):
    name = crop_to_media(_page_or_404(db, import_id, number), (box.x0, box.y0, box.x1, box.y1))
    if not name:
        raise HTTPException(status_code=400, detail="The selected area is too small")
    return {"name": name}


@router.delete("/ocr/imports/{import_id}")
def delete_ocr_import(import_id: int, db: Session = Depends(get_db)):
    """Delete a scan and its uploaded file. Questions already saved from it stay in the bank."""
    # The row lock keeps the worker from claiming a queued scan while it is being deleted
    row = db.get(OcrImport, import_id, with_for_update=True)
    if not row:
        raise HTTPException(status_code=404, detail="OCR import not found")
    if row.status == "processing":
        raise HTTPException(status_code=409, detail="OCR is still running; delete the scan after it finishes")
    stored = row.storage_path
    db.delete(row)
    db.commit()
    storage.delete("ocr", stored)
    return {"deleted": import_id}


@router.post("/ocr/imports/{import_id}/questions", response_model=list[QuestionOut])
def accept_ocr_questions(import_id: int, body: AcceptQuestions, db: Session = Depends(get_db)):
    row = db.get(OcrImport, import_id)
    if not row:
        raise HTTPException(status_code=404, detail="OCR import not found")
    if row.status != "completed":
        raise HTTPException(status_code=409, detail="OCR import is not complete")
    items = [QuestionCreate(**{**q.model_dump(), "source": "ocr", "ocr_import_id": row.id,
                               "topic": q.topic or row.subject}) for q in body.questions]
    return _save(db, items)
