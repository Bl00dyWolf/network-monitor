"""Decides when to alert, and sends the alert to Telegram."""

import logging

import requests

log = logging.getLogger(__name__)


class AlertTracker:
    """Remembers each device's state so that one outage gives one alert.

    A device counts as down only after `failure_threshold` failed checks in a
    row. This avoids false alarms when a single check fails.
    """

    def __init__(self, failure_threshold: int = 3):
        self.failure_threshold = failure_threshold
        self.failures: dict[str, int] = {}
        self.down: set[str] = set()

    def update(self, device: str, is_up: bool) -> str | None:
        """Record a check. Returns "down" or "recovered" when the state changes."""
        if is_up:
            self.failures[device] = 0
            if device in self.down:
                self.down.remove(device)
                return "recovered"
            return None

        self.failures[device] = self.failures.get(device, 0) + 1
        if self.failures[device] >= self.failure_threshold and device not in self.down:
            self.down.add(device)
            return "down"
        return None


def send_telegram(token: str, chat_id: str, text: str) -> bool:
    """Send a message. Returns False on failure, so monitoring can carry on."""
    if not token or not chat_id:
        log.info("Telegram is not configured, alert not sent: %s", text)
        return False

    try:
        response = requests.post(
            f"https://api.telegram.org/bot{token}/sendMessage",
            json={"chat_id": chat_id, "text": text},
            timeout=10,
        )
    except requests.RequestException as error:
        # Log only the error type: the full message contains the secret token.
        log.error("Telegram alert failed: %s", type(error).__name__)
        return False

    if not response.ok:
        log.error("Telegram alert failed: HTTP %s", response.status_code)
        return False
    return True
