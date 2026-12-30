"""Compat shim — canonical location: zimil.knowledge.book_brain (Record 32h Phase-3 restructure).

Kept at the repo root so existing `import book_brain` (tests, scripts,
the running phone) keeps working unchanged. New code should import from
the canonical path `zimil.knowledge.book_brain`.
"""
import sys as _sys

from zimil.knowledge.book_brain import *  # noqa: F401,F403
from zimil.knowledge.book_brain import annotations, json, re, urllib, Any, Callable, FIELDS, FIELD_BY_ID, TRUSTED_REFERENCES, _STOPWORDS, _NEGATIONS, _UA, infer_field, _http_json, fetch_wikipedia, fetch_openlibrary, fetch_google_books, DEFAULT_FETCHERS, _terms, _sentences, extract_claims, _jaccard, corroborate, find_conflicts, five_passes, research_books, save_research, field_coverage  # noqa: F401
from zimil.knowledge import book_brain as _canonical  # noqa: F401

if __name__ != "__main__":
    _sys.modules[__name__] = _canonical
