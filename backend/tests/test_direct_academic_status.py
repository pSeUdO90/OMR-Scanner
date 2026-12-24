from fastapi.testclient import TestClient
from app.main import app

def test_direct_status_is_explicit_and_read_only(monkeypatch):
    client = TestClient(app)
    monkeypatch.delenv("ACADEMIC_DIRECT", raising=False)
    assert client.get("/connection/academic-rpc.php?bridge=status").status_code == 404
    monkeypatch.setenv("ACADEMIC_DIRECT", "1")
    result = client.get("/connection/academic-rpc.php?bridge=status")
    assert result.status_code == 200 and result.json() == {"online": True}
    assert result.headers["cache-control"] == "no-store"
    assert client.get("/connection/academic-rpc.php?bridge=claim").status_code == 404
    assert client.post("/connection/academic-rpc.php?bridge=status").status_code == 405
    assert client.get("/api/academic-sync/status").status_code == 401
