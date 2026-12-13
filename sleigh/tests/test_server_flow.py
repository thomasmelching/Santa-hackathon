"""End-to-end test of server.py and change_wish.py with stand-in runs. No model, no network, no real keys.

    .venv/bin/python tests/test_server_flow.py

Starts the server on port 8765 with its own data folder (tests/b_data), three times:
  A. test mode            the six required checks and a few more
  B. live mode            through a stand-in `op` (tests/b_fake_op.py): unlock, keys held, fallback to replay
  C. live without `op`    falls back to replay; overlapping batches; a run that hangs is killed
Prints PASS or FAIL per check and exits 1 if anything failed.
"""
import json
import os
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent.parent
PY = str(ROOT / ".venv" / "bin" / "python")
DATA = ROOT / "tests" / "b_data"
PORT = 8765
BASE = f"http://127.0.0.1:{PORT}"
DUMMY = "dummy-value-12345"             # given to the server as XAI_API_KEY; must never reach a child
FAKE_OP_VALUE = "fake-op-key-value-67890"   # what the stand-in `op` hands to live children
SEED = json.loads((ROOT / "data" / "kids.seed.json").read_text())
sys.path.insert(0, str(ROOT))
from elves import events as contract_events  # noqa: E402

RESULTS = []


def check(name, ok, detail=""):
    RESULTS.append(bool(ok))
    print(f"{'PASS' if ok else 'FAIL'}  {name}" + (f"   [{detail}]" if detail and not ok else ""), flush=True)


class Server:
    def __init__(self, **env):
        self.env = {k: v for k, v in os.environ.items()
                    if k not in ("ELF_MODE", "OP_ENV_ID", "OP_BIN", "ELF_DEBUG", "ELF_MODEL")}
        self.env.update({
            "SLEIGH_DATA": str(DATA), "ELF_RUN_MODULE": "tests.b_stub_run",
            "ELF_UNLOCK_MODULE": "tests.b_stub_unlock", "SLEIGH_SPEED": "40", "B_STUB_PACE": "0.15",
            "XAI_API_KEY": DUMMY, **env})
        self.events, self.raw, self.lock = [], [], threading.Lock()

    def __enter__(self):
        with socket.socket() as s:
            if s.connect_ex(("127.0.0.1", PORT)) == 0:
                sys.exit(f"Port {PORT} is already in use. Stop whatever runs there and try again.")
        DATA.mkdir(exist_ok=True)
        for name in ("kids.json", "state.json", "b_unlock_fail"):
            (DATA / name).unlink(missing_ok=True)
        self.log = open(DATA / "b_server.log", "w")
        self.proc = subprocess.Popen([PY, "-m", "uvicorn", "server:app", "--port", str(PORT)], cwd=ROOT,
                                     env=self.env, stdout=self.log, stderr=subprocess.STDOUT)
        for _ in range(100):
            try:
                requests.get(BASE + "/api/state", timeout=1)
                break
            except requests.RequestException:
                time.sleep(0.1)
        else:
            self.__exit__()
            sys.exit("The server did not start. See tests/b_data/b_server.log")
        threading.Thread(target=self.listen, daemon=True).start()
        self.wait(lambda evs: any(e["type"] == "state" for e in evs), 5)
        return self

    def __exit__(self, *exc):
        t0 = time.time()
        self.proc.terminate()
        try:
            self.proc.wait(8)
            self.stopped_in = time.time() - t0
        except subprocess.TimeoutExpired:
            self.proc.kill()
            self.stopped_in = None      # had to be killed
        self.log.close()

    def listen(self):
        try:
            with requests.get(BASE + "/api/events", stream=True, timeout=(5, None)) as r:
                for line in r.iter_lines():
                    if line.startswith(b"data: "):
                        with self.lock:
                            self.raw.append(line.decode())
                            self.events.append(json.loads(line[6:]))
        except requests.RequestException:
            pass

    def mark(self):
        with self.lock:
            return len(self.events)

    def since(self, mark, type_=None):
        with self.lock:
            evs = self.events[mark:]
        return [e for e in evs if type_ is None or e["type"] == type_]

    def wait(self, pred, timeout=20, mark=0):
        end = time.time() + timeout
        while time.time() < end:
            if pred(self.since(mark)):
                return True
            time.sleep(0.05)
        return False

    def wait_type(self, type_, mark, timeout=20, count=1, **match):
        def pred(evs):
            return sum(1 for e in evs if e["type"] == type_
                       and all(e.get(k) == v for k, v in match.items())) >= count
        return self.wait(pred, timeout, mark)

    def state(self):
        return requests.get(BASE + "/api/state", timeout=5).json()

    def control(self, action, **kw):
        return requests.post(BASE + "/api/control", json={"action": action}, timeout=10, **kw)

    def change(self, *args):
        return subprocess.run([PY, "change_wish.py", *args], cwd=ROOT, env=self.env, capture_output=True, text=True)

    def text(self):
        with self.lock:
            return "\n".join(self.raw)


