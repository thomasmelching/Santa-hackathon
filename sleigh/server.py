"""Sleigh server: owns the state, flies the sleigh, watches the kids list, runs the elves, streams events.

Run (from the sleigh folder):
    .venv/bin/uvicorn server:app --port 8080

Env:  ELF_MODE      live | test | replay   (default: live when OP_ENV_ID is set, else test)
      OP_ENV_ID     1Password Environment id (not a secret); live runs go through `op run`
      SLEIGH_SPEED  sleigh-minutes per real second (default 0.15)
      ELF_RUN_MODULE / ELF_UNLOCK_MODULE   module names of the run and the unlock (tests swap them)
      OP_BIN        the 1Password CLI to call (default `op`; tests swap it)
      ELF_DEBUG=1   show the stderr of the runs in this terminal
      ELF_RUN_TIMEOUT_S   seconds before a run is killed (default 180; tests shorten it)

The server never holds a key. Names, events and rules are the ones in CONTRACT.md.
"""
import asyncio
import collections
import json
import os
import shutil
import signal
import sys
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from elves import checks, events

# The server never holds a key: drop every secret name from our own environment, first thing.
for _name in events.SECRET_NAMES:
    os.environ.pop(_name, None)

ROOT = Path(__file__).resolve().parent
DATA = checks.DATA
WEB = ROOT / "web"
PY = str(ROOT / ".venv" / "bin" / "python")           # absolute; the symlink itself is not resolved
RUN_MODULE = os.environ.get("ELF_RUN_MODULE") or "elves.run"
UNLOCK_MODULE = os.environ.get("ELF_UNLOCK_MODULE") or "elves.unlock"
OP_ENV_ID = os.environ.get("OP_ENV_ID", "")
OP_BIN = os.environ.get("OP_BIN") or "op"

TICK_S = 0.1              # clock loop
SNAPSHOT_S = 0.25         # state.json at least this often
STATE_EVENT_S = 0.5       # `state` over SSE this often
MONITOR_S = 0.5           # how often the kids list is read
BATCH_WAIT_S = 1.0        # after the first change, wait this long for more before starting the batch
UNLOCK_TIMEOUT_S = 120    # waiting for the fingerprint
RUN_TIMEOUT_S = float(os.environ.get("ELF_RUN_TIMEOUT_S") or 180)   # a run still alive after this is killed
SPEED_MIN, SPEED_MAX = 0.01, 100.0
FIRST_PICKUP_ID = 101
LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}
# A run may not speak for the server: lines of these types from a run are dropped.
SERVER_ONLY_TYPES = {
    "state", "change_detected", "change_ignored", "batch_started", "auth_requested", "auth_ok", "auth_failed",
    "run_started", "keys_held", "route_updated", "route_update_refused", "fallback", "run_finished",
    "batch_finished", "pickup_done", "delivered", "night_over", "reset",
}


def pick_mode():
    """(mode, problem). Live needs OP_ENV_ID and the op binary; without them we use saved results."""
    mode = (os.environ.get("ELF_MODE") or "").strip().lower()
    if mode not in ("live", "test", "replay"):
        mode = "live" if OP_ENV_ID else "test"
    if mode == "live" and not OP_ENV_ID:
        return "replay", "Live mode needs OP_ENV_ID. Using saved results (replay) instead."
    if mode == "live" and not shutil.which(OP_BIN):
        return "replay", "The 1Password CLI (op) was not found. Using saved results (replay) instead."
    return mode, ""


MODE, MODE_PROBLEM = pick_mode()

S: dict = {}            # the state, exactly the CONTRACT.md shape
X: dict = {}            # the server's own bookkeeping, never sent out
RING: collections.deque = collections.deque(maxlen=500)   # last non-state events, replayed to new dashboards
SUBSCRIBERS: set = set()
ROUTE_LOCK = asyncio.Lock()


# ---------- events out ----------

def send(event):
    """Give one event to every open dashboard. Everything but `state` is also kept for late joiners."""
    if event.get("type") != "state":
        RING.append(event)
    for q in list(SUBSCRIBERS):
        q.put_nowait(event)


def emit(type_, **fields):
    send({"type": type_, "ts": time.time(), **fields})


