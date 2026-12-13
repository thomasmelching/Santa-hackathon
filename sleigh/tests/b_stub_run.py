"""Stand-in for elves.run, for the server tests. Same flags, same events, no model and no network.

    .venv/bin/python -m tests.b_stub_run --run-id r1 --kid-id 7 --mode test

How it ends (env B_STUB_END wins; otherwise a word in the wish decides; in replay mode crash and failed
become pick, so the fallback can be seen to work):
    pick      a `pick` at a real San Francisco shop                       (default)
    no_store  `no_store`, then run_done                                   (wish contains "nowhere")
    crash     dies half way, no run_done                                  (wish contains "crash")
    failed    run_done with outcome failed                                (wish contains "fail")
    hang      prints nothing more and never exits                         (wish contains "hang")
B_STUB_PACE scales the pauses (1 = about 5 seconds for the whole run).
"""
import argparse
import os
import sys
import time

from elves import checks, events

AREAS = ["North", "Middle", "West and south"]
# Real shops, real coordinates. Stock and prices are made up: this is test data.
SHOPS = [
    {"store": "Jeffrey's Toys", "address": "45 Kearny St, San Francisco, CA 94108",
     "lat": 37.7884, "lng": -122.4038, "area": "North", "stock": "in_stock", "price": "$24.99"},
    {"store": "Target Metreon", "address": "789 Mission St, San Francisco, CA 94103",
     "lat": 37.7845, "lng": -122.4035, "area": "Middle", "stock": "pickup_today", "price": "$19.99"},
    {"store": "Just for Fun", "address": "3982 24th St, San Francisco, CA 94114",
     "lat": 37.7516, "lng": -122.4318, "area": "Middle", "stock": "listed", "price": "$22.00"},
    {"store": "Target Geary", "address": "2675 Geary Blvd, San Francisco, CA 94118",
     "lat": 37.7822, "lng": -122.4470, "area": "West and south", "stock": "pickup_today", "price": "$19.99"},
    {"store": "Ambassador Toys", "address": "186 West Portal Ave, San Francisco, CA 94127",
     "lat": 37.7399, "lng": -122.4664, "area": "West and south", "stock": "in_stock", "price": "$27.50"},
]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run-id", required=True)
    ap.add_argument("--kid-id", required=True, type=int)
    ap.add_argument("--mode", default="test")
    a = ap.parse_args()
    events.set_run(a.run_id, a.kid_id)
    pace = float(os.environ.get("B_STUB_PACE", "1"))

    def pause(seconds):
        time.sleep(seconds * pace)

    state = checks.load_state()
    kid = checks.find_kid(state, a.kid_id)
    wish = kid["wanted"]
    words = wish.lower()
    end = os.environ.get("B_STUB_END") or next(
        (e for word, e in (("nowhere", "no_store"), ("crash", "crash"), ("fail", "failed"), ("hang", "hang"))
         if word in words), "pick")
    if a.mode == "replay" and end in ("crash", "failed"):
        end = "pick"

    # By name only: which secret names can this process see?
    seen = [n for n in events.SECRET_NAMES if os.environ.get(n)]
    events.emit("log", text=f"stub run for {kid['kid']} ({a.mode}); secret names visible: {','.join(seen) or 'none'}")
    if end == "hang":
        time.sleep(3600)
    pause(0.4)
    events.emit("lead_plan", query=f"{wish} in stock San Francisco toy store", must_words=words.split()[:2],
                avoid_words=["gift card"], note="stub plan")

    found = {area: [] for area in AREAS}
    for shop in SHOPS:
        found[shop["area"]].append({
            "store": shop["store"], "address": shop["address"], "product": f"{wish} (stub product)",
            "price": shop["price"], "url": "https://example.com/stub/" + shop["store"].lower().replace(" ", "-"),
            "stock": shop["stock"], "evidence": "stub data, not a real page", "area": shop["area"]})
    for area in AREAS:
        events.emit("search_started", area=area, round=1, kind="search", query=f"{wish} {area}")
    pause(1.4)
    if end == "crash":
        sys.stderr.write("stub run: crashing on purpose\n")
        os._exit(3)
    for area in AREAS:
        events.emit("search_result", area=area, round=1, kind="search", found=found[area])
        pause(0.2)

    spot = {s["address"]: {"lat": s["lat"], "lng": s["lng"]} for s in SHOPS}
    checked = [checks.check_result(r, wish, state, a.kid_id, geocoder=spot.get)
               for area in AREAS for r in found[area]]
    passed = checks.rank([c for c in checked if c["ok"]])
    dropped = [{"store": c["store"], "product": c["product"], "reason": c["reason"]} for c in checked if not c["ok"]]
    if end == "no_store":
        dropped += [{"store": c["store"], "product": c["product"], "reason": "stub: told to find nothing"}
                    for c in passed]
        passed = []
    events.emit("checks_done", round=1, passed=passed, dropped=dropped)
    pause(0.5)

    if passed:
        best = passed[0]
        events.emit("followup_sent", area=best["area"], kind="confirm",
                    text=f"Confirm that {best['store']} really has {best['product']} today.")
        events.emit("search_started", area=best["area"], round=2, kind="confirm", query=f"{best['store']} {wish}")
        pause(1.2)
        events.emit("search_result", area=best["area"], round=2, kind="confirm", found=[
            {k: best[k] for k in ("store", "address", "product", "price", "url", "stock", "evidence", "area")}])
        # Check again against the newest state: the sleigh may have moved. ("stale" in the wish skips
        # the fresh look, so the server gets a pick that is out of date.)
        if "stale" not in words:
            state = checks.load_state()
        again = [checks.check_result(best, wish, state, a.kid_id, geocoder=spot.get)]
        passed = [c for c in again if c["ok"]]
        events.emit("checks_done", round=2, passed=passed,
                    dropped=[{"store": c["store"], "product": c["product"], "reason": c["reason"]}
                             for c in again if not c["ok"]])
        pause(0.6)

    if end == "failed":
        events.emit("error", message="stub: told to fail")
        events.emit("secrets_check", seen_by_model=0)
        events.emit("run_done", outcome="failed")
        return
    if not passed:
        events.emit("no_store", reason="No store passed the checks (stub)")
        events.emit("secrets_check", seen_by_model=0)
        events.emit("run_done", outcome="no_store")
        return
    pick = dict(passed[0])
    pick["reason"] = f"{pick['store']} has it and adds only {pick['added_min']} minutes (stub)."
    events.emit("pick", **pick)
    pause(0.3)
    events.emit("secrets_check", seen_by_model=0)
    events.emit("run_done", outcome="pick")


if __name__ == "__main__":
    main()
