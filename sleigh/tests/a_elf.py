"""Lane A helper: run the three search elves once for a wish and show the raw answers and timings.

    op run --environment <id> -- .venv/bin/python tests/a_elf.py "Barbie doll" "Barbie fashion doll" [effort]

Prints answers and timings only, never the key.
"""
import os
import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from openai import OpenAI  # noqa: E402

from elves import checks, search  # noqa: E402


def one(area, wish, query, effort, out, max_turns=0):
    client = OpenAI(api_key=os.environ["XAI_API_KEY"], base_url=search.BASE_URL, max_retries=0, timeout=110.0)
    request = {"model": search.MODEL,
               "input": [{"role": "system", "content": search.ELF_SYSTEM},
                         {"role": "user", "content": search.search_prompt(area, wish, query)}],
               "tools": [{"type": "web_search"}]}
    if effort:
        request["reasoning"] = {"effort": effort}
    if max_turns:
        request["extra_body"] = {"max_turns": max_turns}
    t0 = time.time()
    try:
        r = client.responses.create(**request)
        kinds = [getattr(o, "type", "?") for o in (r.output or [])]
        out[area] = (round(time.time() - t0, 1), kinds.count("web_search_call"), r.output_text or "")
    except Exception as exc:
        out[area] = (round(time.time() - t0, 1), 0, f"ERROR {type(exc).__name__} {getattr(exc, 'status_code', '')} {str(getattr(exc, 'body', ''))[:300]}")


def main():
    wish = sys.argv[1]
    query = sys.argv[2] if len(sys.argv) > 2 else wish
    effort = sys.argv[3] if len(sys.argv) > 3 else search.EFFORT
    max_turns = int(sys.argv[4]) if len(sys.argv) > 4 else 0
    out = {}
    threads = [threading.Thread(target=one, args=(a, wish, query, effort, out, max_turns)) for a in search.AREA_NAMES]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    print("PROMPT EXAMPLE:\n" + search.search_prompt("North", wish, query) + "\n")
    for area in search.AREA_NAMES:
        sec, calls, text = out[area]
        print(f"===== {area}: {sec}s, {calls} web searches, effort={effort or 'default'}, max_turns={max_turns}")
        found = search.parse_results(text, area)
        if not found:
            print(text[:1500])
        for r in found:
            ok, why = checks.match_product(wish, r["product"])
            print(f"  [{'name ok' if ok else why}] {r['store']} | {r['address']} | {r['product']} | {r['price']} | {r['stock']}")
            print(f"       {r['url'][:100]} | {r['evidence'][:200]}")


if __name__ == "__main__":
    main()
