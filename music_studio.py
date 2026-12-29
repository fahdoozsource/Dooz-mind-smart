"""Compat shim — canonical location: zimil.studio.music_studio (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import music_studio` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.studio.music_studio`.
"""
import sys as _sys

from zimil.studio.music_studio import *  # noqa: F401,F403
from zimil.studio.music_studio import annotations, math, sqlite3, struct, uuid, wave, Path, Any, MUSIC_GENRES, MUSIC_CLOUD_TOOLS, _norm_genre, _ensure_table, draft_song, _synthesize_preview_wav, produce_song, list_music_genres, build_colab_music_notebook  # noqa: F401
from zimil.studio import music_studio as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
