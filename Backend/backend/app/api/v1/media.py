"""Pictures used inside questions."""

from fastapi import APIRouter, File, HTTPException, UploadFile
from fastapi.responses import Response

from app.services import storage
from app.services.content import MAX_IMAGE_BYTES, MEDIA_NAME, store_image

router = APIRouter()


@router.post("/media", status_code=201)
async def upload_image(file: UploadFile = File(...)):
    try:
        name = store_image(await file.read(MAX_IMAGE_BYTES + 1))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"name": name}


@router.get("/media/{name}")
def get_image(name: str):
    try:
        if not MEDIA_NAME.fullmatch(name):
            raise FileNotFoundError(name)
        return Response(storage.read("media", name), media_type="image/png")
    except FileNotFoundError:
        raise HTTPException(status_code=404, detail="Image not found") from None
