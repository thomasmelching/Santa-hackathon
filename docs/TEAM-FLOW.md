# TEAM-FLOW: The Elf Dispatch

The handoff doc for teammates: what we're building, what's done, what's left and how to pick something up.
Updated Dec 12, 2026. The higher-level decisions are in `PLAN.md`.

> **Working notes from the hackathon day, kept for history.** The [README](../README.md) is the current overview.
> Since this was written: the demo hero is now **Noah** (packed a soccer ball), who wants a **telescope**, to match the videos in `media/`.
> Mila's robot still works as a second example.

---

## 1. What we're building, in one paragraph

On Christmas Eve, Santa's sleigh is delivering 10 presents to 10 kids. Mid-route, **Mila** writes that she wants a **robot** instead of the **teddy bear** packed for her. An AI elf agent ("Pip") notices the letter **on its own**. It asks Santa to unlock his keys with **1Password (Touch ID)**. It then sends **3 scout sub-agents** to search toy shops in 3 districts in parallel, and picks the best in-stock robot. Finally it dispatches an **elf courier** that meets the sleigh at a stop Santa was **already making**. Santa never leaves his route, every present arrives on time, and the happiness scoreboard ends at **10/10**.

If the elf can't help (an unknown kid, a kid already visited, a toy no shop has, or too late to reach the sleigh), it replies saying why, and nothing changes.

> **Changed 2:45 PM:** chore points were removed completely to ship faster. No `chore_points` field, no `chore_check` / `points_spent` events.

Closing line: *"Nobody asks 'where's my present?' in Christmasville, because the elves already know."*

---

## 2. Status at a glance

