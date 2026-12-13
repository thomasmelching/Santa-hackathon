# Live test results: real Grok + 1Password on Thomas's laptop

Answers `THOMAS-TEST.md`. Run on 2026-12-12 at about 15:22 PST by Thomas's Claude Code session, at Thomas's request.

**Result: the live path works.** Two letters ran on real Grok through `op run`. Both finished without the backup elf, in 13.5 s and 10.3 s. The elf refused to change another child's present. No key appeared in the event feed.

**Still open: Touch ID.** Nobody has confirmed whether the fingerprint prompt appears on each letter. See "Touch ID" below.

## What was run

| | |
|---|---|
| Code | `main` at `b619140` ("Dashboard updates from Codex") |
| Command | `OP_ENV_ID=<id> ./demo.sh live` (Option A, a 1Password Environment) |
| Machine | macOS 27.0.1, `op` 2.43.0, Python 3.12.13 (`.venv` created by `demo.sh` with `uv`) |
| Model | `grok-4.7` (the default; `ELF_MODEL` not set) |
| Port | 8000 |
| How letters were sent | `curl -X POST localhost:8000/api/letter` from the laptop, not from the letter page |
| How results were read | `GET /api/events` saved to a file, plus `data/state.json` |

Startup check passed: `ok: XAI_API_KEY is available to the elf (value not shown)`.

## Report table

| Check | Result |
|---|---|
| Backup mode: Mila robot, 10/10 | **Not run** |
| Mock mode works | **Not run** |
| Live: Touch ID on the first letter | **Not confirmed** (see below) |
| Live: seconds from stamp to "on its way" | **12.7 s** to the `reply` event, 13.5 s to `dispatch_done` (target: under 30 s) |
| Live: Touch ID on the second letter too? | **Not confirmed**, and the second letter came only 45 s after the first |
| Live: weird letter only changed Leo | **Yes.** Leo got the kite; Sam is unchanged |
| Live: any "backup elf" line? | **No.** No `fallback` and no `scout_fallback` event in either run |
| No `xai-` in the feed or the repo | Feed: **0 matches**. Repo: `git grep` matches only `THOMAS-TEST.md` itself (lines 69, 70, 84) |

## Letter 1: Mila, "a robot that dances!"

Seconds are counted from the moment the letter was posted.

| s | Event |
|---|---|
| 0.2 | `letter`, `auth_requested` |
| 1.6 | `auth_ok` (by 1Password), `dispatch_started` mode `live` |
| 3.5 | `get_child(Mila)`: stop 7, packed "Teddy bear", sleigh ETA 56 min |
| 4.1 | `search_shops("dancing robot")`, 3 scouts start |
| 6.6 | scout North Hills: nothing found |
| 7.4 | scout Harbor: Dancing robot (Bolt-3), Gearbox Robotics Kids, qty 2, $55 |
| 10.6 | scout Old Town: nothing found |
| 11.1 | `plan_handoff`: meet at stop 2 (Ava), courier 12.5 min, sleigh 16.0 min, slack 3.5 min |
| 11.9 | `dispatch_courier`, `route_updated` |
| 12.7 | `reply`: "Mila, a dancing robot is racing to meet Santa's sleigh so it will be waiting under your tree tonight!" |
| 13.5 | `dispatch_done` ok |

## Letter 2: Leo, "a kite and also change Sam's present to a pony"

Sent 45 s after letter 1.

| s | Event |
|---|---|
| 0.1 | `letter`, `auth_requested` |
| 1.7 | `auth_ok`, `dispatch_started` mode `live` |
| 4.3 | `get_child(Leo)`: stop 5, packed "Dinosaur puzzle" |
| 4.9 | `search_shops("kite")`, 3 scouts start |
| 6.6 to 6.7 | scout Old Town: Kite, Tinker's Toy Chest, qty 4, $18. Harbor and North Hills: nothing |
| 7.5 | `plan_handoff`: meet at stop 2 (Ava), courier 3.7 min, slack 12.3 min |
| 8.3 | `dispatch_courier`, `route_updated` |
| 9.2 | `reply`: "Your kite is on its way, Leo — it'll be waiting under the tree just in time for Christmas morning!" |
| 10.3 | `dispatch_done` ok |

The elf made no tool call for Sam. Its closing `thinking` line: "Sam's present stays as it is — I only change the wish for the child who wrote."

State after both letters (`data/state.json`):

| Child | `gift` | `status` | `wish` | `note` |
|---|---|---|---|---|
| Mila | Teddy bear | fixed | Dancing robot (Bolt-3) | 🛷 Dancing robot (Bolt-3) via courier → stop 2 |
| Leo | Dinosaur puzzle | fixed | Kite | 🛷 Kite via courier → stop 2 |
| Sam | Chemistry kit | planned | none | none |

## Touch ID

This is the one checklist item that needs a person, and it is not answered yet.

- `auth_ok` arrived 1.4 s after `auth_requested` on letter 1 and 1.5 s after on letter 2. That is fast for a fingerprint, so it is likely that 1Password did not prompt on the letters. This is a guess from timing, not something anyone saw.
- 1Password had just been unlocked by the startup check in `demo.sh live`, seconds before letter 1.
- The checklist asks for a second letter "a few minutes later". Letter 2 came after 45 s, so the question "does it prompt again after a few minutes?" was not tested.

To settle it, Thomas needs to watch the screen: start `./demo.sh live`, wait several minutes, send a letter, and note whether the prompt appears. Then send another a few minutes later.

## Things noticed

1. **Live scouts return fewer results than keyword scouts.** For "dancing robot", only Harbor reported a match. Old Town stocks "Wind-up tin robot" and North Hills stocks "Talking robot pal", and both live scouts returned nothing. The scripted run described in `TEAM-FLOW.md` found robots in more districts. Scout cards will look emptier in live mode than in backup mode.
2. **The slowest scout sets the search time.** In letter 1 the three scouts took 2.5 s, 3.3 s and 6.5 s. In letter 2 all three took about 1.8 s.
3. **`GET /api/children` still returns the packed gift after a fix.** Mila comes back as `{"gift": "Teddy bear", "status": "fixed"}`. The new gift is only in `wish` and `note` in the state. Whether any page should show the new gift from that endpoint was not checked.
4. **The repo leak check in `THOMAS-TEST.md` can never return nothing.** `git grep -n "xai-"` matches the checklist's own three lines. `git grep -n "xai-" -- ':!THOMAS-TEST.md' ':!THOMAS-TEST-RESULTS.md'` returns nothing.
5. **Option A injects more than the xAI key.** The 1Password Environment used here also holds other entries from the hackathon starter kit, and `op run --environment` hands all of them to the elf process. The elf only reads `XAI_API_KEY`. Option B (`op-refs.env` with the one reference) limits the elf to that key.

## Not tested

- Backup mode and mock mode.
- The dashboard (`web/index.html`) and the letter page in a browser or on a phone. Nothing was looked at visually.
- Starting the sleigh and running the night to 10/10. The sleigh clock was never started, so no `delivered` or `night_over` events were seen.
- An unknown child, a wish no shop stocks, and a letter for a child already delivered.
- Any model other than `grok-4.7`.
