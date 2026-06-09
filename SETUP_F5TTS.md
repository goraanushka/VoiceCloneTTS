# F5-TTS Setup

## What Changed

The active backend generation path now uses `backend/app/services/f5tts_service.py`.
OpenVoice files are still present, but active API routes no longer import or call
the OpenVoice service.

## Install FFmpeg

```powershell
ffmpeg -version
ffprobe -version
```

If those commands fail, install FFmpeg and add its `bin` folder to `PATH`.

## Install Backend

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\backend
.\venv\Scripts\Activate.ps1
python --version
pip --version
python -m pip install --upgrade pip setuptools wheel
python -m pip install -r requirements.txt
python -m pip install git+https://github.com/SWivid/F5-TTS.git
```

The official F5-TTS CLI is `f5-tts_infer-cli`. This project is configured to use
`F5TTS_Base` because that model is already available in your local cache.

## Config

`backend/.env` should include:

```env
TTS_ENGINE=f5tts
F5TTS_MODEL=F5TTS_Base
F5TTS_MODEL_NAME=
F5TTS_MODEL_PATH=
F5TTS_VOCAB_PATH=
F5TTS_DEVICE=auto
F5TTS_TARGET_SAMPLE_RATE=24000
ENABLE_AUTO_TRANSCRIPTION=false
MAX_UPLOAD_MB=250
MAX_REFERENCE_SECONDS=1200
```

`F5TTS_DEVICE=auto` uses CUDA when PyTorch reports CUDA is available, otherwise
CPU. CPU generation can be slow.

## Start Backend

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\backend
.\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

## Start Frontend

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\frontend
npm install
npm run dev
```

## Test Upload

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/upload-voice" -F "file=@C:\Users\HP\Downloads\my_voice.wav" -F "reference_text=This is the transcript matching my voice sample."
```

## Test Generation

```powershell
curl.exe -X POST "http://127.0.0.1:8000/api/generate-speech" -H "Content-Type: application/json" -d "{\"text\":\"Hello, this is my F5 TTS voice cloning test.\"}"
```

Auto-transcription is disabled. If you did not provide `reference_text` during
upload, generation returns:

```text
reference_text is required because auto-transcription is disabled.
```

## Accuracy Notes

F5-TTS works best with clean single-speaker reference audio and matching
reference text. The backend supports long uploads, but it selects a compact clean
reference segment instead of sending a whole 10+ minute file to inference.

## Troubleshooting

- `F5-TTS is not installed`: install the official package in the backend venv.
- Model download/cache error: keep `F5TTS_MODEL=F5TTS_Base` unless you have fully downloaded `F5TTS_v1_Base`.
- Whisper download starts: stop the backend and confirm `ENABLE_AUTO_TRANSCRIPTION=false`; active generation should require manual `reference_text`.
- CPU is slow: use a compatible CUDA PyTorch install if your GPU driver supports it.
