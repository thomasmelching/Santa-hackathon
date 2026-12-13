"""One run for one kid: plan, three search elves, checks, one round of follow-ups, checks, pick.

    python -m elves.run --run-id r3 --kid-id 7 --mode live|test|replay

Prints one JSON event per line (see CONTRACT.md). The last line is always run_done.
live:   real Grok and real web search (the key comes from the environment, through `op run`).
test:   no model, no network. Fixture data with obviously fake stores (tests/fixture_search.json).
replay: no model. Re-plays the saved results of an earlier live run for the same wish.
"""
import argparse
import json
import os
import queue
import sys
import threading
import time
from pathlib import Path

from . import agent, checks, events, search
from .search import AREA_NAMES

BUDGET = 108.0        # seconds the run plans with; the whole run must end inside 120
WATCHDOG = 118.0      # after this many seconds the run is stopped whatever it is doing
PICK_FROM = 4         # how many of the best passing results the lead elf chooses between
FIXTURE = Path(__file__).resolve().parent.parent / "tests" / "fixture_search.json"
PAUSE = float(os.environ.get("ELF_PAUSE_SCALE") or 1.0)   # test and replay pauses, 0 = none

START = time.time()
_done_lock = threading.Lock()
_done = []


def left():
    return BUDGET - (time.time() - START)


def pause(seconds):
    if PAUSE > 0:
        time.sleep(seconds * PAUSE)


def log(text):
    events.emit("log", text=text)


def finish(outcome):
    """secrets_check, then run_done. Exactly once, whoever gets here first."""
    with _done_lock:
        if _done:
            return
        _done.append(outcome)
        try:
            events.emit("secrets_check", seen_by_model=search.secrets_sent())
        finally:
            events.emit("run_done", outcome=outcome)


def watchdog():
    time.sleep(max(0.0, WATCHDOG - (time.time() - START)))
    if not _done:
        events.emit("error", message="the run hit its time limit and was stopped")
        finish("failed")
        os._exit(1)


class Failed(Exception):
    """The run cannot go on. The message is safe to show."""


def saved_path(wish):
    return checks.DATA / "saved_runs" / f"{agent.slug(wish)}.json"


def geo_key(address):
    return " ".join(str(address).lower().split())


def brief(d):
    return {"store": d.get("store", ""), "product": d.get("product", ""), "reason": d.get("reason", ""),
            "area": d.get("area", "")}


# ---------- where the answers come from, per mode ----------

class Live:
    """Real Grok, real web search."""
    mode = "live"

    def __init__(self, wish):
        self.wish = wish
        self.geocodes = {}
        self.record = {"rounds": {"1": [], "2": []}, "followups": []}
        self._warm = queue.Queue()
        threading.Thread(target=self._warm_loop, daemon=True).start()

    # Map lookups are one a second, so start them the moment results arrive.
    def _warm_loop(self):
        while True:
            address = self._warm.get()
            try:
                checks.geocode(address)
            except Exception:
                pass

    def arrived(self, found, extra_avoid):
        for r in found:
            if checks.match_product(self.wish, r.get("product"), extra_avoid)[0] and r.get("address"):
                self._warm.put(r["address"])

    def geocoder(self, address):
        spot = checks.geocode(address)
        self.geocodes[geo_key(address)] = spot
        return spot

    def plan(self):
        plan, fallback, error = agent.make_plan(self.wish, timeout=min(14.0, left() - 80))
        if fallback:
            log(f"Lead elf's plan was not usable ({error}). Searching for the wish as written.")
        self.record["plan"] = plan
        return plan

    def search_job(self, area, plan, timeout):
        return lambda: search.search_area(area, self.wish, plan["query"], plan["avoid_words"],
                                          plan.get("note", ""), timeout=timeout)

    def write_followups(self, plan, followups, dropped):
        error = agent.write_followups(self.wish, plan, followups, dropped, timeout=min(10.0, left() - 36))
        if error:
            log(f"Lead elf's follow-up wording was not usable ({error}). Using the standard wording.")

    def followup_job(self, f, plan, timeout):
        if f["kind"] == "confirm":
            return lambda: search.confirm_store(f["area"], self.wish, f["target"], timeout=timeout,
                                                lead_text=f["text"])
        return lambda: search.search_area(f["area"], self.wish, f["query"], plan["avoid_words"],
                                          plan.get("note", ""), timeout=timeout, lead_text=f["text"])

    def pick(self, candidates):
        index, reason, fallback = agent.choose(self.wish, candidates, timeout=min(8.0, left() - 2))
        if fallback:
            log("Lead elf's choice was not usable. Taking the top of the checked list.")
        return index, reason

    def save(self, picked, reason):
        self.record.update({
            "wish": self.wish, "slug": agent.slug(self.wish), "saved_at": time.time(),
            "saved_at_text": time.strftime("%Y-%m-%d %H:%M:%S"), "model": search.MODEL,
            "pick_store": picked.get("store", ""), "pick_address": picked.get("address", ""),
            "pick_product": picked.get("product", ""), "pick_reason": reason, "geocodes": self.geocodes,
        })
        path = saved_path(self.wish)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{os.getpid()}.tmp")
        tmp.write_text(json.dumps(self.record, indent=1, ensure_ascii=False))
        tmp.replace(path)


