from pathlib import Path

from pydantic_settings import BaseSettings

BACKEND_ROOT = Path(__file__).resolve().parents[1]


class Settings(BaseSettings):
    app_name: str = "VoiceCloneTTS"
    database_url: str = "sqlite:///./voiceclone.db"
    log_dir: str = "logs"
    max_upload_mb: int = 250
    min_reference_seconds: float = 5.0
    max_reference_seconds: float = 1200.0
    sample_rate: int = 22050
    reference_chunk_seconds: float = 8.0
    selected_reference_min_seconds: float = 15.0
    selected_reference_max_seconds: float = 30.0
    silence_min_length_ms: int = 700
    silence_threshold_db: float = -40.0
    enable_auto_transcription: bool = False
    data_dir: str = "data"
    models_dir: str = "models"
    outputs_dir: str = "outputs"
    raw_audio_dir: str = "data/raw_audio"
    prepared_audio_dir: str = "data/prepared_audio"
    reference_chunks_dir: str = "data/reference_chunks"
    voice_profiles_dir: str = "data/voice_profiles"
    voice_profiles_file: str = "data/voice_profiles/profiles.json"
    speaker_profiles_dir: str = "models/speaker_profiles"
    generated_audio_dir: str = "outputs/generated_audio"
    tts_engine: str = "f5tts"
    f5tts_model: str = "F5TTS_Base"
    f5tts_model_name: str = ""
    f5tts_model_path: str = ""
    f5tts_vocab_path: str = ""
    f5tts_device: str = "cpu"
    f5tts_target_sample_rate: int = 24000
    f5tts_reference_seconds: float = 20.0
    f5tts_min_reference_seconds: float = 15.0
    f5tts_max_reference_seconds: float = 30.0
    f5tts_max_ref_text_chars: int = 350
    f5tts_max_gen_text_chars: int = 320
    f5tts_quality_mode: str = "balanced"
    f5tts_nfe_step: int = 24
    f5tts_speed: float = 0.68
    f5tts_target_rms: float = 0.08
    openvoice_runner: str = "openvoice_runner.py"
    openvoice_python: str = ""
    openvoice_root: str = ""
    openvoice_checkpoints_dir: str = ""
    openvoice_device: str = "cpu"
    cuda_visible_devices: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:5174,http://127.0.0.1:5174"

    def path(self, value: str) -> Path:
        path = Path(value).expanduser()
        return (path if path.is_absolute() else BACKEND_ROOT / path).resolve()

    @property
    def resolved_f5tts_model(self) -> str:
        return (self.f5tts_model_name or self.f5tts_model or "F5TTS_Base").strip()

    class Config:
        env_file = ".env"


settings = Settings()
