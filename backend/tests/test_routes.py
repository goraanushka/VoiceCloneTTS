import io
import math
import wave
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.main import app
from app.services.f5tts_service import f5tts_service


def wav_bytes(seconds=8):
    output = io.BytesIO()
    framerate = 24000
    with wave.open(output, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(framerate)
        frames = bytearray()
        for index in range(framerate * seconds):
            sample = int(9000 * math.sin(2 * math.pi * 220 * index / framerate))
            frames.extend(sample.to_bytes(2, byteorder="little", signed=True))
        wav.writeframes(bytes(frames))
    return output.getvalue()


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "raw_audio_dir", str(tmp_path / "data" / "raw"))
    monkeypatch.setattr(settings, "prepared_audio_dir", str(tmp_path / "data" / "prepared"))
    monkeypatch.setattr(settings, "reference_chunks_dir", str(tmp_path / "data" / "chunks"))
    monkeypatch.setattr(settings, "voice_profiles_dir", str(tmp_path / "data" / "voice_profiles"))
    monkeypatch.setattr(settings, "voice_profiles_file", str(tmp_path / "data" / "voice_profiles" / "profiles.json"))
    monkeypatch.setattr(settings, "speaker_profiles_dir", str(tmp_path / "models" / "profiles"))
    monkeypatch.setattr(settings, "generated_audio_dir", str(tmp_path / "outputs"))
    with TestClient(app) as test_client:
        yield test_client


def upload(client, seconds=8):
    return client.post(
        "/api/upload-reference",
        files={"file": ("sample.wav", wav_bytes(seconds), "audio/wav")},
        data={"consent_confirmed": "true", "reference_text": "This is the reference transcript."},
    )


def test_health(client):
    assert client.get("/api/health").json()["pipeline"] == "local-f5tts-zero-shot"


def test_voice_prefixed_health_alias(client):
    assert client.get("/api/voice/health").json()["engine"] == "f5tts"


def test_upload_requires_consent(client):
    response = client.post("/api/upload-reference", files={"file": ("sample.wav", wav_bytes(), "audio/wav")}, data={"consent_confirmed": "false"})
    assert response.status_code == 400


def test_prepare_validates_reference_duration(client):
    profile_id = upload(client, seconds=4).json()["profile_id"]
    response = client.post("/api/prepare-dataset", json={"profile_id": profile_id})
    assert response.status_code == 400
    assert "between 5 and 1200 seconds" in response.json()["detail"]


def test_upload_prepare_validate_and_adapt(client, monkeypatch):
    profile_id = upload(client).json()["profile_id"]
    assert client.post("/api/prepare-dataset", json={"profile_id": profile_id}).status_code == 200
    assert client.post("/api/validate-dataset", json={"profile_id": profile_id}).status_code == 200

    def fake_profile(profile_id, reference_audio):
        return {"engine": "f5tts", "reference_audio": reference_audio}

    monkeypatch.setattr("app.services.training_service.f5tts_service.create_speaker_profile", fake_profile)
    response = client.post("/api/train", json={"profile_id": profile_id})
    assert response.status_code == 200
    assert response.json()["status"] == "ready"


def test_prepare_long_reference_creates_chunks(client):
    profile_id = upload(client, seconds=18).json()["profile_id"]
    response = client.post("/api/prepare-dataset", json={"profile_id": profile_id})
    assert response.status_code == 200
    data = response.json()
    assert data["duration_seconds"] == 18
    assert data["chunks_created"] >= 2
    assert Path(data["prepared_audio"]).is_file()
    assert Path(data["reference_audio"]).is_file()
    assert data["f5tts_reference_seconds"] <= settings.f5tts_reference_seconds


def test_upload_voice_alias_accepts_existing_curl_shape(client):
    response = client.post(
        "/api/upload-voice",
        files={"file": ("sample.wav", wav_bytes(), "audio/wav")},
    )
    assert response.status_code == 200
    assert response.json()["profile_id"]
    assert "Reference text is required" in response.json()["warning"]


def test_synthesis_requires_local_profile(client):
    response = client.post("/api/synthesize", json={"profile_id": "missing", "text": "Hello"})
    assert response.status_code == 400
    assert response.json()["detail"] == "Voice profile not found. Please upload reference audio again."


