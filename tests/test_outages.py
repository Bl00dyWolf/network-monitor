"""The link between the monitor's alert and the investigator."""

import pytest

from investigator.diagnose import Diagnosis
from monitor import main
from monitor.alerts import AlertTracker
from monitor.checker import DOWN


@pytest.fixture
def sent(monkeypatch):
    messages = []
    monkeypatch.setattr(main, "check_device", lambda device: DOWN)
    monkeypatch.setattr(main, "save_results", lambda results: None)
    monkeypatch.setattr(main, "send_telegram", lambda token, chat, text: messages.append(text))
    monkeypatch.setattr(main, "investigate", lambda device: Diagnosis("service_down", "Why.", [], "Fix."))
    return messages


def test_alert_comes_first_and_the_cause_once(sent):
    device = {"name": "Shop", "host": "shop.lab", "expected_ip": "10.10.3.80"}
    tracker = AlertTracker(failure_threshold=1)
    main.run_once([device], tracker, "", "")
    main.run_once([device], tracker, "", "")  # still down: no second message
    assert len(sent) == 2
    assert "is DOWN" in sent[0]
    assert "service_down" in sent[1]


def test_device_without_expected_ip_only_gets_the_alert(sent):
    main.run_once([{"name": "Router", "host": "10.0.0.1"}], AlertTracker(1), "", "")
    assert len(sent) == 1


def test_a_failed_investigation_does_not_stop_the_monitor(sent, monkeypatch):
    def broken(device):
        raise KeyError("dns_server")  # for example, a field missing from devices.yml

    monkeypatch.setattr(main, "investigate", broken)
    main.run_once([{"name": "Shop", "host": "shop.lab", "expected_ip": "10.10.3.80"}], AlertTracker(1), "", "")
    assert len(sent) == 1
