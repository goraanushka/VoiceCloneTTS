# Final Request Schema Fix Report

## Root Cause

`/api/generate-speech` was close to the right shape, but request validation was
still too easy to trip before route code ran. The global validation handler also
hid the exact parse problem behind the old generic message:

`Invalid request. Provide text, optional profile_id, language, and reference_text.`

This made valid-looking curl/frontend requests hard to debug when PowerShell
quoting produced malformed JSON.

## Backend Schema

The active generate model is now:

```python
class GenerateSpeechRequest(BaseModel):
    text: str = Field(..., min_length=1)
    profile_id: Optional[str] = None
    language: str = "en"
    reference_text: Optional[str] = None
```

The route uses FastAPI/Pydantic body parsing only and logs:

`generate-speech parsed body text_present=%s profile_id=%s language=%s ref_text_present=%s`

## Frontend Payload

The frontend sends:

```javascript
{
  profile_id: profileId || null,
  text: textToSynthesize,
  language: 'en',
  reference_text: transcript,
}
```

It validates blank text and blank reference transcript before calling the
backend.

## Profile Persistence

Profiles persist in:

`backend/data/voice_profiles/profiles.json`

Stored records include `profile_id`, `reference_audio`, `reference_text`,
`engine`, `created_at`, `selected_reference_audio`, `source_seconds`, and
`chunks`.

## Curl Commands

PowerShell:

```powershell
curl.exe -X POST 'http://127.0.0.1:8000/api/generate-speech' `
  -H 'Content-Type: application/json' `
  --data-raw '{"profile_id":"PROFILE_ID","text":"Hello, this is a short F5 TTS test.","language":"en","reference_text":"This is my reference voice audio."}'
```

CMD:

```cmd
curl.exe -X POST "http://127.0.0.1:8000/api/generate-speech" -H "Content-Type: application/json" --data-raw "{\"profile_id\":\"PROFILE_ID\",\"text\":\"Hello test.\",\"language\":\"en\",\"reference_text\":\"This is my reference voice audio.\"}"
```

## Runtime Confirmation

- Active engine: F5-TTS
- Whisper: disabled
- OpenVoice: inactive in frontend/backend route flow
- Manual `reference_text`: required when profile does not already store it