def test_generate_speech_uses_f5tts_service(client, monkeypatch):
    profile_id = upload(client).json()["profile_id"]
    assert client.post("/api/prepare-dataset", json={"profile_id": profile_id}).status_code == 200

    captured = {}

    def fake_synthesize(profile_id, text, language="EN", reference_text=None, quality_mode=None, speed=None):
        captured["reference_text"] = reference_text
        captured["quality_mode"] = quality_mode
        captured["speed"] = speed
        return {"engine": "f5tts", "profile_id": profile_id, "audio_url": "/outputs/fake.wav", "filename": "fake.wav"}

    monkeypatch.setattr("app.api.routes.voice.f5tts_service.synthesize", fake_synthesize)
    response = client.post("/api/generate-speech", json={"profile_id": profile_id, "text": "Hello", "reference_text": "override transcript", "quality_mode": "quality", "speed": 0.88})
    assert response.status_code == 200
    assert response.json()["engine"] == "f5tts"
    assert captured["reference_text"] == "override transcript"
    assert captured["quality_mode"] == "quality"
    assert captured["speed"] == 0.88


def test_generate_speech_accepts_simple_json_shape(client, monkeypatch):
    captured = {}

    def fake_synthesize(profile_id, text, language="en", reference_text=None, quality_mode=None, speed=None):
        captured.update({
            "profile_id": profile_id,
            "text": text,
            "language": language,
            "reference_text": reference_text,
            "quality_mode": quality_mode,
            "speed": speed,
        })
        return {"engine": "f5tts", "profile_id": profile_id, "audio_url": "/outputs/fake.wav", "filename": "fake.wav"}

    monkeypatch.setattr("app.api.routes.voice.f5tts_service.synthesize", fake_synthesize)
    response = client.post(
        "/api/generate-speech",
        json={
            "profile_id": "optional-profile-id",
            "text": " Text to synthesize ",
            "language": "en",
            "reference_text": "Transcript of reference audio",
            "quality_mode": "balanced",
            "speed": 0.82,
        },
    )
    assert response.status_code == 200
    assert captured == {
        "profile_id": "optional-profile-id",
        "text": "Text to synthesize",
        "language": "en",
        "reference_text": "Transcript of reference audio",
        "quality_mode": "balanced",
        "speed": 0.82,
    }