def snapshot():
    sleigh = S["sleigh"]
    return {
        "clock": round(S["clock"], 2), "running": S["running"], "speed": S["speed"], "mode": S["mode"],
        "sleigh": {"lat": round(sleigh["lat"], 5), "lng": round(sleigh["lng"], 5),
                   "next_stop_id": sleigh["next_stop_id"]},
        "stops": S["stops"], "keys": S["keys"], "runs": S["runs"],
        "secrets_seen_by_model": S["secrets_seen_by_model"],
    }


def write_json(path, obj, indent=None):
    """Atomic: write a temp file next to it, then rename."""
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=indent))
    tmp.replace(path)


def write_state():
    write_json(DATA / "state.json", snapshot())
    X["written_at"] = time.monotonic()


def publish():
    """After any change: fresh state.json for the runs and a fresh `state` for the dashboards."""
    write_state()
    send({"type": "state", "ts": time.time(), **snapshot()})
    X["state_sent_at"] = time.monotonic()


# ---------- state ----------

def env_speed():
    try:
        speed = float(os.environ.get("SLEIGH_SPEED", "0.15"))
    except ValueError:
        speed = 0.15
    return speed if speed > 0 else 0.15


def seed_path():
    own = DATA / "kids.seed.json"          # a test data folder may bring its own seed
    return own if own.exists() else ROOT / "data" / "kids.seed.json"


def reset_state():
    """Back to the seed list: fresh kids.json, sleigh at the start, clock 0, nothing running."""
    DATA.mkdir(parents=True, exist_ok=True)
    seed = json.loads(seed_path().read_text())
    write_json(DATA / "kids.json", seed, indent=1)
    stops = [{"id": int(k["id"]), "kind": "kid", "kid": k["kid"], "address": k["address"],
              "lat": k["lat"], "lng": k["lng"], "packed": k["packed"], "was_packed": None,
              "wanted": k["wanted"], "status": "planned", "eta": 0.0, "note": ""} for k in seed["stops"]]
    S.clear()
    S.update({
        "clock": 0.0, "running": False, "speed": env_speed(), "mode": MODE,
        "sleigh": {"lat": seed["start"]["lat"], "lng": seed["start"]["lng"], "next_stop_id": None},
        "stops": stops, "keys": {"locked": True, "holders": []}, "runs": [], "secrets_seen_by_model": 0,
    })
    X.update({
        "seen": {s["id"]: s["wanted"] for s in stops},   # the `wanted` the monitor last saw, per kid
        "pending": None,            # changes waiting to become a batch: {batch_id, kid_ids, at}
        "working": set(),           # kid ids with a batch or run in progress
        "unlocked": set(),          # batch ids whose keys are unlocked right now
        "dwell_stop": None, "dwell_left": 0.0,   # the stop the sleigh is standing at, minutes still to wait
        "next_batch": 1, "next_run": 1, "next_pickup": FIRST_PICKUP_ID,
        "night_over": False,
    })
    X.setdefault("tasks", set())
    X.setdefault("stopping", False)
    refresh_etas()
    write_state()


def unfinished():
    return [s for s in S["stops"] if s["status"] not in checks.FINISHED]


def refresh_etas():
    """ETAs for every stop still to come. While standing at a stop, the rest wait for the remaining dwell."""
    todo = unfinished()
    clock = S["clock"]
    if todo and X["dwell_stop"] == todo[0]["id"]:
        clock -= checks.dwell_min(todo[0]) - X["dwell_left"]     # the moment the sleigh arrived there
    checks.recompute_etas({"sleigh": S["sleigh"], "clock": clock, "stops": S["stops"]})
    S["sleigh"]["next_stop_id"] = todo[0]["id"] if todo else None


# ---------- sleigh clock ----------

def finish_stop(stop):
    """The sleigh has waited long enough here: deliver the gift or load the pickup."""
    if stop["kind"] == "pickup":
        stop["status"] = "done"
        emit("pickup_done", stop_id=stop["id"], for_kid=stop["for_kid"], product=stop["product"],
             store=stop["store"])
        return
    # Right toy: no open change. Either nothing changed, or a pickup was added for the new wish.
    same = str(stop["packed"]).casefold() == str(stop["wanted"]).casefold()
    right = stop["status"] == "resolved" or (stop["status"] == "planned" and same)
    stop["status"] = "delivered"
    stop["right_toy"] = right
    emit("delivered", stop_id=stop["id"], kid=stop["kid"], gift=stop["packed"], right_toy=right)


