import socket

from monitor import main
from monitor.checker import DOWN, check_tcp


def test_open_port_is_up():
    # Port 0 asks the system for any free port, so no internet is needed.
    with socket.create_server(("127.0.0.1", 0)) as server:
        result = check_tcp("127.0.0.1", server.getsockname()[1])
    assert result.is_up
    assert result.latency_ms >= 0
    assert result.packet_loss == 0


def test_refused_connection_is_down():
    # A port that is reserved but not listening refuses connections.
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        result = check_tcp("127.0.0.1", reserved.getsockname()[1])
    assert result == DOWN


def test_timeout_is_down(monkeypatch):
    def never_answers(address, timeout):
        raise TimeoutError

    monkeypatch.setattr(socket, "create_connection", never_answers)
    assert check_tcp("192.0.2.1", 443) == DOWN


def test_device_with_port_uses_tcp(monkeypatch):
    monkeypatch.setattr(main, "check_tcp", lambda host, port: ("tcp", host, port))
    device = {"name": "Website", "host": "example.com", "port": 443}
    assert main.check_device(device) == ("tcp", "example.com", 443)


def test_device_without_port_uses_ping(monkeypatch):
    monkeypatch.setattr(main, "ping", lambda host: ("ping", host))
    assert main.check_device({"name": "Router", "host": "10.0.0.1"}) == ("ping", "10.0.0.1")
