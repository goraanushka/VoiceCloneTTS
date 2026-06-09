# F5-TTS Migration Report

## Files Changed

- `backend/app/config.py`
- `backend/.env`
- `backend/.env.example`
- `backend/app/services/f5tts_service.py`
- `backend/app/services/dataset_service.py`
- `backend/app/services/training_service.py`
- `backend/app/api/routes/voice.py`
- `backend/app/api/routes/users.py`
- `backend/app/main.py`
- `backend/requirements.txt`
- `backend/tests/test_routes.py`
- `frontend/src/App.jsx`
- `README.md`
- `SETUP_F5TTS.md`

## Active Engine

Active engine is now `f5tts`.
Active model is `F5TTS_Base`.
Auto-transcription is disabled with `ENABLE_AUTO_TRANSCRIPTION=false`; active
generation requires manual `reference_text` and does not call Whisper/ASR.

`/api/generate-speech` and `/api/synthesize` call `f5tts_service.synthesize`.
`/api/train` is now a compatibility step that marks the prepared F5-TTS
reference profile ready.

## OpenVoice Backup Status

OpenVoice files were not deleted or moved yet because F5-TTS is not installed in
the backend venv at the time of this migration. Per the safety rule, OpenVoice
should only be moved to `_openvoice_backup` after real F5-TTS generation is
confirmed.

## Requirements

`requirements.txt` documents the official local F5-TTS install command:

```powershell
python -m pip install git+https://github.com/SWivid/F5-TTS.git
```

## Test Results

Backend compile and route tests should pass without importing F5-TTS because the
F5-TTS model is lazy-loaded only during actual generation.

Real generation still requires installing F5-TTS and allowing its local model
weights to be available.

## Remaining Limitation

F5-TTS generation was not confirmed in this environment because `f5_tts` was not
installed. After installing F5-TTS, run the upload and generation curl commands
from `SETUP_F5TTS.md`.