def test_generate_speech_validation_error_is_specific(client):
    response = client.post(
        "/api/generate-speech",
        data="{bad json",
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 400
    assert "Request body could not be parsed" in response.json()["detail"]
    assert response.json()["detail"] != "Invalid request. Provide text, optional profile_id, language, and reference_text."


def test_generate_speech_requires_reference_text_when_auto_transcription_disabled(client):
    response = client.post(
        "/api/upload-voice",
        files={"file": ("sample.wav", wav_bytes(), "audio/wav")},
    )
    profile_id = response.json()["profile_id"]
    response = client.post("/api/generate-speech", json={"profile_id": profile_id, "text": "Hello"})
    assert response.status_code == 400
    assert response.json()["detail"] == "reference_text is required because auto-transcription is disabled. Please provide the transcript of your reference audio."


def test_voice_profile_debug_reports_reference_text(client):
    profile_id = upload(client).json()["profile_id"]
    assert client.post("/api/prepare-dataset", json={"profile_id": profile_id}).status_code == 200
    response = client.get(f"/api/voice-profile/{profile_id}")
    assert response.status_code == 200
    assert response.json()["engine"] == "f5tts"
    assert response.json()["reference_text_present"] is True


def test_latest_voice_profile_debug_survives_registry(client):
    profile_id = upload(client).json()["profile_id"]
    assert client.post("/api/prepare-dataset", json={"profile_id": profile_id}).status_code == 200
    response = client.get("/api/voice-profile/latest")
    assert response.status_code == 200
    assert response.json()["profile_id"] == profile_id
    assert response.json()["reference_text_present"] is True


def test_generate_speech_accepts_missing_profile_id_and_uses_latest(client, monkeypatch):
    profile_id = upload(client).json()["profile_id"]
    assert client.post("/api/prepare-dataset", json={"profile_id": profile_id}).status_code == 200

    captured = {}

    def fake_synthesize(profile_id=None, text="", language="en", reference_text=None, quality_mode=None, speed=None):
        captured["profile_id"] = profile_id
        captured["language"] = language
        return {"engine": "f5tts", "profile_id": profile_id or "latest", "audio_url": "/outputs/fake.wav", "filename": "fake.wav"}

    monkeypatch.setattr("app.api.routes.voice.f5tts_service.synthesize", fake_synthesize)
    response = client.post("/api/generate-speech", json={"text": "Hello"})
    assert response.status_code == 200
    assert captured["profile_id"] is None
    assert captured["language"] == "en"


def test_f5tts_text_cleaning_and_chunking():
    messy = "Hello\n\nthere.   This is a second sentence!  "
    assert f5tts_service.clean_text_for_f5tts(messy) == "Hello there. This is a second sentence!"
    chunks = f5tts_service.split_text_for_f5tts(
        "One short sentence. " + " ".join(["word"] * 140) + ". Final sentence.",
        max_chars=120,
    )
    assert len(chunks) > 1
    assert all(len(chunk) <= 120 for chunk in chunks)


def test_generation_text_is_independent_from_reference_text(monkeypatch, tmp_path):
    reference_audio = tmp_path / "reference.wav"
    with wave.open(str(reference_audio), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\0\0" * 24000)

    captured = []

    class FakeModel:
        def infer(self, ref_file, ref_text, gen_text, file_wave, remove_silence=False, nfe_step=None, target_rms=None, speed=None):
            captured.append((ref_text, gen_text, speed))
            with wave.open(file_wave, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(24000)
                wav.writeframes(b"\0\0" * 2400)

    monkeypatch.setattr(settings, "prepared_audio_dir", str(tmp_path / "prepared"))
    monkeypatch.setattr(f5tts_service, "initialize_f5tts", lambda: FakeModel())
    monkeypatch.setattr(f5tts_service, "_device", "cpu")
    f5tts_service.generate_f5tts_speech(
        "Never Lie by Freida McFadden is a psychological thriller. The story follows newlyweds trapped in a remote mansion during a snowstorm. As secrets unfold, the tension keeps rising.",
        reference_audio,
        tmp_path / "output.wav",
        "Gora, I'm going to read a chapter. Okay, so darkness had come to Hawkins Indiana.",
        profile_id="test-profile",
    )
    assert captured
    assert captured[0][0].startswith("Gora, I'm going to read a chapter")
    assert "Never Lie by Freida McFadden" in captured[0][1]
    assert captured[0][2] == 0.88


def test_f5tts_generation_truncates_reference_and_chunks_text(client, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "generated_audio_dir", str(tmp_path / "outputs"))
    monkeypatch.setattr(settings, "prepared_audio_dir", str(tmp_path / "prepared"))
    reference_audio = tmp_path / "reference.wav"
    with wave.open(str(reference_audio), "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(24000)
        wav.writeframes(b"\0\0" * 24000)

    captured = {}

    class FakeModel:
        def infer(self, ref_file, ref_text, gen_text, file_wave, remove_silence=False, nfe_step=None, target_rms=None, speed=None):
            assert len(ref_text) <= settings.f5tts_max_ref_text_chars
            assert len(gen_text) <= settings.f5tts_max_gen_text_chars
            captured["nfe_step"] = nfe_step
            captured["speed"] = speed
            with wave.open(file_wave, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(24000)
                wav.writeframes(b"\0\0" * 2400)

    monkeypatch.setattr(f5tts_service, "initialize_f5tts", lambda: FakeModel())
    monkeypatch.setattr(f5tts_service, "_device", "cpu")
    result = f5tts_service.generate_f5tts_speech(
        " ".join(["Generate"] * 220),
        reference_audio,
        tmp_path / "outputs" / "final.wav",
        " ".join(["Reference"] * 120),
        profile_id="test-profile",
        quality_mode="fast",
        speed=2.0,
    )
    assert Path(result["output"]).is_file()
    assert "reference_text was too long" in result["warning"]
    assert "split into smaller" in result["warning"]
    assert result["nfe_step"] == 8
    assert result["speed"] == 1.05
    assert captured["speed"] == 1.05


def test_f5tts_cpu_quality_steps():
    assert f5tts_service._nfe_step_for_quality("fast") == 8
    assert f5tts_service._nfe_step_for_quality("balanced") == 12
    assert f5tts_service._nfe_step_for_quality("quality") == 16
    assert f5tts_service._nfe_step_for_quality("high") == 16
    assert f5tts_service._nfe_step_for_quality("ultra") == 24
    assert f5tts_service._speed_for_quality("fast") == 0.95
    assert f5tts_service._speed_for_quality("balanced") == 0.88
    assert f5tts_service._speed_for_quality("quality") == 0.86
    assert f5tts_service._speed_for_quality("ultra") == 0.84
    assert f5tts_service._speed_for_quality("balanced", 0.4) == 0.8
    assert f5tts_service._speed_for_quality("balanced", 2.0) == 1.05
