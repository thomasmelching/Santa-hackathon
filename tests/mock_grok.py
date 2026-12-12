"""Fake xAI endpoint for testing the LIVE code path without a key or credits.
Speaks OpenAI-compatible /v1/chat/completions with tool calls, like Grok does.
Run: .venv/bin/uvicorn tests.mock_grok:app --port 8799
"""
import json
import re
import time
import uuid

from fastapi import FastAPI, Request

app = FastAPI()
CALLS = []  # request log, for assertions


def _resp(message):
    return {"id": "mock-" + uuid.uuid4().hex[:8], "object": "chat.completion", "created": int(time.time()),
            "model": "grok-4.7", "choices": [{"index": 0, "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                                              "message": {"role": "assistant", **message}}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}


def _call(name, **args):
    return {"id": "call_" + uuid.uuid4().hex[:8], "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)}}


@app.post("/v1/chat/completions")
async def chat(req: Request):
    body = await req.json()
    auth = req.headers.get("authorization", "")
    CALLS.append({"model": body.get("model"), "has_tools": bool(body.get("tools")), "auth_present": bool(auth)})
    msgs = body["messages"]

    # scout sub-agent: JSON mode, inventory in the prompt
    if body.get("response_format", {}).get("type") == "json_object":
        prompt = msgs[-1]["content"]
        wish = re.search(r"Wish: '(.*?)'", prompt).group(1).lower()
        inv = json.loads(prompt.split("Inventory: ", 1)[1].rsplit(". Return JSON", 1)[0])
        found = [{"shop_id": s["shop_id"], "shop": s["shop"], "item": it["item"], "qty": it["qty"], "price": it["price"]}
                 for s in inv for it in s["stock"] if any(t in wish for t in it["tags"])]
        return _resp({"content": json.dumps({"found": found})})

    # lead agent: decide the next tool from what has happened so far
    user = next(m["content"] for m in msgs if m["role"] == "user")
    child = re.search(r"New letter from (\w+)", user).group(1)
    wish = re.search(r"<wish>(.*?)</wish>", user, re.S).group(1)
    done = {}
    for m in msgs:
        if m["role"] == "assistant":
            for tc in m.get("tool_calls") or []:
                done.setdefault(tc["function"]["name"], tc["id"])
    results = {m["tool_call_id"]: json.loads(m["content"]) for m in msgs if m["role"] == "tool"}

    def result(name):
        return results.get(done.get(name))

    if "get_child" not in done:
        return _resp({"content": f"Looking up {child} on tonight's route.", "tool_calls": [_call("get_child", child=child)]})
    if not result("get_child").get("ok"):
        return _resp({"tool_calls": [_call("reply_to_child", child=child, message=result("get_child")["error"])]})
    if "search_shops" not in done:
        return _resp({"content": "Sending scouts to every district.", "tool_calls": [_call("search_shops", query=wish)]})
    stock = result("search_shops")["in_stock"]
    if "plan_handoff" not in done:
        if not stock:
            return _resp({"tool_calls": [_call("reply_to_child", child=child, message="No shop has that tonight.")]})
        best = stock[0]
        return _resp({"content": f"Checking a courier for {best['item']}.",
                      "tool_calls": [_call("plan_handoff", child=child, shop_id=best["shop_id"], item=best["item"])]})
    plan = result("plan_handoff")
    if "dispatch_courier" not in done:
        if not plan.get("ok"):
            return _resp({"tool_calls": [_call("reply_to_child", child=child, message=plan["error"])]})
        return _resp({"content": "Dispatching the courier.", "tool_calls": [_call(
            "dispatch_courier", child=child, shop_id=plan["shop_id"], item=plan["item"],
            meet_stop_id=plan["best"]["meet_stop_id"])]})
    if "reply_to_child" not in done:
        return _resp({"tool_calls": [_call("reply_to_child", child=child, message=f"Your {plan['item']} is on its way!")]})
    return _resp({"content": "All done."})


@app.get("/calls")
def calls():
    return CALLS
