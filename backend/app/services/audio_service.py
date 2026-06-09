from pathlib import Path
import json
import subprocess
import soundfile as sf
from pydub import AudioSegment, effects, silence
class AudioService:
    def duration(self, path):
        command = [
            "ffprobe", "-v", "error", "-show_entries", "format=duration",
            "-of", "json", str(path),
        ]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=10)
            if result.returncode != 0:
                raise ValueError(result.stderr.strip() or "ffprobe failed")
            duration = float(json.loads(result.stdout)["format"]["duration"])
            return round(duration, 2)
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Could not read audio duration within 10 seconds") from exc
        except FileNotFoundError:
            # WAV metadata remains quick to inspect when FFmpeg is not on PATH.
            try:
                info = sf.info(path)
                if info.frames <= 0 or info.samplerate <= 0:
                    raise ValueError
                return round(info.duration, 2)
            except Exception as exc:
                if Path(path).suffix.lower() == ".wav":
                    raise ValueError("File could not be decoded as audio") from exc
                raise RuntimeError("ffprobe/ffmpeg is not available in PATH") from exc
        except (KeyError, TypeError, json.JSONDecodeError) as exc:
            raise ValueError("Could not read audio duration") from exc
        except Exception as exc:
            raise ValueError('File could not be decoded as audio') from exc
    def normalize_and_trim(self, path):
        audio = AudioSegment.from_file(path)
        chunks = silence.detect_nonsilent(audio, min_silence_len=400, silence_thresh=audio.dBFS-16)
        if chunks:
            start, end = chunks[0][0], chunks[-1][1]; audio = audio[start:end]
        audio = effects.normalize(audio); audio.export(path, format=Path(path).suffix.replace('.','') or 'wav')
        return path
    def wav_to_mp3(self, wav_path):
        mp3 = str(Path(wav_path).with_suffix('.mp3'))
        AudioSegment.from_wav(wav_path).export(mp3, format='mp3')
        return mp3
audio_service = AudioService()
