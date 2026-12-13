"""Lane A tests for elves.run and elves.unlock. No model, no network.

    .venv/bin/python tests/a_test_run.py

Uses its own data folder (tests/a_data_test), never the real one.
"""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "tests" / "a_data_test"
PY = str(ROOT / ".venv" / "bin" / "python")
AREAS = ["North", "Middle", "West and south"]
RESULT_KEYS = {"store", "address", "product", "price", "url", "stock", "evidence", "area"}
CHECKED_KEYS = RESULT_KEYS | {"ok", "reason", "lat", "lng", "added_min", "insert_before_stop_id", "stock_rank"}
FIELDS = {
    "lead_plan": {"query", "must_words", "avoid_words", "note"},
    "search_started": {"area", "round", "kind", "query"},
    "search_result": {"area", "round", "kind", "found"},
    "checks_done": {"round", "passed", "dropped"},
    "followup_sent": {"area", "kind", "text"},
    "no_store": {"reason"},
    "secrets_check": {"seen_by_model"},
    "log": {"text"},
    "error": {"message"},
    "run_done": {"outcome"},
}
failures = []


def check(ok, what):
    print(("  ok   " if ok else "  FAIL ") + what)
    if not ok:
        failures.append(what)


def env(**extra):
    e = {k: v for k, v in os.environ.items() if k not in ("XAI_API_KEY",)}
    e.update({"SLEIGH_DATA": str(DATA), "ELF_PAUSE_SCALE": "0.02"})
    e.update(extra)
    return e


def make_state(*args):
    subprocess.run([PY, "tests/a_make_state.py", *args], cwd=ROOT, env=env(), check=True, capture_output=True)


def run(*args, **extra):
    started = time.time()
    p = subprocess.run([PY, "-m", "elves.run", *args], cwd=ROOT, env=env(**extra), capture_output=True, text=True,
                       timeout=170)
    events = []
    for line in p.stdout.splitlines():
        events.append(json.loads(line))      # every line must be JSON
    return events, p.returncode, time.time() - started


def shape(events, run_id, kid_id):
    """Every event against CONTRACT.md."""
    good = True
    for e in events:
        need = FIELDS.get(e["type"])
        if e["type"] == "pick":
            need = CHECKED_KEYS
        if need is None or not need <= set(e) or e.get("run_id") != run_id or e.get("kid_id") != kid_id \
                or not isinstance(e.get("ts"), float):
            good = False
            print("     bad event:", json.dumps(e)[:200])
        if e["type"] in ("search_started", "search_result", "followup_sent") and e["area"] not in AREAS:
            good = False
        if e["type"] == "search_result":
            good = good and all(set(r) == RESULT_KEYS for r in e["found"])
        if e["type"] == "checks_done":
            good = good and all(CHECKED_KEYS <= set(r) and r["ok"] is True for r in e["passed"])
            good = good and all({"store", "product", "reason"} <= set(d) for d in e["dropped"])
    return good


def order(events):
    return [e["type"] for e in events if e["type"] != "log"]