def advance(minutes):
    """Move the sleigh forward by this many sleigh-minutes: fly to the next stop, wait there, finish it."""
    while minutes > 1e-9:
        todo = unfinished()
        if not todo:
            break
        nxt = todo[0]
        if X["dwell_stop"] == nxt["id"]:                       # standing at the stop
            used = min(minutes, X["dwell_left"])
            X["dwell_left"] -= used
            S["clock"] += used
            minutes -= used
            if X["dwell_left"] <= 1e-9:
                X["dwell_stop"] = None
                finish_stop(nxt)
            continue
        X["dwell_stop"] = None                                 # (a pickup was put in front: take off again)
        need = checks.travel_min(S["sleigh"], nxt)
        if need <= minutes:                                    # arrives within this tick
            S["sleigh"]["lat"], S["sleigh"]["lng"] = nxt["lat"], nxt["lng"]
            S["clock"] += need
            minutes -= need
            X["dwell_stop"], X["dwell_left"] = nxt["id"], checks.dwell_min(nxt)
        else:                                                  # straight line towards it
            part = minutes / need
            S["sleigh"]["lat"] += (nxt["lat"] - S["sleigh"]["lat"]) * part
            S["sleigh"]["lng"] += (nxt["lng"] - S["sleigh"]["lng"]) * part
            S["clock"] += minutes
            minutes = 0
    refresh_etas()
    if not unfinished() and not X["night_over"]:
        X["night_over"] = True
        S["running"] = False
        kids = [s for s in S["stops"] if s["kind"] == "kid"]
        emit("night_over", right_toys=sum(1 for k in kids if k.get("right_toy")), total=len(kids))
        publish()


async def clock_loop():
    last = time.monotonic()
    while True:
        await asyncio.sleep(TICK_S)
        now = time.monotonic()
        dt, last = now - last, now
        try:
            if S["running"]:
                if unfinished():
                    advance(dt * S["speed"])
                else:
                    S["running"] = False
            if now - X["written_at"] >= SNAPSHOT_S:
                write_state()
            if now - X["state_sent_at"] >= STATE_EVENT_S:
                send({"type": "state", "ts": time.time(), **snapshot()})
                X["state_sent_at"] = now
        except Exception as e:      # the clock must never stop
            emit("error", message=f"clock problem ({type(e).__name__})")


# ---------- monitor: notices changes in data/kids.json by itself ----------

def ignore_change(kid, wanted, reason):
    emit("change_ignored", kid_id=kid["id"], kid=kid["kid"], wanted=wanted, reason=reason)


def check_kids_list():
    """Compare each kid's `wanted` in kids.json with what we last saw. Start a batch when the window closes."""
    try:
        rows = json.loads((DATA / "kids.json").read_text())["stops"]
    except (OSError, ValueError, KeyError, TypeError):
        rows = []                                   # missing or half-written: look again next tick
    changed = False
    for row in rows if isinstance(rows, list) else []:
        try:
            kid_id, wanted = int(row["id"]), str(row["wanted"]).strip()
        except (KeyError, TypeError, ValueError):
            continue
        if kid_id not in X["seen"] or X["seen"][kid_id] == wanted:
            continue
        X["seen"][kid_id] = wanted
        kid = checks.find_kid(S, kid_id)
        if not kid:
            continue
        pending = X["pending"]
        if kid["status"] == "delivered":
            ignore_change(kid, wanted, "Santa already delivered to this kid")
        elif kid_id in X["working"]:
            ignore_change(kid, wanted, "a run is already working on that kid")
        elif not wanted:
            ignore_change(kid, wanted, "the wish is empty")
        elif wanted.casefold() == str(kid["packed"]).casefold():
            # Changed back to the toy Santa already has for this kid: nothing to search for.
            kid["wanted"], kid["note"] = wanted, ""
            if kid["status"] != "resolved":
                kid["status"] = "planned"
            if pending and kid_id in pending["kid_ids"]:
                pending["kid_ids"].remove(kid_id)
            ignore_change(kid, wanted, "that toy is already planned for this kid")
            changed = True
        else:
            if not pending:
                pending = X["pending"] = {"batch_id": f"b{X['next_batch']}", "kid_ids": [], "at": time.monotonic()}
                X["next_batch"] += 1
            if kid_id not in pending["kid_ids"]:
                pending["kid_ids"].append(kid_id)
            kid.update(status="changed", wanted=wanted, note="")
            emit("change_detected", kid_id=kid_id, kid=kid["kid"], packed=kid["packed"], wanted=wanted,
                 batch_id=pending["batch_id"])
            changed = True
    pending = X["pending"]
    if pending and time.monotonic() - pending["at"] >= BATCH_WAIT_S:
        X["pending"] = None
        if pending["kid_ids"]:
            X["working"].update(pending["kid_ids"])
            keep_task(run_batch(pending["batch_id"], pending["kid_ids"]))
    if changed:
        publish()


