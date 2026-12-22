"""Runs the monitor: ping every device, save the results, send alerts, repeat."""

import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
import yaml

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

    # Alerts come first, so they still go out when the database is unavailable.
    for device, result in results:
        event = tracker.update(device["name"], result.is_up)
        if event == "down":
            send_telegram(token, chat_id, f"🔴 {device['name']} ({device['host']}) is DOWN")
        elif event == "recovered":
            send_telegram(token, chat_id, f"🟢 {device['name']} ({device['host']}) is back up")

    try:
        save_results(results)
    except psycopg.OperationalError as error:
        log.error("Could not save results: %s", error)

    up_count = sum(result.is_up for _, result in results)
    log.info("%d of %d devices up", up_count, len(results))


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
