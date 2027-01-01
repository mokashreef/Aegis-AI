"""Corrupt wake-word models must be removed so they can re-download.

Regression: a truncated .onnx exists and is non-empty, so it was
never re-downloaded and load_models failed on every enable forever.
"""

import importlib
from types import SimpleNamespace

ww = importlib.import_module("aegis_core.voice.wake_word")

KNOWN_MODELS = [
    "melspectrogram.onnx",
    "embedding_model.onnx",
    "hey_jarvis_v0.1.onnx",
    "alexa_v0.1.onnx",
]


class _BadOrt:
    class SessionOptions:
        pass

    GraphOptimizationLevel = SimpleNamespace(ORT_ENABLE_ALL=1)

    @staticmethod
    def InferenceSession(path, sess_options=None):
        raise RuntimeError("corrupt model")


def test_corrupt_models_removed_for_redownload(monkeypatch, tmp_path):
    for name in KNOWN_MODELS:
        (tmp_path / name).write_bytes(b"not an onnx model")
    engine = ww.WakeWordEngine(models_dir=tmp_path)
    monkeypatch.setattr(engine, "ensure_models_downloaded", lambda: None)
    monkeypatch.setattr(ww, "VOICE_STACK_AVAILABLE", True)
    monkeypatch.setattr(ww, "ort", _BadOrt)

    assert engine.load_models() is False
    assert engine.is_initialized is False
    assert engine._classifiers == {}
    for name in KNOWN_MODELS:
        assert not (tmp_path / name).exists()
