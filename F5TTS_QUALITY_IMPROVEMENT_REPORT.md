# F5-TTS Quality Improvement Report

## Files Changed

- `backend/app/config.py`
- `backend/app/services/dataset_service.py`
- `backend/app/services/f5tts_service.py`
- `backend/app/api/routes/voice.py`
- `backend/app/main.py`
- `backend/.env`
- `backend/.env.example`
- `frontend/src/App.jsx`
- `backend/tests/test_routes.py`
- `README.md`

## Preprocessing Improvements

- Uploaded audio is converted to mono 24 kHz WAV-compatible audio.
- Broad silence is removed and long silent gaps are collapsed.
- The backend selects a clean short F5-TTS prompt instead of sending full uploaded audio.
- The selected F5 prompt is saved as:
  `backend/data/reference_chunks/<profile_id>/reference_f5tts.wav`

## Reference Segment Selection

- Target prompt length is 10-15 seconds.
- Selection avoids obvious silence and clipping.
- The scoring prefers stable loudness and low silence percentage.

## Quality Modes

- Fast: `nfe_step=8`, `speed=0.95`, `target_rms=0.07`
- Balanced: `nfe_step=12`, `speed=0.88`, `target_rms=0.08`
- Quality: `nfe_step=16`, `speed=0.86`, `target_rms=0.08`
- Ultra: `nfe_step=24`, `speed=0.84`, `target_rms=0.08`

Default mode is `balanced`.

## Post-Processing

- Generated WAV chunks are validated after inference.
- Each generated chunk is post-processed.
- Final audio is post-processed again after concatenation.
- DC offset is removed.
- Peak is normalized to about -3 dB.
- Audio is clipped safely to avoid distortion.
- A short fade-in/fade-out is applied.

## Output Validation

The backend validates:

- file exists
- file size is greater than 1000 bytes
- WAV is readable
- duration is greater than zero
- peak does not exceed a safe clipping threshold

## Frontend Changes

- Quality dropdown includes Fast, Balanced, Quality, and Ultra.
- CPU warning remains visible.
- The synthesize button is disabled while generation is running.
- The frontend uses the returned playable `/generated_audio/...` URL.

## Backend Tests

- Backend route/service tests passed.
- Static audio serving is mounted at `/generated_audio`.
- `/outputs` is kept as a compatibility alias.

## CPU Limitations

CPU generation can still take several minutes. Use Fast or Balanced for regular
testing. Ultra is highest quality but very slow on Intel Iris Xe systems.
