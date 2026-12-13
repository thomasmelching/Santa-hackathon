# Sleigh agent (Thomas's version)

When a kid's wish changes, a lead elf and three search elves find a real toy in a real San Francisco store and add the store to Santa's route as a pickup stop. Self-contained in this folder. `CONTRACT.md` describes every part.

## Run it

From this folder, in two terminal windows.

Window 1, the server (live: real Grok, real web search, keys from 1Password):

```bash
OP_ENV_ID=<1Password Environment id> .venv/bin/uvicorn server:app --port 8080
```

Open http://127.0.0.1:8080/ and press `S` to start the sleigh. Keys: `S` start, `P` pause, `R` reset, `+` faster, `-` slower.

Window 2, the trigger (stands in for mom's message; the monitor notices by itself):

```bash
.venv/bin/python change_wish.py Mila "Barbie doll" Sam "toy dog" Hana "LEGO set"
.venv/bin/python change_wish.py --list
```

Several kids in one command arrive as one batch: one fingerprint, one run per kid, side by side.

## Other modes

```bash
ELF_MODE=replay .venv/bin/uvicorn server:app --port 8080   # saved results of earlier live runs, no network
ELF_MODE=test   .venv/bin/uvicorn server:app --port 8080   # obviously fake stores, for working on the UI
```

Saved runs exist for: Barbie doll, toy dog, LEGO set, teddy bear (`data/saved_runs/`). A live run that fails falls back to the saved run for that wish by itself.

## Good to know

- Do not start the server from a shell that has a key in its environment. Keys reach a run only through `op run`.
- Send a change early enough: a kid who has already been delivered is ignored. The demo kids (Mila, Sam, Hana) are stops 7 to 9.
- A live batch of three takes about 60 to 80 seconds after the fingerprint.
- Tests: `.venv/bin/python tests/test_server_flow.py` and `.venv/bin/python tests/a_test_run.py`.
