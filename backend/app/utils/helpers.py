import re, uuid
from pathlib import Path
ALLOWED_AUDIO = {'.wav','.mp3','.m4a','.flac','.ogg'}
def safe_filename(name: str) -> str:
    stem = re.sub(r'[^a-zA-Z0-9_-]+','_', Path(name).stem)[:80] or 'audio'
    suffix = Path(name).suffix.lower()
    return f'{stem}_{uuid.uuid4().hex[:10]}{suffix}'
def prevent_path_traversal(base: str, filename: str) -> Path:
    base_path = Path(base).resolve(); target = (base_path / filename).resolve()
    if target.parent != base_path: raise ValueError('Invalid path')
    return target
