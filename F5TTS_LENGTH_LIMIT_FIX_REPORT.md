# F5-TTS Length Limit Fix Report

## Root Cause

F5-TTS can exceed its internal sequence limit around 8192 positions when the
backend sends a long reference transcript, long target text, or long reference
audio prompt. The failing symptom was:

`The size of tensor a (...) must match the size of tensor b (8192)`

## Fixes Added

- Added F5-TTS length config:
  - `F5TTS_REFERENCE_SECONDS=12`
  - `F5TTS_MAX_REFERENCE_SECONDS=15`
  - `F5TTS_MAX_REF_TEXT_CHARS=350`
  - `F5TTS_MAX_GEN_TEXT_CHARS=300`
  - `F5TTS_NFE_STEP=8`
- Forced `F5TTS_DEVICE=cpu` for Intel Iris Xe / non-CUDA systems.
- Dataset preparation now writes a short F5 reference file:
  `backend/data/prepared_audio/<profile_id>_reference_audio_f5tts.wav`
- F5-TTS receives the short reference audio, not the whole prepared long prompt.
- Reference text is cleaned, normalized, and truncated at a word boundary.
- Long generation text is split into sentence/word chunks and generated as
  multiple temporary WAV files.
- Chunk WAV files are concatenated into the final output WAV.
- Tensor length errors are converted into a clear user-facing error.
- Frontend now warns if the reference transcript is longer than 500 chars.

## Manual Reference Text Rule

Whisper remains disabled. Because there is no automatic alignment, the user
should paste only the words spoken in the selected 20-30 second reference clip,
not a full chapter transcript.

## Runtime

- Active engine: F5-TTS
- Device: CPU
- Whisper: disabled
- OpenVoice: inactive
- Manual `reference_text`: still required

## Commands

```powershell
cd C:\Users\HP\Downloads\VoiceCloneTTS\VoiceCloneTTS\backend
.\venv\Scripts\Activate.ps1
python -m uvicorn app.main:app
```

Short generation:

```powershell
curl.exe -X POST 'http://127.0.0.1:8000/api/generate-speech' `
  -H 'Content-Type: application/json' `
  --data-raw '{"text":"Hello, this is a short F5 TTS test.","language":"en","reference_text":"This is my reference voice audio."}'
```

## Verification

- Backend compile check passed.
- Backend route/service tests passed: `16 passed`.
- Frontend build passed.
- Active runtime search found no Whisper/ASR imports in the active route flow.
- The only `local_tts_service` hit is the inactive legacy OpenVoice service file,
  which is not imported by `backend/app/api/routes/voice.py`.
