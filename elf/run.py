"""One dispatch run. Usage: python -m elf.run <child> <wish...>
Prints JSON-line events on stdout. Live mode needs XAI_API_KEY (injected by `op run`)."""
import os
import sys

from .agent import run_live, run_scripted
from .tools import emit


def main():
    child, wish = sys.argv[1], " ".join(sys.argv[2:])
    live = os.environ.get("ELF_MODE", "live") != "scripted" and bool(os.environ.get("XAI_API_KEY"))
    if os.environ.get("XAI_API_KEY"):
        emit("auth_ok", by="1Password")  # presence only, never the value
    emit("dispatch_started", child=child, wish=wish, mode="live" if live else "scripted")
    try:
        (run_live if live else run_scripted)(child, wish)
        emit("dispatch_done", ok=True)
    except Exception as e:
        emit("error", message=f"Dispatch failed ({type(e).__name__})")
        emit("dispatch_done", ok=False)


if __name__ == "__main__":
    main()
