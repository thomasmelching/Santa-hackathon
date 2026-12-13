# The Elf Dispatch — locked plan (Dec 12, 2026)

> **Working notes from the hackathon day, kept for history.** The [README](../README.md) is the current overview.
> Since this was written: the demo hero is now **Noah** (packed a soccer ball), who wants a **telescope**, to match the videos in `media/`.
> Mila's robot still works as a second example.

**One sentence:** When a child changes their Christmas wish mid-route, the Elf Dispatch agent notices on its own, asks Santa to unlock his keys with 1Password, scouts toy shops with parallel sub-agents, and sends an elf courier to meet the sleigh at a stop it was already making, so all 10 presents still arrive on time.

Mission: our own idea. It combines *Where's My Present?* (monitoring and rescue) with *Santa's Chief of Staff* (a lead agent sending out sub-agents).

## Decisions (locked)

| Question | Decision | Why |
|---|---|---|
| Story | Danny's "Elf Dispatch": 10 kids, happiness scoreboard, elf courier handoff. **Chore points dropped (2:45 PM) to ship faster** | Simple; judges can still play along by sending letters |
| The kid and the toy | **Mila**: teddy bear → **robot** | Simple and obvious on screen |
| How the message reaches Santa | A **"Letter to Santa" page** (mom's phone) writes to the mailbox data file. A judge can type their own letter | That's the red row: the letter arriving *is* the data change |
| Does the agent watch by itself? | Yes. A watcher polls `data/mailbox.json`, and no one touches the dashboard after the letter is sent | That was the brief |
| 1Password | The server starts **with no secrets**. On a new letter it runs the agent through `op run --environment $OP_ENV_ID`, which triggers Santa's Touch ID. The keys exist only for that run | Real auth, not a mock fingerprint |
| Model | Grok (`grok-4.7`) through the xAI API with an OpenAI-compatible client, like the starter elf | Same setup as the kit |
| Stock and route maths | Checked **in code**, not by the model. Grok only calls the tools | We can trust them, and it's a good story for the judges |
| Search | **Staged shops** (`data/shops.json`) searched by **3 parallel scout sub-agents**, one per district | Fast and the same on every run. Live search (Nimble) is a stretch goal |
| Getting the gift to the sleigh | **Elf courier** meets the sleigh at an existing stop. Santa never leaves his route | Story punchline, no disruption |
| Auto-apply or does Santa confirm? | Applied automatically. The elf replies if it can't help (unknown kid, already delivered, no shop has it, too late) | Keeps the demo moving |
| Fallback | `ELF_MODE=scripted` replays a recorded run if the Wi-Fi, Grok or `op` fails | The demo must never die |
| Activity feed | A live feed on the dashboard shows every tool call (server-sent events) | The audience sees the agent working |

## Architecture

```
letter.html ──POST──▶ server.py ──writes──▶ data/mailbox.json
                         │ watcher sees a new letter
                         ▼
     op run --environment $OP_ENV_ID -- python -m elf.run <letter_id>   (Touch ID)
                         │  JSON-line events on stdout
                         ▼
   server relays the events over SSE ──▶ dashboard (index.html): stops, scoreboard, feed, map
```

- `data/route.json`: the 10 stops (child, gift, position on a Christmasville grid, ETA)
- `data/shops.json`: toy shops by district, with their stock
- `elf/tools.py`: the tools, with every check written in code
- `elf/agent.py`: the Grok tool loop and the parallel scouts
- `elf/run.py`: entry point for one dispatch, which prints JSON-line events
- `server.py`: FastAPI app with the sleigh clock, mailbox watcher, SSE and static pages

## Owners (fill in names)

| Task | Owner | Status |
|---|---|---|
| Upgrade the `op` CLI to 2.41 or later, create the `santa-elf` Environment, add `XAI_API_KEY` | | |
| Agent loop, prompts and tools (`elf/`) | | started |
| Server, watcher, SSE (`server.py`) | | started |
| Dashboard UI (`web/`) | Codex | Scripted run verified at 10/10 |
| Intro and outro videos (Christmas Eve, Christmas morning) | | |
| Check that no secret reaches the model or the logs | | |
| Demo script and rehearsal (3 minutes) | | |
| Ask at check-in: judging, deadline and what to submit, team size, must we use Grok and 1Password? | | |

## Demo script (3 min)
1. Intro video (20 s).
2. Dashboard: the sleigh is moving, 10 green stops, happiness 0/10 and climbing.
3. Mom sends the letter on her phone (or a judge types one). Mila's row turns red.
4. The agent wakes up by itself and Touch ID appears: "Santa, unlock your keys."
5. Feed: 3 scouts search, the best shop is picked, and the courier meets the sleigh at stop N in 12 minutes.
6. Mila's row turns green with 🤖. The sleigh finishes at 10/10.
7. A judge picks any kid and types a wish live. The elf handles it, or says why it can't.
8. Outro video. Closing line: *"Nobody asks 'where's my present?' in Christmasville, because the elves already know."*
