# Final F5-TTS Fix Report

## What Changed

- `/api/generate-speech` now accepts `text`, optional `profile_id`, optional `language`, and optional `reference_text`.
- Uploaded/prepared F5-TTS profiles are persisted in `backend/data/voice_profiles/profiles.json`.
- If `profile_id` is missing, generation can use the latest valid stored F5-TTS profile.
- `reference_text` resolution is now request override first, then stored profile transcript.
- Missing transcript errors now clearly say: `reference_text is required because auto-transcription is disabled. Please provide the transcript of your reference audio.`
- Added safe debug endpoints:
  - `GET /api/voice-profile/latest`
  - `GET /api/voice-profile/{profile_id}`
- FastAPI validation errors now return a clearer 400 response instead of a generic 422 body.
- Frontend generation sends `language: "en"` and includes the manual `reference_text`.

## Active Runtime

- Active TTS engine: `f5tts`
- Active model config: `F5TTS_MODEL=F5TTS_Base`
- Auto transcription: disabled with `ENABLE_AUTO_TRANSCRIPTION=false`
- Whisper/STT: not loaded by active backend/frontend runtime
- OpenVoice: inactive in current route flow
- F5-TTS generation prompt: trimmed locally to `F5TTS_MAX_REFERENCE_SECONDS`
  seconds so long uploads do not exceed the model prompt length.

## Correct PowerShell Tests

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\backend
.\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

Upload:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/upload-voice" -F "file=@C:\Users\HP\Downloads\testing_30sec.wav" -F "reference_text=This is my reference voice audio."
```

Check latest profile:

```powershell
curl.exe -X GET "http://127.0.0.1:8000/api/voice-profile/latest"
```

Generate:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/generate-speech" -H "Content-Type: application/json" -d '{"profile_id":"PROFILE_ID","text":"Hello test.","reference_text":"This is my reference voice audio."}'
```

## Notes

- Use a 30 second or longer reference file unless you changed `MIN_REFERENCE_SECONDS`.
- If `profile_id` is old or invalid, upload the reference audio again so the registry can persist the profile.
