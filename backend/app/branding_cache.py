"""Content revisions memoized by file identity; no user data is cached."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path

@lru_cache(maxsize=32)
def _revision(path: str, modified: int, size: int, changed: int) -> str:
    return sha256(Path(path).read_bytes()).hexdigest()[:20]

def logo_revision(path: Path) -> str:
    stat = path.stat()
    return _revision(str(path.resolve()), stat.st_mtime_ns, stat.st_size, stat.st_ctime_ns)
