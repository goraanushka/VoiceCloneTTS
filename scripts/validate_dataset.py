import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.services.training_service import training_service

profile_id = sys.argv[1] if len(sys.argv) > 1 else ""
if not profile_id:
    raise SystemExit("Usage: python scripts/validate_dataset.py PROFILE_ID")
print(training_service.validate_dataset(profile_id))
