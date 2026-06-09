import os
from pathlib import Path
from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from slowapi import Limiter
from slowapi.util import get_remote_address
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from app.config import settings
from app.database.db import init_db
from app.api.routes import voice, users, history
from app.utils.logger import logger

BASE_DIR = Path(__file__).resolve().parents[1]
GENERATED_AUDIO_DIR = BASE_DIR / "outputs" / "generated_audio"

app = FastAPI(title=settings.app_name, version='1.0.0')
limiter = Limiter(key_func=get_remote_address, default_limits=['60/minute'])
app.state.limiter = limiter; app.add_middleware(SlowAPIMiddleware)
origins=[x.strip() for x in settings.cors_origins.split(',')]
app.add_middleware(CORSMiddleware, allow_origins=origins, allow_credentials=True, allow_methods=['*'], allow_headers=['*'])

@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc):
    logger.warning("request validation failed path=%s errors=%s", request.url.path, exc.errors())
    return JSONResponse(
        status_code=400,
        content={
            "detail": "Request body could not be parsed. Send JSON with text, optional profile_id, language, and reference_text.",
            "errors": exc.errors(),
        },
    )

@app.on_event('startup')
def startup():
    os.makedirs(os.path.dirname(settings.database_url.removeprefix('sqlite:///')) or '.', exist_ok=True)
    init_db(); os.makedirs(settings.raw_audio_dir, exist_ok=True); GENERATED_AUDIO_DIR.mkdir(parents=True, exist_ok=True); os.makedirs(settings.voice_profiles_dir, exist_ok=True)
    logger.info(
        "TTS engine configured engine=%s f5tts_model=%s f5tts_device=%s",
        settings.tts_engine, settings.resolved_f5tts_model, settings.f5tts_device,
    )
@app.get('/health')
def health(): return {'status':'ok'}
app.include_router(voice.router, prefix='/api')
app.include_router(voice.router, prefix='/api/voice')
app.include_router(users.router, prefix='/api')
app.include_router(history.router, prefix='/api')
GENERATED_AUDIO_DIR.mkdir(parents=True, exist_ok=True)
app.mount('/generated_audio', StaticFiles(directory=str(GENERATED_AUDIO_DIR)), name='generated_audio')
app.mount('/outputs', StaticFiles(directory=str(GENERATED_AUDIO_DIR)), name='outputs')
