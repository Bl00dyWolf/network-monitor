"""Breaks the lab in known ways: python -m lab.faults break service_stopped

Every fault is one real change on one machine. Restarting that machine undoes it.
"""

import argparse
import subprocess
from dataclasses import dataclass
from pathlib import Path

COMPOSE_FILE = Path(__file__).with_name("docker-compose.yml")

UNPLUG = "for link in /sys/class/net/eth*; do ip link set $(basename $link) down; done"


@dataclass
class Fault:
    machine: str   # where the change is made
    command: str   # the change
    expected: str  # the cause that the investigator should name


FAULTS = {
    # The service. "[h]ttp" stops pkill from matching its own command line.
    "service_stopped": Fault("web", "pkill -f '[h]ttp.server'", "service_down"),
    "service_frozen": Fault("web", "pkill -STOP -f '[h]ttp.server'", "service_hung"),
    "service_files_lost": Fault("web", "mv /srv/www /srv/lost", "service_error"),
    # DNS
    "dns_stopped": Fault("dns", "pkill dnsmasq", "dns_server_down"),
    "dns_record_changed": Fault(
        "dns", "echo '10.10.3.99 shop.lab' > /etc/lab-hosts && pkill -HUP dnsmasq", "dns_wrong_record"
    ),
    "dns_record_deleted": Fault("dns", ": > /etc/lab-hosts && pkill -HUP dnsmasq", "dns_record_missing"),
    # Routing and cables
    "route_deleted": Fault("router1", "ip route del 10.10.3.0/24", "route_missing"),
    "route_reversed": Fault(
        "router2", "ip route replace 10.10.3.0/24 via 10.10.2.2", "routing_loop"
    ),
    "router1_unplugged": Fault("router1", UNPLUG, "router_down"),
    "router2_unplugged": Fault("router2", UNPLUG, "router_down"),
    "server_unplugged": Fault("web", UNPLUG, "server_down"),
    "bad_link": Fault(
        "router2", "iptables -A FORWARD -m statistic --mode random --probability 0.2 -j DROP", "packet_loss"
    ),
    # Firewalls block a port in three ways: silence, an error message, or a
    # reset that pretends to come from the server itself.
    "firewall_silent": Fault("router2", "iptables -A FORWARD -p tcp --dport 80 -j DROP", "firewall_block"),
    "firewall_message": Fault(
        "router2",
        "iptables -A FORWARD -p tcp --dport 80 -j REJECT --reject-with icmp-admin-prohibited",
        "firewall_block",
    ),
    "firewall_reset": Fault(
        "router2", "iptables -A FORWARD -p tcp --dport 80 -j REJECT --reject-with tcp-reset", "firewall_block"
    ),
    # Faults outside the list of causes. The honest answer is "unknown".
    "return_route_deleted": Fault("router2", "ip route del 10.10.1.0/24", "unknown"),
    "server_ignores_all": Fault("web", "iptables -A INPUT -j DROP", "unknown"),
}


def compose(*arguments: str) -> str:
    completed = subprocess.run(
        ["docker", "compose", "-f", str(COMPOSE_FILE), *arguments],
        capture_output=True, text=True, encoding="utf-8",
    )
    if completed.returncode != 0:
        raise RuntimeError(completed.stderr.strip())
    return completed.stdout


def break_lab(fault: str) -> None:
    compose("exec", "-T", FAULTS[fault].machine, "sh", "-c", FAULTS[fault].command)


def repair_lab(fault: str) -> None:
    compose("restart", FAULTS[fault].machine)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(prog="lab.faults")
    parser.add_argument("action", choices=["break", "repair"])
    parser.add_argument("fault", choices=FAULTS)
    options = parser.parse_args()
    if options.action == "break":
        break_lab(options.fault)
    else:
        repair_lab(options.fault)
    print(f"{options.action}: {options.fault}")
