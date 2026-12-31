"""Record 57 (owner, approved): word-by-word streaming speech synthesis.

The reply text arrives as a chunk iterator (SSE deltas today, true
model tokens tomorrow). `Segmenter` cuts speakable units INCREMENTALLY
— the first unit is short so audio can start almost immediately, later
units end at sentence boundaries — using the same shape as web_app's
split_tts_segments. `stream_synthesize` yields (segment_text,
audio_bytes, mime) the moment a unit completes, WITHOUT consuming the
rest of the chunk iterator first. The synth function is injected:
production passes synthesize_tts_gemini; tests pass a fake.
"""
from __future__ import annotations

from typing import Any, Callable, Iterable, Iterator

_BOUNDARY = set(".,!?؛:؟\n…।")


class Segmenter:
    """Incremental speakable-segment cutter over streamed text."""

    def __init__(self) -> None:
        self._buf = ""
        self._first = True
        self._index = 0
        self._pos = 0

    def _min_len(self) -> int:
        return 18 if self._first else 110

    def _cut_point(self, text: str) -> int | None:
        """Offset just past the next safe cut, or None if we must wait."""
        n = len(text)
        i = 0
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            return None
        min_len = self._min_len()
        j = i
        while j < n:
            if text[j] in _BOUNDARY:
                k = j + 1
                while k < n and text[k] in _BOUNDARY:
                    k += 1
                if k - i >= min_len:
                    return k
                if k >= n:
                    return None
                j = k
                continue
            j += 1
        if n - i > 240:
            sp = text.rfind(" ", i + 90, i + 240)
            return (sp + 1) if sp > i else min(n, i + 240)
        return None

    def feed(self, chunk: str) -> list[dict[str, Any]]:
        self._buf += str(chunk or "")
        out: list[dict[str, Any]] = []
        while True:
            cut = self._cut_point(self._buf)
            if cut is None or cut <= 0:
                break
            seg = self._buf[:cut]
            self._buf = self._buf[cut:]
            if seg.strip():
                out.append({"index": self._index, "start": self._pos,
                            "end": self._pos + cut, "text": seg})
                self._index += 1
                self._first = False
            self._pos += cut
        return out

    def flush(self) -> list[dict[str, Any]]:
        seg = self._buf
        self._buf = ""
        out: list[dict[str, Any]] = []
        if seg.strip():
            out.append({"index": self._index, "start": self._pos,
                        "end": self._pos + len(seg), "text": seg})
            self._index += 1
            self._first = False
        self._pos += len(seg)
        return out


def stream_synthesize(
    chunks: Iterable[str],
    synth_fn: Callable[[str], tuple[bytes, str]],
) -> Iterator[dict[str, Any]]:
    """Yield {index, text, audio, mime} per completed segment, as soon
    as the segment is complete — the chunk iterator is NOT drained
    before the first yield."""
    seg = Segmenter()
    for chunk in chunks:
        for unit in seg.feed(chunk):
            text = unit["text"].strip()
            if not text:
                continue
            audio, mime = synth_fn(text[:900])
            yield {"index": unit["index"], "text": unit["text"],
                   "start": unit["start"], "end": unit["end"],
                   "audio": audio, "mime": mime}
    for unit in seg.flush():
        text = unit["text"].strip()
        if not text:
            continue
        audio, mime = synth_fn(text[:900])
        yield {"index": unit["index"], "text": unit["text"],
               "start": unit["start"], "end": unit["end"],
               "audio": audio, "mime": mime}


TTS_BOUNDARY_CHARS = set(".!؟?\n…")


def split_tts_segments(text: str) -> list[dict[str, Any]]:
    """Cut a finished reply into speakable segments with exact char offsets,
    so the client can voice each segment the moment its words are visible
    (voice+text word-for-word sync). The first segment is kept short so audio
    starts almost immediately; later segments end at sentence boundaries."""
    text = text or ""
    segs: list[dict[str, Any]] = []
    n = len(text)
    i = 0
    idx = 0
    first = True
    while i < n:
        while i < n and text[i] in " \t\r\n":
            i += 1
        if i >= n:
            break
        min_len = 18 if first else 110
        end = n
        j = i
        while j < n:
            if text[j] in TTS_BOUNDARY_CHARS:
                k = j + 1
                while k < n and text[k] in TTS_BOUNDARY_CHARS:
                    k += 1
                if k - i >= min_len or k >= n:
                    end = k
                    break
                j = k
                continue
            j += 1
        if end - i > 240:
            sp = text.rfind(" ", i + 90, i + 240)
            end = (sp + 1) if sp > i else min(n, i + 240)
        if end <= i:
            end = min(n, i + 1)
        seg = text[i:end]
        if seg.strip():
            segs.append({"index": idx, "start": i, "end": end, "text": seg})
            idx += 1
        i = end
        first = False
    return segs
