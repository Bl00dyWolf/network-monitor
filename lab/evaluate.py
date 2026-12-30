"""Measures accuracy: break the lab, ask the investigator, compare, repair.

The investigator runs inside the probe container and is never told which fault
was made. Run it with: python -m lab.evaluate [--ai] [--repeat 3]
"""

import argparse
import json
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from lab.faults import FAULTS, break_lab, compose, repair_lab

# A firewall can fake the server's own "nothing is listening" reply. The five
# checks can't tell the difference yet, so this miss is expected.
KNOWN_MISSES = {"firewall_reset"}

RESULTS = Path(__file__).with_name("results")


def ask(ai: bool = False) -> dict:
    command = ["exec", "-T", "probe", "python3", "-m", "investigator", "--json"]
    return json.loads(compose(*command, *(["--ai"] if ai else [])))


def wait_until_healthy(seconds: int = 30) -> None:
    deadline = time.monotonic() + seconds
    while ask()["cause"] != "healthy":
        if time.monotonic() > deadline:
            raise RuntimeError("The lab did not become healthy, so a result would mean nothing")
        time.sleep(1)


def run_trial(fault: str | None, ai: bool) -> dict:
    wait_until_healthy()
    if fault:
        break_lab(fault)
    started = time.monotonic()
    try:
        answer = ask(ai)
    except RuntimeError as error:
        # One failed answer counts as a miss, and the other trials still run.
        print(str(error).splitlines()[-1])
        answer = {"cause": "error", "evidence": []}
    finally:
        seconds = round(time.monotonic() - started, 1)
        if fault:
            repair_lab(fault)
    expected = FAULTS[fault].expected if fault else "healthy"
    return {
        "fault": fault or "none",
        "expected": expected,
        "answer": answer["cause"],
        "correct": answer["cause"] == expected,
        "seconds": seconds,
        "evidence": answer["evidence"],
    }


def main() -> None:
    parser = argparse.ArgumentParser(prog="lab.evaluate")
    parser.add_argument("--ai", action="store_true")
    parser.add_argument("--repeat", type=int, default=1)
    options = parser.parse_args()

    trials = []
    for _ in range(options.repeat):
        for fault in [None, *FAULTS]:
            trial = run_trial(fault, options.ai)
            trials.append(trial)
            mark = "ok  " if trial["correct"] else "MISS"
            print(f"{mark} {trial['fault']:<20} -> {trial['answer']:<18} {trial['seconds']} s", flush=True)

    correct = sum(trial["correct"] for trial in trials)
    print(f"{correct} of {len(trials)} correct")

    mode = "ai" if options.ai else "rules"
    RESULTS.mkdir(exist_ok=True)
    report = {
        "mode": mode,
        "measured_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "correct": correct,
        "total": len(trials),
        "trials": trials,
    }
    (RESULTS / f"{mode}.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")

    surprises = {trial["fault"] for trial in trials if not trial["correct"]} - KNOWN_MISSES
    if surprises:
        sys.exit(f"Unexpected misses: {', '.join(sorted(surprises))}")


if __name__ == "__main__":
    main()
