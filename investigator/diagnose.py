"""Turns evidence into a cause, using fixed rules.

The rules follow the order of a real connection: find the address (DNS), reach
the machine (routing), reach the port (TCP), get an answer (HTTP). The first
step that fails is the cause.
"""

from dataclasses import dataclass

from investigator.checks import CHECKS, Evidence, run_all_checks

# Every cause the investigator may name, with the fix it suggests.
CAUSES = {
    "healthy": "Nothing to fix.",
    "dns_server_down": "Start the DNS service on the DNS server.",
    "dns_wrong_record": "Correct the address in the DNS record.",
    "dns_record_missing": "Add the missing DNS record.",
    "route_missing": "Restore the route on the router that reports the problem.",
    "routing_loop": "Compare the routes on the routers that repeat in the path.",
    "router_down": "Check the power, cable and interface of the router that doesn't answer.",
    "server_down": "Check the power, cable and interface of the server.",
    "packet_loss": "Look for a bad cable, an overloaded link or interface errors on the path.",
    "firewall_block": "Look for a firewall rule on the path that blocks this port.",
    "service_down": "Start the service on the server and read its log.",
    "service_hung": "Restart the service and read its log to see where it got stuck.",
    "service_error": "Read the service's log. The network is fine.",
    "unknown": "No rule matches. A person should read the evidence.",
}


@dataclass
class Diagnosis:
    cause: str
    explanation: str
    evidence: list[Evidence]
    fix: str


def choose_cause(evidence: dict[str, Evidence], target: dict) -> tuple[str, str, list[str]]:
    """Return the cause, a sentence that explains it, and the checks that prove it."""
    dns, ping, tcp, http = (evidence[name].status for name in ("dns", "ping", "tcp", "http"))

    # 1. Finding the address
    if dns == "no_answer":
        return "dns_server_down", "Names can't be looked up.", ["dns"]
    if dns == "no_such_name":
        return "dns_record_missing", "The DNS server works, but the name isn't in it.", ["dns"]
    if dns == "wrong_address":
        return "dns_wrong_record", "Users are sent to the wrong address.", ["dns"]

    # 2. Reaching the machine
    if ping == "packet_loss":
        return "packet_loss", "Some packets disappear on the way.", ["ping"]
    if ping == "net_unreachable":
        return "route_missing", "A router doesn't know the way to the server.", ["ping", "route"]
    if ping == "loop":
        return "routing_loop", "Routers send the packets back and forth.", ["ping", "route"]
    if ping == "host_unreachable":
        # The last router talks to the server directly. Anyone earlier on the
        # path was trying to reach the next router.
        if evidence["ping"].reported_by == target["path"][-1]:
            return "server_down", "The last router can't find the server.", ["ping", "route"]
        return "router_down", "A router on the way doesn't answer.", ["ping", "route"]

    # 3. Reaching the service, and getting an answer. Many devices ignore ping,
    # so a working page counts as healthy even without ping replies.
    if dns == "correct" and tcp == "open" and http in ("ok", "skipped"):
        return "healthy", "The name is correct and the service answers.", ["dns", "tcp", "http"]
    if tcp == "open" and http == "error":
        return "service_error", "The service runs, but can't do its job.", ["tcp", "http"]
    if tcp == "open" and http == "no_answer":
        return "service_hung", "The service accepts connections, but never answers.", ["tcp", "http"]
    if ping == "replies" and tcp == "refused":
        return "service_down", "The machine is up, but nothing listens on the port.", ["ping", "tcp"]
    if ping == "replies" and tcp in ("no_answer", "unreachable"):
        return "firewall_block", "The machine is up, but the port is blocked on the way.", ["ping", "tcp"]

    return "unknown", "The results fit none of the known faults.", list(CHECKS)


def diagnose(evidence: dict[str, Evidence], target: dict) -> Diagnosis:
    cause, explanation, used = choose_cause(evidence, target)
    return Diagnosis(cause, explanation, [evidence[name] for name in used], CAUSES[cause])


def investigate(target: dict) -> Diagnosis:
    return diagnose(run_all_checks(target), target)


def describe(target: dict, diagnosis: Diagnosis) -> str:
    """The text that people read, on the screen and in Telegram."""
    lines = [f"🔎 {target['name']}: {diagnosis.cause}", diagnosis.explanation]
    lines += [f"• {item.check}: {item.summary}" for item in diagnosis.evidence]
    lines.append(f"Next step: {diagnosis.fix}")
    return "\n".join(lines)
