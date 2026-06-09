from cProfile import label
from email.mime import audio, text
from multiprocessing.util import info
from multiprocessing.util import info
from statistics import mode
import uuid
import re
from pathlib import Path
from typing import Optional

import numpy as np
import soundfile as sf
from pydub import AudioSegment, effects, silence
from pydub import AudioSegment






from app.config import settings
from app.services.dataset_service import dataset_service
from app.utils.logger import logger
import re

def prepare_human_paced_text(text: str) -> str:
    text = text.strip()
    text = re.sub(r"\s+", " ", text)

    if not text:
        return text

    # Split sentence into words
    words = text.split(" ")

    paced_words = []

    for i, word in enumerate(words):
        clean_word = word.strip()

        if not clean_word:
            continue

        paced_words.append(clean_word)

        # Do not add pause after last word
        if i == len(words) - 1:
            continue

        # Small natural pause between normal words
        paced_words.append(",")

    paced_text = " ".join(paced_words)

    # Add full stop at the end for sentence completion
    if not paced_text.endswith((".", "!", "?")):
        paced_text += "."

    return paced_text


class F5TTSService:
    """Local F5-TTS voice cloning service. No hosted API is used."""

    def __init__(self):
        self._model = None
        self._device = None

    def clean_text_for_f5tts(self, value: str) -> str:
        value = " ".join((value or "").replace("\n", " ").split())
        value = re.sub(r"[^A-Za-z0-9\s.,!?;:'\"()\-]", "", value)
        return value.strip()    

    def ensure_directories(self):
        settings.path(settings.generated_audio_dir).mkdir(parents=True, exist_ok=True)
        settings.path(settings.prepared_audio_dir).mkdir(parents=True, exist_ok=True)

    def initialize_f5tts(self):
        if self._model is not None:
            logger.info("F5-TTS model already loaded; reusing cached model device=%s", self._device)
            return self._model
        try:
            from f5_tts.api import F5TTS
        except ImportError as exc:
            raise RuntimeError(
                "F5-TTS is not installed in the backend environment. "
                "Install it locally with: python -m pip install git+https://github.com/SWivid/F5-TTS.git"
            ) from exc
        device = self._resolve_device()
        model_name = settings.resolved_f5tts_model
        kwargs = {
            "model": model_name,
            "device": device,
        }
        if settings.f5tts_model_path.strip():
            kwargs["ckpt_file"] = str(settings.path(settings.f5tts_model_path))
        if settings.f5tts_vocab_path.strip():
            kwargs["vocab_file"] = str(settings.path(settings.f5tts_vocab_path))
        logger.info(
            "loading local F5-TTS model now model=%s device=%s default_nfe_step=%s local_cache_expected=%s",
            model_name,
            device,
            settings.f5tts_nfe_step,
            not bool(settings.f5tts_model_path.strip()),
        )
        self._model = F5TTS(**kwargs)
        self._device = device
        return self._model
    
    def _slow_down_audio_file(self, path, slow_factor=0.74):
        audio_seg = AudioSegment.from_file(str(path))

        slower_audio = audio_seg._spawn(
           audio_seg.raw_data,
           overrides={
              "frame_rate": int(audio_seg.frame_rate * slow_factor)
           }
        ).set_frame_rate(audio_seg.frame_rate)

        slower_audio.export(str(path), format="wav")

    def preprocess_reference_audio(self, input_path):
        self.ensure_directories()
        source = Path(input_path).resolve()
        if not source.is_file():
            raise ValueError(f"Reference audio was not found: {source}")
        try:
            audio = AudioSegment.from_file(source)
        except FileNotFoundError as exc:
            raise RuntimeError("FFmpeg is required. Install FFmpeg and add ffmpeg.exe to PATH.") from exc
        except Exception as exc:
            raise ValueError(f"Could not decode reference audio for F5-TTS: {source.name}") from exc
        processed = settings.path(settings.prepared_audio_dir) / f"f5tts_{source.stem}.wav"
        audio = effects.normalize(audio).set_channels(1).set_frame_rate(settings.f5tts_target_sample_rate)
        audio.export(processed, format="wav")
        return {
            "duration_seconds": round(len(audio) / 1000, 2),
            "sample_rate": settings.f5tts_target_sample_rate,
            "processed_path": str(processed),
            "selected_reference_path": str(processed),
        }

    def create_speaker_profile(self, profile_id, reference_audio):
        metadata = dataset_service.profile_for_generation(profile_id)
        return {
            "profile_id": metadata["profile_id"],
            "engine": "f5tts",
            "reference_audio": metadata["reference_audio"],
            "reference_text_provided": metadata["reference_text_provided"],
            "message": "F5-TTS uses the prepared reference audio directly at generation time.",
        }

    def synthesize(
        self,
        profile_id: Optional[str],
        text: str,
        language: str = "en",
        reference_text: Optional[str] = None,
        quality_mode: Optional[str] = None,
        speed: Optional[float] = None,
    ):
        if not text.strip():
            raise ValueError("Text must not be blank.")
        self.ensure_directories()
        profile = dataset_service.profile_for_generation(profile_id)
        request_has_text = bool(reference_text and reference_text.strip())
        stored_has_text = bool(profile.get("reference_text") and profile.get("reference_text").strip())
        logger.info(
            "synth request profile_id=%s request_ref_text=%s stored_ref_text=%s",
            profile.get("profile_id"),
            request_has_text,
            stored_has_text,
        )
        ref_text = ((reference_text or "").strip() or (profile.get("reference_text") or "").strip())
        if not ref_text.strip() and not settings.enable_auto_transcription:
            raise ValueError(
                "reference_text is required because auto-transcription is disabled. "
                "Please provide the transcript of your reference audio."
            )
        output = settings.path(settings.generated_audio_dir) / f"generated_{uuid.uuid4().hex[:12]}.wav"
        result = self.generate_f5tts_speech(
            text.strip(),
            profile["reference_audio"],
            output,
            ref_text,
            profile_id=profile["profile_id"],
            quality_mode=quality_mode,
            speed=speed,
        )
        return {
            **result,
            "success": True,
            "profile_id": profile["profile_id"],
            "engine": "f5tts",
            "audio_url": f"/generated_audio/{output.name}",
            "filename": output.name,
            "message": "Speech generated locally with F5-TTS.",
        }

    def generate_f5tts_speech(self, text, reference_audio_path, output_path, reference_text=None, profile_id=None, quality_mode=None, speed=None):
        if not (reference_text or "").strip() and not settings.enable_auto_transcription:
            raise ValueError(
                "reference_text is required because auto-transcription is disabled. "
                "Please provide the transcript of your reference audio."
            )
        text = self.clean_text_for_f5tts(text)
        reference_text = self.clean_text_for_f5tts(reference_text or "")
        warnings = []
        if len(reference_text) > settings.f5tts_max_ref_text_chars:
            original_length = len(reference_text)
            reference_text = self._truncate_at_word(reference_text, settings.f5tts_max_ref_text_chars)
            warnings.append("reference_text was too long and was shortened for F5-TTS.")
            logger.warning("reference_text too long for F5-TTS; truncating from %s chars", original_length)
        chunks = self.split_text_for_f5tts(text, settings.f5tts_max_gen_text_chars)
        if len(chunks) > 1:
            warnings.append("Generation text was split into smaller F5-TTS chunks.")
        mode = self._normalize_quality_mode(quality_mode)
        nfe_step = self._nfe_step_for_quality(mode)
        resolved_speed = self._speed_for_quality(mode, speed)
        logger.info(
            "f5tts request ref_text_chars=%s gen_text_chars=%s gen_chunks=%s selected_nfe_step=%s speed=%.2f target_rms=%.3f",
            len(reference_text),
            len(text),
            len(chunks),
            nfe_step,
            resolved_speed,
            self._target_rms_for_quality(mode),
        )
        model = self.initialize_f5tts()
        output = Path(output_path).resolve()
        output.parent.mkdir(parents=True, exist_ok=True)
        reference_prompt = self._reference_prompt_for_generation(reference_audio_path)
        device = self._device or settings.f5tts_device
        logger.info(
            "F5-TTS inference settings mode=%s speed=%.2f nfe_step=%s device=%s",
            mode,
            resolved_speed,
            nfe_step,
            device,
        )
        logger.info(
            "f5tts inference device=%s mode=%s speed=%.2f nfe_step=%s ref_text_chars=%s gen_text_chars=%s chunks=%s ref_audio=%s",
            device,
            mode,
            resolved_speed,
            nfe_step,
            len(reference_text or ""),
            len(text or ""),
            len(chunks),
            reference_prompt,
        )
        logger.info(
            "running F5-TTS generation model=%s device=%s nfe_step=%s speed=%.2f output=%s reference_text_provided=%s chunks=%s",
            settings.resolved_f5tts_model,
            device,
            nfe_step,
            resolved_speed,
            output,
            bool((reference_text or "").strip()),
            len(chunks),
        )
        logger.info(
            "f5tts inference input lengths profile_id=%s ref_audio=%s ref_text_chars=%s gen_text_chars=%s",
            profile_id,
            reference_prompt,
            len(reference_text or ""),
            len(text or ""),
        )
        chunk_outputs = []
        for index, chunk in enumerate(chunks, start=1):
            chunk_output = output if len(chunks) == 1 else output.with_name(f"{output.stem}_part_{index:03d}{output.suffix}")
            self._infer_chunk(model, reference_prompt, reference_text, chunk, chunk_output, nfe_step, mode, resolved_speed)
            self._postprocess_generated_audio(chunk_output)
            self._validate_wav(chunk_output, label=f"generated chunk {index}")
            chunk_outputs.append(chunk_output)
        if len(chunk_outputs) > 1:
            self._concat_wavs(chunk_outputs, output)
        self._postprocess_final_audio(output)
        metadata = self._validate_wav(output, label="final generated audio")
        logger.info(
            "F5-TTS generation finished output=%s duration=%.2f size_bytes=%s device=%s nfe_step=%s speed=%.2f",
            output,
            metadata["duration"],
            metadata["size_bytes"],
            device,
            nfe_step,
            resolved_speed,
        )
        return {
            "output": str(output),
            "device": device,
            "quality_mode": mode,
            "nfe_step": nfe_step,
            "speed": resolved_speed,
            "duration": metadata["duration"],
            "size_bytes": metadata["size_bytes"],
            "sample_rate": metadata["sample_rate"],
            "warning": " ".join(warnings),
        }
    
    def _infer_chunk(self, model, reference_prompt, reference_text, text, output, nfe_step, quality_mode, speed):
        try:
            model.infer(
                ref_file=str(reference_prompt),
                ref_text=(reference_text or "").strip(),
                gen_text=self.prepare_human_paced_text(text),
                file_wave=str(output),
                remove_silence=False,
                nfe_step=nfe_step,
                target_rms=self._target_rms_for_quality(quality_mode),
                speed=speed,
            )
        except TypeError:
            try:
                model.infer(
                    ref_file=str(reference_prompt),
                    ref_text=(reference_text or "").strip(),
                    gen_text=self.prepare_human_paced_text(text),
                    file_wave=str(output),
                    remove_silence=False,
                    nfe_step=nfe_step,
                    speed=speed,
                )
            except TypeError:
                try:
                    model.infer(
                        ref_file=str(reference_prompt),
                        ref_text=(reference_text or "").strip(),
                        gen_text=self.prepare_human_paced_text(text),
                        file_wave=str(output),
                        speed=speed,
                    )
                except TypeError:
                    model.infer(
                        ref_file=str(reference_prompt),
                        ref_text=(reference_text or "").strip(),
                        gen_text=self.prepare_human_paced_text(text),
                        file_wave=str(output),
                    )
        except Exception as exc:
            message = str(exc)
            if "must match the size of tensor" in message or "8192" in message:
                raise RuntimeError(
                    "F5-TTS input was too long. Please use a shorter reference transcript and shorter generation text. "
                    "The backend also chunks text automatically."
                ) from exc
            raise RuntimeError(f"F5-TTS generation failed: {exc}") from exc

    def _reference_prompt_for_generation(self, reference_audio_path):
        source = Path(reference_audio_path).resolve()
        if not source.is_file():
            raise ValueError(f"Reference audio was not found: {source}")
        max_seconds = min(settings.f5tts_reference_seconds, settings.f5tts_max_reference_seconds)
        max_ms = int(max(1.0, max_seconds) * 1000)
        try:
            audio = AudioSegment.from_file(source)
        except FileNotFoundError as exc:
            raise RuntimeError("FFmpeg is required. Install FFmpeg and add ffmpeg.exe to PATH.") from exc
        except Exception as exc:
            raise ValueError(f"Could not decode reference audio for F5-TTS: {source.name}") from exc
        audio = effects.normalize(audio).set_channels(1).set_frame_rate(settings.f5tts_target_sample_rate)
        if len(audio) > max_ms:
            audio = audio[:max_ms]
        prompt = settings.path(settings.prepared_audio_dir) / f"f5tts_prompt_{source.stem}.wav"
        prompt.parent.mkdir(parents=True, exist_ok=True)
        audio.export(prompt, format="wav")
        logger.info(
            "F5-TTS reference prompt ready source=%s prompt=%s seconds=%.2f",
            source,
            prompt,
            len(audio) / 1000,
        )
        return prompt

    def _concat_wavs(self, chunk_outputs, output):
        combined = AudioSegment.empty()
        for chunk in chunk_outputs:
            segment = self._trim_long_silence(AudioSegment.from_file(chunk))
            if len(combined):
                combined = combined.append(segment, crossfade=min(120, len(combined), len(segment)))
            else:
                combined = segment
        combined.export(output, format="wav")
        logger.info("F5-TTS chunks concatenated count=%s output=%s", len(chunk_outputs), output)

    def prepare_human_paced_text(self, text: str) -> str:
        text = self.clean_text_for_f5tts(text)

        if not text:
          return text

        text = re.sub(r"\s+", " ", text).strip()

    # Detect alphabet/spelling style: A B C D or A.N.U.S.H.K.A
        compact = re.sub(r"[^A-Za-z]", "", text)
        raw_tokens = re.split(r"[\s.\-_,]+", text)
        raw_tokens = [t for t in raw_tokens if t]

        is_spelling = (
        len(raw_tokens) >= 2
        and all(len(t) == 1 and t.isalpha() for t in raw_tokens)
    )

        if is_spelling:
            return "... ".join(t.upper() for t in raw_tokens) + "."

    # Add pause after punctuation.
        text = re.sub(r"\s*([.?!])\s*", r"\1 ... ", text)
        text = re.sub(r"\s*([,;:])\s*", r"\1 .. ", text)

        words = text.split()

    # For short text, slow every word.
    # Example: my name is anushka -> my... name... is... anushka.
        if len(words) <= 8 and "..." not in text:
            text = "... ".join(words)

    # For medium text, add small pause every 4 words.
        elif len(words) <= 25:
            grouped = []
            for i, word in enumerate(words, start=1):
               grouped.append(word)
               if i % 4 == 0:
                grouped.append("...")
            text = " ".join(grouped)

        text = re.sub(r"\s+", " ", text).strip()

        if not text.endswith((".", "!", "?")):
          text += "."

        return text

    def split_text_for_f5tts(self, text: str, max_chars: int = 450) -> list[str]:
        text = self.clean_text_for_f5tts(text)
        if not text:
            return []
        sentences = []
        start = 0
        for index, char in enumerate(text):
            if char in ".?!":
                sentence = text[start:index + 1].strip()
                if sentence:
                    sentences.append(sentence)
                start = index + 1
        tail = text[start:].strip()
        if tail:
            sentences.append(tail)
        chunks = []
        current = ""
        for sentence in sentences:
            if len(sentence) > max_chars:
                if current:
                    chunks.append(current)
                    current = ""
                chunks.extend(self._split_words(sentence, max_chars))
                continue
            candidate = f"{current} {sentence}".strip()
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = sentence
        if current:
            chunks.append(current)
        return chunks or self._split_words(text, max_chars)

    def _split_words(self, text, max_chars):
        words = text.split()
        chunks = []
        current = ""
        for word in words:
            candidate = f"{current} {word}".strip()
            if len(candidate) <= max_chars:
                current = candidate
            else:
                if current:
                    chunks.append(current)
                current = word[:max_chars]
        if current:
            chunks.append(current)
        return chunks

    def _truncate_at_word(self, text, max_chars):
        if len(text) <= max_chars:
            return text
        truncated = text[:max_chars].rsplit(" ", 1)[0].strip()
        return truncated or text[:max_chars].strip()

    def _trim_long_silence(self, audio):
        if audio.dBFS == float("-inf"):
            return audio
        threshold = max(-45, audio.dBFS - 20)
        chunks = silence.split_on_silence(audio, min_silence_len=700, silence_thresh=threshold, keep_silence=120)
        if not chunks:
            return audio
        output = AudioSegment.empty()
        for chunk in chunks:
            output += chunk
        return output

    def _postprocess_final_audio(self, output):
        self._postprocess_generated_audio(output)
        self._validate_wav(output, label="postprocessed generated audio")

    def _postprocess_generated_audio(self, path):
        audio, sr = sf.read(str(path), always_2d=False)

        if getattr(audio, "ndim", 1) > 1:
            audio = np.mean(audio, axis=1)

        audio = audio.astype(np.float32, copy=False)

        if audio.size:
        # Remove DC offset first.
            audio = audio - float(np.mean(audio))

            peak = float(np.max(np.abs(audio)))

            if peak >= 0.999:
                logger.warning(
                "Generated audio may be clipping before normalization. peak=%.3f path=%s",
                peak,
                path,
            )

        # Normalize safely, but do not over-amplify very quiet noise.
        if peak > 0.0001:
            audio = audio / peak * 0.85

        audio = np.clip(audio, -0.98, 0.98)

        # Tiny fade avoids click/pop at start and end.
        fade_samples = min(int(sr * 0.015), len(audio) // 2)

        if fade_samples > 0:
            audio[:fade_samples] *= np.linspace(0, 1, fade_samples, dtype=np.float32)
            audio[-fade_samples:] *= np.linspace(1, 0, fade_samples, dtype=np.float32)

        sf.write(str(path), audio, sr, subtype="PCM_16")
    
    def _validate_wav(self, output_path, label="generated audio"):
        output_path = Path(output_path)

        if not output_path.exists():
            raise RuntimeError(f"F5-TTS did not create output file: {output_path}")

        size = output_path.stat().st_size
        if size < 1000:
           raise RuntimeError(f"Generated audio file is empty or too small: {output_path}")

        try:
            info = sf.info(str(output_path))
        except Exception as exc:
            raise RuntimeError(f"Generated audio is not a readable WAV file: {output_path}") from exc

        if info.duration <= 0:
            raise RuntimeError(f"Generated audio has zero duration: {output_path}")

        audio, _ = sf.read(str(output_path), always_2d=False)

        peak = float(np.max(np.abs(audio))) if getattr(audio, "size", 0) else 0.0
 
    # 0.85 is safe. Real clipping is near 1.0.
    # So do not crash for normal loud audio.
        if peak >= 0.999:
            logger.warning(
            "%s may be clipping. peak=%.3f path=%s",
            label,
            peak,
            output_path,
        )

        logger.info(
        "generated audio saved path=%s duration=%.2f size=%s peak=%.3f sample_rate=%s label=%s",
        output_path,
        info.duration,
        size,
        peak,
        info.samplerate,
        label,
    )

        return {
        "duration": round(float(info.duration), 2),
        "sample_rate": int(info.samplerate),
        "size_bytes": int(size),
        "peak": round(peak, 3),
    }

    def _nfe_step_for_quality(self, quality_mode=None):
        mode = self._normalize_quality_mode(quality_mode)
 
        if mode == "fast":
          return 8

        if mode == "balanced":
          return 12

        if mode == "quality":
          return 16

        if mode == "ultra":
          return 24

        return settings.f5tts_nfe_step

    def _target_rms_for_quality(self, quality_mode=None):
        mode = self._normalize_quality_mode(quality_mode)
        return 0.07 if mode == "fast" else settings.f5tts_target_rms

    def _speed_for_quality(self, quality_mode=None, speed=None):
        mode = self._normalize_quality_mode(quality_mode)
        if speed is None:
            value = {
                "fast": 0.92,
                "balanced": 0.86,
                "quality": 0.84,
                "ultra": 0.82,
            }.get(mode, settings.f5tts_speed)
        else:
            try:
                value = float(speed)
            except (TypeError, ValueError) as exc:
                raise ValueError("Speed must be a number between 0.75 and 1.05.") from exc
        return max(0.75, min(value, 1.05))

    def _normalize_quality_mode(self, quality_mode=None):
        mode = (quality_mode or settings.f5tts_quality_mode or "balanced").strip().lower()
        if mode in {"high", "high_quality", "high quality"}:
            return "quality"
        if mode not in {"fast", "balanced", "quality", "ultra"}:
            fallback = (settings.f5tts_quality_mode or "balanced").strip().lower()
            if fallback in {"high", "high_quality", "high quality"}:
                return "quality"
            if fallback in {"fast", "balanced", "quality", "ultra"}:
                return fallback
            return "balanced"
        return mode

    def _resolve_device(self):
        requested = settings.f5tts_device.strip().lower() or "auto"
        if requested == "cpu":
            return "cpu"
        if requested in {"cuda", "mps", "xpu"}:
            return requested
        try:
            import torch
        except ImportError:
            return "cpu"
        if torch.cuda.is_available():
            return "cuda"
        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "mps"
        return "cpu"


f5tts_service = F5TTSService()