def kid(state, name):
    return next(s for s in state["stops"] if s["kind"] == "kid" and s["kid"] == name)


def pickups(state):
    return [s for s in state["stops"] if s["kind"] == "pickup"]


def etas_increase(state):
    etas = [s["eta"] for s in state["stops"] if s["status"] not in ("delivered", "done")]
    return all(a < b for a, b in zip(etas, etas[1:]))


def types(evs):
    return [e["type"] for e in evs if e["type"] != "state"]


# ---------- A. test mode ----------

def phase_a():
    print("\nA. test mode")
    with Server(ELF_MODE="test") as sv:
        st = sv.state()
        check("start: 10 planned kid stops, clock 0, not running, keys locked, mode test",
              len(st["stops"]) == 10 and all(s["kind"] == "kid" and s["status"] == "planned" and s["was_packed"] is None
                                             and s["note"] == "" for s in st["stops"])
              and st["clock"] == 0 and st["running"] is False and st["keys"] == {"locked": True, "holders": []}
              and st["mode"] == "test" and st["runs"] == [] and st["sleigh"]["next_stop_id"] == 1
              and etas_increase(st), st)
        check("start: data/kids.json is a copy of the seed", json.loads((DATA / "kids.json").read_text()) == SEED)

        # 5. control endpoint
        r1, r2 = sv.control("faster"), sv.control("slower")
        check("5. control from localhost works (faster doubles the speed, slower halves it)",
              r1.status_code == 200 and r1.json()["speed"] == 80 and r2.json()["speed"] == 40, (r1.text, r2.text))
        check("5. control refuses a form post, a foreign Host, a foreign Origin and an unknown action",
              requests.post(BASE + "/api/control", data={"action": "start"}).status_code == 415
              and sv.control("start", headers={"Host": "evil.example"}).status_code == 403
              and sv.control("start", headers={"Origin": "http://evil.example"}).status_code == 403
              and sv.control("explode").status_code == 400 and sv.state()["running"] is False)

        # 1. three kids in one call -> one batch
        m = sv.mark()
        out = sv.change("mila", "Barbie doll", "Sam", "toy dog", "HANA", "LEGO set")
        check("change_wish: one confirmation line per kid, names case-insensitive",
              out.returncode == 0 and len(out.stdout.strip().splitlines()) == 3, out.stdout + out.stderr)
        done = sv.wait_type("batch_finished", m, 30)
        time.sleep(1.5)     # anything extra (a second batch, say) would show up by now
        evs = sv.since(m)
        n = {t: sum(1 for e in evs if e["type"] == t) for t in (
            "change_detected", "batch_started", "auth_requested", "auth_ok", "run_started", "route_updated",
            "run_finished", "batch_finished", "pick", "run_done", "keys_held", "fallback", "error")}
        batch = sv.since(m, "batch_started")
        check("1. exactly one batch_started with the three kid ids",
              done and n["batch_started"] == 1 and sorted(batch[0]["kid_ids"]) == [7, 8, 9]
              and n["change_detected"] == 3
              and {e["batch_id"] for e in sv.since(m, "change_detected")} == {batch[0]["batch_id"]}, n)
        auth = sv.since(m, "auth_ok")
        check("1. one auth_requested, one auth_ok (simulated, no keys)",
              n["auth_requested"] == 1 and n["auth_ok"] == 1 and auth[0]["simulated"] is True and auth[0]["keys"] == [], n)
        check("1. three run_started, three route_updated, three run_finished resolved, one batch_finished",
              n["run_started"] == 3 and n["route_updated"] == 3 and n["batch_finished"] == 1 and n["run_finished"] == 3
              and all(e["outcome"] == "resolved" and e["mode"] == "test" for e in sv.since(m, "run_finished"))
              and n["keys_held"] == 0 and n["fallback"] == 0 and n["error"] == 0, n)
        order = types(evs)
        check("1. order: batch_started, auth_requested, auth_ok, run_started; run events relayed; batch_finished last",
              order.index("batch_started") < order.index("auth_requested") < order.index("auth_ok")
              < order.index("run_started") < order.index("pick") < order.index("route_updated")
              and order[-1] == "batch_finished" and n["pick"] == 3 and n["run_done"] == 3
              and {"lead_plan", "search_started", "search_result", "checks_done", "followup_sent",
                   "secrets_check"} <= set(order), order)
        st = sv.state()
        ids = [s["id"] for s in st["stops"]]
        ps = pickups(st)
        check("1. state has three pickup stops (ids 101-103), each before its kid's stop",
              sorted(p["id"] for p in ps) == [101, 102, 103] and sorted(p["for_kid_id"] for p in ps) == [7, 8, 9]
              and all(ids.index(p["id"]) < ids.index(p["for_kid_id"]) and p["status"] == "pending" for p in ps), ids)
        check("1. ETAs increase along the route", etas_increase(st), [s["eta"] for s in st["stops"]])
        mila = kid(st, "Mila")
        check("1. kids are resolved: packed is the picked product, was_packed the old toy, note says where",
              mila["status"] == "resolved" and mila["was_packed"] == "Teddy bear" and mila["wanted"] == "Barbie doll"
              and mila["packed"] == "Barbie doll (stub product)" and mila["note"].startswith("Pick up at ")
              and all(kid(st, k)["status"] == "resolved" for k in ("Sam", "Hana")), mila)
        check("1. keys locked again, three runs listed as resolved, state.json on disk agrees",
              st["keys"] == {"locked": True, "holders": []} and [r["status"] for r in st["runs"]] == ["resolved"] * 3
              and len(json.loads((DATA / "state.json").read_text())["stops"]) == 13, st["keys"])
        upd = sv.since(m, "route_updated")[0]
        check("1. route_updated carries every contract field",
              all(k in upd for k in ("run_id", "kid_id", "kid", "new_stop_id", "store", "address", "product", "price",
                                     "url", "insert_before_stop_id", "added_min", "reason")) and upd["reason"], upd)

        # 6. no secret reaches a child in test mode
        logs = [e["text"] for e in sv.since(m, "log")]
        check("6. children in test mode see none of events.SECRET_NAMES (stub reports names only)",
              len(logs) == 3 and all(t.endswith("secret names visible: none") for t in logs), logs)

        # unknown kid: nothing written
        before = (DATA / "kids.json").read_text()
        out = sv.change("Theo", "Robot", "Bob", "Kite")
        check("change_wish: unknown name -> message with the names, exit 1, nothing written",
              out.returncode == 1 and "Oscar" in out.stdout and (DATA / "kids.json").read_text() == before, out.stdout)
        out = sv.change("--list")
        check("change_wish --list prints the ten kids", out.returncode == 0 and len(out.stdout.strip().splitlines()) == 10
              and "Barbie doll" in out.stdout, out.stdout)

        # 3. no_store and crash
        m = sv.mark()
        sv.change("Theo", "nowhere toy", "Ava", "crash toy")
        started = sv.wait_type("run_started", m, 10, count=2)
        done = sv.wait_type("batch_finished", m, 30)
        fin = {e["kid_id"]: e for e in sv.since(m, "run_finished")}
        st = sv.state()
        theo, ava = kid(st, "Theo"), kid(st, "Ava")
        check("3. a run that ends no_store leaves the kid unresolved with a note, toy unchanged",
              started and done and fin.get(1, {}).get("outcome") == "no_store" and theo["status"] == "unresolved"
              and theo["note"] and theo["packed"] == "Wooden train set" and theo["wanted"] == "nowhere toy", theo)
        check("3. a run that crashes ends failed (no replay fallback in test mode), kid unresolved",
              fin.get(2, {}).get("outcome") == "failed" and not sv.since(m, "fallback") and ava["status"] == "unresolved"
              and ava["note"] and [r["status"] for r in st["runs"]][3:] == ["no_store", "failed"]
              and len(pickups(st)) == 3, (fin, ava))
        # wish changed back to the toy that is already packed: green again, no run
        m = sv.mark()
        sv.change("Ava", "Art easel")
        back = sv.wait_type("change_ignored", m, 10, kid_id=2)
        time.sleep(1.5)
        check("a wish changed back to the packed toy turns the row planned again without a run",
              back and kid(sv.state(), "Ava")["status"] == "planned" and not sv.since(m, "batch_started"))

        # 4. the night
        m = sv.mark()
        route = sv.state()["stops"]
        r = sv.control("start")
        over = sv.wait_type("night_over", m, 60)
        evs = sv.since(m)
        delivered = [e for e in evs if e["type"] == "delivered"]
        seq = [e["stop_id"] for e in evs if e["type"] in ("delivered", "pickup_done")]
        st = sv.state()
        check("4. with the clock started, every stop is finished in route order and night_over arrives",
              r.json()["running"] is True and over and seq == [s["id"] for s in route]
              and all(s["status"] == ("done" if s["kind"] == "pickup" else "delivered") for s in st["stops"]), seq)
        right = {e["kid"]: e["right_toy"] for e in delivered}
        night = sv.since(m, "night_over")
        check("4. right_toy: true for resolved and untouched kids, false for the unresolved one; night_over 9 of 10",
              right == {s["kid"]: s["kid"] != "Theo" for s in SEED["stops"]}
              and night and night[0]["right_toys"] == 9 and night[0]["total"] == 10
              and len(sv.since(m, "night_over")) == 1, (right, night))
        gifts = {e["kid"]: e["gift"] for e in delivered}
        last = st["stops"][-1]
        check("4. gifts: the picked product for Mila, the packed toy for Theo; clock stopped at the last stop",
              gifts.get("Mila") == "Barbie doll (stub product)" and gifts.get("Theo") == "Wooden train set"
              and st["running"] is False and st["sleigh"]["next_stop_id"] is None and st["clock"] > 60
              and abs(st["sleigh"]["lat"] - last["lat"]) < 1e-4 and abs(st["sleigh"]["lng"] - last["lng"]) < 1e-4,
              (gifts, st["sleigh"], st["clock"]))

        # 2. change for a delivered kid
        m = sv.mark()
        sv.change("Oscar", "Robot")
        got = sv.wait_type("change_ignored", m, 10, kid_id=10)
        time.sleep(1.5)
        ign = sv.since(m, "change_ignored")
        check("2. a change for a kid who is already delivered gives change_ignored, no batch",
              got and "delivered" in ign[0]["reason"] and not sv.since(m, "batch_started")
              and kid(sv.state(), "Oscar")["status"] == "delivered", ign)

        # a new dashboard gets the earlier events first, then the state
        with requests.get(BASE + "/api/events", stream=True, timeout=(5, 10)) as r:
            first = []
            for line in r.iter_lines():
                if line.startswith(b"data: "):
                    first.append(json.loads(line[6:]))
                    if first[-1]["type"] == "state":
                        break
        earlier = [e for e in sv.since(0) if e["type"] != "state"][-500:]
        check("SSE: a new connection gets the earlier non-state events (up to 500) in order, then the current state",
              len(first) > 100 and first[:-1] == earlier and len(first[-1]["stops"]) == 13,
              (len(first), len(earlier)))

        # 5. reset
        m = sv.mark()
        r = sv.control("reset")
        got = sv.wait_type("reset", m, 10)
        st = sv.state()
        check("5. reset restores the seed list: 10 planned stops, clock 0, no runs, kids.json is the seed again",
              r.status_code == 200 and got and len(st["stops"]) == 10 and st["clock"] == 0 and st["running"] is False
              and all(s["status"] == "planned" and s["packed"] == s["wanted"] for s in st["stops"]) and st["runs"] == []
              and [s["wanted"] for s in st["stops"]] == [s["wanted"] for s in SEED["stops"]]
              and json.loads((DATA / "kids.json").read_text()) == SEED and st["keys"]["locked"] is True, st["clock"])

        # the sleigh gets there while the run is still working: wrong toy, the late pick is refused
        m = sv.mark()
        sv.change("Theo", "stale robot")
        sv.wait_type("run_started", m, 10)
        sv.control("start")
        got = sv.wait_type("run_finished", m, 20)
        sv.control("pause")
        d = [e for e in sv.since(m, "delivered") if e["kid"] == "Theo"]
        refused = sv.since(m, "route_update_refused")
        fin = sv.since(m, "run_finished")
        check("a kid reached while its run is still working is delivered with the packed toy, right_toy false",
              got and d and d[0]["right_toy"] is False and d[0]["gift"] == "Wooden train set", d)
        check("the late pick is refused (route_update_refused, run_finished no_store), kid stays delivered",
              len(refused) == 1 and "delivered" in refused[0]["reason"] and fin[0]["outcome"] == "no_store"
              and kid(sv.state(), "Theo")["status"] == "delivered" and not pickups(sv.state()), (refused, fin))

        # a second change for the same kid replaces the pickup that is still pending
        sv.control("reset")
        m = sv.mark()
        sv.change("Mila", "Barbie doll")
        sv.wait_type("batch_finished", m, 20)
        m = sv.mark()
        sv.change("Mila", "LEGO set")
        sv.wait_type("batch_finished", m, 20)
        st = sv.state()
        ps = pickups(st)
        check("a second change for the same kid replaces the pending pickup (one store stop, original toy kept as was_packed)",
              len(ps) == 1 and ps[0]["id"] == 102 and ps[0]["product"] == "LEGO set (stub product)"
              and kid(st, "Mila")["was_packed"] == "Teddy bear" and kid(st, "Mila")["packed"] == "LEGO set (stub product)"
              and etas_increase(st), ps)

        # mid-flight: a pickup put in front of the stop the sleigh is flying to makes it turn
        sv.control("reset")
        sv.control("slower"), sv.control("slower"), sv.control("slower"), sv.control("slower")   # 2.5 min per second
        m = sv.mark()
        sv.control("start")
        sv.change("Theo", "robot")
        got = sv.wait_type("route_updated", m, 20)
        st = sv.state()
        sv.control("pause")
        check("while flying: pickup inserted before the next stop, sleigh heads for it, ETAs still increase",
              got and st["sleigh"]["next_stop_id"] == 101 and st["stops"][0]["id"] == 101 and st["clock"] > 0
              and etas_increase(st) and st["stops"][0]["eta"] > st["clock"], (st["sleigh"], st["clock"]))

        check("6. the dummy key value given to the server appears in no event and not in state.json",
              DUMMY not in sv.text() and DUMMY not in (DATA / "state.json").read_text())
    check("the server stops within 3 seconds on SIGTERM even with a dashboard connected",
          sv.stopped_in is not None and sv.stopped_in < 3, sv.stopped_in)


