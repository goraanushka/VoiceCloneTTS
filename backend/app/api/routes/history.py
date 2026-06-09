import os
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.api.dependencies import get_current_user
from app.config import settings
from app.database.db import get_db
from app.database.models import GenerationHistory, User
from app.utils.helpers import prevent_path_traversal
from app.utils.logger import logger

router = APIRouter()


@router.get("/history")
def history(
    q: str = "", page: int = 1, limit: int = 10,
    db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    query = db.query(GenerationHistory).filter_by(user_id=user.id)
    if q:
        query = query.filter(GenerationHistory.text.contains(q))
    total = query.count()
    rows = query.order_by(GenerationHistory.created_at.desc()).offset((page - 1) * limit).limit(limit).all()
    return {"total": total, "page": page, "items": [{
        "id": row.id, "date": row.created_at, "text": row.text, "language": row.language,
        "filename": os.path.basename(row.output_file),
        "audio_url": f"/api/download/{os.path.basename(row.output_file)}",
    } for row in rows]}


@router.get("/download/{filename}")
def download(
    filename: str, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    try:
        path = prevent_path_traversal(settings.output_dir, filename)
    except ValueError as exc:
        raise HTTPException(400, "Invalid filename") from exc
    item = db.query(GenerationHistory).filter_by(user_id=user.id, output_file=str(path)).first()
    if item is None or not path.exists():
        raise HTTPException(404, "Audio file not found")
    return FileResponse(str(path), media_type="audio/wav", filename=filename)


@router.delete("/history/{item_id}")
def delete_history(
    item_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user),
):
    item = db.query(GenerationHistory).filter_by(id=item_id, user_id=user.id).first()
    if item is None:
        raise HTTPException(404, "History item not found")
    try:
        Path(item.output_file).unlink(missing_ok=True)
        Path(item.output_file).with_suffix(".mp3").unlink(missing_ok=True)
    except OSError:
        logger.exception("failed to delete generated file history_id=%s", item.id)
    db.delete(item)
    db.commit()
    return {"message": "Deleted"}
