"""Lane A test helper: build a valid state.json in a private data folder (never the real one).

    SLEIGH_DATA="$PWD/tests/a_data" .venv/bin/python tests/a_make_state.py --kid-id 7 --wanted "Barbie doll"
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from elves import checks  # noqa: E402


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--kid-id", type=int, default=7)
    parser.add_argument("--wanted", default="Barbie doll")
    parser.add_argument("--mode", default="test")
    parser.add_argument("--also", action="append", default=[], help='more changes, like 10="LEGO set"')
    args = parser.parse_args()
    if not os.environ.get("SLEIGH_DATA") or checks.DATA.resolve() == (ROOT / "data").resolve():
        raise SystemExit("Set SLEIGH_DATA to a private folder. This helper never writes the real data folder.")
    seed = json.loads((ROOT / "data" / "kids.seed.json").read_text())
    stops = []
    for s in seed["stops"]:
        stop = {"id": s["id"], "kind": "kid", "kid": s["kid"], "address": s["address"], "lat": s["lat"],
                "lng": s["lng"], "packed": s["packed"], "was_packed": None, "wanted": s["wanted"],
                "status": "planned", "eta": 0.0, "note": ""}
        changes = {args.kid_id: args.wanted}
        changes.update({int(a.split("=", 1)[0]): a.split("=", 1)[1] for a in args.also})
        if s["id"] in changes:
            stop["wanted"], stop["status"] = changes[s["id"]], "changed"
        stops.append(stop)
    kid = next((s for s in stops if s["id"] == args.kid_id), None)
    if not kid:
        raise SystemExit("no such kid in the seed list")
    state = {
        "clock": 0.0, "running": False, "speed": 0.15, "mode": args.mode,
        "sleigh": {"lat": seed["start"]["lat"], "lng": seed["start"]["lng"], "next_stop_id": stops[0]["id"]},
        "stops": stops,
        "keys": {"locked": False, "holders": ["t1"]},
        "runs": [{"run_id": "t1", "batch_id": "b1", "kid_id": kid["id"], "kid": kid["kid"],
                  "wanted": args.wanted, "mode": args.mode, "status": "running"}],
        "secrets_seen_by_model": 0,
    }
    checks.recompute_etas(state)
    checks.DATA.mkdir(parents=True, exist_ok=True)
    (checks.DATA / "state.json").write_text(json.dumps(state, indent=1))
    print(f"wrote {checks.DATA / 'state.json'}: {kid['kid']} (id {kid['id']}) now wants {args.wanted!r}")


if __name__ == "__main__":
    main()
