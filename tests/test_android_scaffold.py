from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.configure_android_build import (
    DEFAULT_BASE_URL,
    configure_capacitor_config,
    patch_native_server_urls,
    validate_server_url,
)


class TestAndroidBuildConfiguration(unittest.TestCase):
    def test_remote_https_updates_capacitor_and_native_clients(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = root / "capacitor.config.json"
            cfg.write_text(
                json.dumps({"server": {"cleartext": True}, "android": {"allowMixedContent": True}}),
                encoding="utf-8",
            )
            java = root / "java"
            java.mkdir()
            for filename in ("ZimilWakeService.java", "ZimilLiveOverlay.java", "ZimilShareActivity.java"):
                (java / filename).write_text(
                    f'private static final String BASE = "{DEFAULT_BASE_URL}";',
                    encoding="utf-8",
                )
            url = "https://zimil.example.ts.net"
            self.assertEqual(configure_capacitor_config(cfg, url), url)
            patch_native_server_urls(java, url)
            configured = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertEqual(configured["server"]["url"], url)
            self.assertFalse(configured["server"]["cleartext"])
            self.assertFalse(configured["android"]["allowMixedContent"])
            for filename in ("ZimilWakeService.java", "ZimilLiveOverlay.java", "ZimilShareActivity.java"):
                self.assertIn(url, (java / filename).read_text(encoding="utf-8"))

    def test_only_loopback_http_is_allowed(self) -> None:
        self.assertEqual(validate_server_url("http://127.0.0.1:8080/"), "http://127.0.0.1:8080")
        self.assertEqual(validate_server_url("http://localhost:8080"), "http://localhost:8080")
        with self.assertRaises(ValueError):
            validate_server_url("http://192.168.1.20:8080")

    def test_credentials_and_paths_are_rejected(self) -> None:
        with self.assertRaises(ValueError):
            validate_server_url("https://user:pass@example.com")
        with self.assertRaises(ValueError):
            validate_server_url("https://example.com/subpath")

    def test_empty_url_removes_stale_remote_configuration(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg = Path(td) / "capacitor.config.json"
            cfg.write_text(
                json.dumps({"server": {"url": "https://old.example", "cleartext": True}}),
                encoding="utf-8",
            )
            configure_capacitor_config(cfg, "")
            configured = json.loads(cfg.read_text(encoding="utf-8"))
            self.assertNotIn("url", configured["server"])
            self.assertFalse(configured["server"]["cleartext"])


class TestAndroidWakeSecurity(unittest.TestCase):
    def test_wake_recognition_never_falls_back_to_network_speech_service(self) -> None:
        root = Path(__file__).resolve().parents[1]
        wake = (root / "android" / "ZimilWakeService.template.java").read_text(encoding="utf-8")
        self.assertIn("createOnDeviceSpeechRecognizer", wake)
        self.assertIn("clip.delete()", wake)
        self.assertIn("ByteArrayOutputStream", wake)
        self.assertNotIn("createSpeechRecognizer(this)", wake)
        self.assertIn('String decision = "unavailable";', wake)
        self.assertIn('decision = "unavailable"; // fail closed', wake)
        self.assertNotIn('decision = "proceed"; // recording/server issue: fail open', wake)

    def test_apk_workflow_uses_native_context_and_blocks_unsigned_tag_release(self) -> None:
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
        config = json.loads((root / "android" / "capacitor.config.json").read_text(encoding="utf-8"))
        self.assertIn("new ZimilNative(this, getBridge().getWebView().getSettings().getUserAgentString())", workflow)
        self.assertIn("requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO}, 5101)", workflow)
        self.assertIn("onRequestPermissionsResult", workflow)
        self.assertIn("--java-dir android/app/src/main/java/ai/zimil/app", workflow)
        self.assertIn("Refusing to publish a tag release without a real release keystore", workflow)
        self.assertNotIn("android.intent.action.USER_PRESENT", workflow)
        self.assertFalse(config["server"]["cleartext"])
        self.assertFalse(config["android"]["allowMixedContent"])

    def test_native_api_clients_forward_session_cookie_and_device_user_agent(self) -> None:
        root = Path(__file__).resolve().parents[1]
        for filename in (
            "ZimilWakeService.template.java",
            "ZimilLiveOverlay.template.java",
            "ZimilShareActivity.template.java",
        ):
            source = (root / "android" / filename).read_text(encoding="utf-8")
            self.assertIn('getCookie(', source)
            self.assertIn('getString("web_user_agent"', source)
            self.assertIn('setRequestProperty("User-Agent", ua)', source)

    def test_boot_receiver_does_not_start_microphone_service_from_background(self) -> None:
        root = Path(__file__).resolve().parents[1]
        boot = (root / "android" / "ZimilBootReceiver.template.java").read_text(encoding="utf-8")
        manifest = (root / "android" / "AndroidManifest.template.xml").read_text(encoding="utf-8")
        self.assertNotIn("ZimilWakeService.startFromApp", boot)
        self.assertNotIn("android.intent.action.USER_PRESENT", manifest)


if __name__ == "__main__":
    unittest.main()