class Canned:
    """Answers that are already on disk: the test fixture or a saved live run. No model."""
    geocodes = {}

    def arrived(self, found, extra_avoid):
        pass

    def _later(self, seconds, value):
        def job():
            pause(seconds)
            return value
        return job

    def save(self, picked, reason):
        pass


class Test(Canned):
    """Fixture data. Every store name starts with TEST STORE; nothing is looked up anywhere."""
    mode = "test"

    def __init__(self, wish):
        self.wish = wish
        raw = FIXTURE.read_text().replace("{wish}", json.dumps(str(wish), ensure_ascii=False)[1:-1])
        self.data = json.loads(raw)
        self.geocodes = {geo_key(k): v for k, v in self.data["geocodes"].items()}

    def geocoder(self, address):
        return self.geocodes.get(geo_key(address))

    def plan(self):
        pause(1.0)
        plan = dict(self.data["plan"])
        plan["must_words"] = [g[0] for g in checks.wish_keywords(self.wish)][:3]
        return plan

    def _found(self, items, area):
        return [dict(item, area=area) for item in items]

    def search_job(self, area, plan, timeout):
        wait = 1.5 + 0.8 * AREA_NAMES.index(area)
        return self._later(wait, (self._found(self.data["round1"].get(area, []), area), ""))

    def write_followups(self, plan, followups, dropped):
        pause(0.8)
        texts = self.data["texts"]
        for f in followups:
            if f["kind"] == "confirm":
                t = f["target"]
                f["text"] = texts["confirm"].replace("{store}", t.get("store", "")).replace("{product}", t.get("product", ""))
                f["query"] = t.get("product", "")
            else:
                f["text"] = texts["retry"].replace("{area}", f["area"])
                f["query"] = texts["retry_query"]

    def followup_job(self, f, plan, timeout):
        wait = 1.2 + 0.7 * AREA_NAMES.index(f["area"])
        if f["kind"] == "confirm":
            fields = ("store", "address", "product", "price", "url", "stock", "evidence", "area")
            updated = {k: f["target"].get(k, "") for k in fields}
            updated.update(self.data["confirm"])
            return self._later(wait, ([updated], "", "yes"))
        return self._later(wait, (self._found(self.data["retry"].get(f["area"], []), f["area"]), ""))

    def pick(self, candidates):
        pause(0.8)
        return 0, self.data["texts"]["pick"]


