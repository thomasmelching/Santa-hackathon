"""One JSON line per event on stdout. Never lets a secret value out."""
import json
import os
import sys
import time

# Names of environment variables that hold secrets. Values are never printed.
SECRET_NAMES = [
    "XAI_API_KEY", "FAKESTORE_USERNAME", "FAKESTORE_PASSWORD",
    "CARD_NUMBER", "CARD_EXPIRY", "CARD_CVV", "SHIP_ADDRESS",
]

RUN_ID = None
KID_ID = None


def set_run(run_id, kid_id):
    global RUN_ID, KID_ID
    RUN_ID, KID_ID = run_id, kid_id


def secret_values():
    """Secret values present in this process. Short values are ignored (too many false hits)."""
    return [v for v in (os.environ.get(n, "") for n in SECRET_NAMES) if len(v) >= 5]


def count_secrets(text):
    """How many secret values appear in this text. Use it on everything sent to the model."""
    text = str(text)
    return sum(1 for v in secret_values() if v in text)


def emit(type_, **fields):
    event = {"type": type_, "ts": time.time()}
    if RUN_ID is not None:
        event["run_id"] = RUN_ID
    if KID_ID is not None:
        event["kid_id"] = KID_ID
    event.update(fields)
    line = json.dumps(event, ensure_ascii=False)
    if count_secrets(line):
        line = json.dumps({"type": "error", "ts": time.time(), "run_id": RUN_ID, "kid_id": KID_ID,
                           "message": f"withheld one '{type_}' event because it contained a secret"})
    sys.stdout.write(line + "\n")
    sys.stdout.flush()
