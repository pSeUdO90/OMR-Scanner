import logging

from fastapi import HTTPException

from app import online_tag_pull


def test_worker_retries_at_two_minute_intervals(monkeypatch):
    class Stop:
        waits = []

        def wait(self, seconds):
            self.waits.append(seconds)
            return len(self.waits) == 3

    stop = Stop()
    clock = iter([120, 122, 240, 240])
    pulls = []

    def pull(*, stop):
        pulls.append(stop)
        if len(pulls) == 1:
            raise HTTPException(502, "Hostinger unavailable")

    monkeypatch.setattr(online_tag_pull, "monotonic", lambda: next(clock))
    monkeypatch.setattr(online_tag_pull, "pull_once", pull)
    online_tag_pull.repeat_pull(stop, logging.getLogger(__name__))
    assert stop.waits == [120, 118, 120]
    assert pulls == [stop, stop]