class Replay(Canned):
    """The saved results of the last good live run for this wish, checked again against tonight's route."""
    mode = "replay"

    def __init__(self, wish):
        self.wish = wish
        self.data = json.loads(saved_path(wish).read_text())
        self.geocodes = {geo_key(k): v for k, v in (self.data.get("geocodes") or {}).items()}

    def geocoder(self, address):
        key = geo_key(address)
        if key in self.geocodes:
            return self.geocodes[key]
        return checks.geocode(address)

    def plan(self):
        pause(1.5)
        plan = self.data.get("plan") or agent.plain_plan(self.wish)
        return {"query": str(plan.get("query") or self.wish), "must_words": list(plan.get("must_words") or []),
                "avoid_words": list(plan.get("avoid_words") or []), "note": str(plan.get("note") or "")}

    def _saved(self, round_no, area, kind=None):
        for entry in self.data.get("rounds", {}).get(str(round_no), []):
            if entry.get("area") == area and (kind is None or entry.get("kind") == kind):
                return entry
        return None

    def search_job(self, area, plan, timeout):
        entry = self._saved(1, area) or {}
        wait = 2.5 + 1.0 * AREA_NAMES.index(area)
        return self._later(wait, ([dict(r, area=area) for r in entry.get("found", [])], entry.get("error", "")))

    def write_followups(self, plan, followups, dropped):
        pause(1.0)
        saved = {(f.get("area"), f.get("kind")): f for f in self.data.get("followups", [])}
        for f in followups:
            if f["kind"] == "confirm":
                f["text"], f["query"] = agent.plain_confirm_text(f["target"]), f["target"].get("product", "")
            else:
                f["text"], f["query"] = agent.plain_retry(self.wish, f["area"], plan)
            old = saved.get((f["area"], f["kind"]))
            same_store = f["kind"] == "retry" or (old or {}).get("store_key") == search.store_key(f["target"])
            if old and same_store and old.get("text"):
                f["text"], f["query"] = old["text"], old.get("query") or f["query"]

    def followup_job(self, f, plan, timeout):
        wait = 2.0 + 1.0 * AREA_NAMES.index(f["area"])
        entry = self._saved(2, f["area"], f["kind"])
        if f["kind"] == "confirm":
            if entry and entry.get("store_key") == search.store_key(f["target"]):
                found = [dict(r, area=f["area"]) for r in entry.get("found", [])]
                return self._later(wait, (found, entry.get("error", ""), entry.get("sells_it", "unsure")))
            return self._later(wait, ([], "the saved run has no confirm for this store", "unsure"))
        if entry:
            return self._later(wait, ([dict(r, area=f["area"]) for r in entry.get("found", [])], entry.get("error", "")))
        return self._later(wait, ([], "the saved run has no retry for this area"))

    def pick(self, candidates):
        pause(1.0)
        top = candidates[0]
        if (self.data.get("pick_reason") and self.data.get("pick_store") == top.get("store")
                and self.data.get("pick_product") == top.get("product")):
            return 0, self.data["pick_reason"]
        return 0, agent.plain_pick_reason(top)


# ---------- the run ----------

def check_list(src, raw, wish, kid_id, extra_avoid, deadline):
    """Every result through checks.check_result against the newest state. Returns (passed, dropped)."""
    state = checks.load_state()
    passed, dropped = [], []
    for r in raw:
        if time.time() > deadline:
            dropped.append(dict(r, ok=False, reason="not checked, the run was out of time"))
            continue
        c = checks.check_result(r, wish, state, kid_id, extra_avoid=extra_avoid, geocoder=src.geocoder)
        (passed if c.get("ok") else dropped).append(c)
    return checks.rank(passed), dropped


def do_round(src, round_no, jobs, deadline, extra_avoid):
    """Start every job, emit search_started for each, then search_result as each one comes back."""
    by_area = {j["area"]: j for j in jobs}
    for j in jobs:
        events.emit("search_started", area=j["area"], round=round_no, kind=j["kind"], query=j["query"])
    answers = {}

    def on_done(area, value):
        j = by_area[area]
        sells = "unsure"
        if value is None:
            found, error = [], "timed out"
        elif isinstance(value, Exception):
            found, error = [], f"the elf stopped ({type(value).__name__})"
        else:
            found, error = value[0], value[1]
            if len(value) > 2:
                sells = value[2]
        fields = {"area": area, "round": round_no, "kind": j["kind"], "found": found}
        if error:
            fields["error"] = error
        events.emit("search_result", **fields)
        src.arrived(found, extra_avoid)
        answers[area] = {"found": found, "error": error, "sells_it": sells}

    search.run_jobs({j["area"]: j["fn"] for j in jobs}, deadline, on_done)
    return answers


