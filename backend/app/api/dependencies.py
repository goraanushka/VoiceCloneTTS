from fastapi import Depends, Header, HTTPException
from sqlalchemy.orm import Session

from app.database.db import get_db
from app.database.models import User


def get_current_user(
    x_user_id: int = Header(default=1, alias="X-User-ID"),
    db: Session = Depends(get_db),
) -> User:
    """Prototype mock auth. Replace this header dependency with real auth."""
    if x_user_id < 1:
        raise HTTPException(status_code=401, detail="Invalid user")
    user = db.get(User, x_user_id)
    if user is None:
        user = User(id=x_user_id, name=f"Prototype User {x_user_id}")
        db.add(user)
        db.commit()
        db.refresh(user)
    return user
