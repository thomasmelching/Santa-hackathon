#!/usr/bin/env python3
"""Stand-in for the 1Password CLI, for the server tests only. No fingerprint, no real key.

    b_fake_op.py run --environment <id> -- <command...>

Runs the command with a made-up XAI_API_KEY in its environment, like `op run` would with the real one.
It also prints a line of its own first, the way `op` sometimes does: the server must not forward it.
"""
import os
import sys


def main():
    args = sys.argv[1:]
    if len(args) < 4 or args[0] != "run" or args[1] != "--environment" or "--" not in args:
        sys.stderr.write("fake op: expected `run --environment <id> -- <command>`\n")
        return 2
    command = args[args.index("--") + 1:]
    print("fake op: this line is not JSON", flush=True)
    env = dict(os.environ, XAI_API_KEY="fake-op-key-value-67890")
    os.execve(command[0], command, env)


if __name__ == "__main__":
    sys.exit(main())
