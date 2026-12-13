"""Stand-in for elves.unlock, for the server tests. Prints one JSON line, names only.

Says auth_ok when the stand-in `op` (tests/b_fake_op.py) put XAI_API_KEY in the environment, unless the
file <data folder>/b_unlock_fail exists: then auth_failed and exit 1.
"""
import json
import os
import sys

from elves import checks, events


def main():
    if (checks.DATA / "b_unlock_fail").exists():
        print(json.dumps({"type": "auth_failed", "reason": "stub: the fingerprint was not accepted"}), flush=True)
        return 1
    names = [n for n in events.SECRET_NAMES if os.environ.get(n)]
    if "XAI_API_KEY" not in names:
        print(json.dumps({"type": "auth_failed", "reason": "XAI_API_KEY is not in the environment"}), flush=True)
        return 1
    print(json.dumps({"type": "auth_ok", "keys": names}), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