def main():
    shutil.rmtree(DATA, ignore_errors=True)

    print("test mode, Barbie doll")
    make_state("--kid-id", "7", "--wanted", "Barbie doll")
    ev, code, sec = run("--run-id", "r3", "--kid-id", "7", "--mode", "test")
    kinds = order(ev)
    check(code == 0 and ev[-1] == {**ev[-1], "type": "run_done", "outcome": "pick"}, "ends with run_done pick, exit 0")
    check(shape(ev, "r3", 7), "every event has the contract's fields, run_id and kid_id")
    check(kinds[:8] == ["lead_plan"] + ["search_started"] * 3 + ["search_result"] * 3 + ["checks_done"],
          "plan, three searches started, three results, checks round 1")
    r1 = [e for e in ev if e["type"] == "search_started" and e["round"] == 1]
    check([e["area"] for e in r1] == AREAS and all(e["kind"] == "search" for e in r1), "round 1 covers the three areas")
    ups = [e for e in ev if e["type"] == "followup_sent"]
    c1 = next(e for e in ev if e["type"] == "checks_done" and e["round"] == 1)
    check([u["kind"] for u in ups].count("confirm") == 1 and ups[0]["area"] == c1["passed"][0]["area"],
          "one confirm, to the area of the top-ranked result")
    empty = [a for a in AREAS if a not in {r["area"] for r in c1["passed"]}]
    check(sorted(u["area"] for u in ups if u["kind"] == "retry") == sorted(empty) and empty,
          "a retry for every area with nothing passing")
    check(len({u["area"] for u in ups}) == len(ups), "one follow-up per elf at most")
    r2 = [e for e in ev if e["type"] == "search_started" and e["round"] == 2]
    check([(e["area"], e["kind"]) for e in r2] == [(u["area"], u["kind"]) for u in ups], "round 2 matches the follow-ups")
    check(kinds[-4:] == ["checks_done", "pick", "secrets_check", "run_done"], "checks round 2, pick, secrets_check, run_done")
    reasons = " | ".join(d["reason"] for e in ev if e["type"] == "checks_done" for d in e["dropped"])
    check("wrong kind of product" in reasons and "not in San Francisco" in reasons and "outside San Francisco" in reasons
          and "does not mention" in reasons and "not found on the map" in reasons, "the bad fixture results are dropped")
    pick = next(e for e in ev if e["type"] == "pick")
    check(pick["store"].startswith("TEST STORE") and pick["product"].startswith("TEST") and pick["stock"] == "pickup_today"
          and len(pick["reason"]) > 10, "pick is an obviously fake store, with a reason")
    check(all(r["store"].startswith("TEST STORE") for e in ev if e["type"] == "search_result" for r in e["found"]),
          "every fixture store is named TEST STORE")
    check(next(e for e in ev if e["type"] == "secrets_check")["seen_by_model"] == 0, "secrets_check is 0")

    print("test mode, other wishes and kids")
    for kid, wish in ((1, "toy dog"), (10, "LEGO set"), (4, 'Robot "Zed" 3000'), (2, "dinosaurs")):
        make_state("--kid-id", str(kid), "--wanted", wish)
        ev, code, sec = run("--run-id", "r9", "--kid-id", str(kid), "--mode", "test")
        check(ev[-1]["outcome"] == "pick" and shape(ev, "r9", kid) and any(e["type"] == "followup_sent" for e in ev),
              f"kid {kid}, {wish!r}: follow-up round and pick")

    print("replay mode")
    make_state("--kid-id", "7", "--wanted", "Wooden yo-yo")
    ev, code, sec = run("--run-id", "r4", "--kid-id", "7", "--mode", "replay")
    check(order(ev) == ["no_store", "secrets_check", "run_done"] and ev[-1]["outcome"] == "no_store"
          and next(e for e in ev if e["type"] == "no_store")["reason"] == "no saved run for this wish",
          "no saved file: no_store 'no saved run for this wish'")
    saved = sorted((ROOT / "data" / "saved_runs").glob("*.json")) if (ROOT / "data" / "saved_runs").exists() else []
    for path in saved:
        wish = json.loads(path.read_text())["wish"]
        (DATA / "saved_runs").mkdir(exist_ok=True)
        shutil.copy(path, DATA / "saved_runs" / path.name)
        make_state("--kid-id", "7", "--wanted", wish)
        ev, code, sec = run("--run-id", "r5", "--kid-id", "7", "--mode", "replay", XAI_API_KEY="")
        cache = DATA / "geocode_cache.json"
        check(ev[-1]["outcome"] == "pick" and shape(ev, "r5", 7) and not cache.exists(),
              f"replay of {wish!r} ends in pick, no map lookup needed ({sec:.1f}s)")
    if not saved:
        print("  (no saved live runs in data/saved_runs yet, replay-with-file not tested)")

    print("things going wrong")
    make_state("--kid-id", "7", "--wanted", "Barbie doll")
    ev, code, sec = run("--run-id", "r6", "--kid-id", "99", "--mode", "test")
    check(order(ev) == ["error", "secrets_check", "run_done"] and ev[-1]["outcome"] == "failed" and code == 1,
          "unknown kid: error, then run_done failed")
    ev, code, sec = run("--run-id", "r7", "--kid-id", "7", "--mode", "live")
    check(order(ev) == ["error", "secrets_check", "run_done"] and ev[-1]["outcome"] == "failed",
          "live without the key: error, then run_done failed (the server falls back to replay)")
    state = json.loads((DATA / "state.json").read_text())
    next(s for s in state["stops"] if s["id"] == 7)["status"] = "delivered"
    (DATA / "state.json").write_text(json.dumps(state))
    ev, code, sec = run("--run-id", "r8", "--kid-id", "7", "--mode", "test")
    check(order(ev) == ["no_store", "secrets_check", "run_done"], "kid already delivered: no_store")
    (DATA / "state.json").write_text("{not json")
    ev, code, sec = run("--run-id", "r8", "--kid-id", "7", "--mode", "test")
    check(order(ev) == ["error", "secrets_check", "run_done"] and ev[-1]["outcome"] == "failed"
          and "Traceback" not in json.dumps(ev), "unreadable state: error without exception text, run_done failed")

    print("unlock")
    p = subprocess.run([PY, "-m", "elves.unlock"], cwd=ROOT, env=env(), capture_output=True, text=True)
    out = json.loads(p.stdout)
    check(p.returncode == 1 and out["type"] == "auth_failed" and out["reason"], "no key: auth_failed, exit 1")
    p = subprocess.run([PY, "-m", "elves.unlock"], cwd=ROOT, env=env(XAI_API_KEY="not-a-real-key-0000", CARD_CVV="000"),
                       capture_output=True, text=True)
    check(p.returncode == 0 and p.stdout.strip() == '{"type":"auth_ok","keys":["XAI_API_KEY","CARD_CVV"]}'
          and "not-a-real-key" not in p.stdout, "key set: auth_ok with names only, exit 0")

    shutil.rmtree(DATA, ignore_errors=True)
    print("\n" + ("ALL PASSED" if not failures else f"{len(failures)} FAILED: " + "; ".join(failures)))
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
