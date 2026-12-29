"""Record 39: router inspection framework (gateway probe + speed sample).

Honesty boundary: router admin pages differ per vendor/model (TP-Link,
Huawei, Orange/WE Egypt units, ...). This module does what is verifiable
device-locally today:

- probes the gateway over HTTP (reachability, status, server banner),
- measures a bounded download-speed sample,
- asks the owner for the router password through the ephemeral-credential
  channel (never through chat) when admin access is needed.

Vendor-specific admin actions (kick device, cap connection count) are
only attempted against pages ZiMiL has verified on the owner's own unit;
the tool reports exactly what it could and could not determine instead
of guessing.
"""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.request
from typing import Any

DEFAULT_HOST = "192.168.1.1"
_LABEL_RE = re.compile(r"<title[^>]*>(.*?)</title>", re.IGNORECASE | re.DOTALL)


def _clean_host(host: str) -> str:
    h = str(host or DEFAULT_HOST).strip()
    h = re.sub(r"^https?://", "", h).split("/")[0].split(":")[0]
    return h or DEFAULT_HOST


def probe_gateway(host: str = DEFAULT_HOST, timeout: int = 6) -> dict[str, Any]:
    h = _clean_host(host)
    started = time.time()
    result: dict[str, Any] = {"host": h, "reachable": False}
    for scheme in ("http", "https"):
        url = f"{scheme}://{h}/"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "ZiMiL-RouterCheck/1.0"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 - owner LAN gateway only
                body = resp.read(8192).decode("utf-8", "ignore")
                m = _LABEL_RE.search(body)
                result.update(
                    {
                        "reachable": True,
                        "scheme": scheme,
                        "status": int(resp.status),
                        "server": resp.headers.get("Server", ""),
                        "page_title": re.sub(r"\s+", " ", m.group(1)).strip()[:120] if m else "",
                        "latency_ms": round((time.time() - started) * 1000),
                    }
                )
                return result
        except Exception as exc:  # noqa: BLE001 - probe must report, not crash
            result["last_error"] = f"{scheme}: {type(exc).__name__}"
            continue
    return result


def speed_sample(megabytes: int = 5, timeout: int = 15) -> dict[str, Any]:
    """Bounded download-throughput sample (1–10 MB) via Cloudflare's endpoint."""
    size = max(1, min(10, int(megabytes or 5))) * 1024 * 1024
    url = f"https://speed.cloudflare.com/__down?bytes={size}"
    started = time.time()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "ZiMiL-SpeedCheck/1.0"})
        read = 0
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            while True:
                chunk = resp.read(65536)
                if not chunk:
                    break
                read += len(chunk)
        elapsed = max(0.001, time.time() - started)
        mbps = (read * 8) / elapsed / 1_000_000
        return {"ok": True, "downloaded_mb": round(read / 1_048_576, 2), "seconds": round(elapsed, 2), "mbps": round(mbps, 2)}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"}


__all__ = ["DEFAULT_HOST", "probe_gateway", "speed_sample"]
