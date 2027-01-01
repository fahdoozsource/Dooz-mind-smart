#!/usr/bin/env python3
"""Retired legacy unencrypted Drive project backup.

The former implementation is intentionally removed. It uploaded a plaintext
project archive and must never be revived as a fallback. Use the separate,
owner-opt-in encrypted age workflow instead.
"""
from __future__ import annotations

import sys


def main(argv: list[str] | None = None) -> int:
    del argv
    print(
        "[ERR] Retired legacy unencrypted project backup is permanently disabled. "
        "Use 'dooz backup-encrypted' only after explicit owner opt-in."
    )
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
