# F5-TTS Reference Text Fix Report

## Bug Found

Generation failed with:

```text
reference_text is required because auto-transcription is disabled.
```

The frontend uploaded `reference_text`, but synthesize requests did not send it
as a fallback. The backend also needed clearer profile metadata checks and a
better error when an old profile lacks stored transcript text.

## Files Changed

- `backend/app/api/routes/voice.py`
- `backend/app/services/dataset_service.py`
- `backend/app/services/f5tts_service.py`
- `backend/tests/test_routes.py`
- `frontend/src/App.jsx`
- `F5TTS_REFERENCE_TEXT_FIX_REPORT.md`

## Reference Text Flow Now

1. Frontend requires transcript text before upload.
2. Frontend sends `reference_text` in `/api/upload-voice` form data.
3. Backend stores the cleaned text in raw upload metadata.
4. Backend copies the text into prepared profile/chunk metadata.
5. Frontend sends `reference_text` again in `/api/generate-speech` as a fallback.
6. Backend uses request text first, then stored profile text.
7. If neither exists, backend returns:

```text
reference_text is required because auto-transcription is disabled. Please upload again with reference_text or provide reference_text in this request.
```

## Profile ID Handling

Upload responses return `profile_id`, and the frontend stores the latest value.
The debug endpoint `GET /api/voice-profile/{profile_id}` reports whether the
prepared profile has reference text without returning the transcript content.

## Whisper Status

`ENABLE_AUTO_TRANSCRIPTION=false` remains configured. Active backend and frontend
code do not import or call Whisper, faster-whisper, Hugging Face ASR pipelines,
or transcription functions.

## Test Commands

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\backend
.\venv\Scripts\Activate.ps1
python -m compileall -q app tests
python -m pytest -q tests\test_routes.py
```

## Manual Curl Tests

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/upload-voice" -F "file=@C:\Users\HP\Downloads\testing_20sec.wav" -F "reference_text=This is my reference voice audio."
curl.exe -X POST "http://127.0.0.1:8000/api/generate-speech" -H "Content-Type: application/json" -d "{\"text\":\"Hello, this is a short F5 TTS test.\",\"reference_text\":\"This is my reference voice audio.\"}"
```

## Remaining Note

Real generation still depends on a working local F5-TTS install and cached model
weights. The active model remains `F5TTS_Base`.
