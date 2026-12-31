"""A stub/truncated Piper download must not count as installed.

Regression: is_model_installed only required the .onnx to exist and be
>1024 bytes, so an interrupted download (stub .onnx, truncated config)
reported the offline voice ready, synthesis always failed to load it,
and download_model() early-returned "already downloaded" instead of
repairing it.
"""

import json

from aegis_core.voice.piper_engine import PiperNeuralEngine

_KEY = "ar_JO-kareem-medium"


def _write(engine, onnx_bytes, config_text):
    onnx_path, json_path = engine.get_model_paths(_KEY)
    onnx_path.write_bytes(b"\0" * onnx_bytes)
    json_path.write_text(config_text, encoding="utf-8")


def test_missing_model_is_not_installed(tmp_path):
    engine = PiperNeuralEngine(models_dir=tmp_path)
    assert engine.is_model_installed(_KEY) is False


def test_stub_onnx_is_not_installed(tmp_path):
    engine = PiperNeuralEngine(models_dir=tmp_path)
    _write(engine, 2048, json.dumps({"audio": {"sample_rate": 22050}}))
    assert engine.is_model_installed(_KEY) is False


def test_truncated_config_is_not_installed(tmp_path):
    engine = PiperNeuralEngine(models_dir=tmp_path)
    _write(engine, 1_000_001, '{"audio": {"sample_ra')
    assert engine.is_model_installed(_KEY) is False


def test_complete_model_is_installed(tmp_path):
    engine = PiperNeuralEngine(models_dir=tmp_path)
    _write(engine, 1_000_001, json.dumps({"audio": {"sample_rate": 22050}}))
    assert engine.is_model_installed(_KEY) is True
