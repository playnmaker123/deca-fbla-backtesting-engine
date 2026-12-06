"""Replay explicit orders against a caller-supplied local price scenario."""
import argparse
import json
import sys
from pathlib import Path
from .simulation import Rules, canonical, replay


def run_payload(payload):
    allowed = {"orders", "quotes", "sessions", "start", "end", "rules"}
    if set(payload) - allowed:
        raise ValueError("Unknown scenario fields")
    quotes = {}
    for row in payload["quotes"]:
        key = (canonical(row["symbol"]), row["date"])
        if key in quotes:
            raise ValueError("Duplicate symbol/date quote")
        quotes[key] = dict(row)
    return replay(payload["orders"], quotes, payload["sessions"], start=payload["start"],
                  end=payload["end"], rules=Rules(**payload.get("rules", {})))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path)
    parser.add_argument("--output", type=Path, help="New output file; never overwrites")
    args = parser.parse_args(argv)
    try:
        result = run_payload(json.loads(args.input.read_text(encoding="utf-8")))
        text = json.dumps(result, indent=2, allow_nan=False) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as handle:
                handle.write(text)
        else:
            sys.stdout.write(text)
        return 0 if result["summary"]["valid"] else 2
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError) as error:
        parser.exit(2, f"Backtest failed: {error}\n")