async def monitor_loop():
    while True:
        await asyncio.sleep(MONITOR_S)
        try:
            check_kids_list()
        except Exception as e:      # the monitor must never stop
            emit("error", message=f"monitor problem ({type(e).__name__})")


def keep_task(coro):
    """asyncio holds tasks weakly; keep a reference until the task is done."""
    task = asyncio.create_task(coro)
    X["tasks"].add(task)
    task.add_done_callback(X["tasks"].discard)
    return task


# ---------- batch: one unlock, then one run per change, side by side ----------

def child_env():
    env = {k: v for k, v in os.environ.items() if k not in events.SECRET_NAMES}
    env["PYTHONUNBUFFERED"] = "1"
    return env


def command(module, args, live):
    cmd = [PY, "-m", module, *args]
    if live:        # the only way a key ever reaches a child
        # --no-masking: op's masking replaces any output text equal to a secret value, and one
        # secret in the Environment is three digits long, so it corrupts timestamps and zip codes
        # in the event lines. events.emit already withholds any line that contains a real secret.
        cmd = [OP_BIN, "run", "--environment", OP_ENV_ID, "--no-masking", "--", *cmd]
    return cmd


async def stop_process(proc):
    if proc.returncode is not None:
        return
    try:
        proc.terminate()
        await asyncio.wait_for(proc.wait(), 2)
    except (asyncio.TimeoutError, ProcessLookupError):
        try:
            proc.kill()
        except ProcessLookupError:
            pass


