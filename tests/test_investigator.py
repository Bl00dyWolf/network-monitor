import socket

import pytest

from investigator.checks import (
    CHECKS,
    Evidence,
    check_http,
    check_tcp,
    parse_dig,
    parse_ping,
    parse_traceroute,
)
from investigator.diagnose import CAUSES, describe, diagnose

TARGET = {
    "name": "Shop",
    "host": "shop.lab",
    "port": 80,
    "expected_ip": "10.10.3.80",
    "dns_server": "10.10.1.53",
    "path": ["10.10.1.2", "10.10.2.3"],
}


# --- Reading what the commands print ---


@pytest.mark.parametrize(
    ("output", "status"),
    [
        (";; status: NOERROR, id: 1\nshop.lab.\t0\tIN\tA\t10.10.3.80", "correct"),
        (";; status: NOERROR, id: 1\nshop.lab.\t0\tIN\tA\t10.10.3.99", "wrong_address"),
        (";; status: NXDOMAIN, id: 1", "no_such_name"),
        (";; status: REFUSED, id: 1", "other_error"),
        (";; no servers could be reached", "no_answer"),
    ],
)
def test_dig(output, status):
    assert parse_dig(output, TARGET).status == status


@pytest.mark.parametrize(
    ("output", "status", "reported_by"),
    [
        ("15 packets transmitted, 15 received, 0% packet loss, time 2800ms", "replies", ""),
        ("15 packets transmitted, 10 received, 33.3333% packet loss, time 2800ms", "packet_loss", ""),
        ("From 10.10.1.2 icmp_seq=1 Destination Net Unreachable\n100% packet loss", "net_unreachable", "10.10.1.2"),
        ("From 10.10.2.3 icmp_seq=1 Destination Host Unreachable\n100% packet loss", "host_unreachable", "10.10.2.3"),
        ("From 10.10.1.2 icmp_seq=1 Time to live exceeded\n100% packet loss", "loop", "10.10.1.2"),
        ("15 packets transmitted, 0 received, 100% packet loss", "no_reply", ""),
    ],
)
def test_ping(output, status, reported_by):
    evidence = parse_ping(output, TARGET)
    assert (evidence.status, evidence.reported_by) == (status, reported_by)


def test_traceroute_shows_where_the_path_stops():
    complete = " 1  10.10.1.2  0.1 ms\n 2  10.10.2.3  0.1 ms\n 3  10.10.3.80  0.1 ms"
    stopped = " 1  10.10.1.2  0.1 ms\n 2  *\n 3  *"
    assert parse_traceroute(complete, TARGET).status == "complete"
    evidence = parse_traceroute(stopped, TARGET)
    assert evidence.status == "incomplete"
    assert evidence.summary.endswith(": 10.10.1.2.")


# --- Checks against real sockets on this computer ---


def local_target(port: int) -> dict:
    return {**TARGET, "expected_ip": "127.0.0.1", "port": port}


def test_tcp_open_and_refused():
    with socket.create_server(("127.0.0.1", 0)) as server:
        assert check_tcp(local_target(server.getsockname()[1])).status == "open"
    with socket.socket() as reserved:  # reserved, but not listening
        reserved.bind(("127.0.0.1", 0))
        assert check_tcp(local_target(reserved.getsockname()[1])).status == "refused"


def test_http_is_skipped_on_other_ports():
    assert check_http(local_target(443)).status == "skipped"


# --- Choosing the cause ---


def evidence(dns="correct", ping="replies", tcp="open", http="ok", route="complete", reported_by=""):
    statuses = {"dns": dns, "ping": ping, "tcp": tcp, "http": http, "route": route}
    return {
        name: Evidence(name, status, "", "", reported_by if name == "ping" else "")
        for name, status in statuses.items()
    }


@pytest.mark.parametrize(
    ("found", "cause"),
    [
        (evidence(), "healthy"),
        (evidence(ping="no_reply"), "healthy"),  # many devices ignore ping
        (evidence(dns="no_answer"), "dns_server_down"),
        (evidence(dns="no_such_name"), "dns_record_missing"),
        (evidence(dns="wrong_address"), "dns_wrong_record"),
        (evidence(ping="packet_loss"), "packet_loss"),
        (evidence(ping="net_unreachable", tcp="unreachable"), "route_missing"),
        (evidence(ping="loop", tcp="no_answer"), "routing_loop"),
        (evidence(ping="host_unreachable", tcp="unreachable", reported_by="10.10.2.3"), "server_down"),
        (evidence(ping="host_unreachable", tcp="unreachable", reported_by="10.10.1.2"), "router_down"),
        (evidence(tcp="refused", http="no_connection"), "service_down"),
        (evidence(tcp="no_answer", http="no_connection"), "firewall_block"),
        (evidence(tcp="unreachable", http="no_connection"), "firewall_block"),
        (evidence(http="error"), "service_error"),
        (evidence(http="no_answer"), "service_hung"),
        (evidence(ping="no_reply", tcp="no_answer", http="no_connection"), "unknown"),
    ],
)
def test_cause(found, cause):
    diagnosis = diagnose(found, TARGET)
    assert diagnosis.cause == cause
    assert diagnosis.evidence  # never a cause without proof


def test_every_cause_is_tested():
    tested = {case[1] for case in test_cause.pytestmark[0].args[1]}
    assert tested == set(CAUSES)


def test_unknown_shows_all_evidence():
    diagnosis = diagnose(evidence(ping="no_reply", tcp="no_answer"), TARGET)
    assert [item.check for item in diagnosis.evidence] == list(CHECKS)


def test_message_names_the_cause_and_the_next_step():
    text = describe(TARGET, diagnose(evidence(tcp="refused"), TARGET))
    assert "Shop: service_down" in text
    assert "Next step: Start the service" in text
