# VoiceCloneTTS

Local reference voice cloning with React, FastAPI, and F5-TTS.

The app never calls a paid TTS API or a hosted speech API. Reference audio and
generated WAV files stay on your machine.

## Current Engine

Active engine: `f5tts`

The backend accepts clean single-speaker reference audio of about 2 minutes.
F5-TTS works best with a compact prompt, so the backend preprocesses uploads into
mono 24 kHz WAV, removes broad silence, and selects a clean short speech prompt
for inference. Supplying 1-3 lines of exact matching reference transcript
improves voice similarity.

Auto-transcription is disabled. The app does not load Whisper or any extra
speech-to-text model. Provide `reference_text` manually for generation.

## Install

See [SETUP_F5TTS.md](SETUP_F5TTS.md) for the full local setup.

Short version:

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\backend
py -3.10 -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements-torch-cpu.txt
python -m pip install -r requirements.txt
python -m pip install git+https://github.com/SWivid/F5-TTS.git
```

## Run

Backend:

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\backend
.\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

Frontend:

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\frontend
npm install
npm run dev
```

## API Test

PowerShell:

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/upload-voice" -F "file=@C:\Users\HP\Downloads\my_voice.wav" -F "reference_text=This is the transcript matching my voice sample."
curl.exe -X GET "http://127.0.0.1:8000/api/voice-profile/latest"
curl.exe -X POST 'http://127.0.0.1:8000/api/generate-speech' `
  -H 'Content-Type: application/json' `
  --data-raw '{"profile_id":"PROFILE_ID","text":"Hello, this is a short F5 TTS test.","language":"en","reference_text":"This is my reference voice audio."}'
```

CMD-compatible one-liner:

```cmd
curl.exe -X POST "http://127.0.0.1:8000/api/generate-speech" -H "Content-Type: application/json" --data-raw "{\"profile_id\":\"PROFILE_ID\",\"text\":\"Hello test.\",\"language\":\"en\",\"reference_text\":\"This is my reference voice audio.\"}"
```

`profile_id` is optional for `/api/generate-speech` after one prepared profile
exists; the backend falls back to the latest valid F5-TTS profile stored in
`backend/data/voice_profiles/profiles.json`.

## Common Errors

- `F5-TTS is not installed`: run the F5-TTS install command in the backend venv.
- `FFmpeg is required`: install FFmpeg and add its `bin` folder to PATH.
- Poor similarity: use clean single-speaker audio with no music/echo and provide 1-3 exact matching transcript lines.

## Quality Settings

Backend `.env` supports:

- `F5TTS_QUALITY_MODE=fast|balanced|quality|ultra`
- `F5TTS_NFE_STEP=12`
- `F5TTS_SPEED=0.88`
- `F5TTS_TARGET_RMS=0.08`
- `F5TTS_REFERENCE_SECONDS=12`
- `F5TTS_MIN_REFERENCE_SECONDS=5`
- `F5TTS_MAX_REFERENCE_SECONDS=15`
- `F5TTS_MAX_REF_TEXT_CHARS=350`
- `F5TTS_MAX_GEN_TEXT_CHARS=320`

Quality modes:

- `fast`: `nfe_step=8`, `speed=0.95`, `target_rms=0.07`
- `balanced`: `nfe_step=12`, `speed=0.88`, `target_rms=0.08` (default)
- `quality`: `nfe_step=16`, `speed=0.86`, `target_rms=0.08`
- `ultra`: `nfe_step=24`, `speed=0.84`, `target_rms=0.08` (very slow on CPU)

If speech sounds rushed, choose `balanced` with `speed=0.88` or `slow` pace
from the frontend. Speed is clamped between `0.80` and `1.05`.

## Manual Testing Checklist

1. Install Python requirements in the backend venv.
2. Install FFmpeg and confirm `ffmpeg` is available in PATH.
3. Run backend: `python -m uvicorn app.main:app --reload`.
4. Run frontend: `npm run dev`.
5. Upload clean single-speaker reference voice with no music or echo.
6. Enter 1-3 lines of exact reference transcript for that voice sample.
7. Generate one short sentence and play the output.
8. Generate a longer paragraph and confirm the backend chunks it safely.
9. Confirm the output WAV plays in the browser.