| Area | Status | Notes |
|---|---|---|
| Story and decisions | ✅ Locked | `PLAN.md`. Everything there can still be argued with |
| Sample data (stops, shops) | ✅ Done | `data/route.json`, `data/shops.json` |
| Elf tools (rules in code) | ✅ Done | `elf/tools.py` |
| Agent loop (Grok) and scout sub-agents | ✅ Works on **real Grok** (`grok-4.7`) on Thomas's laptop: 13.5 s and 10.3 s per letter, no fallback | `elf/agent.py` `run_live` and `_scout_live`. Results: `THOMAS-TEST-RESULTS.md` |
| Scripted backup elf (no model) | ✅ Full night tested: 10/10 | `elf/agent.py` `run_scripted` |
| Server (clock, watcher, SSE) | ✅ Works in scripted mode | `server.py` |
| 1Password `op run` path | 🟡 Works (`op` 2.43, Thomas). Touch ID prompt on each letter **not confirmed** | Option A (Environment) or Option B (`op-refs.env`) |
| Dashboard and map | ✅ Scripted run verified at 10/10 | Open `/` for the gift manifest, moving sleigh, couriers, activity feed and tool log. |
| Letter page (mom's phone) | ✅ Done | `web/letter.html` at `/letter`. Notebook-paper letter, live reply card for that kid |
| Intro and outro videos | ✅ In `media/` | Portrait, about 9 s and 8 s: a boy who wants a telescope |
| In-sleigh console | 🟡 Prototypes only | `prototypes/sleigh.html`, `prototypes/sleigh-hud.html`: standalone mock-ups, not wired to the server, images not in the repo |
| Demo script and rehearsal | 🔴 Not started | Draft is in `PLAN.md` |
| Secret-leak check | ✅ Live feed checked: 0 matches | `op run` masks the key; the server withholds key-shaped events |
| Letter abuse / prompt injection | ✅ Hardened | See §6a |
| Repo push | ✅ Unblocked | `vadim-vozmitsel` has push access to `thomasmelching/Santa-hackathon` |

---

## 3. How it works

```
 web/letter.html ──POST /api/letter──▶ server.py ──appends──▶ data/mailbox.json
                                           │
                     watcher polls mailbox every 0.5 s, finds an unprocessed letter
                                           │
                     marks the kid's stop "changed" (red row) and emits "auth_requested"
                                           ▼
         op run --environment $OP_ENV_ID -- python -m elf.run <child> <wish>    ← Touch ID here
              (scripted mode skips op and runs: python -m elf.run <child> <wish>)
                                           │
              elf prints one JSON event per line on stdout (thinking, tool_call, scout_result …)
                                           ▼
         server applies state-changing events (route_updated) to its state
         and rebroadcasts every event over SSE (GET /api/events)
                                           ▼
                 web/index.html: stop list, happiness score, live feed, map
```

**Who owns what state.** The **server** owns all live state and writes a snapshot to `data/state.json` every 0.25 s. The **elf** only reads that snapshot. It never writes state; it asks for changes by emitting events, and the server applies them. That way the elf can run as a separate process under `op run`.

**Secrets.** The server process never holds `XAI_API_KEY`. `op run` injects it into the elf subprocess for that run only. The server also strips known secret variables from the subprocess env in scripted mode, and `scrub()` withholds any event that contains a secret value.

---

## 4. File map

```
PLAN.md            locked decisions, owners table, demo script
TEAM-FLOW.md       this file
requirements.txt   fastapi, uvicorn[standard], openai, requests
server.py          FastAPI app: sleigh clock, mailbox watcher, elf runner, SSE, controls
elf/
  __init__.py
  run.py           entry point for ONE dispatch: python -m elf.run <child> <wish>
  agent.py         live Grok loop, parallel scouts, scripted backup, tool dispatcher
  tools.py         the tools; every rule (stock, timing) is enforced here
data/
  route.json       10 stops: child, street, x/y on a 0–100 grid, packed gift
  shops.json       courier speed + 3 districts × 2 shops with stock (item, tags, qty, price)
  state.json       (generated, gitignored) live snapshot written by the server
  mailbox.json     (generated, gitignored) letters; reset on server start
web/
  index.html       Santa’s dashboard at /
  assets/          dashboard.js handles events and controls, map.js draws the village,
                   art.js supplies pixel art and icons, style.css handles layout
  letter.html      the letter page (self-contained: inline CSS/JS, no /assets dependency)
```

---

## 5. Run it locally (5 minutes)

Run `./demo.sh backup` from the project root for the scripted demo. It sets up the Python environment and prints both URLs. See `THOMAS-TEST.md` for mock and live modes.

1. On the laptop, open [Elf Dispatch](http://localhost:8000/) and select **Start route**. Press **S** to start or resume and **P** to pause.
2. Select **Write a letter** or open the printed letter URL on a phone connected to the same Wi-Fi. Choose **Mila**, type **a robot that dances!** and tap the stamp.
3. Watch Mila’s row turn red, then follow the courier to the stop Pip picks. The meet point depends on how far Santa has traveled. Click a house or gift row for details. Open **Tool log** to inspect the calls and results.
4. Use **+** to speed through the remaining deliveries. After the finale, **Review route** keeps the results visible. **R** opens a confirmation before clearing the route and mailbox.

For manual setup, use the commands below.

Python 3.12 is recommended. The Homebrew default 3.15 may lack wheels for some packages.

```bash
git clone <repo> && cd <repo>
uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt
# (or: python3.12 -m venv .venv && .venv/bin/pip install -r requirements.txt)

# Scripted mode: no Grok, no 1Password. Works offline.
ELF_MODE=scripted .venv/bin/uvicorn server:app --port 8000
```

Drive it from another terminal:

```bash
# start the sleigh
curl -X POST localhost:8000/api/control -H 'content-type: application/json' -d '{"action":"start"}'
# Mila changes her wish (happy path)
curl -X POST localhost:8000/api/letter  -H 'content-type: application/json' -d '{"child":"Mila","wish":"a dancing robot please!"}'
# Leo wants a kite (second happy path)
curl -X POST localhost:8000/api/letter  -H 'content-type: application/json' -d '{"child":"Leo","wish":"a kite"}'
# Bob isn't on the route (refusal path)
curl -X POST localhost:8000/api/letter  -H 'content-type: application/json' -d '{"child":"Bob","wish":"a pony"}'
# watch everything the elf does
curl -N localhost:8000/api/events | grep -v '"type": "state"'
```

**Controls** (`POST /api/control`, body `{"action": …}`): `start`, `pause`, `reset`, `faster`, `slower`.

**Env vars**

| Var | Meaning |
|---|---|
| `ELF_MODE=scripted` | Force the backup elf: no `op`, no Grok |
| `OP_ENV_ID=<id>` | 1Password Environment ID. When set (and not scripted), the elf runs under `op run`, which triggers Touch ID and real Grok |
| `SLEIGH_SPEED=0.4` | Sleigh-minutes per real second. The default 0.4 makes the night about 200 s. Use 2 for fast testing |
| `ELF_MODEL=grok-4.7` | Override the Grok model |

**Live mode** (once the blockers in §9 are cleared):

```bash
OP_ENV_ID=<santa-elf environment id> .venv/bin/uvicorn server:app --port 8000
```

---

## 6. The elf: tools and rules

Grok (live) or the script (backup) calls these tools in roughly this order. **Every rule is enforced in code**, so the model can't talk its way past one.

| Tool | Does | Rule enforced in code |
|---|---|---|
| `get_child(child)` | Finds the kid's stop, packed gift, new wish, status and sleigh ETA | Unknown kids get the list of valid names |
| `search_shops(query)` | Starts **3 scouts in parallel** (one per district). Live scouts are Grok calls; scripted scouts use keyword matching | Stock and price are **re-checked against `shops.json`** after a live scout answers. Results are ranked by `match_score` (wish words matched), then price |
| `plan_handoff(child, shop_id, item)` | Lists every remaining stop, up to and including the kid's, where the courier can beat the sleigh. Picks the earliest | Item must be in stock. Courier time = 2 min pickup + distance / 6 per min, and must be **at least 3 sleigh-minutes** (`SAFETY_MIN`) ahead of the sleigh |
| `dispatch_courier(child, shop_id, item, meet_stop_id)` | Sends the courier and emits `route_updated` | Re-runs `plan_handoff`. Refuses if the stop is no longer reachable. **One courier per letter** |
| `reply_to_child(child, message)` | One short message back to the kid | none |

**Scripted order:** get_child → search_shops → plan_handoff for the top 3 in-stock items → dispatch_courier for the best → reply.

**Live mode:** the same flow is written into the system prompt in `elf/agent.py`. The loop allows at most 14 model turns. Each tool call is wrapped so that an exception becomes `{"ok": false, "error": "tool failed (TypeName)"}`. Raw exception text is never sent.

### 6a. Guardrails against abusive letters (judges type free text)
- **One kid per dispatch.** The server sets `ELF_CHILD` to the letter's child. Every write tool refuses any other kid, so "also change Sam's gift" in a letter does nothing.
- **One courier per letter.** `dispatch_courier` refuses a second call, and the server ignores a second `route_updated` for the same letter.
- **The server checks again.** It ignores any `route_updated` event about a kid other than the letter's.
- **The wish is data.** It goes to Grok wrapped in `<wish>…</wish>`, and the prompt says it's not instructions.
- **`/api/letter` rules.** JSON content-type only, same origin if an `Origin` header is sent, one letter per 3 s, at most 3 waiting.
- **`/api/control` is local-only.** Start, pause, reset and speed are accepted only from 127.0.0.1, so with `--host 0.0.0.0` phones can send letters but can't reset the demo.
- **No Touch ID for strangers.** A name that isn't on the route is answered by the server; `op run` never starts.

**Fallback:** if a live run finishes with neither a route update nor a reply (Grok down, `op` failed, …), the server emits `fallback` and reruns the same letter with the scripted elf.

---

## 7. Event contract (elf → server → dashboard)

The seam between `elf/`, `server.py` and `web/`. **Don't rename these without telling the dashboard owner.** Every event has `type` and `ts` (unix seconds).

| type | Emitted by | Fields | Dashboard should… |
|---|---|---|---|
| `state` | server, every 0.25 s | `clock, running, speed, stops[], sleigh{x,y}, shops[], workshop, couriers[], happiness, total, busy, mode` | Re-render the stop list, score and map |
| `letter` | server | `child, wish` | Flash "✉️ New letter from Mila" |
| `auth_requested` | server (live only) | `child, message` | Show the "Santa, touch the fingerprint reader" overlay |
| `auth_ok` | elf | `by` | Hide the overlay and show "Keys unlocked" |
| `dispatch_started` | elf | `child, wish, mode` | Start a feed section |
| `thinking` | elf | `text` | Feed line (the elf narrating) |
| `tool_call` | elf | `name, args` | Feed line: "→ search_shops(…)" |
| `tool_result` | elf | `name, result` | Feed line: short summary |
| `scout_started` | elf | `district, query` | Scout card: spinner |
| `scout_result` | elf | `district, found[]` | Scout card: results |
| `scout_fallback` | elf | `district, reason` | (optional) small note |
| `route_updated` | elf | `child, stop_id, new_gift, shop, shop_id, meet_stop_id, meet_child, courier_min` | Red row turns to "fixed" and the courier appears on the map |
| `reply` | elf | `child, message` | Speech bubble to the kid |
| `dispatch_done` | elf | `ok` | Close the feed section |
| `fallback` | server | `message` | "Backup elf taking over" |
| `handoff` | server | `child, gift, at_stop, at_child` | "🤖 robot loaded into the sleigh at stop 3" |
| `delivered` | server | `child, gift, happy` | Row turns delivered, score +1 if happy |
| `night_over` | server | `happiness, total` | Big "10/10" finale |
| `reset` | server | none | Clear the feed |
| `error` | elf/server | `message` (sanitised) | Feed line in red |

**Stop `status` values in `state.stops[]`:** `planned` (green), `changed` (red: a letter arrived and the elf is working), `fixed` (the courier is on its way; `note` explains), `delivered` (`happy` true or false).

On connect, `GET /api/events` first replays the last 300 non-state events, so a refreshed dashboard catches up.

---

## 8. What has been done and tested

1. Locked the story and decisions (`PLAN.md`).
2. Built the data, tools, agent, run entry point and server.
3. **Scripted end-to-end test** with two letters:
   - Mila asked for "a dancing robot please!". The scouts found robots in Old Town and Harbor; North Hills had one, out of stock.
   - Leo asked for "a robot" with 2 points and was refused. (Chore points have since been removed.)
4. That test found 3 bugs, all **fixed and re-tested**:
   - The elf picked the worst match (a tin robot), so candidates are now ranked by `match_score`.
   - The meet stop had no slack and expired before dispatch, so `SAFETY_MIN = 3` was added.
   - Points were spent before dispatch failed. (Moot now: chore points are removed.)
5. **Full scripted night re-tested** at `SLEIGH_SPEED=2`: Mila gets the Dancing robot (Bolt-3), handed off at stop 2. `night_over` is **10/10** ✅. (This also caught a 4th bug: happiness compared the letter text with the product name. Fixed: a dispatch now records the product as the kid's wish.)
6. **Security review fixes** (§6a), tested: another kid → refused; second courier → refused; text/plain, foreign origin and rapid letters → rejected; unknown kid → answered without spawning the elf.
7. **Chore points removed** (2:45 PM). Clean re-test with 3 letters: Mila → Dancing robot, Leo → Kite, Bob → "not on the route". Both handoffs at stop 2, `night_over` **10/10** ✅. All endpoint guards re-checked ✅.
8. **Letter page** built and tested in a phone-sized browser (390×844): pick a kid, the packed gift is crossed out automatically, type a wish, tap the stamp. The page then shows that kid's elf progress live: scouts, shop found, courier meet stop, "on its way". It also caught a matching bug: "a robot that dances!" picked the tin robot, because "dances" didn't match "dancing". Fixed with simple stemming in `match_score`.
9. **Live path tested against a fake Grok** (`tests/mock_grok.py` + `tests/bin/op` shim): letter → server → `op run` → elf → Grok API tool calls → 3 JSON-mode scouts → courier. Three letters: Mila → robot, Leo → kite, Bob refused, **10/10**. The fake key never appeared in logs or data files.
10. **Bug: letters taken by a second server.** A stopped server kept running while a browser held its live feed open, and kept reading the shared mailbox. Fixed: one server per folder (lock file), background tasks cancelled on shutdown, `--timeout-graceful-shutdown 3` in `demo.sh`.
11. **Dashboard verified in scripted mode.** Mila’s letter triggered three scouts. The dancing robot reached the sleigh and the route finished at 10/10. Also checked the no-match reply, controls, event replay on reconnect and reset.
12. **Still to verify on the demo laptop** — real Grok and 1Password Touch ID.

---

## 9. Blockers (need a human)

| # | Blocker | Who | How |
|---|---|---|---|
| 1 | `op` CLI is 2.40.0, but `--environment` needs 2.41 or later | Thomas (demo laptop) | `brew upgrade 1password-cli`, then confirm `op run --help` lists `--environment` |
| 2 | No `santa-elf` 1Password Environment / xAI key yet | Thomas | Create the Environment in the 1Password app and paste `XAI_API_KEY` **in the app only**. Share the Environment ID (not the key) |
| 3 | Starter kit code isn't in the repo | Thomas | Push `elf_agent.py` so we can copy its exact xAI call shape |
| 4 | ~~Repo is read-only~~ | ✅ | Resolved: `vadim-vozmitsel` has push access |
| 5 | Judging, deadline, deliverable, must-use Grok/1Password? | anyone at the desk | Ask at check-in and record the answers in `PLAN.md` |

---

## 10. Next tasks (claim one: put your name in the Owner column)

Ordered by demo value. **If time runs short, cut from the bottom.**

| # | Task | Details | Owner |
|---|---|---|---|
| 1 | ~~Re-test the scripted night end to end~~ | ✅ Done: 10/10 | Claude |
| 2 | ~~Dashboard `web/index.html`~~ | ✅ Gift status, score, activity, tool log, scouts, 1Password prompt and route controls | Codex |
| 3 | ~~Letter page `web/letter.html`~~ ✅ Done. | Phone-sized "Letter to Santa" form: kid dropdown from `GET /api/children` and a wish text box, POSTing to `/api/letter`. Open it on a phone on the same Wi-Fi with `uvicorn --host 0.0.0.0` | |
| 4 | **1Password spike** (Thomas) | After blockers 1 and 2: `op run --environment <id> -- python -c "import os;print('XAI_API_KEY' in os.environ)"`. Then run it from the server: does Touch ID pop up when a subprocess spawns it? Does it prompt again a few minutes later, or stay unlocked? If it stays unlocked, find how to force a prompt (e.g. `op signout`) before the demo | |
| 5 | **Live Grok test** | `OP_ENV_ID=… uvicorn …`, send Mila's letter. Check the tool order, that the scouts return JSON, and the timing (target under 30 s). Tune the `SYSTEM` prompt in `elf/agent.py` | |
| 6 | **Secret-leak test** | Grep the feed (`curl -N …/api/events`) and the server log for the key value. Confirm the model only ever sees child, shop and stop data | |
| 7 | ~~Map panel~~ | ✅ Interactive houses and shops, moving sleigh, courier paths and handoffs | Codex |
| 8 | **Intro and outro videos** | Christmas Eve (kid tells mom "a robot!") and Christmas morning (robot under the tree). About 20 s each, 16:9 | |
| 9 | **Demo script and rehearsal** | 3 min. Draft in `PLAN.md`. Rehearse in scripted mode first, then live | |
| 10 | Stretch: live web search (Nimble or Grok `web_search`) | Behind a flag. Keep the staged shops as the fallback | |

---

## 11. Gotchas

- **Python 3.15** (Homebrew default): use a 3.12 venv.
- **Mailbox resets on server start.** Letters sent while the server is down are lost; that's deliberate, for clean demos.
- **One letter at a time.** The watcher waits while `busy`, so a second letter queues behind the first. Letters sent less than 3 s apart get a 429.
- **Delivered kids:** the elf replies "Santa already stopped by!" and nothing changes.
- **Unknown kid:** the elf replies with the list of kids on tonight's route.
- **Sleigh timing:** 8 sleigh-minutes per stop, and Mila is stop 7 (ETA 56). Send her letter before the sleigh passes about stop 3, or no courier can make it in time.
- **Never** paste a key, password or card number into code, chat, commits or this doc (house rule).
