#!/usr/bin/env python3
"""Validate the Android server origin and keep Capacitor/native API URLs aligned."""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path
from urllib.parse import urlsplit

DEFAULT_BASE_URL = "http://127.0.0.1:8080"
NATIVE_CLIENTS = (
    "ZimilWakeService.java",
    "ZimilLiveOverlay.java",
    "ZimilShareActivity.java",
)
LOOPBACK_HOSTS = {"127.0.0.1", "localhost", "::1"}


def validate_server_url(raw: str | None) -> str:
    value = str(raw or "").strip()
    if not value:
        return ""
    try:
        parsed = urlsplit(value)
        host = (parsed.hostname or "").lower()
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("عنوان السيرفر غير صالح.") from exc
    if parsed.scheme not in ("https", "http") or not host:
        raise ValueError("عنوان السيرفر يجب أن يبدأ بـ https:// أو http://.")
    if parsed.username or parsed.password:
        raise ValueError("ممنوع تضمين اسم مستخدم أو كلمة مرور داخل عنوان السيرفر.")
    if parsed.query or parsed.fragment or parsed.path not in ("", "/"):
        raise ValueError("اكتب أصل السيرفر فقط بدون مسار أو query أو fragment.")
    if parsed.scheme == "http" and host not in LOOPBACK_HOSTS:
        raise ValueError("اتصالات HTTP مسموحة للـ loopback فقط؛ استخدم HTTPS لأي سيرفر بعيد.")
    return value.rstrip("/")


def configure_capacitor_config(config_path: Path, server_url: str) -> str:
    normalized = validate_server_url(server_url)
    cfg = json.loads(config_path.read_text(encoding="utf-8"))
    server = cfg.setdefault("server", {})
    if normalized:
        server["url"] = normalized
    else:
        server.pop("url", None)
    server["cleartext"] = bool(normalized and normalized.startswith("http://"))
    android = cfg.setdefault("android", {})
    android["allowMixedContent"] = False
    config_path.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return normalized


def patch_native_server_urls(java_dir: Path, server_url: str) -> None:
    normalized = validate_server_url(server_url)
    if not normalized:
        return
    for filename in NATIVE_CLIENTS:
        path = java_dir / filename
        if not path.is_file():
            continue
        source = path.read_text(encoding="utf-8")
        if DEFAULT_BASE_URL in source:
            source = source.replace(DEFAULT_BASE_URL, normalized)
        elif normalized not in source:
            raise ValueError(f"تعذر ضبط عنوان السيرفر داخل {filename}: الثابت المتوقع غير موجود.")
        path.write_text(source, encoding="utf-8")


def patch_main_activity(main_activity: Path) -> bool:
    """Install the native bridge and permission-gated wake hook exactly once."""
    path = main_activity
    if not path.is_file():
        raise FileNotFoundError(f"Generated MainActivity was not found: {path}")
    source = path.read_text(encoding="utf-8")
    changed = False
    hook_marker = "// ZIMIL_NATIVE_WAKE_HOOK"
    call = "super.onCreate(savedInstanceState);"
    if hook_marker not in source:
        hook = """        // ZIMIL_NATIVE_WAKE_HOOK
        try {
            getBridge().getWebView().addJavascriptInterface(
                    new ZimilNative(this, getBridge().getWebView().getSettings().getUserAgentString()),
                    "ZimilNative");
        } catch (Exception ignored) {
        }
        if (android.os.Build.VERSION.SDK_INT >= 23
                && checkSelfPermission(android.Manifest.permission.RECORD_AUDIO)
                    != android.content.pm.PackageManager.PERMISSION_GRANTED) {
            requestPermissions(new String[]{android.Manifest.permission.RECORD_AUDIO}, 5101);
        } else {
            try {
                ZimilWakeService.startFromApp(this);
            } catch (Exception ignored) {
            }
            if (android.os.Build.VERSION.SDK_INT >= 33
                    && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 5102);
            }
        }
"""
        if call in source:
            source = source.replace(call, call + "\n" + hook, 1)
        else:
            if re.search(r"onCreate\s*\(", source):
                raise ValueError("Existing MainActivity onCreate could not be safely patched.")
            class_open = re.search(r"class\s+MainActivity\b[^\{]*\{", source)
            if not class_open:
                raise ValueError("Generated MainActivity class declaration was not found.")
            method = """\n    @Override
    public void onCreate(android.os.Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
""" + hook + """    }
"""
            source = source[:class_open.end()] + method + source[class_open.end():]
        changed = True
    callback_marker = "// ZIMIL_WAKE_PERMISSION_CALLBACK"
    if callback_marker not in source:
        callback_body = """        // ZIMIL_WAKE_PERMISSION_CALLBACK
        if (requestCode == 5101 && grantResults.length > 0
                && grantResults[0] == android.content.pm.PackageManager.PERMISSION_GRANTED) {
            ZimilWakeService.startFromApp(this);
            if (android.os.Build.VERSION.SDK_INT >= 33
                    && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 5102);
            }
        }
"""
        method = re.search(
            r"public\s+void\s+onRequestPermissionsResult\s*\([^)]*\)\s*\{",
            source,
        )
        if method:
            source = source[:method.end()] + "\n" + callback_body + source[method.end():]
        elif "onRequestPermissionsResult" in source:
            raise ValueError("Existing MainActivity permission callback could not be safely merged.")
        else:
            callback = """
    @Override
    public void onRequestPermissionsResult(int requestCode, String[] permissions, int[] grantResults) {
        super.onRequestPermissionsResult(requestCode, permissions, grantResults);
        // ZIMIL_WAKE_PERMISSION_CALLBACK
        if (requestCode == 5101 && grantResults.length > 0
                && grantResults[0] == android.content.pm.PackageManager.PERMISSION_GRANTED) {
            ZimilWakeService.startFromApp(this);
            if (android.os.Build.VERSION.SDK_INT >= 33
                    && checkSelfPermission(android.Manifest.permission.POST_NOTIFICATIONS)
                        != android.content.pm.PackageManager.PERMISSION_GRANTED) {
                requestPermissions(new String[]{android.Manifest.permission.POST_NOTIFICATIONS}, 5102);
            }
        }
    }
"""
            insert_at = source.rfind("}")
            if insert_at < 0:
                raise ValueError("Generated MainActivity has no class terminator.")
            source = source[:insert_at] + callback + source[insert_at:]
        changed = True
    if changed:
        path.write_text(source, encoding="utf-8")
    return changed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-url", default="")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--java-dir", type=Path)
    parser.add_argument("--main-activity", type=Path)
    args = parser.parse_args(argv)
    try:
        normalized = configure_capacitor_config(args.config, args.server_url)
        if args.java_dir is not None:
            patch_native_server_urls(args.java_dir, normalized)
        if args.main_activity is not None:
            patched = patch_main_activity(args.main_activity)
            print("[ANDROID] MainActivity native wake hook: " + ("installed" if patched else "already present"))
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(2, f"[ANDROID] {exc}\n")
    print("[ANDROID] Server URL: " + (normalized or "loopback default"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
