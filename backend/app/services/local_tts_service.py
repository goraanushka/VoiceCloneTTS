import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

from app.config import settings
from app.utils.logger import logger


class LocalTTSService:
    """Run an explicitly configured local OpenVoice V2 installation. No network API is called."""

    def ensure_directories(self):
        settings.path(settings.speaker_profiles_dir).mkdir(parents=True, exist_ok=True)
        settings.path(settings.generated_audio_dir).mkdir(parents=True, exist_ok=True)

    def _python(self):
        return settings.openvoice_python.strip() or sys.executable

    def _runner(self):
        runner = settings.path(settings.openvoice_runner)
        logger.info("resolved OpenVoice runner path=%s", runner)
        if not runner.is_file():
            raise RuntimeError(f"Local OpenVoice runner was not found: {runner}")
        if not settings.openvoice_root.strip():
            raise RuntimeError("OPENVOICE_ROOT is not configured. Set it to your local OpenVoice repository folder.")
        openvoice_root = settings.path(settings.openvoice_root)
        logger.info("resolved OpenVoice root=%s", openvoice_root)
        if not openvoice_root.is_dir():
            raise RuntimeError(f"OPENVOICE_ROOT folder does not exist: {openvoice_root}")
        if not settings.openvoice_checkpoints_dir.strip():
            raise RuntimeError("OPENVOICE_CHECKPOINTS_DIR is not configured. Set it to your local OpenVoice V2 checkpoints folder.")
        checkpoints = settings.path(settings.openvoice_checkpoints_dir)
        logger.info("resolved OpenVoice checkpoints dir=%s", checkpoints)
        if not checkpoints.is_dir():
            raise RuntimeError(
                f"OpenVoice V2 checkpoints folder does not exist: {checkpoints}. "
                "Download the official OpenVoice V2 checkpoints and place them in that folder."
            )
        converter = checkpoints / "converter"
        if not (converter / "config.json").is_file() or not (converter / "checkpoint.pth").is_file():
            raise RuntimeError(
                f"OpenVoice V2 converter checkpoints are incomplete in: {converter}. "
                "Expected config.json and checkpoint.pth."
            )
        return runner

    def _run(self, *arguments):
        runner = self._runner()
        action = arguments[0] if arguments else "unknown"
        timeout = 300 if action == "prepare" else 600
        requested_device = settings.openvoice_device.strip().lower() or "cpu"
        if requested_device not in {"cpu", "cuda", "auto"}:
            raise RuntimeError("OPENVOICE_DEVICE must be one of: cpu, cuda, auto.")
        command = [
            self._python(), str(runner), *arguments,
            "--openvoice-root", str(settings.path(settings.openvoice_root)),
            "--checkpoints-dir", str(settings.path(settings.openvoice_checkpoints_dir)),
            "--device", requested_device,
        ]
        child_env = os.environ.copy()
        child_env["PYTORCH_ENABLE_MPS_FALLBACK"] = "1"
        child_env["OPENVOICE_DEVICE"] = requested_device
        cuda_hidden = False
        if requested_device == "cpu":
            child_env["CUDA_VISIBLE_DEVICES"] = ""
            cuda_hidden = True
        logger.info(
            "local OpenVoice command started action=%s timeout_seconds=%s requested_device=%s cuda_hidden=%s runner=%s openvoice_root=%s checkpoints_dir=%s",
            action,
            timeout,
            requested_device,
            cuda_hidden,
            runner,
            settings.path(settings.openvoice_root),
            settings.path(settings.openvoice_checkpoints_dir),
        )
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, env=child_env)
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Local OpenVoice {action} timed out after {timeout} seconds.") from exc
        except OSError as exc:
            raise RuntimeError(f"Could not start local OpenVoice: {exc}") from exc
        logger.info("local OpenVoice command finished action=%s return_code=%s", action, result.returncode)
        if result.returncode != 0:
            detail = self._failure_detail(result.stdout, result.stderr, requested_device)
            logger.error(
                "local OpenVoice command failed action=%s stdout=%s stderr=%s",
                action, result.stdout.strip()[-1600:], result.stderr.strip()[-1600:],
            )
            raise RuntimeError(f"Local OpenVoice operation failed: {detail}")
        lines = [line for line in result.stdout.splitlines() if line.strip()]
        return json.loads(lines[-1]) if lines else {}

    def _failure_detail(self, stdout, stderr, requested_device):
        combined = "\n".join(part for part in (stderr, stdout) if part).strip()
        lowered = combined.lower()
        if requested_device == "cpu" and "cuda" in lowered and (
            "driver version is insufficient" in lowered
            or "cuda failed" in lowered
            or "cuda error" in lowered
            or "cuda was requested" in lowered
        ):
            return "CUDA was still accessed even in CPU mode. Check for hardcoded CUDA usage."
        useful_lines = [
            line for line in combined.splitlines()
            if not self._is_noisy_failure_line(line)
        ]
        for line in reversed(useful_lines):
            if line.startswith("OpenVoice runner failed:"):
                return line.removeprefix("OpenVoice runner failed:").strip()[-1600:]
        for line in reversed(useful_lines):
            if line.strip() and not line.lstrip().startswith("File "):
                return line.strip()[-1600:]
        detail = "\n".join(useful_lines).strip() or combined or "unknown error"
        return detail[-1600:]

    def _is_noisy_failure_line(self, line):
        lowered = line.lower()
        return (
            "futurewarning" in lowered
            or "userwarning" in lowered
            or "warning:" in lowered
            or "torch.load" in lowered
            or "pkg_resources is deprecated" in lowered
            or "huggingface_hub" in lowered
            or "symbolic links" in lowered
            or "weightnorm" in lowered
            or "traceback (most recent call last)" in lowered
        )

    def create_speaker_profile(self, profile_id, reference_audio):
        self.ensure_directories()
        reference = Path(reference_audio).resolve()
        if not reference.is_file():
            raise ValueError(f"Prepared reference audio does not exist: {reference}")
        profile = settings.path(settings.speaker_profiles_dir) / f"{profile_id}.pth"
        profile.parent.mkdir(parents=True, exist_ok=True)
        result = self._run("prepare", "--reference-audio", str(reference), "--profile-output", str(profile))
        if not profile.is_file():
            raise RuntimeError("Local OpenVoice did not create the speaker profile.")
        logger.info("local speaker profile created profile_id=%s path=%s", profile_id, profile)
        return {**result, "speaker_profile": str(profile)}

    def synthesize(self, profile_id, text, language="EN"):
        if not text.strip():
            raise ValueError("Text must not be blank.")
        self.ensure_directories()
        if not profile_id:
            profile_id = self.latest_profile_id()
        profile = settings.path(settings.speaker_profiles_dir) / f"{profile_id}.pth"
        if not profile.is_file():
            raise ValueError("No local speaker profile found. Prepare reference and create the local voice profile first.")
        output = settings.path(settings.generated_audio_dir) / f"generated_{uuid.uuid4().hex[:12]}.wav"
        result = self._run("synthesize", "--speaker-profile", str(profile), "--text", text.strip(), "--language", language.upper(), "--output", str(output))
        if not output.is_file():
            raise RuntimeError("Local OpenVoice completed without creating an output WAV file.")
        return {**result, "profile_id": profile_id, "audio_url": f"/outputs/{output.name}", "filename": output.name, "message": "Speech generated locally with the prepared speaker profile."}

    def latest_profile_id(self):
        profiles = sorted(settings.path(settings.speaker_profiles_dir).glob("*.pth"), key=lambda path: path.stat().st_mtime, reverse=True)
        if not profiles:
            raise ValueError("No local speaker profile found. Create a voice profile before generating speech.")
        return profiles[0].stem


local_tts_service = LocalTTSService()
