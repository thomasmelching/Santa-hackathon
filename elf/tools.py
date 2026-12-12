"""Elf tools. Every rule (chore points, stock, route timing) is enforced here in code,
never left to the model. Tools read the server's snapshot (data/state.json) and report
changes back as JSON-line events on stdout; the server owns and applies all state."""
import json
import math
import os
import time
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"


def emit(type_, **fields):
    """One JSON line per event. Never put env values or raw exceptions in here."""
    print(json.dumps({"type": type_, "ts": time.time(), **fields}), flush=True)


def _load(name):
    return json.loads((DATA / name).read_text())


def _state():
    return _load("state.json")


def _shops():
    return _load("shops.json")


def _dist(a, b):
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def _authorized(child):
    """The runner binds each dispatch to the letter's child (ELF_CHILD). The model can't pick another kid."""
    bound = os.environ.get("ELF_CHILD", "").strip().lower()
    if bound and str(child).strip().lower() != bound:
        return {"ok": False, "error": f"This dispatch is only for {os.environ['ELF_CHILD']}; refusing to act for {child}."}
    return None


def _find_stop(state, child):
    for s in state["stops"]:
        if s["child"].lower() == str(child).strip().lower():
            return s
    return None


def get_child(child):
    state = _state()
    s = _find_stop(state, child)
    if not s:
        names = ", ".join(x["child"] for x in state["stops"])
        return {"ok": False, "error": f"No child named {child} on tonight's route. Children: {names}"}
    return {
        "ok": True,
        "child": s["child"], "stop_id": s["id"], "street": s["street"],
        "packed_gift": s["gift"], "new_wish": s.get("wish"),
        "status": s["status"], "sleigh_eta_min": round(s["eta"] - state["clock"], 1),
    }


def check_chore_points(child):
    denied = _authorized(child)
    if denied:
        return denied
    state = _state()
    s = _find_stop(state, child)
    if not s:
        return {"ok": False, "error": f"Unknown child {child}"}
    cost = state["change_cost"]
    have = s["chore_points"]
    res = {"child": s["child"], "have": have, "cost": cost, "enough": have >= cost,
           "chores_needed": max(0, cost - have)}
    emit("chore_check", **res)
    return res


STOPWORDS = {"the", "and", "please", "want", "wish", "for", "new", "instead", "really", "would", "like", "can", "have"}


def match_score(query, it):
    """How many wish words this item matches (item name + tags). Code, not model."""
    words = [w.strip("!?.,'\"") for w in query.lower().replace("-", " ").split()]
    words = [w for w in words if len(w) > 2 and w not in STOPWORDS]
    hay = (it["item"] + " " + " ".join(it["tags"])).lower()
    return sum(1 for w in words if w in hay or w.rstrip("s") in hay)


def scout_district_keyword(district, query):
    """Plain keyword scout, used in scripted mode and as a check on the Grok scouts."""
    found = []
    for shop in district["shops"]:
        for it in shop["stock"]:
            sc = match_score(query, it)
            if sc:
                found.append({"shop_id": shop["id"], "shop": shop["name"], "item": it["item"],
                              "in_stock": it["qty"] > 0, "qty": it["qty"], "price": it["price"], "match": sc})
    return found


def verify_stock(shop_id, item):
    for d in _shops()["districts"]:
        for shop in d["shops"]:
            if shop["id"] == shop_id:
                for it in shop["stock"]:
                    if it["item"].lower() == str(item).lower():
                        return shop, it
                return shop, None
    return None, None


SAFETY_MIN = 3  # courier must arrive at least this many sleigh-minutes before the sleigh


def plan_handoff(child, shop_id, item):
    """Where can the courier meet the sleigh, at a stop Santa already makes, no later than the child's stop?"""
    denied = _authorized(child)
    if denied:
        return denied
    state = _state()
    s = _find_stop(state, child)
    if not s:
        return {"ok": False, "error": f"Unknown child {child}"}
    shop, it = verify_stock(shop_id, item)
    if not shop:
        return {"ok": False, "error": f"No shop {shop_id}"}
    if not it or it["qty"] <= 0:
        return {"ok": False, "error": f"{item} is not in stock at {shop['name']}"}
    courier = _shops()["courier"]
    now = state["clock"]
    options = []
    for stop in state["stops"]:
        if stop["status"] == "delivered" or stop["id"] > s["id"]:
            continue
        courier_min = courier["pickup_minutes"] + _dist(shop, stop) / courier["speed_per_min"]
        sleigh_min = stop["eta"] - now
        if courier_min + SAFETY_MIN <= sleigh_min:
            options.append({"meet_stop_id": stop["id"], "meet_child": stop["child"],
                            "courier_min": round(courier_min, 1), "sleigh_min": round(sleigh_min, 1),
                            "slack_min": round(sleigh_min - courier_min, 1)})
    if not options:
        return {"ok": False, "shop": shop["name"],
                "error": "Courier can't reach any remaining stop before the sleigh passes it."}
    # least disruption: earliest stop the courier can make (gift is in the sleigh soonest)
    best = min(options, key=lambda o: o["sleigh_min"])
    return {"ok": True, "shop": shop["name"], "shop_id": shop_id, "item": it["item"], "price": it["price"],
            "best": best, "detour_min": 0, "all_options": options}


_DISPATCHED: list = []  # one courier per letter (each run is its own process)


def dispatch_courier(child, shop_id, item, meet_stop_id):
    denied = _authorized(child)
    if denied:
        return denied
    plan = plan_handoff(child, shop_id, item)
    if not plan.get("ok"):
        return plan
    opt = next((o for o in plan["all_options"] if o["meet_stop_id"] == int(meet_stop_id)), None)
    if not opt:
        return {"ok": False, "error": f"Stop {meet_stop_id} isn't reachable in time; use one of "
                f"{[o['meet_stop_id'] for o in plan['all_options']]}"}
    state = _state()
    s = _find_stop(state, child)
    if not s:
        return {"ok": False, "error": f"Unknown child {child}"}
    if _DISPATCHED:
        return {"ok": False, "error": "A courier is already on the way for this letter."}
    cost = state["change_cost"]
    if s["chore_points"] < cost:  # enforced here, whatever order the model calls tools in
        return {"ok": False, "error": f"{s['child']} has {s['chore_points']} chore points; a change costs {cost}."}
    _DISPATCHED.append(s["id"])
    emit("points_spent", child=s["child"], spent=cost, left=s["chore_points"] - cost)
    emit("route_updated", child=s["child"], stop_id=s["id"], new_gift=plan["item"], shop=plan["shop"],
         shop_id=shop_id, meet_stop_id=opt["meet_stop_id"], meet_child=opt["meet_child"],
         courier_min=opt["courier_min"])
    return {"ok": True, "message": f"Courier dispatched: {plan['item']} from {plan['shop']} meets the "
            f"sleigh at stop {opt['meet_stop_id']} ({opt['meet_child']}) in {opt['courier_min']} min."}


def reply_to_child(child, message):
    denied = _authorized(child)
    if denied:
        return denied
    emit("reply", child=child, message=message)
    return {"ok": True}
