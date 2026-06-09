import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.local_tts_service import local_tts_service

if len(sys.argv) < 3:
    raise SystemExit('Usage: python scripts/test_voice.py PROFILE_ID "Text to synthesize"')
profile_id, text = sys.argv[1], " ".join(sys.argv[2:])
try:
    print(local_tts_service.synthesize(profile_id, text))
except (ValueError, RuntimeError) as exc:
    print(exc)
    raise SystemExit(1)
