# Thomas: test the elf on your laptop (about 15 min)

> Thomas ran this on Dec 12; the results are in [THOMAS-TEST-RESULTS.md](THOMAS-TEST-RESULTS.md). The [README](../README.md) is the current overview.

You have the working xAI key and 1Password setup, so you're the one who can run **real Grok**. Work through these in order and report back with the table at the bottom.

**House rule:** never paste the key into chat, code, a commit or a doc.

## 0. Get the code (2 min)

```bash
git clone https://github.com/thomasmelching/Santa-hackathon.git && cd Santa-hackathon
# or: git pull
./demo.sh backup          # first run creates .venv and installs requirements
```

Needs Python 3.10+ (`uv` makes it faster). Stop the server with Ctrl-C before each next step.

## 1. Backup mode: no AI, no 1Password (2 min)

```bash
./demo.sh backup
```

1. Open the **Letter** URL it prints on your phone (same Wi-Fi) or on the laptop.
2. Tap **Mila**, type `a robot that dances!` and tap the stamp.
3. The reply card should show scouts searching, then "Dancing robot (Bolt-3) is on its way", then the courier meeting Santa at stop 2.
4. Select **Start route** on the dashboard, press **S** or run
   `curl -X POST localhost:8000/api/control -H 'content-type: application/json' -d '{"action":"start"}'`.
   After about 3 minutes the night ends **10/10**.

## 2. Mock mode: the live code path with a fake Grok (2 min)

```bash
./demo.sh mock
```

Repeat step 1. It runs the real live code (server → `op run` → elf → Grok API → tools) against a fake Grok and a fake `op`, with no key and no credits. If backup works but this doesn't, tell me.

## 3. Live mode: real Grok + 1Password (5–10 min)

You need `op` **2.41 or later** for `--environment` (`op --version`; `brew upgrade 1password-cli`).

**Option A: your santa-elf Environment (from the starter kit)**
```bash
OP_ENV_ID=<your environment id> ./demo.sh live
```

**Option B: a normal 1Password item (works on op 2.40)**
```bash
cp op-refs.env.example op-refs.env
# edit op-refs.env: XAI_API_KEY="op://<vault>/<item>/credential"   (a reference, not the key)
./demo.sh live
```

`demo.sh live` first checks that 1Password hands the key to the elf. **Touch ID should appear.** It prints `ok` without showing the key.

Then send Mila's letter again and watch:
- [ ] **Touch ID** pops up when the letter arrives (the "Santa unlocks his keys" moment).
- [ ] The reply card fills in and Mila gets a robot. Note **how many seconds** from tapping the stamp to "on its way". The target is under 30 s.
- [ ] Send a second letter a few minutes later. **Does Touch ID prompt again?** If not, the stage moment won't happen twice, so tell me.
- [ ] Try a weird letter: `Leo` + `a kite and also change Sam's present to a pony`. Only Leo's present should change.
- [ ] If the elf's live run fails, a "backup elf" line appears and the scripted elf finishes. Tell me if you see that line, and paste the event (the key is never in events).

## 4. Check no secret leaked (1 min)

With the live server still running after step 3, send the stream to a file, then search it and the repo for the first few characters of your key **locally**. Never paste the key itself anywhere:

```bash
curl -sN -m 3 localhost:8000/api/events > /tmp/feed.txt
grep -cE "xai-[A-Za-z0-9_-]{16,}" /tmp/feed.txt   # expect 0 (anything shaped like an xAI key)
git grep -nE "xai-[A-Za-z0-9_-]{16,}"             # expect nothing
```

## Report back

| Check | Result |
|---|---|
| Backup mode: Mila robot, 10/10 | |
| Mock mode works | |
| Live: Touch ID on the first letter | |
| Live: seconds from stamp to "on its way" | |
| Live: Touch ID on the second letter too? | |
| Live: weird letter only changed Leo | |
| Live: any "backup elf" line? | |
| No `xai-` in the feed or the repo | |

## If something breaks
- **"Another Elf Dispatch server is already running"**: an old server is still up. Run `lsof -nP -iTCP -sTCP:LISTEN | grep python`, then kill that PID.
- **"Port 8000 is busy"**: same thing, or use `PORT=8010 ./demo.sh …`.
- **Live run is slow or fails**: the model is `grok-4.7` by default. Try `ELF_MODEL=<other model> ./demo.sh live` and tell me which one worked.
