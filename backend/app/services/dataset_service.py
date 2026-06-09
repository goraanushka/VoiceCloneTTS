import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from pydub import AudioSegment, effects, silence

from app.config import settings
from app.utils.helpers import safe_filename
from app.utils.logger import logger

SUPPORTED_AUDIO = {".wav", ".mp3", ".m4a", ".flac", ".ogg"}


class DatasetService:
    def ensure_directories(self):
        for directory in (
            settings.raw_audio_dir,
            settings.prepared_audio_dir,
            settings.reference_chunks_dir,
            settings.voice_profiles_dir,
        ):
            settings.path(directory).mkdir(parents=True, exist_ok=True)

    async def save_upload(self, file, reference_text=""):
        self.ensure_directories()
        extension = Path(file.filename or "").suffix.lower()
        if extension not in SUPPORTED_AUDIO:
            raise ValueError("Unsupported audio extension. Use .wav, .mp3, .m4a, .flac, or .ogg.")
        content = await file.read()
        if not content:
            raise ValueError("Reference audio file is empty.")
        if len(content) > settings.max_upload_mb * 1024 * 1024:
            raise ValueError(f"Reference audio is larger than {settings.max_upload_mb} MB.")
        profile_id = uuid.uuid4().hex[:12]
        destination = settings.path(settings.raw_audio_dir) / f"{profile_id}_{safe_filename(file.filename)}"
        destination.write_bytes(content)
        reference_text = (reference_text or "").strip()
        metadata = {
            "profile_id": profile_id,
            "filename": destination.name,
            "source_audio": str(destination),
            "reference_audio": str(destination),
            "size": len(content),
            "reference_text": reference_text,
            "reference_text_provided": bool(reference_text),
            "auto_transcription_enabled": settings.enable_auto_transcription,
            "engine": "f5tts",
            "created_at": self._now(),
        }
        (settings.path(settings.raw_audio_dir) / f"{profile_id}.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        logger.info("reference audio uploaded profile_id=%s path=%s bytes=%s", profile_id, destination, len(content))
        return {
            "profile_id": profile_id,
            "filename": destination.name,
            "size": len(content),
            "reference_text_provided": bool(reference_text),
            "warning": "" if reference_text else "Reference text is required for best F5-TTS quality. Please paste the transcript of the reference audio.",
        }

    def prepare_reference(self, profile_id):
        self.ensure_directories()
        matches = list(settings.path(settings.raw_audio_dir).glob(f"{profile_id}_*"))
        if len(matches) != 1:
            raise ValueError("Reference audio profile was not found. Upload the voice sample again.")
        source = matches[0]
        upload_metadata = self.upload_metadata(profile_id)
        destination = settings.path(settings.prepared_audio_dir) / f"{profile_id}.wav"
        chunks_dir = settings.path(settings.reference_chunks_dir) / profile_id
        try:
            audio = AudioSegment.from_file(source)
        except FileNotFoundError as exc:
            raise RuntimeError("FFmpeg is required. Install FFmpeg and add ffmpeg.exe to PATH.") from exc
        except Exception as exc:
            raise ValueError(f"Could not decode reference audio: {source.name}. The file may be corrupt or unsupported.") from exc
        seconds = len(audio) / 1000
        if not settings.min_reference_seconds <= seconds <= settings.max_reference_seconds:
            raise ValueError(
                f"Reference audio must be between {settings.min_reference_seconds:g} "
                f"and {settings.max_reference_seconds:g} seconds."
            )
        audio = self._preprocess_audio(audio)
        speech = self._speech_only_audio(audio)
        if len(speech) < settings.f5tts_min_reference_seconds * 1000:
            raise ValueError(
                f"Reference audio must contain at least {settings.f5tts_min_reference_seconds:g} seconds "
                "of clean speech after silence filtering."
            )
        chunks = self._export_chunks(profile_id, speech, chunks_dir)
        selected = self._select_reference_chunk(chunks)
        selected["audio"].export(destination, format="wav")
        f5tts_reference = chunks_dir / "reference_f5tts.wav"
        f5tts_audio = self._select_f5tts_prompt(speech)
        f5tts_audio.export(f5tts_reference, format="wav")
        metadata = {
            "profile_id": profile_id,
            "source_audio": str(source),
            "reference_audio": str(f5tts_reference),
            "full_prepared_audio": str(destination),
            "prepared_audio": str(destination),
            "selected_reference_audio": str(f5tts_reference),
            "engine": "f5tts",
            "duration_seconds": round(seconds, 2),
            "usable_speech_seconds": round(len(speech) / 1000, 2),
            "sample_rate": settings.sample_rate,
            "chunk_seconds": settings.reference_chunk_seconds,
            "f5tts_reference_seconds": round(len(f5tts_audio) / 1000, 2),
            "chunks_created": len(chunks),
            "selected_chunk": {
                "path": str(selected["path"]),
                "duration_seconds": round(selected["duration_seconds"], 2),
                "dBFS": round(selected["dBFS"], 2),
                "score": round(selected["score"], 2),
            },
            "reference_text": upload_metadata.get("reference_text", ""),
            "reference_text_provided": bool(upload_metadata.get("reference_text", "")),
            "auto_transcription_enabled": settings.enable_auto_transcription,
            "created_at": upload_metadata.get("created_at") or self._now(),
            "quality_warnings": [],
        }
        (chunks_dir / "metadata.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
        self._save_profile_record(metadata)
        logger.info(
            "reference audio prepared profile_id=%s source_seconds=%.2f usable_seconds=%.2f chunks=%s selected=%s",
            profile_id, seconds, len(speech) / 1000, len(chunks), selected["path"],
        )
        return {
            "profile_id": profile_id,
            "prepared_audio": str(destination),
            "reference_audio": str(f5tts_reference),
            "reference_text_present": metadata["reference_text_provided"],
            "duration_seconds": round(seconds, 2),
            "usable_speech_seconds": round(len(speech) / 1000, 2),
            "f5tts_reference_seconds": round(len(f5tts_audio) / 1000, 2),
            "selected_seconds": round(len(f5tts_audio) / 1000, 2),
            "chunks_created": len(chunks),
            "selected_reference_segment": str(selected["path"]),
            "reference_text_provided": metadata["reference_text_provided"],
            "warning": "" if metadata["reference_text_provided"] else "Reference text is required for best F5-TTS quality. Please paste the transcript of the reference audio.",
            "message": "Reference prepared. The cleanest short speech prompt was selected for local F5-TTS voice cloning.",
        }

    def validate_reference(self, profile_id):
        prepared = settings.path(settings.prepared_audio_dir) / f"{profile_id}.wav"
        if not prepared.is_file():
            raise ValueError("Prepared reference audio was not found. Run Prepare reference first.")
        metadata_path = settings.path(settings.reference_chunks_dir) / profile_id / "metadata.json"
        metadata = {}
        if metadata_path.is_file():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        return {
            "profile_id": profile_id,
            "prepared_audio": str(prepared),
            "duration_seconds": metadata.get("duration_seconds"),
            "usable_speech_seconds": metadata.get("usable_speech_seconds"),
            "chunks_created": metadata.get("chunks_created", 0),
            "selected_chunk": metadata.get("selected_chunk"),
            "reference_text": metadata.get("reference_text", ""),
            "reference_text_provided": metadata.get("reference_text_provided", False),
            "reference_text_present": metadata.get("reference_text_provided", False),
            "auto_transcription_enabled": settings.enable_auto_transcription,
            "message": "Reference audio is ready for local speaker profile adaptation.",
        }

    def chunks(self, profile_id):
        metadata_path = settings.path(settings.reference_chunks_dir) / profile_id / "metadata.json"
        if not metadata_path.is_file():
            raise ValueError("Chunk metadata was not found. Run Prepare reference first.")
        return json.loads(metadata_path.read_text(encoding="utf-8"))

    def latest_profile_id(self):
        latest = self.latest_profile()
        if latest:
            return latest["profile_id"]
        metadata_files = sorted(
            settings.path(settings.reference_chunks_dir).glob("*/metadata.json"),
            key=lambda path: path.stat().st_mtime,
            reverse=True,
        )
        if metadata_files:
            return metadata_files[0].parent.name
        prepared = sorted(settings.path(settings.prepared_audio_dir).glob("*.wav"), key=lambda path: path.stat().st_mtime, reverse=True)
        if prepared:
            return prepared[0].stem
        raise ValueError("Voice profile not found. Please upload reference audio again.")

    def profile_for_generation(self, profile_id=""):
        profile_id = (profile_id or "").strip()
        registry_profile = self.profile_record(profile_id) if profile_id else self.latest_profile()
        if registry_profile:
            profile_id = registry_profile["profile_id"]
        elif not profile_id:
            profile_id = self.latest_profile_id()

        prepared_value = (registry_profile or {}).get("selected_reference_audio_path") or (registry_profile or {}).get("reference_audio")
        prepared = Path(prepared_value) if prepared_value else settings.path(settings.prepared_audio_dir) / f"{profile_id}.wav"
        if not prepared.is_file():
            raise ValueError("Voice profile not found. Please upload reference audio again.")
        metadata = {}
        metadata_path = settings.path(settings.reference_chunks_dir) / profile_id / "metadata.json"
        if metadata_path.is_file():
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        combined = {**metadata, **(registry_profile or {})}
        return {
            "profile_id": profile_id,
            "reference_audio": str(prepared),
            "reference_text": combined.get("reference_text", ""),
            "reference_text_provided": bool(combined.get("reference_text", "")),
            "reference_text_present": bool(combined.get("reference_text", "")),
            "auto_transcription_enabled": settings.enable_auto_transcription,
            "metadata": combined,
        }

    def latest_profile(self):
        profiles = [
            profile for profile in self._profiles().values()
            if profile.get("profile_id") and self._profile_reference_exists(profile)
        ]
        if not profiles:
            return None
        return max(profiles, key=lambda item: item.get("created_at", ""))

    def profile_record(self, profile_id):
        profile_id = (profile_id or "").strip()
        if not profile_id:
            return None
        profile = self._profiles().get(profile_id)
        return profile if profile and self._profile_reference_exists(profile) else None

    def safe_profile_metadata(self, profile_id=""):
        profile = self.profile_for_generation(profile_id)
        metadata = profile.get("metadata", {})
        return {
            "profile_id": profile["profile_id"],
            "engine": metadata.get("engine", "f5tts"),
            "reference_audio_exists": Path(profile["reference_audio"]).is_file(),
            "reference_text_present": profile["reference_text_present"],
            "auto_transcription_enabled": profile["auto_transcription_enabled"],
            "created_at": metadata.get("created_at"),
            "duration_seconds": metadata.get("duration_seconds"),
            "chunks_created": metadata.get("chunks_created", 0),
        }

    def upload_metadata(self, profile_id):
        metadata_path = settings.path(settings.raw_audio_dir) / f"{profile_id}.json"
        if metadata_path.is_file():
            return json.loads(metadata_path.read_text(encoding="utf-8"))
        return {}

    def _profiles_path(self):
        return settings.path(settings.voice_profiles_file)

    def _profiles(self):
        path = self._profiles_path()
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            logger.warning("voice profile registry is invalid JSON path=%s", path)
            return {}
        profiles = data.get("profiles", data)
        if isinstance(profiles, list):
            return {item["profile_id"]: item for item in profiles if isinstance(item, dict) and item.get("profile_id")}
        if isinstance(profiles, dict):
            return {key: value for key, value in profiles.items() if isinstance(value, dict)}
        return {}

    def _write_profiles(self, profiles):
        path = self._profiles_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"profiles": profiles}, indent=2), encoding="utf-8")

    def _save_profile_record(self, metadata):
        profile_id = metadata["profile_id"]
        profiles = self._profiles()
        profiles[profile_id] = {
            "profile_id": profile_id,
            "original_audio_path": metadata.get("source_audio", ""),
            "reference_audio": metadata.get("reference_audio") or metadata.get("prepared_audio", ""),
            "selected_reference_audio": metadata.get("selected_reference_audio") or metadata.get("reference_audio") or metadata.get("prepared_audio", ""),
            "selected_reference_audio_path": metadata.get("selected_reference_audio") or metadata.get("reference_audio") or metadata.get("prepared_audio", ""),
            "reference_text": metadata.get("reference_text", ""),
            "engine": "f5tts",
            "created_at": metadata.get("created_at") or self._now(),
            "original_audio": metadata.get("source_audio", ""),
            "source_seconds": metadata.get("duration_seconds"),
            "duration_seconds": metadata.get("duration_seconds"),
            "selected_seconds": metadata.get("f5tts_reference_seconds"),
            "f5tts_reference_seconds": metadata.get("f5tts_reference_seconds"),
            "chunks": metadata.get("chunks_created", 0),
            "chunks_created": metadata.get("chunks_created", 0),
            "sample_rate": metadata.get("sample_rate"),
            "quality_warnings": metadata.get("quality_warnings", []),
            "auto_transcription_enabled": settings.enable_auto_transcription,
        }
        self._write_profiles(profiles)
        logger.info("voice profile persisted profile_id=%s registry=%s", profile_id, self._profiles_path())

    def _profile_reference_exists(self, profile):
        path = profile.get("selected_reference_audio_path") or profile.get("reference_audio")
        return bool(path and Path(path).is_file())

    def _now(self):
        return datetime.now(timezone.utc).isoformat()

    def _preprocess_audio(self, audio):
        return effects.normalize(audio).set_channels(1).set_frame_rate(settings.f5tts_target_sample_rate)

    def _speech_only_audio(self, audio):
        threshold = settings.silence_threshold_db
        if audio.dBFS != float("-inf"):
            threshold = max(settings.silence_threshold_db, audio.dBFS - 18)
        regions = silence.detect_nonsilent(
            audio,
            min_silence_len=settings.silence_min_length_ms,
            silence_thresh=threshold,
        )
        if not regions:
            raise ValueError("Reference audio appears silent or unreadable. Upload a clean voice sample.")
        pieces = []
        join_gap = AudioSegment.silent(duration=100, frame_rate=settings.f5tts_target_sample_rate)
        for start, end in regions:
            padded_start = max(0, start - 120)
            padded_end = min(len(audio), end + 120)
            pieces.append(audio[padded_start:padded_end])
        combined = AudioSegment.empty()
        for piece in pieces:
            if len(combined):
                combined += join_gap
            combined += piece
        return effects.normalize(combined)

    def _export_chunks(self, profile_id, audio, chunks_dir):
        chunks_dir.mkdir(parents=True, exist_ok=True)
        for stale in chunks_dir.glob("*.wav"):
            stale.unlink()
        chunk_ms = max(int(settings.f5tts_min_reference_seconds * 1000), int(settings.reference_chunk_seconds * 1000))
        chunks = []
        for index, start in enumerate(range(0, len(audio), chunk_ms), start=1):
            segment = audio[start:start + chunk_ms]
            if len(segment) < settings.f5tts_min_reference_seconds * 1000 and chunks:
                continue
            path = chunks_dir / f"chunk_{index:04d}.wav"
            segment.export(path, format="wav")
            chunks.append({
                "path": path,
                "audio": segment,
                "duration_seconds": len(segment) / 1000,
                "dBFS": segment.dBFS if segment.dBFS != float("-inf") else -120.0,
            })
        if not chunks:
            raise ValueError("No usable reference chunks could be created from the uploaded audio.")
        return chunks

    def _select_reference_chunk(self, chunks):
        min_seconds = settings.f5tts_min_reference_seconds
        max_seconds = min(settings.selected_reference_max_seconds, settings.f5tts_max_reference_seconds)
        candidates = []
        for chunk in chunks:
            duration = chunk["duration_seconds"]
            if duration < min_seconds:
                continue
            trimmed_audio = chunk["audio"][:int(max_seconds * 1000)]
            clipped = {**chunk, "audio": trimmed_audio, "duration_seconds": len(trimmed_audio) / 1000}
            loudness = clipped["dBFS"]
            duration_score = min(clipped["duration_seconds"], max_seconds)
            loudness_penalty = abs(-20 - loudness) if loudness > -60 else 40
            clipped["score"] = duration_score - loudness_penalty * 0.25
            candidates.append(clipped)
        if not candidates:
            raise ValueError("No clean 6-10 second speech segment could be selected from the uploaded audio.")
        return max(candidates, key=lambda item: item["score"])

    def _select_f5tts_prompt(self, speech):
        target_ms = int(settings.f5tts_reference_seconds * 1000)
        min_ms = int(settings.f5tts_min_reference_seconds * 1000)
        max_ms = int(settings.f5tts_max_reference_seconds * 1000)
        if len(speech) <= max_ms:
            return speech[:max(min(len(speech), target_ms), min_ms)]
        step_ms = 1000
        candidates = []
        search_start = min(2000, max(0, len(speech) - min_ms))
        search_end = max(search_start + 1, len(speech) - min(2000, max_ms))
        for start in range(search_start, max(search_start + 1, search_end - target_ms + 1), step_ms):
            segment = speech[start:start + target_ms]
            if len(segment) < min_ms:
                continue
            loudness = segment.dBFS if segment.dBFS != float("-inf") else -120.0
            silent_ranges = silence.detect_silence(segment, min_silence_len=500, silence_thresh=max(-45, loudness - 18))
            silent_ms = sum(end - begin for begin, end in silent_ranges)
            silence_ratio = silent_ms / max(1, len(segment))
            samples = segment.get_array_of_samples()
            clipped_ratio = sum(1 for sample in samples if abs(sample) > 32000) / max(1, len(samples))
            loudness_penalty = abs(-20 - loudness) if loudness > -60 else 50
            score = -loudness_penalty - silence_ratio * 20 - clipped_ratio * 80
            candidates.append((score, segment))
        if not candidates:
            raise ValueError("Could not find a clean short speech segment for F5-TTS.")
        return effects.normalize(max(candidates, key=lambda item: item[0])[1])


dataset_service = DatasetService()
