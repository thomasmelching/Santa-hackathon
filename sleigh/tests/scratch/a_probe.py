"""Lane A probe: which request shapes does xAI accept for web search, and how slow are they.

Run through `op run`. Prints shapes and timings only, never the key.
"""
import json
import os
import sys
import threading
import time

from openai import OpenAI

MODEL = os.environ.get("ELF_MODEL", "grok-4.7")
PROMPT = ("Find up to 3 physical stores in the Mission, Castro or Noe Valley in San Francisco that sell a "
          "Barbie doll. Reply with ONLY a JSON array of objects with keys store, address, product, price, "
          "url, stock, evidence. Be quick: at most 3 searches.")

VARIANTS = {
    "plain": {},
    "effort_low": {"reasoning": {"effort": "low"}},
    "max_tool_calls": {"max_tool_calls": 4},
    "location": {"_tool": {"user_location": {"type": "approximate", "country": "US",
                                             "city": "San Francisco", "region": "California"}}},
}


def one(name, extra, out):
    client = OpenAI(api_key=os.environ["XAI_API_KEY"], base_url="https://api.x.ai/v1",
                    max_retries=0, timeout=100.0)
    extra = dict(extra)
    tool = {"type": "web_search"}
    tool.update(extra.pop("_tool", {}))
    t0 = time.time()
    try:
        r = client.responses.create(model=MODEL, input=[{"role": "user", "content": PROMPT}],
                                    tools=[tool], **extra)
        kinds = [getattr(o, "type", "?") for o in (r.output or [])]
        usage = r.usage.model_dump() if r.usage else {}
        out[name] = {"ok": True, "sec": round(time.time() - t0, 1), "kinds": kinds,
                     "usage": {k: usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens")},
                     "text": (r.output_text or "")[:1500]}
    except Exception as exc:  # shape only
        status = getattr(exc, "status_code", None)
        body = ""
        try:
            body = json.dumps(getattr(exc, "body", None))[:300]
        except Exception:
            pass
        out[name] = {"ok": False, "sec": round(time.time() - t0, 1), "error": type(exc).__name__,
                     "status": status, "body": body}


def main():
    names = sys.argv[1:] or list(VARIANTS)
    out = {}
    threads = [threading.Thread(target=one, args=(n, VARIANTS[n], out)) for n in names]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    for n in names:
        print("=====", n)
        print(json.dumps(out.get(n), indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
