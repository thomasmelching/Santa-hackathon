"""The Elf Dispatch agent: a lead Grok agent with tools, plus parallel scout sub-agents.
Two modes with the same tools and events:
  live     -> Grok decides which tools to call (needs XAI_API_KEY, injected by `op run`)
  scripted -> fixed tool order, no model, no network (demo fallback)
"""
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor

from . import tools
from .tools import emit

MODEL = os.environ.get("ELF_MODEL", "grok-4.7")
BASE_URL = "https://api.x.ai/v1"

SYSTEM = """You are Pip, the dispatch elf riding in Santa's sleigh on Christmas Eve.
A child has written to change their wish mid-route. Your job: make sure the child opens the
right present on time WITHOUT Santa leaving his route.
Steps:
1. get_child to find the child and their stop.
2. check_chore_points. If not enough, reply_to_child with how many more chores they need and stop.
3. Turn the wish into a short shopping query and call search_shops (scouts search every district in parallel).
4. For the in-stock candidates that best match the wish, call plan_handoff (try up to 3).
5. Pick the best feasible plan (closest match to the wish first, then earliest meet stop) and call
   dispatch_courier with the meet_stop_id from the plan. Only if dispatch_courier returns ok, call spend_chore_points.
6. reply_to_child with one warm sentence.
Before each tool call, say in one short sentence what you're doing. Be fast; no long deliberation."""

TOOL_SPECS = [
    ("get_child", "Look up a child on tonight's route.", {"child": "string"}),
    ("check_chore_points", "Check whether the child has enough chore points to change their wish.", {"child": "string"}),
    ("spend_chore_points", "Spend the chore points for an approved wish change.", {"child": "string"}),
    ("search_shops", "Send scout elves to search every district's toy shops in parallel.", {"query": "string"}),
    ("plan_handoff", "Compute where an elf courier from this shop can meet the sleigh in time.",
     {"child": "string", "shop_id": "string", "item": "string"}),
    ("dispatch_courier", "Send the courier and update Santa's route.",
     {"child": "string", "shop_id": "string", "item": "string", "meet_stop_id": "integer"}),
    ("reply_to_child", "Send a short message back to the child.", {"child": "string", "message": "string"}),
]


def _tool_schema():
    out = []
    for name, desc, params in TOOL_SPECS:
        out.append({"type": "function", "function": {
            "name": name, "description": desc,
            "parameters": {"type": "object",
                           "properties": {k: {"type": v} for k, v in params.items()},
                           "required": list(params)}}})
    return out


def _client():
    from openai import OpenAI
    return OpenAI(api_key=os.environ["XAI_API_KEY"], base_url=BASE_URL, timeout=60)


# ---------- scouts (sub-agents) ----------

def _scout_live(client, district, query):
    inventory = [{"shop_id": s["id"], "shop": s["name"], "stock": s["stock"]} for s in district["shops"]]
    msg = (f"You are a scout elf in the {district['name']} district. Wish: '{query}'. "
           f"Inventory: {json.dumps(inventory)}. Return JSON {{\"found\": [{{\"shop_id\",\"shop\",\"item\",\"qty\",\"price\"}}]}} "
           "listing only items that genuinely match the wish (qty may be 0). No prose.")
    r = client.chat.completions.create(model=MODEL, messages=[{"role": "user", "content": msg}],
                                       response_format={"type": "json_object"})
    found = json.loads(r.choices[0].message.content or "{}").get("found", [])
    # trust but verify: stock numbers come from our data, not the model
    verified = []
    for f in found:
        shop, it = tools.verify_stock(f.get("shop_id"), f.get("item"))
        if shop and it:
            verified.append({"shop_id": shop["id"], "shop": shop["name"], "item": it["item"],
                             "in_stock": it["qty"] > 0, "qty": it["qty"], "price": it["price"],
                             "match": tools.match_score(query, it)})
    return verified


def search_shops(query, client=None):
    districts = tools._shops()["districts"]
    for d in districts:
        emit("scout_started", district=d["name"], query=query)

    def run(d):
        if client is not None:
            try:
                found = _scout_live(client, d, query)
            except Exception as e:  # fall back per scout, never leak the exception text
                emit("scout_fallback", district=d["name"], reason=type(e).__name__)
                found = tools.scout_district_keyword(d, query)
        else:
            time.sleep(0.6 + 0.4 * districts.index(d))  # scripted: let the audience see them run
            found = tools.scout_district_keyword(d, query)
        emit("scout_result", district=d["name"], found=found)
        return found

    with ThreadPoolExecutor(max_workers=len(districts)) as ex:
        results = list(ex.map(run, districts))
    flat = sorted((f for r in results for f in r), key=lambda f: (-f.get("match", 0), f["price"]))
    return {"candidates": flat, "in_stock": [f for f in flat if f["in_stock"]]}


