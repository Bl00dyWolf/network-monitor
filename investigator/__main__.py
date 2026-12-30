"""Investigate devices from the config file: python -m investigator [--ai] [--json]"""

import argparse
import json
import os
from dataclasses import asdict

import yaml

from investigator.ai import investigate_with_ai
from investigator.diagnose import describe, investigate


def main() -> None:
    parser = argparse.ArgumentParser(prog="investigator")
    parser.add_argument("--ai", action="store_true", help="let Claude choose the checks")
    parser.add_argument("--json", action="store_true", help="print JSON for other programs")
    options = parser.parse_args()
    if options.ai and not os.environ.get("ANTHROPIC_API_KEY"):
        parser.error("--ai needs ANTHROPIC_API_KEY, see the README")

    with open(os.environ.get("CONFIG_PATH", "devices.yml"), encoding="utf-8") as file:
        devices = yaml.safe_load(file)["devices"]

    for device in devices:
        if "expected_ip" not in device:
            continue  # the investigator needs to know what healthy looks like
        diagnosis = investigate_with_ai(device) if options.ai else investigate(device)
        print(json.dumps(asdict(diagnosis)) if options.json else describe(device, diagnosis))


if __name__ == "__main__":
    main()
