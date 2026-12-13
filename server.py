"""Elf Dispatch server: owns the sleigh state, watches the mailbox, runs the elf, streams events.

Run:  .venv/bin/uvicorn server:app --port 8000
Env:  OP_ENV_ID=<1Password Environment id>  -> elf runs under `op run` (Touch ID, real Grok)
      OP_ENV_FILE=op-refs.env               -> same, using op:// references to a normal 1Password item
      ELF_MODE=scripted                     -> no op, no Grok: fixed tool order (fallback)
      SLEIGH_SPEED=0.4                      -> sleigh minutes per real second
The server process itself never holds XAI_API_KEY.
"""
import asyncio
import fcntl
import json
import os
import re
import sys
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
WEB = ROOT / "web"
OP_ENV_ID = os.environ.get("OP_ENV_ID", "")
OP_ENV_FILE = os.environ.get("OP_ENV_FILE", "")  # file of op:// references (no secrets); works with op < 2.41
SECRET_KEYS = ("XAI_API_KEY", "OP_SERVICE_ACCOUNT_TOKEN", "FAKESTORE_PASSWORD")

app = FastAPI()
app.mount("/assets", StaticFiles(directory=WEB / "assets"), name="assets")
subscribers: set[asyncio.Queue] = set()
feed: list[dict] = []  # replay for late-joining dashboards
S: dict = {}


def mode():
    if os.environ.get("ELF_MODE") == "scripted" or not (OP_ENV_ID or OP_ENV_FILE):
        return "scripted"
    return "live"


def reset():
    route = json.loads((DATA / "route.json").read_text())
    shops = json.loads((DATA / "shops.json").read_text())
    mps = route["minutes_per_stop"]
    S.clear()
    S.update({
        "clock": 0.0, "running": False, "speed": float(os.environ.get("SLEIGH_SPEED", "0.4")),
        "workshop": route["workshop"],
        "shops": [{"id": s["id"], "name": s["name"], "x": s["x"], "y": s["y"], "district": d["name"]}
                  for d in shops["districts"] for s in d["shops"]],
        "stops": [{**s, "eta": (i + 1) * mps, "status": "planned", "wish": None, "note": None,
                   "delivered_gift": None, "happy": None} for i, s in enumerate(route["stops"])],
        "couriers": [], "busy": False, "mode": mode(),
    })
    feed.clear()
    (DATA / "mailbox.json").write_text(json.dumps({"letters": []}, indent=2))
    write_state()


def write_state():
    tmp = DATA / "state.json.tmp"
    tmp.write_text(json.dumps({k: S[k] for k in ("clock", "stops")}))
    tmp.replace(DATA / "state.json")


def stop(child_or_id):
    for s in S["stops"]:
        if s["id"] == child_or_id or s["child"].lower() == str(child_or_id).strip().lower():
            return s
    return None


