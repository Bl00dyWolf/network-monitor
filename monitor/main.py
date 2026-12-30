"""Runs the monitor: ping every device, save the results, send alerts, repeat."""

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import yaml

from investigator.diagnose import describe, investigate
from monitor.alerts import AlertTracker, send_telegram
from monitor.checker import check_tcp, ping
from monitor.database import save_results

log = logging.getLogger(__name__)


def load_config(path: str) -> dict:
    with open(path, encoding="utf-8") as file:
        return yaml.safe_load(file)


def check_device(device: dict):
    port = device.get("port")
    if port:
        return check_tcp(device["host"], port)
    return ping(device["host"])


def run_checks(devices: list[dict]) -> list[tuple[dict, object]]:
    """Ping all devices at the same time, so one slow device doesn't delay the rest."""
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(check_device, devices))
    return list(zip(devices, results))


def run_once(devices: list[dict], tracker: AlertTracker, token: str, chat_id: str) -> None:
    results = run_checks(devices)
    went_down = []

    # Alerts come first, so they still go out when the database is unavailable.
    for device, result in results:
        event = tracker.update(device["name"], result.is_up)
        if event == "down":
            send_telegram(token, chat_id, f"🔴 {device['name']} ({device['host']}) is DOWN")
            went_down.append(device)
        elif event == "recovered":
            send_telegram(token, chat_id, f"🟢 {device['name']} ({device['host']}) is back up")

    try:
        save_results(results)
    except psycopg.OperationalError as error:
        log.error("Could not save results: %s", error)

    up_count = sum(result.is_up for _, result in results)
    log.info("%d of %d devices up", up_count, len(results))

    # Finding the cause takes some seconds, so it must not delay the alerts above.
    explain_outages(went_down, token, chat_id)


def explain_outages(devices: list[dict], token: str, chat_id: str) -> None:
    """Send a second message with the likely cause and the evidence for it."""
    # Without expected_ip the investigator can't know what healthy looks like.
    known = [device for device in devices if "expected_ip" in device]
    if not known:
        return
    with ThreadPoolExecutor(max_workers=5) as pool:
        for text in pool.map(explain, known):
            if text:
                send_telegram(token, chat_id, text)


def explain(device: dict) -> str | None:
    """Return the diagnosis as text. A failed investigation must not stop the monitor."""
    try:
        return describe(device, investigate(device))
    except Exception:
        log.exception("Could not investigate %s", device["name"])
        return None


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")

    config = load_config(os.environ.get("CONFIG_PATH", "devices.yml"))
    interval = config["interval_seconds"]
    tracker = AlertTracker(config["failure_threshold"])
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "")
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "")

    log.info("Monitoring %d devices every %d seconds", len(config["devices"]), interval)
    while True:
        started = time.monotonic()
        run_once(config["devices"], tracker, token, chat_id)
        elapsed = time.monotonic() - started
        time.sleep(max(0, interval - elapsed))


if __name__ == "__main__":
    main()
