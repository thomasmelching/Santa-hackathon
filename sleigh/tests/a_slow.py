"""Lane A test: live mode with a fake, slow model. Proves the time limit. No network, no real key.

    SLEIGH_DATA="$PWD/tests/a_data_slow" .venv/bin/python tests/a_slow.py all_timeout|followups_timeout|hang

all_timeout:        every model call times out            -> run_done failed after about a minute
followups_timeout:  plan and searches answer, the rest times out -> still a pick, from code fallbacks
hang:               a model call never returns at all     -> the watchdog ends the run before 120 s
"""
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
os.environ["XAI_API_KEY"] = "fake-key-for-a-test-0000"

from elves import run, search  # noqa: E402

SCENARIO = sys.argv[1]
SPOTS = {"North": ("TEST STORE Slow North", "789 Mission St, San Francisco, CA 94103"),
         "Middle": ("TEST STORE Slow Middle", "2690 Mission St, San Francisco, CA 94110"),
         "West and south": ("TEST STORE Slow West", "285 Winston Dr, San Francisco, CA 94132")}


class APITimeoutError(Exception):
    pass


class FakeResponses:
    def __init__(self, timeout):
        self.timeout = timeout

    def create(self, **request):
        system = request["input"][0]["content"]
        user = request["input"][1]["content"]

        def answer(value):
            return type("R", (), {"output_text": json.dumps(value)})()

        def too_slow():
            if SCENARIO == "hang":
                time.sleep(600)
            time.sleep(self.timeout)
            raise APITimeoutError("slow")

        if SCENARIO in ("all_timeout", "hang"):
            too_slow()
        if system == search.ELF_SYSTEM:
            time.sleep(1.0)
            area = next(a for a in search.AREA_NAMES if f"({a})" in user)
            store, address = SPOTS[area]
            return answer([{"store": store, "address": address, "product": "TEST Barbie doll", "price": "$1.00",
                            "url": "https://example.com/slow", "stock": "listed", "evidence": "TEST"}])
        if "lead elf" in system and '"query"' in system and "must_words" in system:
            return answer({"query": "TEST Barbie doll", "must_words": ["barbie"], "avoid_words": [], "note": "TEST"})
        too_slow()


class FakeClient:
    def __init__(self, timeout):
        self.responses = FakeResponses(timeout)


search._client = lambda timeout: FakeClient(timeout)
# Coordinates for the three addresses, so this test needs no map lookup.
run.checks.geocode = lambda address: {"789 mission": {"lat": 37.7846, "lng": -122.4038},
                                      "2690 missio": {"lat": 37.7540, "lng": -122.4190},
                                      "285 winston": {"lat": 37.7265, "lng": -122.4775}}.get(address.lower()[:11])
run.main(["--run-id", "slow", "--kid-id", "7", "--mode", "live"])