# ---------- B. live mode through a stand-in `op` ----------

def phase_b():
    print("\nB. live mode (stand-in op, no real keys)")
    with Server(ELF_MODE="live", OP_ENV_ID="test-environment-id", OP_BIN=str(ROOT / "tests" / "b_fake_op.py"),
                B_STUB_PACE="0.4") as sv:
        check("live: state.mode is live", sv.state()["mode"] == "live")
        m = sv.mark()
        sv.change("Mila", "Barbie doll", "Sam", "crash toy")
        done = sv.wait_type("batch_finished", m, 40)
        evs = sv.since(m)
        auth = sv.since(m, "auth_ok")
        check("live: one unlock for the batch: auth_ok with key names only, not simulated",
              done and len(sv.since(m, "auth_requested")) == 1 and len(auth) == 1 and auth[0]["simulated"] is False
              and auth[0]["keys"] == ["XAI_API_KEY"], auth)
        held = [(e["run_id"], e["held"]) for e in evs if e["type"] == "keys_held"]
        check("live: keys_held true when each run starts and false when it exits",
              sorted(held) == [("r1", False), ("r1", True), ("r2", False), ("r2", True)], held)
        during = [e["keys"] for e in evs if e["type"] == "state"]
        check("live: keys unlocked with the live runs as holders during the batch, locked and empty after",
              {"locked": False, "holders": ["r1", "r2"]} in during
              and sv.state()["keys"] == {"locked": True, "holders": []}, during[-3:])
        logs = {(e["run_id"], e["text"].split("; ")[-1]) for e in evs if e["type"] == "log"}
        check("live: only children started through op see XAI_API_KEY; the replay rerun sees none",
              logs == {("r1", "secret names visible: XAI_API_KEY"), ("r2", "secret names visible: XAI_API_KEY"),
                       ("r2", "secret names visible: none")}, logs)
        fb = sv.since(m, "fallback")
        fin = {e["run_id"]: (e["outcome"], e["mode"]) for e in sv.since(m, "run_finished")}
        st = sv.state()
        check("live: the crashed run falls back to replay under the same run id and resolves",
              len(fb) == 1 and fb[0]["run_id"] == "r2" and fin == {"r1": ("resolved", "live"), "r2": ("resolved", "replay")}
              and len(pickups(st)) == 2 and [r["mode"] for r in st["runs"]] == ["live", "replay"]
              and len(sv.since(m, "run_started")) == 2, (fb, fin))

        (DATA / "b_unlock_fail").touch()
        m = sv.mark()
        sv.change("Hana", "LEGO set")
        done = sv.wait_type("batch_finished", m, 40)
        (DATA / "b_unlock_fail").unlink()
        started = sv.since(m, "run_started")
        fin = sv.since(m, "run_finished")
        check("live: a failed unlock gives auth_failed, then fallback and a replay run; keys stay locked",
              done and len(sv.since(m, "auth_failed")) == 1 and not sv.since(m, "auth_ok")
              and len(sv.since(m, "fallback")) == 1 and started[0]["mode"] == "replay"
              and fin[0]["outcome"] == "resolved" and fin[0]["mode"] == "replay" and not sv.since(m, "keys_held")
              and all(e["keys"]["locked"] for e in sv.since(m, "state")), (started, fin))
        text = sv.text()
        check("live: no key value in any event or in state.json; op's own output is not forwarded",
              DUMMY not in text and FAKE_OP_VALUE not in text and "fake op" not in text
              and FAKE_OP_VALUE not in (DATA / "state.json").read_text())


