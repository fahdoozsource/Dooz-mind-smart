"""Local, single-engine Piper TTS for ZiMiL.

The local model is opt-in via ZIMIL_TTS_ENGINE=piper. Model files must live
inside data/voice_lab/models and include Piper's matching .onnx.json config.
No shell is used; input/output are bounded and inference has a hard timeout.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from zimil.core import config


def _models_dir() -> Path:
    return (Path(config.DATA_DIR) / "voice_lab" / "models").resolve()


def _selected_model() -> Path:
    root = _models_dir()
    configured = str(os.environ.get("ZIMIL_PIPER_MODEL") or "").strip()
    candidates = [Path(configured)] if configured else sorted(root.glob("*.onnx"))
    for candidate in candidates:
        try:
            model = candidate.resolve() if candidate.is_absolute() else (root / candidate).resolve()
            if model.parent == root and model.is_file() and model.suffix.lower() == ".onnx":
                sidecar = Path(str(model) + ".json")
                if sidecar.is_file() and sidecar.resolve().parent == root:
                    return model
        except (OSError, RuntimeError):
            continue
    raise RuntimeError("لا يوجد نموذج Piper محلي صالح داخل data/voice_lab/models.")


def local_piper_status() -> dict[str, object]:
    binary = shutil.which("piper")
    try:
        model = _selected_model()
    except RuntimeError as exc:
        return {"available": False, "engine": "piper", "binary_found": bool(binary), "model": "", "reason": str(exc)}
    return {"available": bool(binary), "engine": "piper", "binary_found": bool(binary),
            "model": model.name, "reason": "" if binary else "Piper executable is not installed."}


def synthesize_local_piper(text: str, *, timeout: float = 30.0) -> tuple[bytes, str, dict[str, str]]:
    """Synthesize Egyptian Arabic text locally; never falls through to a cloud provider."""
    spoken = str(text or "").strip()
    if not spoken:
        raise ValueError("النص فارغ.")
    if len(spoken) > 900:
        raise ValueError("النص أطول من الحد المسموح للنطق المحلي.")
    binary = shutil.which("piper")
    if not binary:
        raise RuntimeError("محرك Piper المحلي غير مثبت.")
    model = _selected_model()
    with tempfile.TemporaryDirectory(prefix="zimil-piper-") as td:
        output = Path(td) / "speech.wav"
        try:
            proc = subprocess.run(
                [binary, "--model", str(model), "--output_file", str(output)],
                input=spoken + "\n", text=True, capture_output=True,
                timeout=max(5.0, min(float(timeout), 60.0)), check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError("انتهت مهلة توليد الصوت المحلي.") from exc
        if proc.returncode != 0 or not output.is_file():
            detail = (proc.stderr or proc.stdout or "Piper failed").strip()[:240]
            raise RuntimeError("فشل توليد Piper المحلي: " + detail)
        size = output.stat().st_size
        if size < 44 or size > 10 * 1024 * 1024:
            raise RuntimeError("حجم ملف الصوت المحلي غير صالح.")
        audio = output.read_bytes()
        if not audio.startswith(b"RIFF") or audio[8:12] != b"WAVE":
            raise RuntimeError("Piper لم يُنتج ملف WAV صالحًا.")
    return audio, "audio/wav", {"engine": "piper", "model": model.name}
