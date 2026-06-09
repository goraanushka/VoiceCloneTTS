import os
from types import SimpleNamespace

import pytest

from openvoice_runner import load_openvoice, resolve_device, select_speaker_id


def test_cpu_device_never_touches_cuda():
    torch = SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: (_ for _ in ()).throw(AssertionError("CUDA touched"))))
    assert resolve_device("cpu", torch) == "cpu"


def test_auto_falls_back_when_cuda_probe_fails():
    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: True),
        zeros=lambda *_args, **_kwargs: (_ for _ in ()).throw(RuntimeError("CUDA driver version is insufficient")),
    )
    assert resolve_device("auto", torch) == "cpu"


def test_cpu_load_hides_cuda_before_heavy_imports(monkeypatch, tmp_path):
    root = tmp_path / "OpenVoice"
    root.mkdir()
    checkpoints = root / "checkpoints_v2" / "converter"
    checkpoints.mkdir(parents=True)
    (checkpoints / "config.json").write_text("{}", encoding="utf-8")
    (checkpoints / "checkpoint.pth").write_bytes(b"checkpoint")

    class FakeConverter:
        def __init__(self, _config, device):
            assert os.environ["CUDA_VISIBLE_DEVICES"] == ""
            assert device == "cpu"
        def load_ckpt(self, _checkpoint):
            return None

    monkeypatch.setitem(__import__("sys").modules, "torch", SimpleNamespace(cuda=SimpleNamespace(is_available=lambda: (_ for _ in ()).throw(AssertionError("CUDA touched")))))
    monkeypatch.setitem(__import__("sys").modules, "openvoice", SimpleNamespace(se_extractor=object()))
    monkeypatch.setitem(__import__("sys").modules, "openvoice.api", SimpleNamespace(ToneColorConverter=FakeConverter))
    monkeypatch.setitem(__import__("sys").modules, "melo.api", SimpleNamespace(TTS=object))
    load_openvoice(str(root), str(root / "checkpoints_v2"), "cpu")


def test_select_speaker_prefers_english_us():
    model = SimpleNamespace(hps=SimpleNamespace(data=SimpleNamespace(spk2id={"EN-BR": 1, "EN-US": 0})))
    assert select_speaker_id(model, "EN") == ("EN-US", 0)


def test_select_speaker_falls_back_to_first_string_key():
    model = SimpleNamespace(hps=SimpleNamespace(data=SimpleNamespace(spk2id={"EN-AU": 4})))
    assert select_speaker_id(model, "EN") == ("EN-AU", 4)


def test_select_speaker_rejects_empty_mapping():
    model = SimpleNamespace(hps=SimpleNamespace(data=SimpleNamespace(spk2id={})))
    with pytest.raises(RuntimeError, match="did not expose any speaker IDs"):
        select_speaker_id(model, "EN")
