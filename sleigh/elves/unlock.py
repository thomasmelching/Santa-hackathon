"""Run once per batch through `op run`. Says which keys are unlocked, by name only.

    op run --environment $OP_ENV_ID -- .venv/bin/python -m elves.unlock

Prints {"type":"auth_ok","keys":["XAI_API_KEY"]} and exits 0 if the Grok key is set,
else {"type":"auth_failed","reason":"..."} and exits 1. Never prints a value.
"""
import json
import os
import sys

from .events import SECRET_NAMES


def main():
    held = [name for name in SECRET_NAMES if os.environ.get(name, "").strip()]
    if "XAI_API_KEY" in held:
        print(json.dumps({"type": "auth_ok", "keys": held}, separators=(",", ":")), flush=True)
        return 0
    print(json.dumps({"type": "auth_failed", "reason": "XAI_API_KEY is not set in this environment"},
                     separators=(",", ":")), flush=True)
    return 1


if __name__ == "__main__":
    sys.exit(main())