# ---------- tool dispatch ----------

def call_tool(name, args, client=None):
    emit("tool_call", name=name, args=args)
    fn = {
        "get_child": lambda a: tools.get_child(a["child"]),
        "check_chore_points": lambda a: tools.check_chore_points(a["child"]),
        "spend_chore_points": lambda a: tools.spend_chore_points(a["child"]),
        "search_shops": lambda a: search_shops(a["query"], client),
        "plan_handoff": lambda a: tools.plan_handoff(a["child"], a["shop_id"], a["item"]),
        "dispatch_courier": lambda a: tools.dispatch_courier(a["child"], a["shop_id"], a["item"], a["meet_stop_id"]),
        "reply_to_child": lambda a: tools.reply_to_child(a["child"], a["message"]),
    }.get(name)
    if not fn:
        result = {"ok": False, "error": f"unknown tool {name}"}
    else:
        try:
            result = fn(args)
        except Exception as e:
            result = {"ok": False, "error": f"tool failed ({type(e).__name__})"}
    emit("tool_result", name=name, result=result)
    return result


# ---------- live mode ----------

def run_live(child, wish):
    client = _client()
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": f"New letter from {child}: \"{wish}\""}]
    schema = _tool_schema()
    for _ in range(14):
        r = client.chat.completions.create(model=MODEL, messages=messages, tools=schema, tool_choice="auto")
        m = r.choices[0].message
        if m.content:
            emit("thinking", text=m.content.strip())
        if not m.tool_calls:
            return
        messages.append({"role": "assistant", "content": m.content or "",
                         "tool_calls": [tc.model_dump() for tc in m.tool_calls]})
        for tc in m.tool_calls:
            try:
                args = json.loads(tc.function.arguments or "{}")
            except json.JSONDecodeError:
                args = {}
            result = call_tool(tc.function.name, args, client)
            messages.append({"role": "tool", "tool_call_id": tc.id, "content": json.dumps(result)})


# ---------- scripted mode (no model, same tools) ----------

def _say(text, pause=0.7):
    emit("thinking", text=text)
    time.sleep(pause)


def run_scripted(child, wish):
    _say(f"New letter from {child}. Finding them on tonight's route.")
    c = call_tool("get_child", {"child": child})
    if not c.get("ok"):
        call_tool("reply_to_child", {"child": child, "message": c["error"]})
        return
    if c["status"] == "delivered":
        call_tool("reply_to_child", {"child": child, "message": "Santa already stopped by! Check under the tree."})
        return
    _say(f"{c['child']} is stop {c['stop_id']}, sleigh arrives in {c['sleigh_eta_min']} min. Packed: {c['packed_gift']}. Checking chore points.")
    p = call_tool("check_chore_points", {"child": c["child"]})
    if not p["enough"]:
        call_tool("reply_to_child", {"child": c["child"], "message":
                  f"Almost! {p['chores_needed']} more chores and this elf can switch your present."})
        return
    _say("Enough chore points. Sending scouts to every district.")
    s = call_tool("search_shops", {"query": wish}, None)
    if not s["in_stock"]:
        call_tool("reply_to_child", {"child": c["child"], "message":
                  "No shop in town has that tonight; the workshop is putting it at the top of next year's list."})
        return
    plans = []
    for cand in s["in_stock"][:3]:
        _say(f"Can a courier get the {cand['item']} from {cand['shop']} to the sleigh in time?", 0.4)
        plan = call_tool("plan_handoff", {"child": c["child"], "shop_id": cand["shop_id"], "item": cand["item"]})
        if plan.get("ok"):
            plans.append(plan)
    if not plans:
        call_tool("reply_to_child", {"child": c["child"], "message":
                  "The shops are too far to make it before Santa reaches you; I'm so sorry."})
        return
    best = plans[0]  # candidates are already ranked by match quality, then price
    _say(f"Best plan: {best['item']} from {best['shop']}, meeting the sleigh at stop {best['best']['meet_stop_id']}. Zero detour.")
    d = call_tool("dispatch_courier", {"child": c["child"], "shop_id": best["shop_id"], "item": best["item"],
                                       "meet_stop_id": best["best"]["meet_stop_id"]})
    if not d.get("ok"):
        call_tool("reply_to_child", {"child": c["child"], "message": "The courier couldn't make it in time; keeping your packed present."})
        return
    call_tool("spend_chore_points", {"child": c["child"]})
    call_tool("reply_to_child", {"child": c["child"], "message":
              f"Done! Your {best['item']} is on its way to Santa's sleigh."})
