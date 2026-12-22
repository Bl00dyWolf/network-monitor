import requests

from monitor.alerts import AlertTracker, send_telegram


def test_no_alert_before_threshold():
    tracker = AlertTracker(failure_threshold=3)
    assert tracker.update("router", False) is None
    assert tracker.update("router", False) is None


def test_one_alert_per_outage():
    tracker = AlertTracker(failure_threshold=3)
    events = [tracker.update("router", False) for _ in range(6)]
    assert events == [None, None, "down", None, None, None]


def test_recovery_alert():
    tracker = AlertTracker(failure_threshold=1)
    assert tracker.update("router", False) == "down"
    assert tracker.update("router", True) == "recovered"
    assert tracker.update("router", True) is None


def test_success_resets_the_failure_count():
    tracker = AlertTracker(failure_threshold=2)
    tracker.update("router", False)
    tracker.update("router", True)
    assert tracker.update("router", False) is None


def test_devices_are_tracked_separately():
    tracker = AlertTracker(failure_threshold=2)
    tracker.update("router", False)
    assert tracker.update("server", False) is None
    assert tracker.update("router", False) == "down"


def test_telegram_failure_is_handled_without_leaking_the_token(monkeypatch, caplog):
    def fail(url, **kwargs):
        raise requests.ConnectionError(f"could not reach {url}")

    monkeypatch.setattr(requests, "post", fail)
    assert send_telegram("secret-token", "123", "hello") is False
    assert "secret-token" not in caplog.text
