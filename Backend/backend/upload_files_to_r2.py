"""Copy the files in the local upload folders into the R2 bucket (run once when moving to a server).

Run from Backend/backend with STORAGE=r2 and the R2_* values set in .env:
    python upload_files_to_r2.py
Files already in the bucket are skipped, so it is safe to run again.
"""

from app.core.config import settings
from app.services import storage

if settings.STORAGE != "r2":
    raise SystemExit("Set STORAGE=r2 (and the R2_* values) in .env first.")

for kind in ("pdf", "ocr", "media"):
    files = [path for path in storage.folder(kind).glob("*") if path.is_file()]
    sent = 0
    for path in files:
        if not storage.exists(kind, path.name):
            storage.save(kind, path.name, path.read_bytes())
            sent += 1
    print(f"{kind}: {sent} uploaded, {len(files) - sent} already there")
