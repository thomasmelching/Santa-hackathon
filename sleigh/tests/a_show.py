"""Lane A helper: print a run's JSON-line events in a compact, readable form.

    .venv/bin/python tests/a_show.py run.jsonl
"""
import json
import sys


def main():
    t0 = None
    for line in open(sys.argv[1]):
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
        except ValueError:
            print("NOT JSON:", line[:200])
            continue
        t0 = t0 or e["ts"]
        t = f"{e['ts'] - t0:5.1f}s"
        kind = e["type"]
        if kind == "log":
            print(t, "log:", e["text"])
        elif kind == "lead_plan":
            print(t, "PLAN:", e["query"], "| must", e["must_words"], "| avoid", e["avoid_words"], "|", e["note"])
        elif kind == "search_started":
            print(t, f"start r{e['round']} {e['kind']} [{e['area']}]:", e["query"])
        elif kind == "search_result":
            print(t, f"result r{e['round']} {e['kind']} [{e['area']}]: {len(e['found'])} found", e.get("error", ""))
            for r in e["found"]:
                print("        -", r["store"], "|", r["address"], "|", r["product"], "|", r["price"], "|", r["stock"])
                print("          ", r["url"][:110], "|", r["evidence"][:160])
        elif kind == "checks_done":
            print(t, f"CHECKS r{e['round']}: {len(e['passed'])} passed, {len(e['dropped'])} dropped")
            for r in e["passed"]:
                print("        ok ", r["store"], "|", r["address"], "|", r["product"], "|", r["stock"],
                      f"| +{r['added_min']} min before stop {r['insert_before_stop_id']} | {r['lat']:.4f},{r['lng']:.4f}")
            for d in e["dropped"]:
                print("        no ", d["store"], "|", d["product"], "|", d["reason"])
        elif kind == "followup_sent":
            print(t, f"FOLLOWUP {e['kind']} [{e['area']}]:", e["text"])
        elif kind == "pick":
            print(t, "PICK:", e["store"], "|", e["address"], "|", e["product"], "|", e["price"], "|", e["stock"],
                  f"| +{e['added_min']} min")
            print("        why:", e["reason"])
            print("        url:", e["url"])
        else:
            print(t, kind.upper() + ":", {k: v for k, v in e.items() if k not in ("type", "ts", "run_id", "kid_id")})


if __name__ == "__main__":
    main()
