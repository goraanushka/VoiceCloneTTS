from fastapi import APIRouter

router = APIRouter()


@router.get("/pipeline-info")
def pipeline_info():
    return {
        "pipeline": "local-f5tts-zero-shot",
        "engine": "f5tts",
        "message": "Upload a reference, prepare it, then synthesize locally with F5-TTS.",
    }