# ---------- C. live asked for, but no `op` ----------

def phase_c():
    print("\nC. live without op -> replay; overlapping batches; a run that hangs")
    with Server(ELF_MODE="live", OP_ENV_ID="test-environment-id", OP_BIN="/nonexistent/op", B_STUB_PACE="0.5",
                ELF_RUN_TIMEOUT_S="5") as sv:
        errors = sv.since(0, "error")
        check("no op binary: an error event says so and the mode is replay",
              sv.state()["mode"] == "replay" and errors and "op" in errors[0]["message"], errors)
        m = sv.mark()
        sv.change("Mila", "Barbie doll")
        sv.wait_type("run_started", m, 10)
        sv.change("Sam", "toy dog", "Mila", "another toy")
        second = sv.wait_type("run_started", m, 10, count=2)
        overlap = not sv.since(m, "batch_finished")
        ign = sv.since(m, "change_ignored")
        done = sv.wait_type("batch_finished", m, 40, count=2)
        starts = sv.since(m, "run_started")
        check("a new batch starts while an earlier one is still running (b1 and b2 overlap, both replay)",
              second and overlap and done and [e["batch_id"] for e in starts] == ["b1", "b2"]
              and all(e["mode"] == "replay" for e in starts) and len(pickups(sv.state())) == 2
              and sv.state()["keys"]["locked"] is True, starts)
        check("2b. a change for a kid whose run is still working gives change_ignored, the run goes on",
              len(ign) == 1 and ign[0]["kid_id"] == 7 and "working" in ign[0]["reason"]
              and ign[0]["wanted"] == "another toy" and kid(sv.state(), "Mila")["wanted"] == "Barbie doll"
              and len(sv.since(m, "run_started")) == 2, ign)
        m = sv.mark()
        sv.change("Leo", "hang toy")
        done = sv.wait_type("batch_finished", m, 30)
        fin = sv.since(m, "run_finished")
        leo = kid(sv.state(), "Leo")
        left = subprocess.run(["pgrep", "-f", "tests.b_stub_run --run-id"], capture_output=True, text=True).stdout.split()
        check("a run that never ends is killed after the time limit: failed, kid unresolved, process gone",
              done and fin and fin[0]["outcome"] == "failed" and leo["status"] == "unresolved" and leo["note"]
              and not left and any("too long" in e["message"] for e in sv.since(m, "error")), (fin, left))


def main():
    phase_a()
    phase_b()
    phase_c()
    names_ok = set(contract_events.SECRET_NAMES) >= {"XAI_API_KEY"}
    failed = RESULTS.count(False)
    print(f"\n{len(RESULTS) - failed} passed, {failed} failed" + ("" if names_ok else " (SECRET_NAMES looks wrong)"))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
