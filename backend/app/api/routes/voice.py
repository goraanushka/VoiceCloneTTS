from typing import Optional

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.services.dataset_service import dataset_service
from app.services.f5tts_service import f5tts_service
from app.services.training_service import training_service
from app.utils.logger import logger

router = APIRouter()


class ProfileRequest(BaseModel):
    profile_id: str = Field(..., min_length=1, max_length=64)


class SynthesizeRequest(BaseModel):
    profile_id: Optional[str] = None
    text: str = Field(..., min_length=1)
    language: str = "en"
    reference_text: Optional[str] = None
    quality_mode: str = "balanced"
    speed: Optional[float] = None


class GenerateSpeechRequest(BaseModel):
    text: str = Field(..., min_length=1)
    profile_id: Optional[str] = None
    language: str = "en"
    reference_text: Optional[str] = None
    quality_mode: str = "balanced"
    speed: Optional[float] = None


def clean_error(exc):
    logger.exception("local voice operation failed")
    return HTTPException(400 if isinstance(exc, ValueError) else 500, str(exc))


@router.get("/health")
def api_health():
    return {"status": "ok", "pipeline": "local-f5tts-zero-shot", "engine": "f5tts"}


@router.post("/upload-reference")
async def upload_reference(file: UploadFile = File(...), consent_confirmed: bool = Form(...), reference_text: str | None = Form(default=None)):
    if not consent_confirmed:
        raise HTTPException(400, "Permission confirmation is required.")
    try:
        return {**await dataset_service.save_upload(file, reference_text), "engine": "f5tts", "message": "Reference voice uploaded. Prepare it next."}
    except Exception as exc:
        raise clean_error(exc) from exc


@router.post("/upload-dataset")
async def upload_dataset(file: UploadFile = File(...), consent_confirmed: bool = Form(...), reference_text: str | None = Form(default=None)):
    return await upload_reference(file, consent_confirmed, reference_text)


@router.post("/upload-voice")
async def upload_voice(file: UploadFile = File(...), consent_confirmed: bool = Form(default=True), reference_text: str | None = Form(default=None)):
    uploaded = await upload_reference(file, consent_confirmed, reference_text)
    prepared = dataset_service.prepare_reference(uploaded["profile_id"])
    return {
        **uploaded,
        **prepared,
        "success": True,
        "engine": "f5tts",
        "message": "Reference voice uploaded and prepared for local F5-TTS.",
    }


@router.post("/prepare-dataset")
def prepare_dataset(request: ProfileRequest):
    try:
        result = dataset_service.prepare_reference(request.profile_id)
        result.setdefault("message", "Reference audio prepared. Validate it next.")
        return result
    except Exception as exc:
        raise clean_error(exc) from exc


@router.post("/validate-dataset")
def validate_dataset(request: ProfileRequest):
    try:
        return training_service.validate_dataset(request.profile_id)
    except Exception as exc:
        raise clean_error(exc) from exc


@router.post("/train")
def train(request: ProfileRequest):
    try:
        return training_service.train(request.profile_id)
    except Exception as exc:
        raise clean_error(exc) from exc


@router.get("/training-status")
def training_status():
    return training_service.status()


@router.get("/voice-profile/status")
def voice_profile_status():
    return training_service.status()


@router.get("/voice-profile/chunks/{profile_id}")
def voice_profile_chunks(profile_id: str):
    try:
        return dataset_service.chunks(profile_id)
    except Exception as exc:
        raise clean_error(exc) from exc


@router.get("/voice-profile/latest")
def latest_voice_profile():
    try:
        return dataset_service.safe_profile_metadata()
    except Exception as exc:
        raise clean_error(exc) from exc


@router.get("/voice-profile/{profile_id}")
def voice_profile(profile_id: str):
    try:
        return dataset_service.safe_profile_metadata(profile_id)
    except Exception as exc:
        raise clean_error(exc) from exc


@router.post("/synthesize")
def synthesize(request: SynthesizeRequest):
    try:
        text = (request.text or "").strip()
        if not text:
            raise HTTPException(status_code=400, detail="Text is required.")
        return f5tts_service.synthesize(
            request.profile_id,
            text,
            request.language or "en",
            request.reference_text,
            request.quality_mode,
            request.speed,
        )
    except HTTPException:
        raise
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("local voice operation failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc


@router.post("/generate-speech")
async def generate_speech(request: GenerateSpeechRequest):
    text = (request.text or "").strip()
    if not text:
        raise HTTPException(status_code=400, detail="Text is required.")
    logger.info(
        "generate-speech parsed body text_present=%s profile_id=%s language=%s ref_text_present=%s quality_mode=%s speed=%s",
        bool(text),
        request.profile_id,
        request.language,
        bool(request.reference_text and request.reference_text.strip()),
        request.quality_mode,
        request.speed,
    )
    try:
        return f5tts_service.synthesize(
            profile_id=request.profile_id,
            text=text,
            language=request.language or "en",
            reference_text=request.reference_text,
            quality_mode=request.quality_mode,
            speed=request.speed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        logger.exception("local voice operation failed")
        raise HTTPException(status_code=500, detail=str(exc)) from exc