def sleigh_pos():
    pts = [S["workshop"]] + S["stops"]
    mps = S["stops"][0]["eta"]
    seg = min(int(S["clock"] // mps), len(pts) - 2)
    f = min(1.0, (S["clock"] - seg * mps) / mps)
    a, b = pts[seg], pts[seg + 1]
    return {"x": a["x"] + (b["x"] - a["x"]) * f, "y": a["y"] + (b["y"] - a["y"]) * f}


def snapshot():
    happy = sum(1 for s in S["stops"] if s["happy"])
    couriers = []
    for c in S["couriers"]:
        span = max(0.01, c["ready_at"] - c["start"])
        f = max(0.0, min(1.0, (S["clock"] - c["start"]) / span))
        couriers.append({**c, "x": c["from"]["x"] + (c["to"]["x"] - c["from"]["x"]) * f,
                         "y": c["from"]["y"] + (c["to"]["y"] - c["from"]["y"]) * f, "progress": f})
    return {"type": "state", "clock": round(S["clock"], 2), "running": S["running"], "speed": S["speed"],
            "stops": S["stops"], "sleigh": sleigh_pos(), "shops": S["shops"], "workshop": S["workshop"],
            "couriers": couriers, "happiness": happy, "total": len(S["stops"]), "busy": S["busy"],
            "mode": S["mode"]}


KEY_SHAPE = re.compile(r"xai-[A-Za-z0-9_-]{16,}")  # xAI keys; the server never holds the real value


def scrub(ev):
    """Last line of defence before anything reaches a screen. `op run` already masks the key in the
    elf's output; this also redacts anything shaped like an xAI key or equal to a known secret.
    It redacts the matching text only: withholding whole events would let a letter containing
    key-shaped text freeze the dashboard, because state snapshots carry the letter's wish."""
    secrets = sorted((v for v in (os.environ.get(k) for k in SECRET_KEYS) if v), key=len, reverse=True)

    def leaks(txt):
        return KEY_SHAPE.search(txt) or any(v in txt or json.dumps(v)[1:-1] in txt for v in secrets)

    if not leaks(json.dumps(ev)):
        return ev

    def clean(x):
        if isinstance(x, str):
            for v in secrets:  # exact secrets first, longest first, then anything key-shaped
                x = x.replace(v, "[redacted]")
            return KEY_SHAPE.sub("[redacted]", x)
        if isinstance(x, dict):
            return {clean(k) if isinstance(k, str) else k: clean(v) for k, v in x.items()}
        if isinstance(x, (list, tuple)):
            return [clean(v) for v in x]
        return x

    out = clean(ev)
    if leaks(json.dumps(out)):  # fail closed if redaction missed anything
        return {"type": "error", "message": "event withheld: it looked like it contained a secret", "ts": time.time()}
    return out


async def broadcast(ev):
    ev = scrub(ev)
    if ev.get("type") != "state":
        feed.append(ev)
        del feed[:-300]
    for q in list(subscribers):
        q.put_nowait(ev)


# ---------- sleigh clock ----------

async def ticker():
    last = time.monotonic()
    while True:
        await asyncio.sleep(0.25)
        now = time.monotonic()
        dt, last = now - last, now
        if S["running"]:
            S["clock"] += dt * S["speed"]
            for s in S["stops"]:
                if s["status"] in ("delivered",) or s["eta"] > S["clock"]:
                    continue
                # handoff: courier meets the sleigh here
                for c in S["couriers"]:
                    if c["meet_stop_id"] == s["id"] and not c["done"]:
                        c["done"] = True
                        tgt = stop(c["stop_id"])
                        tgt["gift"] = c["new_gift"]
                        await broadcast({"type": "handoff", "child": tgt["child"], "gift": c["new_gift"],
                                         "at_stop": s["id"], "at_child": s["child"], "ts": time.time()})
                wanted = s["wish"] or s["gift"]
                s["delivered_gift"] = s["gift"]
                s["happy"] = s["gift"] == wanted
                s["status"] = "delivered"
                await broadcast({"type": "delivered", "child": s["child"], "gift": s["gift"],
                                 "happy": s["happy"], "ts": time.time()})
            if all(s["status"] == "delivered" for s in S["stops"]):
                S["running"] = False
                await broadcast({"type": "night_over", "happiness": sum(1 for s in S["stops"] if s["happy"]),
                                 "total": len(S["stops"]), "ts": time.time()})
        write_state()
        await broadcast(snapshot())


# ---------- mailbox watcher + elf runner ----------

async def apply(ev, ctx):
    t = ev.get("type")
    if t == "route_updated" and str(ev.get("child", "")).lower() != ctx["child"].lower():
        return False  # the elf may only change the letter-writer's present
    if t == "route_updated":
        if ctx["fixed"]:
            return False  # one courier per letter
        ctx["fixed"] = True
        s = stop(ev["stop_id"])
        meet = stop(ev["meet_stop_id"])
        shop = next(x for x in S["shops"] if x["id"] == ev["shop_id"])
        s["status"], s["note"] = "fixed", f"🛷 {ev['new_gift']} via courier → stop {ev['meet_stop_id']}"
        s["wish"] = ev["new_gift"]  # the letter is now fulfilled by this exact product
        S["couriers"].append({"id": uuid.uuid4().hex[:6], "stop_id": s["id"], "meet_stop_id": meet["id"],
                              "new_gift": ev["new_gift"], "shop": ev["shop"], "start": S["clock"],
                              "ready_at": S["clock"] + ev["courier_min"], "from": {"x": shop["x"], "y": shop["y"]},
                              "to": {"x": meet["x"], "y": meet["y"]}, "done": False})
    elif t == "reply":
        ctx["reply"] = ev["message"]
    return True


async def run_elf(child, wish, force_scripted=False):
    use_op = mode() == "live" and not force_scripted
    py = [sys.executable, "-m", "elf.run", child, wish]
    op = ["op", "run", "--environment", OP_ENV_ID, "--"] if OP_ENV_ID else ["op", "run", "--env-file", OP_ENV_FILE, "--"]
    cmd = op + py if use_op else py
    env = {k: v for k, v in os.environ.items() if k not in SECRET_KEYS}
    env["ELF_CHILD"] = child  # tools refuse to act for anyone else
    if not use_op:
        env["ELF_MODE"] = "scripted"
    if use_op:
        await broadcast({"type": "auth_requested", "child": child, "ts": time.time(),
                         "message": "Santa, touch the sleigh's fingerprint reader to unlock your keys."})
    ctx = {"fixed": False, "reply": None, "ok": False, "child": child}
    proc = await asyncio.create_subprocess_exec(*cmd, cwd=ROOT, env=env, stdout=asyncio.subprocess.PIPE,
                                                stderr=asyncio.subprocess.DEVNULL)
    assert proc.stdout
    async for raw in proc.stdout:
        try:
            ev = json.loads(raw.decode())
        except (json.JSONDecodeError, UnicodeDecodeError):
            continue  # op's own output; never forwarded
        if not await apply(ev, ctx):
            continue
        if ev.get("type") == "dispatch_done":
            ctx["ok"] = ev.get("ok", False)
        await broadcast(ev)
    await proc.wait()
    return ctx


async def handle_letter(letter):
    child, wish = letter["child"], letter["wish"]
    s = stop(child)
    await broadcast({"type": "letter", "child": child, "wish": wish, "ts": time.time()})
    if not s:  # never unlock Santa's keys for a name that isn't on the route
        names = ", ".join(x["child"] for x in S["stops"])
        await broadcast({"type": "reply", "child": child, "ts": time.time(),
                         "message": f"No {child} on tonight's route. Children: {names}"})
        return
    child = s["child"]
    if s and s["status"] != "delivered":
        s["wish"], s["status"], s["note"] = wish, "changed", f"✉️ wants: {wish}"
    S["busy"] = True
    try:
        ctx = await run_elf(child, wish)
        if not ctx["fixed"] and not ctx["reply"] and mode() == "live":
            await broadcast({"type": "fallback", "message": "Live elf didn't finish; backup elf taking over.",
                             "ts": time.time()})
            ctx = await run_elf(child, wish, force_scripted=True)
    finally:
        S["busy"] = False
    if s and not ctx["fixed"] and s["status"] == "changed":
        # change not approved / not possible: keep the packed present, show why
        s["wish"], s["status"], s["note"] = None, "planned", f"✉️ {ctx['reply'] or 'no change possible'}"


async def watcher():
    path = DATA / "mailbox.json"
    while True:
        await asyncio.sleep(0.5)
        try:
            box = json.loads(path.read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            continue
        pending = [l for l in box["letters"] if not l.get("processed")]
        if not pending:
            continue
        letter = pending[0]
        letter["processed"] = True
        path.write_text(json.dumps(box, indent=2))
        # handle letters one at a time, awaited: no fire-and-forget task that can be garbage-collected
        try:
            await handle_letter(letter)
        except Exception as e:
            S["busy"] = False
            await broadcast({"type": "error", "message": f"Letter failed ({type(e).__name__})", "ts": time.time()})


BACKGROUND: set = set()
_LOCK = None


def _single_instance():
    """Two servers on one data/ folder steal each other's letters. Refuse to start a second one."""
    global _LOCK
    _LOCK = open(DATA / ".server.lock", "w")
    try:
        fcntl.flock(_LOCK, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Another Elf Dispatch server is already running from this folder. Stop it first "
                         "(lsof -nP -iTCP -sTCP:LISTEN | grep python), then start again.")


@app.on_event("startup")
async def startup():
    _single_instance()
    reset()
    # keep strong references: asyncio holds tasks weakly, and a GC'd watcher silently stops reading letters
    BACKGROUND.update({asyncio.create_task(ticker()), asyncio.create_task(watcher())})


@app.on_event("shutdown")
async def shutdown():
    # stop reading the mailbox at once, even while a dashboard still holds an SSE connection open
    for task in BACKGROUND:
        task.cancel()


# ---------- HTTP ----------

@app.get("/")
def index():
    return FileResponse(WEB / "index.html")


@app.get("/letter")
def letter_page():
    return FileResponse(WEB / "letter.html")


@app.get("/api/children")
def children():
    return [{"child": s["child"], "gift": s["gift"],
             "status": s["status"]} for s in S["stops"]]


def _bad_request(req):
    """JSON only (blocks simple cross-site form posts) and same-origin when the browser says where it came from."""
    if not req.headers.get("content-type", "").startswith("application/json"):
        return JSONResponse({"ok": False, "error": "JSON only"}, status_code=415)
    origin = req.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != req.headers.get("host"):
        return JSONResponse({"ok": False, "error": "bad origin"}, status_code=403)
    return None


LETTER_GAP_S = 3.0
_last_letter = [0.0]


@app.post("/api/letter")
async def post_letter(req: Request):
    bad = _bad_request(req)
    if bad:
        return bad
    if time.monotonic() - _last_letter[0] < LETTER_GAP_S:
        return JSONResponse({"ok": False, "error": "The elves are busy; try again in a moment."}, status_code=429)
    _last_letter[0] = time.monotonic()
    try:
        body = await req.json()
    except (json.JSONDecodeError, ValueError):
        return JSONResponse({"ok": False, "error": "bad JSON"}, status_code=400)
    child = str(body.get("child", "")).strip()[:40]
    wish = str(body.get("wish", "")).strip()[:200]
    if not child or not wish:
        return {"ok": False, "error": "child and wish required"}
    path = DATA / "mailbox.json"
    box = json.loads(path.read_text())
    if sum(1 for l in box["letters"] if not l.get("processed")) >= 3:
        return JSONResponse({"ok": False, "error": "Mailbox full; try again shortly."}, status_code=429)
    box["letters"].append({"id": uuid.uuid4().hex[:8], "child": child, "wish": wish, "sent": time.time()})
    path.write_text(json.dumps(box, indent=2))
    return {"ok": True}


LOCAL_HOSTS = {"127.0.0.1", "::1", "localhost"}


@app.post("/api/control")
async def control(req: Request):
    # start/pause/reset only from the demo laptop itself; phones on the venue Wi-Fi can only send letters
    if not req.client or req.client.host not in LOCAL_HOSTS:
        return JSONResponse({"ok": False, "error": "controls are local-only"}, status_code=403)
    # fixed allowlist, not Host-vs-Origin: blocks DNS-rebinding pages in the laptop's browser
    host = (req.headers.get("host") or "").rsplit(":", 1)[0].strip("[]")
    origin = req.headers.get("origin")
    origin_host = origin.split("://", 1)[-1].rsplit(":", 1)[0].strip("[]") if origin else None
    if host not in LOCAL_HOSTS or (origin_host is not None and origin_host not in LOCAL_HOSTS):
        return JSONResponse({"ok": False, "error": "controls are local-only"}, status_code=403)
    bad = _bad_request(req)
    if bad:
        return bad
    a = (await req.json()).get("action")
    if a == "start":
        S["running"] = True
    elif a == "pause":
        S["running"] = False
    elif a == "reset":
        reset()
        await broadcast({"type": "reset", "ts": time.time()})
    elif a in ("faster", "slower"):
        S["speed"] = min(5.0, max(0.1, S["speed"] * (1.5 if a == "faster" else 1 / 1.5)))
    return {"ok": True, "running": S["running"], "speed": S["speed"]}


@app.get("/api/events")
async def events(req: Request):
    q: asyncio.Queue = asyncio.Queue()
    subscribers.add(q)

    async def gen():
        try:
            for ev in feed:
                yield f"data: {json.dumps(ev)}\n\n"
            yield f"data: {json.dumps(snapshot())}\n\n"
            while not await req.is_disconnected():
                try:
                    ev = await asyncio.wait_for(q.get(), 15)
                    yield f"data: {json.dumps(ev)}\n\n"
                except asyncio.TimeoutError:
                    yield ": ping\n\n"
        finally:
            subscribers.discard(q)

    return StreamingResponse(gen(), media_type="text/event-stream")
