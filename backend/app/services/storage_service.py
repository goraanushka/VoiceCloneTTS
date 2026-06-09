import os
from pathlib import Path

from app.config import settings
from app.utils.helpers import safe_filename

UPLOAD_AUDIO = {".wav", ".mp3", ".m4a", ".flac", ".ogg"}


class StorageService:
    def __init__(self) -> None:
        os.makedirs(settings.upload_dir, exist_ok=True)
        os.makedirs(settings.output_dir, exist_ok=True)

    async def save_upload(self, file) -> tuple[str, int]:
        ext = os.path.splitext(file.filename or "")[1].lower()
        if ext not in UPLOAD_AUDIO:
            raise ValueError("Unsupported audio extension. Use .wav, .mp3, .m4a, .flac, or .ogg")
        content_type = (file.content_type or "").lower()
        if content_type and not (
            content_type.startswith("audio/") or content_type == "application/octet-stream"
        ):
            raise ValueError("Unsupported MIME type")
        path = os.path.join(settings.upload_dir, safe_filename(file.filename))
        limit = settings.max_upload_mb * 1024 * 1024
        try:
            content = await file.read()
            size = len(content)
            if size > limit:
                raise ValueError("File too large")
            if size == 0:
                raise ValueError("Audio file is empty")
            Path(path).write_bytes(content)
            return path, size
        except Exception:
            Path(path).unlink(missing_ok=True)
            raise


storage_service = StorageService()
