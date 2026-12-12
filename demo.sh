#!/bin/sh
# One-command start for The Elf Dispatch.
#   ./demo.sh backup   no AI, no 1Password: fixed script (safety net)
#   ./demo.sh live     real Grok via 1Password: needs OP_ENV_ID=<environment id> or op-refs.env
#   ./demo.sh mock     rehearse the LIVE path with a fake Grok + fake op (no key, no credits)
# Then open the dashboard on this laptop and the letter page on any phone on the same Wi-Fi.
set -e
cd "$(dirname "$0")"
MODE="${1:-backup}"
PORT="${PORT:-8000}"

if [ ! -x .venv/bin/uvicorn ]; then
  echo "Setting up Python env..."
  if command -v uv >/dev/null; then uv venv --python 3.12 .venv -q && uv pip install -q --python .venv/bin/python -r requirements.txt
  else python3 -m venv .venv && .venv/bin/pip install -q -r requirements.txt; fi
fi

if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "Port $PORT is busy. Stop the other server first:"; lsof -nP -iTCP:"$PORT" -sTCP:LISTEN; exit 1
fi

case "$MODE" in
  backup)
    export ELF_MODE=scripted ;;
  live)
    command -v op >/dev/null || { echo "1Password CLI (op) not found."; exit 1; }
    if [ -z "$OP_ENV_ID" ]; then
      [ -f op-refs.env ] || { echo "Set OP_ENV_ID=<1Password Environment id>, or create op-refs.env from op-refs.env.example."; exit 1; }
      export OP_ENV_FILE=op-refs.env
    fi
    echo "Checking 1Password can unlock the xAI key (Touch ID may appear)..."
    if [ -n "$OP_ENV_ID" ]; then OPRUN="op run --environment $OP_ENV_ID --"; else OPRUN="op run --env-file $OP_ENV_FILE --"; fi
    $OPRUN .venv/bin/python -c "import os,sys; sys.exit(0 if os.environ.get('XAI_API_KEY') else 1)" \
      && echo "  ok: XAI_API_KEY is available to the elf (value not shown)" \
      || { echo "  FAILED: op run did not provide XAI_API_KEY. Check the Environment / item reference."; exit 1; } ;;
  mock)
    .venv/bin/uvicorn tests.mock_grok:app --port 8799 --log-level warning &
    MOCK=$!
    export PATH="$PWD/tests/bin:$PATH" OP_ENV_FILE=op-refs.env XAI_BASE_URL=http://127.0.0.1:8799/v1 ;;
  *) echo "usage: ./demo.sh [backup|live|mock]"; exit 1 ;;
esac

IP=$(ipconfig getifaddr en0 2>/dev/null || hostname -I 2>/dev/null | awk '{print $1}')
echo ""
echo "  Mode:       $MODE"
echo "  Dashboard:  http://localhost:$PORT/        (this laptop)"
echo "  Letter:     http://$IP:$PORT/letter   (any phone on this Wi-Fi)"
echo "  Controls:   curl -X POST localhost:$PORT/api/control -H 'content-type: application/json' -d '{\"action\":\"start\"}'"
echo ""
exec_cmd=".venv/bin/uvicorn server:app --host 0.0.0.0 --port $PORT --timeout-graceful-shutdown 3"
if [ "$MODE" = "mock" ]; then
  $exec_cmd & SRV=$!
  trap 'kill $SRV $MOCK 2>/dev/null; wait $SRV 2>/dev/null' INT TERM EXIT
  wait $SRV
else
  exec $exec_cmd
fi
