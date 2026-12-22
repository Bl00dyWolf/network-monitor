"""Checks whether a device answers ping, and how well."""

import os
import re
import socket
import subprocess
import time
from dataclasses import dataclass


@dataclass
class PingResult:
    is_up: bool
    latency_ms: float | None  # None when no reply came back
    packet_loss: float  # percent, 0-100


DOWN = PingResult(is_up=False, latency_ms=None, packet_loss=100.0)


def parse_ping_output(output: str) -> PingResult:
    """Read packet loss and average delay from the summary that Linux ping prints."""
    loss_match = re.search(r"([\d.]+)% packet loss", output)
    if loss_match is None:
        # No summary at all, for example "Name or service not known".
        return DOWN

    packet_loss = float(loss_match.group(1))

    # "rtt min/avg/max/mdev = 11.2/12.5/14.1/1.0 ms": the second number is the average.
    latency_match = re.search(r"= [\d.]+/([\d.]+)/", output)
    latency_ms = float(latency_match.group(1)) if latency_match else None

    return PingResult(
        is_up=packet_loss < 100,
        latency_ms=latency_ms,
        packet_loss=packet_loss,
    )


def ping(host: str, count: int = 4, timeout_seconds: int = 2) -> PingResult:
    """Send `count` pings to a host and return the result."""
    command = ["ping", "-c", str(count), "-W", str(timeout_seconds), host]
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            timeout=count + timeout_seconds + 5,
            env={**os.environ, "LC_ALL": "C"},  # always English output
        )
    except subprocess.TimeoutExpired:
        return DOWN
    return parse_ping_output(completed.stdout)


def check_tcp(host: str, port: int, timeout_seconds: int = 2) -> PingResult:
    """Check whether a service accepts connections on a port."""
    start = time.monotonic()
    try:
        connection = socket.create_connection((host, port), timeout=timeout_seconds)
    except OSError:
        return DOWN
    connection.close()
    latency_ms = (time.monotonic() - start) * 1000
    return PingResult(is_up=True, latency_ms=latency_ms, packet_loss=0.0)
