from threading import Lock

from app.services.dataset_service import dataset_service
from app.services.f5tts_service import f5tts_service


class TrainingService:
    """F5-TTS uses zero-shot reference audio, not fake from-scratch training."""

    def __init__(self):
        self.state = {"status": "idle", "message": "Upload and prepare a reference voice sample."}
        self._lock = Lock()
        self._active_profiles = set()

    def validate_dataset(self, profile_id):
        return dataset_service.validate_reference(profile_id)

    def train(self, profile_id):
        with self._lock:
            if profile_id in self._active_profiles:
                raise ValueError("A local speaker profile is already being created for this reference.")
            self._active_profiles.add(profile_id)
        try:
            validation = self.validate_dataset(profile_id)
            profile = f5tts_service.create_speaker_profile(profile_id, validation["prepared_audio"])
            self.state = {
                "status": "ready",
                "profile_id": profile_id,
                "engine": "f5tts",
                "message": "F5-TTS reference profile is ready. You can synthesize speech now.",
                "profile": profile,
            }
            return self.state
        finally:
            with self._lock:
                self._active_profiles.discard(profile_id)

    def status(self):
        return self.state


training_service = TrainingService()
