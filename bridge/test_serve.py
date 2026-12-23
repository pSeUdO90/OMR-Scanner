import base64
import hashlib
import json
import threading
import time

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from serve import Relay


class Response:
    def raise_for_status(self):
        return None

    def json(self):
        return {"ok": True}


class ConcurrentClient:
    def __init__(self):
        self.active = 0
        self.maximum = 0
        self.lock = threading.Lock()

    def post(self, *_args, **_kwargs):
        with self.lock:
            self.active += 1
            self.maximum = max(self.maximum, self.active)
        time.sleep(0.03)
        with self.lock:
            self.active -= 1
        return Response()


def relay_for_test(client):
    relay = Relay.__new__(Relay)
    relay.remote = "https://example.invalid/connection/academic-rpc.php"
    relay.token = "test-token"
    relay.client = client
    relay.stop = threading.Event()
    return relay


def test_api_calls_can_overlap_for_claim_and_heartbeat():
    client = ConcurrentClient()
    relay = relay_for_test(client)
    threads = [threading.Thread(target=relay.api, args=(name,)) for name in ("claim", "worker-heartbeat", "complete")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert client.maximum >= 2


def test_seal_round_trip_preserves_request_identifier_and_direction():
    relay = Relay.__new__(Relay)
    token = "unit-test-token"
    key = HKDF(algorithm=hashes.SHA256(), length=32, salt=b"", info=b"academic-http-bridge-v1").derive(hashlib.sha256(token.encode()).digest())
    relay.aead = AESGCM(key)
    value = {"status": 503, "request_id": "abc123", "retryable": True}
    envelope = relay.seal(value, "abc123", "response")
    assert relay.open(envelope, "abc123", "response") == value
    try:
        relay.open(envelope, "wrong-id", "response")
    except Exception:
        pass
    else:
        raise AssertionError("Envelope accepted the wrong request identifier")
