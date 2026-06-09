"""Small local-only bridge for a separately installed OpenVoice V2 repository."""

import argparse
import json
import os
import sys
import traceback
from pathlib import Path
from collections.abc import Mapping


# Important: hide CUDA as early as possible.
# This prevents broken NVIDIA/CUDA setups from crashing CPU mode.
if os.environ.get("OPENVOICE_DEVICE", "cpu").lower() == "cpu":
    os.environ["CUDA_VISIBLE_DEVICES"] = ""
    os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")


def hide_cuda_for_cpu(requested: str) -> None:
    if (requested or "cpu").lower() == "cpu":
        os.environ["CUDA_VISIBLE_DEVICES"] = ""
        os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")
        print("OpenVoice CPU mode: CUDA hidden before heavy imports", file=sys.stderr)


def resolve_device(requested: str, torch):
    requested = (requested or "cpu").lower()

    if requested == "cpu":
        print(
            "OpenVoice device requested=cpu resolved=cpu "
            "cuda_available=not_checked cuda_hidden=true fallback=false",
            file=sys.stderr,
        )
        return "cpu"

    cuda_available = torch.cuda.is_available()

    if requested == "cuda" and not cuda_available:
        raise RuntimeError(
            "CUDA was requested, but torch.cuda.is_available() is false. "
            "Set OPENVOICE_DEVICE=cpu."
        )

    if requested in {"cuda", "auto"} and cuda_available:
        try:
            torch.zeros(1, device="cuda")
            torch.cuda.synchronize()
            print(
                f"OpenVoice device requested={requested} resolved=cuda "
                "cuda_available=true fallback=false",
                file=sys.stderr,
            )
            return "cuda"
        except Exception as exc:
            if requested == "cuda":
                raise RuntimeError(
                    f"CUDA was requested but is not usable: {exc}. "
                    "Set OPENVOICE_DEVICE=cpu."
                ) from exc

            print(f"CUDA unavailable or incompatible, using CPU. reason={exc}", file=sys.stderr)
            print(
                "OpenVoice device requested=auto resolved=cpu "
                "cuda_available=true fallback=true",
                file=sys.stderr,
            )
            return "cpu"

    print(
        "CUDA unavailable or incompatible, using CPU. "
        "reason=torch.cuda.is_available() is false",
        file=sys.stderr,
    )
    print(
        "OpenVoice device requested=auto resolved=cpu "
        "cuda_available=false fallback=true",
        file=sys.stderr,
    )
    return "cpu"


def patch_se_extractor_for_cpu(se_extractor, requested_device: str) -> None:
    """
    OpenVoice V2 se_extractor.py may hardcode:
        WhisperModel(..., device='cuda', compute_type='float16')

    This monkey patch forces faster-whisper to CPU when requested_device=cpu.
    """
    if (requested_device or "cpu").lower() != "cpu":
        return

    if not hasattr(se_extractor, "WhisperModel"):
        return

    original_whisper_model = se_extractor.WhisperModel

    def cpu_whisper_model(*args, **kwargs):
        kwargs["device"] = "cpu"
        kwargs["compute_type"] = "int8"
        print("OpenVoice CPU mode: forcing se_extractor WhisperModel to CPU/int8", file=sys.stderr)
        return original_whisper_model(*args, **kwargs)

    se_extractor.WhisperModel = cpu_whisper_model


def load_openvoice(openvoice_root, checkpoints_dir, requested_device):
    requested_device = (requested_device or "cpu").lower()
    hide_cuda_for_cpu(requested_device)

    openvoice_root = Path(openvoice_root).resolve()
    checkpoints = Path(checkpoints_dir).resolve()

    if not openvoice_root.exists():
        raise RuntimeError(f"OpenVoice root does not exist: {openvoice_root}")

    if not checkpoints.exists():
        raise RuntimeError(f"OpenVoice checkpoints folder does not exist: {checkpoints}")

    sys.path.insert(0, str(openvoice_root))

    try:
        import torch
        from openvoice import se_extractor
        from openvoice.api import ToneColorConverter
        from melo.api import TTS
    except ImportError as exc:
        raise RuntimeError(
            "OpenVoice V2 or MeloTTS is not installed in this Python environment. "
            "Follow the README local OpenVoice setup steps."
        ) from exc

    patch_se_extractor_for_cpu(se_extractor, requested_device)

    device = resolve_device(requested_device, torch)

    converter_dir = checkpoints / "converter"
    converter_config = converter_dir / "config.json"
    converter_checkpoint = converter_dir / "checkpoint.pth"

    if not converter_config.exists():
        raise RuntimeError(f"OpenVoice converter config missing: {converter_config}")

    if not converter_checkpoint.exists():
        raise RuntimeError(f"OpenVoice converter checkpoint missing: {converter_checkpoint}")

    converter = ToneColorConverter(str(converter_config), device=device)
    converter.load_ckpt(str(converter_checkpoint))

    return torch, se_extractor, converter, TTS, checkpoints, device


