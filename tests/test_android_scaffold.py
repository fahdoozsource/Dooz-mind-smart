from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from scripts.configure_android_build import (
    DEFAULT_BASE_URL,
    configure_capacitor_config,
    patch_main_activity,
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

    def test_android_build_runs_for_ui_changes_and_final_review_prs(self) -> None:
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github" / "workflows" / "android-build.yml").read_text(encoding="utf-8")
        self.assertEqual(workflow.count("'ui/**'"), 2)
        self.assertIn("work/final-integration-review-*", workflow)

    def test_apk_workflow_uses_native_context_and_blocks_unsigned_tag_release(self) -> None:
        root = Path(__file__).resolve().parents[1]
        workflow = (root / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
        config = json.loads((root / "android" / "capacitor.config.json").read_text(encoding="utf-8"))
        helper = (root / "scripts" / "configure_android_build.py").read_text(encoding="utf-8")
        self.assertIn("--main-activity android/app/src/main/java/ai/zimil/app/MainActivity.java", workflow)
        self.assertIn("new ZimilNative(this, getBridge().getWebView().getSettings().getUserAgentString())", helper)
        self.assertIn("requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO}, 5101)", helper)
        self.assertIn("requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 5102)", helper)
        self.assertIn("onRequestPermissionsResult", helper)
        self.assertIn("--java-dir android/app/src/main/java/ai/zimil/app", workflow)
        self.assertIn("Refusing to publish a tag release without a real release keystore", workflow)
        self.assertNotIn("android.intent.action.USER_PRESENT", workflow)
        self.assertFalse(config["server"]["cleartext"])
        self.assertFalse(config["android"]["allowMixedContent"])

    def test_main_activity_patch_is_idempotent_and_requests_permissions(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "MainActivity.java"
            path.write_text(
                "package ai.zimil.app;\n"
                "public class MainActivity extends BridgeActivity {\n"
                "  public void onCreate(Bundle savedInstanceState) {\n"
                "    super.onCreate(savedInstanceState);\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            self.assertTrue(patch_main_activity(path))
            patched = path.read_text(encoding="utf-8")
            self.assertIn("new ZimilNative(this, getBridge().getWebView().getSettings().getUserAgentString())", patched)
            self.assertIn("requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO}, 5101)", patched)
            self.assertIn("requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 5102)", patched)
            self.assertIn("ZIMIL_WAKE_PERMISSION_CALLBACK", patched)
            self.assertFalse(patch_main_activity(path))
            self.assertEqual(patched.count("ZIMIL_NATIVE_WAKE_HOOK"), 1)

    def test_main_activity_patch_creates_on_create_when_generated_class_is_empty(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "MainActivity.java"
            path.write_text(
                "package ai.zimil.app;\n"
                "public class MainActivity extends BridgeActivity {}\n",
                encoding="utf-8",
            )
            self.assertTrue(patch_main_activity(path))
            patched = path.read_text(encoding="utf-8")
            self.assertIn("public void onCreate(android.os.Bundle savedInstanceState)", patched)
            self.assertIn("ZIMIL_NATIVE_WAKE_HOOK", patched)

    def test_main_activity_patch_merges_existing_permission_callback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / "MainActivity.java"
            path.write_text(
                "public class MainActivity extends BridgeActivity {\n"
                "  public void onCreate(Bundle savedInstanceState) { super.onCreate(savedInstanceState); }\n"
                "  public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {\n"
                "    super.onRequestPermissionsResult(requestCode, permissions, grantResults);\n"
                "  }\n"
                "}\n",
                encoding="utf-8",
            )
            self.assertTrue(patch_main_activity(path))
            patched = path.read_text(encoding="utf-8")
            self.assertEqual(patched.count("public void onRequestPermissionsResult"), 1)
            self.assertIn("ZIMIL_WAKE_PERMISSION_CALLBACK", patched)

    def test_screen_share_declares_and_uses_media_projection_foreground_service(self) -> None:
        root = Path(__file__).resolve().parents[1]
        manifest = (root / "android" / "AndroidManifest.template.xml").read_text(encoding="utf-8")
        workflow = (root / ".github" / "workflows" / "build-apk.yml").read_text(encoding="utf-8")
        overlay = (root / "android" / "ZimilLiveOverlay.template.java").read_text(encoding="utf-8")
        self.assertIn("android.permission.FOREGROUND_SERVICE_MEDIA_PROJECTION", manifest)
        self.assertIn('android:foregroundServiceType="microphone|mediaProjection"', manifest)
        self.assertIn("android.permission.FOREGROUND_SERVICE_MEDIA_PROJECTION", workflow)
        self.assertIn('android:foregroundServiceType="microphone|mediaProjection"', workflow)
        self.assertIn("FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION", overlay)
        self.assertIn("projection.registerCallback(projectionCallback, main)", overlay)
        self.assertIn("public void onStop()", overlay)
        self.assertIn("AtomicBoolean frameSending", overlay)
        self.assertIn("AtomicLong screenSession", overlay)
        self.assertIn("screenSharing && sessionId == screenSession.get()", overlay)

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
