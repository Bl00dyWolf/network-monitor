"""Five read-only network checks. Each one returns evidence, not an opinion.

The monitor only needs to know "up or down". Finding a cause needs more detail:
a refused connection and a connection that gets no answer are different faults.
"""

import errno
import re
import socket
import subprocess
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass


@dataclass
class Evidence:
    check: str    # which check ran
    status: str   # the short result that the diagnosis uses
    summary: str  # one sentence for a person
    raw: str      # what the command printed, so the claim can be verified
    reported_by: str = ""  # the router that reported a delivery problem, if any


def run(command: list[str], timeout_seconds: int = 20) -> str:
    try:
        completed = subprocess.run(
            command, capture_output=True, text=True, timeout=timeout_seconds
        )
    except subprocess.TimeoutExpired:
        return "command timed out"
    return (completed.stdout + completed.stderr).strip()


# --- DNS: which address does the name have? ---


def parse_dig(output: str, target: dict) -> Evidence:
    """Statuses: correct, wrong_address, no_such_name, other_error, no_answer."""
    host, server = target["host"], target["dns_server"]
    code = re.search(r"status: (\w+)", output)
    if code is None:
        return Evidence("dns", "no_answer", f"DNS server {server} did not answer.", output)
    if code.group(1) == "NXDOMAIN":
        return Evidence("dns", "no_such_name", f"DNS server {server} does not know {host}.", output)

    addresses = re.findall(r"\sIN\s+A\s+([\d.]+)", output)
    if not addresses:
        return Evidence("dns", "other_error", f"DNS gave no address ({code.group(1)}).", output)
    if target["expected_ip"] in addresses:
        return Evidence(
            "dns", "correct", f"{host} resolves to {target['expected_ip']}, as expected.", output
        )
    return Evidence(
        "dns",
        "wrong_address",
        f"{host} resolves to {', '.join(addresses)}, but should be {target['expected_ip']}.",
        output,
    )


def check_dns(target: dict) -> Evidence:
    """Ask the DNS server directly, so a cached answer can't hide a fault."""
    return parse_dig(
        run(["dig", "+time=2", "+tries=1", f"@{target['dns_server']}", target["host"], "A"]),
        target,
    )


# --- Ping: can packets reach the machine? ---

# What ping prints, the status we give it, and what it means.
ROUTER_REPORTS = [
    ("Destination Net Unreachable", "net_unreachable", "it has no route to that network"),
    ("Destination Host Unreachable", "host_unreachable", "the next machine doesn't answer"),
    ("Time to live exceeded", "loop", "the packet travelled too long without arriving"),
]


def parse_ping(output: str, target: dict) -> Evidence:
    """Statuses: replies, packet_loss, net_unreachable, host_unreachable, loop, no_reply."""
    address = target["expected_ip"]
    loss = re.search(r"([\d.]+)% packet loss", output)
    if loss and float(loss.group(1)) < 100:
        status = "replies" if float(loss.group(1)) < 5 else "packet_loss"
        return Evidence("ping", status, f"{address} answers ping with {loss.group(1)}% loss.", output)

    # A machine that can't deliver a packet says so, and says who it is.
    for message, status, meaning in ROUTER_REPORTS:
        report = re.search(rf"From ([\d.]+).*{message}", output)
        if report:
            sender = report.group(1)
            return Evidence("ping", status, f"{sender} reports that {meaning}.", output, sender)
    return Evidence("ping", "no_reply", f"{address} does not answer ping.", output)


def check_ping(target: dict) -> Evidence:
    """Ping the known address, so that this check works even when DNS is broken."""
    address = target["expected_ip"]
    evidence = parse_ping(run(["ping", "-c", "15", "-i", "0.2", "-W", "2", address]), target)
    if evidence.status == "no_reply":
        # Silence can be temporary, so try again slowly, for two reasons:
        # - a router needs some seconds to notice that its neighbour is gone;
        # - Linux routers limit error reports, and fast pings can use up the limit.
        evidence = parse_ping(run(["ping", "-c", "5", "-i", "3", "-W", "2", address]), target)
    return evidence


# --- TCP: does the port accept connections? ---


def check_tcp(target: dict, timeout_seconds: int = 3) -> Evidence:
    """Statuses: open, refused, no_answer, unreachable."""
    address, port = target["expected_ip"], target["port"]
    where = f"{address} port {port}"
    try:
        socket.create_connection((address, port), timeout=timeout_seconds).close()
    except ConnectionRefusedError as error:
        # An answer came back: nothing is listening on this port.
        return Evidence("tcp", "refused", f"{where} refuses connections.", str(error))
    except TimeoutError as error:
        # Silence: something dropped the packets on the way.
        return Evidence("tcp", "no_answer", f"{where} gives no answer.", str(error))
    except OSError as error:
        name = errno.errorcode.get(error.errno, "unknown error")
        return Evidence("tcp", "unreachable", f"{where} can't be reached ({name}).", str(error))
    return Evidence("tcp", "open", f"{where} accepts connections.", "connected")


# --- HTTP: does the program behind the port do its job? ---


def check_http(target: dict, timeout_seconds: int = 4) -> Evidence:
    """Statuses: ok, error, no_answer, no_connection, skipped.

    An open port only proves that the system accepts connections. The program
    behind it can still be stuck, or answer every request with an error.
    """
    if target["port"] != 80:
        return Evidence("http", "skipped", "Only web services on port 80 are asked for a page.", "")

    request = urllib.request.Request(
        f"http://{target['expected_ip']}/", headers={"Host": target["host"]}
    )
    # Never go through a proxy: that would test the proxy's path, not ours.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=timeout_seconds) as response:
            code = response.status
    except urllib.error.HTTPError as error:
        return Evidence("http", "error", f"The web server answers with error {error.code}.", str(error))
    except urllib.error.URLError as error:
        return Evidence("http", "no_connection", "No connection, so no page.", str(error))
    except TimeoutError as error:
        return Evidence("http", "no_answer", "The connection opens, but no page comes back.", str(error))
    return Evidence("http", "ok", f"The web page opens (HTTP {code}).", f"HTTP {code}")


# --- Route: which routers does the traffic pass? ---


def parse_traceroute(output: str, target: dict) -> Evidence:
    """Statuses: complete, incomplete."""
    address = target["expected_ip"]
    # Hop lines look like " 2  10.10.2.3  0.080 ms". Silent hops show "*".
    hops = re.findall(r"^\s*\d+\s+([\d.]+)\s", output, flags=re.MULTILINE)
    path = " > ".join(hops) or "nothing"
    if address in hops:
        return Evidence("route", "complete", f"The path reaches the server: {path}.", output)
    return Evidence("route", "incomplete", f"The path does not reach the server: {path}.", output)


def check_route(target: dict) -> Evidence:
    """List the routers on the way, to see where packets stop."""
    return parse_traceroute(
        run(["traceroute", "-n", "-q", "1", "-w", "1", "-m", "6", target["expected_ip"]]),
        target,
    )


CHECKS = {
    "dns": check_dns,
    "ping": check_ping,
    "tcp": check_tcp,
    "http": check_http,
    "route": check_route,
}


def run_all_checks(target: dict) -> dict[str, Evidence]:
    """Run the checks at the same time, because several of them wait for timeouts."""
    with ThreadPoolExecutor(max_workers=len(CHECKS)) as pool:
        results = pool.map(lambda check: check(target), CHECKS.values())
        return dict(zip(CHECKS, results))