async def unlock():
    """Live mode only: one `op run` for the whole batch. This is where the fingerprint prompt appears.
    Returns (True, key names) or (False, reason)."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *command(UNLOCK_MODULE, [], live=True), cwd=ROOT, env=child_env(),
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL)
    except OSError:
        return False, "the 1Password CLI could not be started"
    try:
        out, _ = await asyncio.wait_for(proc.communicate(), UNLOCK_TIMEOUT_S)
    except asyncio.TimeoutError:
        return False, "nobody touched the fingerprint reader in time"
    finally:
        await stop_process(proc)
    for line in out.decode(errors="replace").splitlines():
        try:
            ev = json.loads(line)
        except ValueError:
            continue
        if not isinstance(ev, dict):
            continue
        if ev.get("type") == "auth_ok" and proc.returncode == 0:
            keys = ev.get("keys") if isinstance(ev.get("keys"), list) else []
            return True, [k for k in keys if k in events.SECRET_NAMES]      # names only, never values
        if ev.get("type") == "auth_failed":
            return False, str(ev.get("reason") or "the keys stayed locked")[:200]
    return False, "the keys stayed locked"


async def run_batch(batch_id, kid_ids):
    mode = S["mode"]
    emit("batch_started", batch_id=batch_id, kid_ids=kid_ids)
    unlock_failed = False
    if mode == "live":
        n = len(kid_ids)
        emit("auth_requested", batch_id=batch_id,
             message=f"Santa, one fingerprint unlocks the keys for {n} change{'s' if n != 1 else ''}.")
        ok, info = await unlock()
        if ok:
            emit("auth_ok", batch_id=batch_id, keys=info, simulated=False)
        else:
            emit("auth_failed", batch_id=batch_id, reason=info)
            unlock_failed, mode = True, "replay"
    else:
        emit("auth_requested", batch_id=batch_id, message=f"{mode.capitalize()} mode: no keys needed, no fingerprint.")
        emit("auth_ok", batch_id=batch_id, keys=[], simulated=True)
    if not unlock_failed:
        X["unlocked"].add(batch_id)
        S["keys"]["locked"] = False

    runs = []
    for kid_id in kid_ids:
        kid = checks.find_kid(S, kid_id)
        run = {"run_id": f"r{X['next_run']}", "batch_id": batch_id, "kid_id": kid_id, "kid": kid["kid"],
               "wanted": kid["wanted"], "mode": mode, "status": "running"}
        X["next_run"] += 1
        S["runs"].append(run)
        runs.append(run)
        emit("run_started", run_id=run["run_id"], batch_id=batch_id, kid_id=kid_id, kid=kid["kid"],
             packed=kid["packed"], wanted=kid["wanted"], mode=mode)
        if unlock_failed:
            emit("fallback", run_id=run["run_id"], kid_id=kid_id,
                 message="The keys stayed locked. Using the saved results of an earlier run.")
    publish()
    try:
        await asyncio.gather(*(run_change(run) for run in runs))      # all together
    finally:
        X["unlocked"].discard(batch_id)
        S["keys"]["locked"] = not X["unlocked"]
    emit("batch_finished", batch_id=batch_id)
    publish()


async def run_change(run):
    """One change from start to outcome. A live run that fails is done again from saved results."""
    try:
        done = await run_process(run)
        if not done and run["mode"] == "live":
            emit("fallback", run_id=run["run_id"], kid_id=run["kid_id"],
                 message="The live run did not finish. Using the saved results of an earlier run.")
            run["mode"] = "replay"
            publish()
            done = await run_process(run)
    except asyncio.CancelledError:
        raise
    except Exception as e:
        emit("error", message=f"run {run['run_id']} broke ({type(e).__name__})")
        done = run["status"] != "running"
    finally:
        X["working"].discard(run["kid_id"])
    if not done:
        kid = checks.find_kid(S, run["kid_id"])
        if kid and kid["status"] == "changed":
            kid.update(status="unresolved", note="The elves could not finish the search")
        finish_run(run, "failed")
    publish()


def finish_run(run, outcome):
    run["status"] = outcome
    emit("run_finished", run_id=run["run_id"], kid_id=run["kid_id"], outcome=outcome, mode=run["mode"])


async def run_process(run):
    """Start one run, relay its JSON lines, act on the ones that matter. True when it reached an outcome."""
    live = run["mode"] == "live"
    run_id, kid_id = run["run_id"], run["kid_id"]
    args = ["--run-id", run_id, "--kid-id", str(kid_id), "--mode", run["mode"]]
    try:
        proc = await asyncio.create_subprocess_exec(
            *command(RUN_MODULE, args, live), cwd=ROOT, env=child_env(), limit=8 * 1024 * 1024,
            stdout=asyncio.subprocess.PIPE,
            stderr=None if os.environ.get("ELF_DEBUG") else asyncio.subprocess.DEVNULL)
    except OSError:
        emit("error", message=f"run {run_id} could not be started")
        return False
    if live:
        S["keys"]["holders"].append(run_id)
        emit("keys_held", run_id=run_id, held=True)
        publish()

    async def relay():
        while True:
            try:
                raw = await proc.stdout.readline()
            except ValueError:          # a line longer than the limit: skip it
                continue
            if not raw:
                return
            try:
                ev = json.loads(raw.decode(errors="replace"))
            except ValueError:
                continue                # not JSON (op's own output, stray prints): never forwarded
            if not isinstance(ev, dict) or not isinstance(ev.get("type"), str):
                continue
            if ev["type"] in SERVER_ONLY_TYPES:
                continue                # a run cannot speak for the server
            # Only events for this run's own kid are trusted. Missing ids are filled in.
            if ev.get("run_id") is None:
                ev["run_id"] = run_id
            if ev.get("kid_id") is None:
                ev["kid_id"] = kid_id
            if str(ev["run_id"]) != run_id or str(ev["kid_id"]) != str(kid_id):
                continue
            send(ev)                    # rebroadcast unchanged
            kind = ev["type"]
            if kind == "pick" and run["status"] == "running":
                await apply_pick(run, ev)
            elif kind == "no_store" and run["status"] == "running":
                kid = checks.find_kid(S, kid_id)
                if kid and kid["status"] == "changed":
                    kid.update(status="unresolved", note=str(ev.get("reason") or "No store passed the checks")[:300])
                finish_run(run, "no_store")
                publish()
            elif kind == "secrets_check":
                try:
                    S["secrets_seen_by_model"] += max(0, int(ev.get("seen_by_model") or 0))
                except (TypeError, ValueError):
                    pass
            elif kind == "run_done":
                return                  # always the last line; `failed` shows as no outcome reached

    try:
        await asyncio.wait_for(relay(), RUN_TIMEOUT_S)
        await asyncio.wait_for(proc.wait(), 5)
    except asyncio.TimeoutError:
        if run["status"] == "running":
            emit("error", message=f"run {run_id} took too long and was stopped")
    finally:
        await stop_process(proc)
    if live:
        if run_id in S["keys"]["holders"]:
            S["keys"]["holders"].remove(run_id)
        emit("keys_held", run_id=run_id, held=False)
        publish()
    return run["status"] != "running"


# ---------- route update: one at a time, in the order the picks arrive ----------

async def apply_pick(run, pick):
    async with ROUTE_LOCK:
        run_id, kid_id = run["run_id"], run["kid_id"]
        kid = checks.find_kid(S, kid_id)

        def refuse(reason):
            emit("route_update_refused", run_id=run_id, kid_id=kid_id, reason=reason)
            if kid and kid["status"] == "changed":
                kid.update(status="unresolved", note=reason)
            finish_run(run, "no_store")
            publish()

        store, product = str(pick.get("store") or "").strip(), str(pick.get("product") or "").strip()
        try:
            lat, lng = float(pick["lat"]), float(pick["lng"])
        except (KeyError, TypeError, ValueError):
            return refuse("the pick has no place on the map")
        if not store or not product:
            return refuse("the pick has no store or no product")
        if not checks.in_sf(lat, lng):
            return refuse("store is outside San Francisco")
        # An earlier pickup for this kid that the sleigh has not reached yet is for an older wish: it goes.
        old = [s["id"] for s in S["stops"]
               if s["kind"] == "pickup" and s["for_kid_id"] == kid_id and s["status"] == "pending"]
        stops = [s for s in S["stops"] if s["id"] not in old]
        plan = checks.plan_insertion({**S, "stops": stops}, kid_id, lat, lng)
        if not plan["ok"]:
            return refuse(plan["reason"])

        new_id = X["next_pickup"]
        X["next_pickup"] += 1
        address = str(pick.get("address") or "")
        price, url = str(pick.get("price") or ""), str(pick.get("url") or "")
        before = plan["insert_before_stop_id"]
        at = next(i for i, s in enumerate(stops) if s["id"] == before)
        stops.insert(at, {"id": new_id, "kind": "pickup", "for_kid_id": kid_id, "for_kid": kid["kid"],
                          "store": store, "address": address, "lat": lat, "lng": lng, "product": product,
                          "price": price, "url": url, "status": "pending", "eta": 0.0})
        S["stops"] = stops
        was = kid["was_packed"] if (old and kid["was_packed"]) else kid["packed"]
        kid.update(status="resolved", was_packed=was, packed=product, note=f"Pick up at {store}")
        refresh_etas()      # if the sleigh was flying to `before`, it now turns towards the pickup
        emit("route_updated", run_id=run_id, kid_id=kid_id, kid=kid["kid"], new_stop_id=new_id, store=store,
             address=address, product=product, price=price, url=url, insert_before_stop_id=before,
             added_min=plan["added_min"], reason=str(pick.get("reason") or ""))
        finish_run(run, "resolved")
        publish()


# ---------- start, stop, reset ----------

async def stop_batches():
    """Cancel every batch and run in progress (their processes are stopped on the way out)."""
    current = asyncio.current_task()
    tasks = [t for t in X.get("tasks", ()) if t is not current]
    for t in tasks:
        t.cancel()
    await asyncio.gather(*tasks, return_exceptions=True)


async def reset():
    await stop_batches()
    reset_state()
    RING.clear()
    emit("reset")
    if MODE_PROBLEM:
        emit("error", message=MODE_PROBLEM)
    publish()


def stop_streams_on_exit():
    """Ctrl+C: end the open SSE streams first, or uvicorn waits for the dashboards to go away."""
    for sig in (signal.SIGINT, signal.SIGTERM):
        old = signal.getsignal(sig)

        def handler(signum, frame, old=old):
            X["stopping"] = True
            if callable(old):
                old(signum, frame)
        try:
            signal.signal(sig, handler)
        except ValueError:      # not the main thread
            pass


@asynccontextmanager
async def lifespan(_app):
    reset_state()
    if MODE_PROBLEM:
        emit("error", message=MODE_PROBLEM)
    publish()
    stop_streams_on_exit()
    loops = [asyncio.create_task(clock_loop()), asyncio.create_task(monitor_loop())]
    port = sys.argv[sys.argv.index("--port") + 1] if "--port" in sys.argv[:-1] else "8000"
    print(f"Sleigh server: mode {MODE}. Dashboard: http://127.0.0.1:{port}/"
          + (f"  ({MODE_PROBLEM})" if MODE_PROBLEM else ""), flush=True)
    yield
    X["stopping"] = True
    for t in loops:
        t.cancel()
    await stop_batches()


app = FastAPI(lifespan=lifespan)
WEB.mkdir(exist_ok=True)
app.mount("/web", StaticFiles(directory=WEB), name="web")


# ---------- HTTP ----------

@app.get("/")
async def index():
    page = WEB / "index.html"
    if page.exists():
        return FileResponse(page, headers={"Cache-Control": "no-store"})
    return HTMLResponse("<p>Sleigh server is running. The dashboard (web/index.html) is not there yet. "
                        "See <a href='/api/state'>/api/state</a>.</p>")


@app.get("/api/state")
async def get_state():
    return JSONResponse(snapshot(), headers={"Cache-Control": "no-store"})


@app.get("/api/events")
async def get_events(req: Request):
    q: asyncio.Queue = asyncio.Queue()
    SUBSCRIBERS.add(q)
    first = [*RING, {"type": "state", "ts": time.time(), **snapshot()}]

    async def stream():
        try:
            for ev in first:
                yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
            quiet = 0
            while not X["stopping"] and not await req.is_disconnected():
                try:
                    ev = await asyncio.wait_for(q.get(), 1.0)
                    yield f"data: {json.dumps(ev, ensure_ascii=False)}\n\n"
                    quiet = 0
                except asyncio.TimeoutError:
                    quiet += 1
                    if quiet % 15 == 0:
                        yield ": ping\n\n"
        finally:
            SUBSCRIBERS.discard(q)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _host(value):
    """`127.0.0.1:8787` -> `127.0.0.1`, `[::1]:8787` -> `::1`."""
    value = (value or "").strip()
    if value.startswith("["):
        return value[1:].split("]", 1)[0]
    return value.rsplit(":", 1)[0] if ":" in value else value


@app.post("/api/control")
async def control(req: Request):
    # Start, pause and reset only from the demo laptop itself.
    refused = JSONResponse({"ok": False, "error": "controls are local-only"}, status_code=403)
    if not req.client or req.client.host not in LOCAL_HOSTS:
        return refused
    # Fixed allowlist for Host and Origin: a web page elsewhere cannot press the buttons.
    origin = req.headers.get("origin")
    if _host(req.headers.get("host")) not in LOCAL_HOSTS:
        return refused
    if origin and _host(origin.split("://", 1)[-1]) not in LOCAL_HOSTS:
        return refused
    if not req.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"ok": False, "error": "JSON only"}, status_code=415)
    try:
        body = await req.json()
        action = body.get("action") if isinstance(body, dict) else None
    except ValueError:
        return JSONResponse({"ok": False, "error": "bad JSON"}, status_code=400)
    if action == "start":
        S["running"] = bool(unfinished())
    elif action == "pause":
        S["running"] = False
    elif action == "reset":
        await reset()
    elif action in ("faster", "slower"):
        S["speed"] = round(min(SPEED_MAX, max(SPEED_MIN, S["speed"] * (2 if action == "faster" else 0.5))), 4)
    else:
        return JSONResponse({"ok": False, "error": "unknown action"}, status_code=400)
    publish()
    return {"ok": True, "running": S["running"], "speed": S["speed"]}
