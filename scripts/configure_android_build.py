#!/usr/bin/env python3
"""Validate the Android server origin and keep Capacitor/native API URLs aligned."""
from __future__ import annotations

import argparse
import json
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--server-url", default="")
    parser.add_argument("--config", type=Path, required=True)
    parser.add_argument("--java-dir", type=Path)
    args = parser.parse_args(argv)
    try:
        normalized = configure_capacitor_config(args.config, args.server_url)
        if args.java_dir is not None:
            patch_native_server_urls(args.java_dir, normalized)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        parser.exit(2, f"[ANDROID] {exc}\n")
    print("[ANDROID] Server URL: " + (normalized or "loopback default"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
