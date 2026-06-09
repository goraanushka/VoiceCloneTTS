# Clean ZIP Instructions

Zip only source code and empty folder placeholders.

Do not include:

- `backend/venv/` or any virtual environment
- `frontend/node_modules/`, `dist/`, or `build/`
- Python caches such as `__pycache__/`, `.pytest_cache/`, or `*.pyc`
- `backend/data/raw_audio/`, `backend/data/prepared_audio/`, or uploaded references
- `backend/outputs/` or `backend/models/speaker_profiles/`
- `.env`, databases, logs, caches, model weights, or old ZIP files

From the parent folder in PowerShell:

```powershell
Compress-Archive -LiteralPath .\VoiceCloneTTS -DestinationPath .\VoiceCloneTTS-clean.zip
```

7-Zip is also suitable. Inspect the archive before sharing it.
