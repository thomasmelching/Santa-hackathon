"""The demo trigger: stands in for mom's message. Changes what one or more kids want.

    .venv/bin/python change_wish.py Mila "Barbie doll"
    .venv/bin/python change_wish.py Mila "Barbie doll" Sam "toy dog" Hana "LEGO set"
    .venv/bin/python change_wish.py --list

It only edits `wanted` in data/kids.json, in ONE atomic write, so several changes arrive together as
one batch. It never talks to the server: the server's monitor has to notice by itself.
"""
import json
import os
import sys

from elves import checks

KIDS = checks.DATA / "kids.json"
USAGE = 'Usage: change_wish.py <kid> "<toy>" [<kid> "<toy>" ...]   or   change_wish.py --list'


def main(args):
    if not args or args[0] in ("-h", "--help"):
        print(USAGE)
        return 0 if args else 1
    try:
        data = json.loads(KIDS.read_text())
        kids = data["stops"]
    except FileNotFoundError:
        print(f"{KIDS} does not exist: the server is not running. Start it first "
              "(.venv/bin/uvicorn server:app --port 8080).")
        return 1
    except (ValueError, KeyError, TypeError):
        print(f"{KIDS} is not readable. Reset the server and try again.")
        return 1

    if args[0] == "--list":
        for k in kids:
            line = f"{k['kid']:<6} packed: {k['packed']}"
            if k["wanted"] != k["packed"]:
                line += f"   wants: {k['wanted']}"
            print(line)
        return 0

    if len(args) % 2:
        print("Every kid needs a toy.\n" + USAGE)
        return 1
    by_name = {k["kid"].lower(): k for k in kids}
    names = ", ".join(k["kid"] for k in kids)
    changes = []
    for name, toy in zip(args[0::2], args[1::2]):
        kid, toy = by_name.get(name.strip().lower()), toy.strip()
        if not kid:
            print(f"No kid called '{name}' on tonight's route. Kids: {names}. Nothing was changed.")
            return 1
        if not toy:
            print(f"The toy for {kid['kid']} is empty. Nothing was changed.")
            return 1
        changes.append((kid, toy))

    lines = []
    for kid, toy in changes:
        if kid["wanted"] == toy:
            lines.append(f"{kid['kid']} already wants: {toy} (no change)")
        else:
            lines.append(f"{kid['kid']} now wants: {toy} (was: {kid['wanted']})")
            kid["wanted"] = toy

    tmp = KIDS.with_name(f"{KIDS.name}.{os.getpid()}.tmp")      # one atomic write: temp file, then rename
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    tmp.replace(KIDS)
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
