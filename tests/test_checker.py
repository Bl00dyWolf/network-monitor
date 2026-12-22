from monitor.checker import parse_ping_output

HEALTHY = """PING 8.8.8.8 (8.8.8.8) 56(84) bytes of data.
64 bytes from 8.8.8.8: icmp_seq=1 ttl=117 time=11.2 ms

--- 8.8.8.8 ping statistics ---
4 packets transmitted, 4 received, 0% packet loss, time 3004ms
rtt min/avg/max/mdev = 11.215/12.480/14.103/1.055 ms
"""

PARTIAL_LOSS = """--- 192.168.1.1 ping statistics ---
4 packets transmitted, 3 received, 25% packet loss, time 3010ms
rtt min/avg/max/mdev = 1.100/2.500/4.000/0.900 ms
"""

NO_REPLY = """--- 192.0.2.1 ping statistics ---
4 packets transmitted, 0 received, 100% packet loss, time 3068ms
"""


def test_healthy_device():
    result = parse_ping_output(HEALTHY)
    assert result.is_up
    assert result.latency_ms == 12.480
    assert result.packet_loss == 0


def test_partial_loss_still_counts_as_up():
    result = parse_ping_output(PARTIAL_LOSS)
    assert result.is_up
    assert result.latency_ms == 2.5
    assert result.packet_loss == 25


def test_no_reply_is_down():
    result = parse_ping_output(NO_REPLY)
    assert not result.is_up
    assert result.latency_ms is None
    assert result.packet_loss == 100


def test_unknown_host_is_down():
    # ping prints nothing to standard output when the name can't be found.
    assert not parse_ping_output("").is_up
