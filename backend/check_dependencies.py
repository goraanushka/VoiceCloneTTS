import importlib
import shutil
import sys
from pathlib import Path

from app.config import settings


def check_import(module):
    try:
        importlib.import_module(module)
        print(f"[OK] Python package: {module}")
        return True
    except Exception as exc:
        print(f"[MISSING] Python package: {module} ({exc})")
        return False


print(f"Python: {sys.version.split()[0]}")
checks = [check_import(name) for name in ("fastapi", "torch", "librosa", "soundfile", "pydub")]
ffmpeg = shutil.which("ffmpeg")
print(f"[{'OK' if ffmpeg else 'MISSING'}] FFmpeg: {ffmpeg or 'install FFmpeg and add it to PATH'}")
openvoice_root = settings.path(settings.openvoice_root) if settings.openvoice_root.strip() else None
checkpoints = settings.path(settings.openvoice_checkpoints_dir) if settings.openvoice_checkpoints_dir.strip() else None
openvoice_ok = bool(openvoice_root and openvoice_root.is_dir())
checkpoints_ok = bool(checkpoints and (checkpoints / "converter" / "config.json").is_file() and (checkpoints / "converter" / "checkpoint.pth").is_file())
print(f"[{'OK' if openvoice_ok else 'MISSING'}] OpenVoice repository: {openvoice_root or 'set OPENVOICE_ROOT in .env'}")
print(f"[{'OK' if checkpoints_ok else 'MISSING'}] OpenVoice V2 checkpoints: {checkpoints or 'set OPENVOICE_CHECKPOINTS_DIR in .env'}")
if openvoice_ok:
    sys.path.insert(0, str(openvoice_root))
    checks.extend((check_import("openvoice"), check_import("melo")))
if not all(checks) or not ffmpeg or not openvoice_ok or not checkpoints_ok:
    print("Some local dependencies are missing. Follow the README setup steps, then run this check again.")
    raise SystemExit(1)
print("Local OpenVoice voice-cloning dependencies are available.")
