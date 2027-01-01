from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

from zimil.voice import local_piper


class LocalPiperTests(unittest.TestCase):
    def test_requires_model_and_sidecar_inside_voice_lab(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "voice_lab" / "models"
            root.mkdir(parents=True)
            model = root / "zimil.onnx"
            model.write_bytes(b"model")
            with mock.patch.object(local_piper, "_models_dir", return_value=root):
                with self.assertRaises(RuntimeError):
                    local_piper._selected_model()
                Path(str(model) + ".json").write_text("{}", encoding="utf-8")
                self.assertEqual(local_piper._selected_model(), model)

    def test_local_synthesis_is_shell_free_and_validates_wav(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "voice_lab" / "models"
            root.mkdir(parents=True)
            model = root / "zimil.onnx"
            model.write_bytes(b"model")
            Path(str(model) + ".json").write_text("{}", encoding="utf-8")
            def fake_run(args, **kwargs):
                out = Path(args[args.index("--output_file") + 1])
                out.write_bytes(b"RIFF" + b"\\x00" * 4 + b"WAVE" + b"\\x00" * 40)
                self.assertFalse(kwargs.get("shell", True))
                self.assertEqual(kwargs["input"], "أهلا يا زميل\n")
                return mock.Mock(returncode=0, stdout="", stderr="")
            with mock.patch.object(local_piper, "_models_dir", return_value=root), \
                 mock.patch.object(local_piper.shutil, "which", return_value="/usr/bin/piper"), \
                 mock.patch.object(local_piper.subprocess, "run", side_effect=fake_run):
                audio, mime, meta = local_piper.synthesize_local_piper("أهلا يا زميل")
            self.assertEqual(mime, "audio/wav")
            self.assertEqual(meta["engine"], "piper")
            self.assertTrue(audio.startswith(b"RIFF"))

    def test_rejects_empty_and_oversized_text(self):
        with self.assertRaises(ValueError):
            local_piper.synthesize_local_piper("")
        with self.assertRaises(ValueError):
            local_piper.synthesize_local_piper("x" * 901)


if __name__ == "__main__":
    unittest.main()