def run(run_id, kid_id, mode):
    state = checks.load_state()
    kid = checks.find_kid(state, kid_id)
    if not kid:
        raise Failed("that kid is not on tonight's route")
    wish = str(kid.get("wanted") or "").strip()
    name = kid.get("kid", "the kid")
    if not wish:
        raise Failed("the list has no wish for this kid")
    if kid.get("status") == "delivered":
        events.emit("no_store", reason="Santa already delivered to this kid")
        return "no_store"
    label = {"live": "", "test": " (TEST DATA, fake stores)", "replay": " (replay of a saved live run)"}[mode]
    log(f"{name} now wants \"{wish}\". The sleigh has \"{kid.get('packed', '')}\" packed.{label}")

    if mode == "live":
        if not os.environ.get("XAI_API_KEY"):
            raise Failed("the Grok key is not unlocked for this run")
        src = Live(wish)
    elif mode == "test":
        src = Test(wish)
    else:
        if not saved_path(wish).exists():
            events.emit("no_store", reason="no saved run for this wish")
            return "no_store"
        src = Replay(wish)
        when = src.data.get("saved_at_text") or "earlier"
        log(f"Replaying the search results saved on {when}. The checks run fresh against tonight's route.")

    # 1. The lead elf plans.
    plan = src.plan()
    events.emit("lead_plan", query=plan["query"], must_words=plan["must_words"],
                avoid_words=plan["avoid_words"], note=plan["note"])
    extra_avoid = plan["avoid_words"]

    # 2. Three search elves, one per part of the city, at the same time.
    log("Three search elves go out, one for each part of the city.")
    round1_end = time.time() + min(48.0, left() - 46)
    jobs = [{"area": a, "kind": "search", "query": plan["query"],
             "fn": src.search_job(a, plan, round1_end - time.time())} for a in AREA_NAMES]
    answers = do_round(src, 1, jobs, round1_end, extra_avoid)
    if mode == "live":
        src.record["rounds"]["1"] = [{"area": a, "kind": "search", "query": plan["query"],
                                      "found": answers[a]["found"], "error": answers[a]["error"]}
                                     for a in AREA_NAMES]
    if all(answers[a]["error"] and not answers[a]["found"] for a in AREA_NAMES):
        raise Failed("no search elf could search (" + answers[AREA_NAMES[0]]["error"] + ")")

    # 3. Checks in code. Same store name and address twice counts once.
    raw, seen = [], set()
    for a in AREA_NAMES:
        for r in answers[a]["found"]:
            key = search.store_key(r)
            if key not in seen:
                seen.add(key)
                raw.append(r)
    total = sum(len(answers[a]["found"]) for a in AREA_NAMES)
    log(f"{total} results came back, {len(raw)} different stores. Code checks each one: right product, "
        f"real address in San Francisco, on the map, reachable before {name}'s house.")
    passed, dropped = check_list(src, raw, wish, kid_id, extra_avoid, time.time() + max(4.0, left() - 44))
    events.emit("checks_done", round=1, passed=passed, dropped=[brief(d) for d in dropped])
    log(f"Round 1: {len(passed)} passed, {len(dropped)} dropped.")

    # 4. The lead elf sends elves back out, one follow-up per elf at most. Who gets what is decided here in code.
    followups = agent.decide_followups(passed)
    if left() < 24:
        log("Not enough time left for follow-ups. Picking from what has passed.")
        followups = []
    if followups:
        src.write_followups(plan, followups, [brief(d) for d in dropped])
        for f in followups:
            events.emit("followup_sent", area=f["area"], kind=f["kind"], text=f["text"])
        round2_end = time.time() + min(30.0, left() - 10)
        jobs = [{"area": f["area"], "kind": f["kind"], "query": f["query"],
                 "fn": src.followup_job(f, plan, round2_end - time.time())} for f in followups]
        answers2 = do_round(src, 2, jobs, round2_end, extra_avoid)

        dropped2 = []
        state = checks.load_state()
        for f in followups:
            got = answers2[f["area"]]
            if mode == "live":
                entry = {"area": f["area"], "kind": f["kind"], "query": f["query"], "found": got["found"],
                         "error": got["error"]}
                saved_f = {"area": f["area"], "kind": f["kind"], "text": f["text"], "query": f["query"]}
                if f["kind"] == "confirm":
                    entry["store_key"] = saved_f["store_key"] = search.store_key(f["target"])
                    entry["sells_it"] = got["sells_it"]
                src.record["rounds"]["2"].append(entry)
                src.record["followups"].append(saved_f)
            if f["kind"] == "retry":
                for r in got["found"]:
                    key = search.store_key(r)
                    if key not in seen:
                        seen.add(key)
                        raw.append(r)
                continue
            # confirm: the answer replaces the earlier result for the same store, if it passes the checks.
            target_key = search.store_key(f["target"])
            place = next((i for i, r in enumerate(raw) if search.store_key(r) == target_key), None)
            store = f["target"].get("store", "the store")
            if got["sells_it"] == "no":
                if place is not None:
                    raw.pop(place)
                dropped2.append(dict(f["target"], reason="the elf went back: the store's own page says it is not available there"))
                log(f"{store}: the elf went back and the store's own page says it is not available there. Dropped.")
            elif got["found"]:
                new = dict(got["found"][0], area=f["area"])
                for field in ("price", "url"):      # a blank in the confirm answer does not erase what was seen before
                    if not new.get(field) and f["target"].get(field):
                        new[field] = f["target"][field]
                c = checks.check_result(new, wish, state, kid_id, extra_avoid=extra_avoid, geocoder=src.geocoder)
                if c.get("ok"):
                    if place is not None:
                        raw[place] = new
                    else:
                        raw.append(new)
                    seen.add(search.store_key(new))
                    log(f"{store} confirmed: \"{new.get('product', '')}\" {new.get('price', '')}, "
                        f"stock on the page: {c['stock'].replace('_', ' ')}.")
                else:
                    dropped2.append(dict(new, reason=f"confirm answer did not pass ({c.get('reason', '')}); kept the earlier listing"))
                    log(f"{store}: the confirm answer did not pass the checks. Keeping the earlier listing.")
            else:
                why = got["error"] or "nothing came back"
                log(f"{store} could not be confirmed ({why}). Keeping the earlier listing as it was.")

        was_ok = {search.store_key(r) for r in passed}
        passed, dropped_now = check_list(src, raw, wish, kid_id, extra_avoid, time.time() + max(3.0, left() - 9))
        old_dropped = {search.store_key(d) for d in dropped}
        for d in dropped_now:
            # Report what is new in this round: new results that failed, and earlier ones that no longer pass.
            if search.store_key(d) not in old_dropped or search.store_key(d) in was_ok:
                dropped2.append(d)
        events.emit("checks_done", round=2, passed=passed, dropped=[brief(d) for d in dropped2])
        log(f"Round 2: {len(passed)} passed in total, {len(dropped2)} more dropped.")
        dropped = dropped + dropped2

    # 5. The lead elf picks one store and one product.
    if not passed:
        if not raw and not dropped:
            reason = "the search elves found no stores that sell it"
        else:
            reasons = [d.get("reason", "") for d in dropped if d.get("reason")]
            common = max(set(reasons), key=reasons.count) if reasons else "none passed"
            reason = f"no store passed the checks ({len(dropped)} dropped, mostly: {common})"
        events.emit("no_store", reason=reason)
        return "no_store"
    candidates = passed[:PICK_FROM]
    index, reason = src.pick(candidates)
    if not isinstance(index, int) or not 0 <= index < len(candidates):
        index, reason = 0, agent.plain_pick_reason(candidates[0])
    picked = dict(candidates[index])
    picked["reason"] = reason
    events.emit("pick", **picked)
    if mode == "live":
        try:
            src.save(picked, reason)
        except Exception as exc:
            log(f"Could not save this run for replay ({type(exc).__name__}).")
    return "pick"


def main(argv=None):
    parser = argparse.ArgumentParser(description="One elf run for one kid.")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--kid-id", required=True, type=int)
    parser.add_argument("--mode", required=True, choices=["live", "test", "replay"])
    args = parser.parse_args(argv)
    events.set_run(args.run_id, args.kid_id)
    threading.Thread(target=watchdog, daemon=True).start()
    outcome = "failed"
    try:
        outcome = run(args.run_id, args.kid_id, args.mode)
    except Failed as exc:
        events.emit("error", message=str(exc))
    except BaseException as exc:  # never raw exception text in an event
        events.emit("error", message=f"the run stopped ({type(exc).__name__})")
    finally:
        finish(outcome)
    sys.stdout.flush()
    os._exit(0 if outcome != "failed" else 1)


if __name__ == "__main__":
    main()
