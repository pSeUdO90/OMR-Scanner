from pathlib import Path
from app.branding_cache import logo_revision, _revision

def test_unchanged_logo_hash_is_reused_and_replacement_invalidates(tmp_path,monkeypatch):
    path=tmp_path/'logo.svg';path.write_bytes(b'first')
    _revision.cache_clear();original=Path.read_bytes;reads=[]
    def read(file):
        reads.append(file)
        return original(file)
    monkeypatch.setattr(Path,'read_bytes',read)
    first=logo_revision(path)
    assert logo_revision(path)==first and len(reads)==1
    path.write_bytes(b'replacement')
    assert logo_revision(path)!=first and len(reads)==2
