import hashlib, json, os, sqlite3, tempfile, time
from pathlib import Path

BASE_DIR = Path.home() / "dooz_mind_smart"
MEM_DIR = BASE_DIR / "memory"
MEM_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = MEM_DIR / "mind_memory.sqlite3"
MD_LOG = MEM_DIR / "decisions_log.md"

def atomic_write_text(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(path.parent), prefix=".tmp_")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_name, path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise

def init_db() -> None:
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS memory (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                kind TEXT NOT NULL,
                key_hash TEXT UNIQUE NOT NULL,
                payload TEXT NOT NULL,
                created_at REAL NOT NULL
            )
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cache (
                cache_key TEXT PRIMARY KEY,
                response_text TEXT NOT NULL,
                expires_at REAL NOT NULL
            )
        """)
        conn.commit()

def save_lesson(kind: str, title: str, root_cause: str, fix: str) -> None:
    init_db()
    record = {"title": title, "root_cause": root_cause, "fix": fix}
    raw = json.dumps(record, ensure_ascii=False, sort_keys=True)
    key_hash = hashlib.sha256(f"{kind}:{raw}".encode("utf-8")).hexdigest()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR IGNORE INTO memory(kind, key_hash, payload, created_at) VALUES(?,?,?,?)",
            (kind, key_hash, raw, time.time()),
        )
        conn.commit()
    line = f"- [{kind}] **{title}** | السبب: {root_cause} | الحل: {fix}\n"
    existing = MD_LOG.read_text(encoding="utf-8") if MD_LOG.exists() else "# سجل الدروس والقرارات\n\n"
    atomic_write_text(MD_LOG, existing + line)

def cache_get(key: str):
    init_db()
    now = time.time()
    with sqlite3.connect(DB_PATH) as conn:
        row = conn.execute("SELECT response_text, expires_at FROM cache WHERE cache_key=?", (key,)).fetchone()
        if not row:
            return None
        if row[1] < now:
            conn.execute("DELETE FROM cache WHERE cache_key=?", (key,))
            conn.commit()
            return None
        return row[0]

def cache_set(key: str, text: str, ttl_seconds: int = 3600) -> None:
    init_db()
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO cache(cache_key, response_text, expires_at) VALUES(?,?,?)",
            (key, text, time.time() + ttl_seconds),
        )
        conn.commit()

def route_with_failover(prompt: str, providers: list, max_retries: int = 2):
    """
    providers: list of dicts -> [{"name": "gemini-flash", "fn": callable}, ...]
    """
    cache_key = hashlib.sha256(prompt.encode("utf-8")).hexdigest()
    cached = cache_get(cache_key)
    if cached is not None:
        return {"source": "cache", "text": cached}

    errors = []
    for p in providers:
        name = p.get("name", "unknown")
        fn = p["fn"]
        for attempt in range(max_retries + 1):
            try:
                out = fn(prompt)
                cache_set(cache_key, out)
                return {"source": name, "text": out}
            except Exception as e:
                errors.append(f"{name}#{attempt+1}: {e}")
                time.sleep(min(2 ** attempt, 5))
    raise RuntimeError("All providers failed: " + " | ".join(errors))