def prepare(args):
    torch, se_extractor, converter, _, _, device = load_openvoice(
        args.openvoice_root,
        args.checkpoints_dir,
        args.device,
    )

    reference_audio = Path(args.reference_audio).resolve()
    profile_output = Path(args.profile_output).resolve()

    if not reference_audio.exists():
        raise RuntimeError(f"Reference audio not found: {reference_audio}")

    profile_output.parent.mkdir(parents=True, exist_ok=True)

    # If caller gives .json, save embedding beside it as .pth.
    # If caller gives .pth, save JSON beside it as .json.
    if profile_output.suffix.lower() == ".json":
        embedding_output = profile_output.with_suffix(".pth")
        json_output = profile_output
    elif profile_output.suffix.lower() == ".pth":
        embedding_output = profile_output
        json_output = profile_output.with_suffix(".json")
    else:
        embedding_output = profile_output.with_suffix(".pth")
        json_output = profile_output.with_suffix(".json")

    print(f"Preparing speaker profile from reference_audio={reference_audio}", file=sys.stderr)
    print(f"Speaker embedding output={embedding_output}", file=sys.stderr)
    print(f"Speaker profile JSON output={json_output}", file=sys.stderr)

    target_se, audio_name = se_extractor.get_se(
        str(reference_audio),
        converter,
        vad=False,
    )

    torch.save(target_se, str(embedding_output))

    profile = {
        "ready": True,
        "device": device,
        "reference_audio": str(reference_audio),
        "speaker_embedding": str(embedding_output),
        "audio_name": audio_name,
    }

    json_output.write_text(json.dumps(profile, indent=2), encoding="utf-8")

    return {
        "speaker_profile": str(json_output),
        "speaker_embedding": str(embedding_output),
        "ready": True,
    }


def speaker_mapping(raw_speaker_ids):
    if isinstance(raw_speaker_ids, Mapping):
        return dict(raw_speaker_ids)

    if hasattr(raw_speaker_ids, "items"):
        return dict(raw_speaker_ids.items())

    if hasattr(raw_speaker_ids, "keys") and hasattr(raw_speaker_ids, "__getitem__"):
        return {key: raw_speaker_ids[key] for key in raw_speaker_ids.keys()}

    if hasattr(raw_speaker_ids, "__dict__"):
        return {
            key: value
            for key, value in vars(raw_speaker_ids).items()
            if isinstance(key, str) and not key.startswith("_")
        }

    raise RuntimeError(f"MeloTTS speaker IDs are not a mapping: {type(raw_speaker_ids).__name__}")


def select_speaker_id(model, language):
    speakers = speaker_mapping(model.hps.data.spk2id)

    if not speakers:
        raise RuntimeError("MeloTTS did not expose any speaker IDs for this language.")

    available = [str(key) for key in speakers.keys()]
    print(f"MeloTTS available speaker IDs for {language}: {available}", file=sys.stderr)

    preferred_keys = [
        "EN-US",
        "EN-BR",
        "EN_INDIA",
        "EN-AU",
        "EN-Default",
        "EN",
    ]

    selected_key = None

    for preferred in preferred_keys:
        if preferred in speakers:
            selected_key = preferred
            break

    if selected_key is None:
        selected_key = next((key for key in speakers.keys() if isinstance(key, str)), None)

    if selected_key is None:
        raise RuntimeError(f"Could not select a valid MeloTTS speaker from: {available}")

    speaker_id = speakers[selected_key]

    if speaker_id is None:
        raise RuntimeError(f"MeloTTS speaker ID for {selected_key} is empty.")

    print(f"MeloTTS selected speaker_key={selected_key} speaker_id={speaker_id}", file=sys.stderr)

    return selected_key, speaker_id


def find_base_speaker_embedding(checkpoints: Path, language: str) -> Path:
    base_dir = checkpoints / "base_speakers" / "ses"

    if not base_dir.exists():
        raise RuntimeError(f"OpenVoice base speaker folder missing: {base_dir}")

    lang = language.lower()

    candidates = [
        base_dir / f"{lang}.pth",
        base_dir / "en-us.pth",
        base_dir / "en-default.pth",
        base_dir / "en.pth",
    ]

    for candidate in candidates:
        if candidate.exists():
            print(f"Using OpenVoice base speaker embedding: {candidate}", file=sys.stderr)
            return candidate

    en_matches = sorted(base_dir.glob("en*.pth"))
    if en_matches:
        print(f"Using fallback OpenVoice base speaker embedding: {en_matches[0]}", file=sys.stderr)
        return en_matches[0]

    all_files = sorted(path.name for path in base_dir.glob("*.pth"))

    raise RuntimeError(
        "OpenVoice base speaker embedding missing. "
        f"Expected an English .pth file in {base_dir}. "
        f"Available .pth files: {all_files}"
    )


def load_speaker_profile(torch, speaker_profile_path: str):
    speaker_profile = Path(speaker_profile_path).resolve()

    if not speaker_profile.exists():
        raise RuntimeError(f"Speaker profile not found: {speaker_profile}")

    if speaker_profile.suffix.lower() == ".json":
        profile_data = json.loads(speaker_profile.read_text(encoding="utf-8"))
        embedding_path = Path(profile_data.get("speaker_embedding", "")).resolve()

        if not embedding_path.exists():
            raise RuntimeError(f"Speaker embedding from profile JSON not found: {embedding_path}")

        return torch.load(str(embedding_path), map_location="cpu")

    return torch.load(str(speaker_profile), map_location="cpu")


def synthesize(args):
    torch, _, converter, TTS, checkpoints, device = load_openvoice(
        args.openvoice_root,
        args.checkpoints_dir,
        args.device,
    )

    if not args.text:
        raise RuntimeError("Text is required for synthesis.")

    language = (args.language or "EN").upper()

    source_profile = find_base_speaker_embedding(checkpoints, language)
    source_se = torch.load(str(source_profile), map_location="cpu")
    target_se = load_speaker_profile(torch, args.speaker_profile)

    output = Path(args.output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)

    temporary = output.with_name(f"{output.stem}_base.wav")

    print(f"Starting MeloTTS base synthesis language={language} device={device}", file=sys.stderr)

    model = TTS(language=language, device=device)
    _, speaker_id = select_speaker_id(model, language)

    model.tts_to_file(args.text, speaker_id, str(temporary), speed=1.0)

    print("Starting OpenVoice tone conversion", file=sys.stderr)

    converter.convert(
        audio_src_path=str(temporary),
        src_se=source_se,
        tgt_se=target_se,
        output_path=str(output),
        message="@MyShell",
    )

    temporary.unlink(missing_ok=True)

    return {"output": str(output)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("prepare", "synthesize"))
    parser.add_argument("--openvoice-root", required=True)
    parser.add_argument("--checkpoints-dir", required=True)
    parser.add_argument("--device", choices=("cpu", "cuda", "auto"), default="cpu")
    parser.add_argument("--reference-audio")
    parser.add_argument("--profile-output")
    parser.add_argument("--speaker-profile")
    parser.add_argument("--text")
    parser.add_argument("--language", default="EN")
    parser.add_argument("--output")

    args = parser.parse_args()

    hide_cuda_for_cpu(args.device)

    try:
        if args.action == "prepare":
            if not args.reference_audio:
                raise RuntimeError("--reference-audio is required for prepare.")
            if not args.profile_output:
                raise RuntimeError("--profile-output is required for prepare.")
            result = prepare(args)
        else:
            if not args.speaker_profile:
                raise RuntimeError("--speaker-profile is required for synthesize.")
            if not args.text:
                raise RuntimeError("--text is required for synthesize.")
            if not args.output:
                raise RuntimeError("--output is required for synthesize.")
            result = synthesize(args)

        print(json.dumps(result))

    except Exception as exc:
        traceback.print_exc(file=sys.stderr)
        print(f"OpenVoice runner failed: {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()