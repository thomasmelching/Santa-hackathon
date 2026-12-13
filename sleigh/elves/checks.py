"""Rules in code. The agents cannot get these wrong or be talked out of them.

Pure functions over the state object (see CONTRACT.md), plus geocode(), which looks an
address up on OpenStreetMap and caches the answer.
"""
import json
import math
import os
import re
import threading
import time
from pathlib import Path

# SLEIGH_DATA lets a test use its own data folder so it cannot clash with a running server.
DATA = Path(os.environ.get("SLEIGH_DATA") or Path(__file__).resolve().parent.parent / "data")

MIN_PER_KM = 1.5          # sleigh-minutes per kilometre
DWELL_MIN = 3.0           # sleigh-minutes at a kid's house
PICKUP_DWELL_MIN = 2.0    # sleigh-minutes at a store
MAX_ADDED_MIN = 25.0      # a pickup may add at most this much to the route
SF_BOX = (37.703, 37.835, -122.520, -122.355)   # south, north, west, east

FINISHED = {"delivered", "done"}
STOCK_ORDER = {"pickup_today": 0, "in_stock": 1, "listed": 2, "unknown": 3}


# ---------- state ----------

def load_state():
    """The server's latest snapshot. Retries briefly in case it is mid-write."""
    for _ in range(20):
        try:
            return json.loads((DATA / "state.json").read_text())
        except (FileNotFoundError, json.JSONDecodeError):
            time.sleep(0.05)
    raise RuntimeError("state.json is not readable")


def find_kid(state, kid_id):
    for s in state["stops"]:
        if s.get("kind") == "kid" and s["id"] == int(kid_id):
            return s
    return None


# ---------- route maths ----------

def km(a, b):
    lat1, lng1, lat2, lng2 = map(math.radians, (a["lat"], a["lng"], b["lat"], b["lng"]))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2
    return 6371.0 * 2 * math.asin(math.sqrt(h))


def travel_min(a, b):
    return km(a, b) * MIN_PER_KM


def dwell_min(stop):
    return PICKUP_DWELL_MIN if stop.get("kind") == "pickup" else DWELL_MIN


def in_sf(lat, lng):
    south, north, west, east = SF_BOX
    return south <= lat <= north and west <= lng <= east


def recompute_etas(state):
    """Arrival time for every stop not finished yet, from the sleigh's position and the clock."""
    pos = state["sleigh"]
    t = state["clock"]
    for s in state["stops"]:
        if s.get("status") in FINISHED:
            continue
        t += travel_min(pos, s)
        s["eta"] = round(t, 1)
        t += dwell_min(s)
        pos = s
    return state


def plan_insertion(state, kid_id, lat, lng):
    """Where a pickup at (lat, lng) fits before this kid's stop with the least added time."""
    kid = find_kid(state, kid_id)
    if not kid:
        return {"ok": False, "reason": "that kid is not on tonight's route"}
    if kid.get("status") == "delivered":
        return {"ok": False, "reason": "Santa already delivered to this kid"}
    store = {"lat": lat, "lng": lng}
    points = [state["sleigh"]]
    for s in state["stops"]:
        if s.get("status") in FINISHED:
            continue
        points.append(s)
        if s is kid:
            break
    best = None
    for a, b in zip(points, points[1:]):
        added = travel_min(a, store) + travel_min(store, b) - travel_min(a, b) + PICKUP_DWELL_MIN
        if best is None or added < best[0]:
            best = (added, b["id"])
    if best is None:
        return {"ok": False, "reason": "no room left on the route before this kid"}
    added, before_id = best
    if added > MAX_ADDED_MIN:
        return {"ok": False, "reason": f"adds {added:.0f} minutes, more than the {MAX_ADDED_MIN:.0f} allowed"}
    return {"ok": True, "added_min": round(added, 1), "insert_before_stop_id": before_id}


# ---------- does the product fit the wish ----------

STOP_WORDS = {
    "a", "an", "the", "toy", "toys", "new", "for", "please", "some", "my", "i", "want", "wants",
    "would", "like", "of", "with", "and", "set", "sets", "kit", "kids", "kid", "children", "little",
    "big", "one", "instead", "really", "to", "me", "her", "his", "their", "wish",
}
SYNONYMS = {
    "dog": ["dog", "puppy", "pup", "doggy", "doggie"],
    "cat": ["cat", "kitten", "kitty"],
    "doll": ["doll", "barbie"],
    "bear": ["bear", "teddy"],
    "teddy": ["teddy", "bear"],
    "car": ["car", "racer"],
    "truck": ["truck"],
    "robot": ["robot", "bot"],
    "dinosaur": ["dinosaur", "dino", "rex"],
    "bike": ["bike", "bicycle"],
    "blocks": ["blocks", "block", "bricks"],
}
# Things that match the words but are the wrong kind of product.
AVOID = {
    "dog": ["for dogs", "dog toy", "dog toys", "chew", "pet toy", "squeak", "leash", "collar", "treat", "pet supplies"],
    "cat": ["for cats", "cat toy", "cat toys", "catnip", "litter"],
    "barbie": ["book", "costume", "dvd", "blu-ray", "shirt", "pajama", "movie", "sticker", "soundtrack"],
    "*": ["gift card"],
}


def _words(text):
    return re.findall(r"[a-z0-9]+", str(text).lower())


def wish_keywords(wish):
    """Groups of acceptable words. Every group must be matched by the product name."""
    words = [w for w in _words(wish) if w not in STOP_WORDS] or _words(wish)
    groups = []
    for w in words:
        base = w[:-1] if w.endswith("s") and len(w) > 3 and w[:-1] in SYNONYMS else w
        groups.append(SYNONYMS.get(base, [base]))
    return groups


def match_product(wish, product, extra_avoid=()):
    """(ok, reason). The product name must contain the key words of the wish."""
    name = str(product or "").lower()
    if not name.strip():
        return False, "no product name"
    tokens = set(_words(name))
    tokens |= {t[:-1] for t in tokens if t.endswith("s") and len(t) > 3}
    for group in wish_keywords(wish):
        if not any(alt in tokens for alt in group):
            return False, f"product name does not mention {group[0]}"
    avoid = list(AVOID["*"]) + [str(a).lower() for a in extra_avoid if str(a).strip()]
    for w in _words(wish):
        avoid += AVOID.get(w, []) + AVOID.get(w.rstrip("s"), [])
    for phrase in avoid:
        if phrase in name:
            return False, f"looks like the wrong kind of product ({phrase})"
    return True, ""


# ---------- where is the store ----------

_geo_lock = threading.Lock()
_last_call = [0.0]


def _cache_path():
    return DATA / "geocode_cache.json"


def _read_cache():
    try:
        return json.loads(_cache_path().read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return {}


def _write_cache(cache):
    tmp = _cache_path().with_suffix(f".{os.getpid()}.tmp")
    tmp.write_text(json.dumps(cache, indent=1))
    tmp.replace(_cache_path())


def _lookup(query):
    import requests
    south, north, west, east = SF_BOX
    r = requests.get(
        "https://nominatim.openstreetmap.org/search",
        params={"q": query, "format": "json", "limit": 1, "countrycodes": "us",
                "viewbox": f"{west},{north},{east},{south}", "bounded": 1},
        headers={"User-Agent": "santa-sleigh-demo/1.0"}, timeout=8)
    r.raise_for_status()
    hits = r.json()
    if not hits:
        return None
    return {"lat": float(hits[0]["lat"]), "lng": float(hits[0]["lon"])}


def _lookup_census(query):
    """Second map source (US Census). It copes with post-office spellings such as 'Ofarrell St'."""
    import requests
    r = requests.get(
        "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress",
        params={"address": query, "benchmark": "Public_AR_Current", "format": "json"},
        headers={"User-Agent": "santa-sleigh-demo/1.0"}, timeout=8)
    r.raise_for_status()
    matches = r.json().get("result", {}).get("addressMatches", [])
    if not matches:
        return None
    c = matches[0]["coordinates"]
    return {"lat": float(c["y"]), "lng": float(c["x"])}


def geocode(address):
    """{'lat', 'lng'} for a street address in San Francisco, or None. Cached; one lookup a second."""
    key = " ".join(str(address).lower().split())
    if not key:
        return None
    with _geo_lock:
        cache = _read_cache()
        if key in cache:
            return cache[key]
        # Try the address as given, then without a suite or unit number.
        tries = [str(address)]
        simpler = re.sub(r"(?i)\b(suite|ste|unit|#)\s*[\w-]+,?", "", str(address)).strip()
        if simpler and simpler != str(address):
            tries.append(simpler)
        found = None
        for q in tries:
            wait = 1.1 - (time.time() - _last_call[0])
            if wait > 0:
                time.sleep(wait)
            try:
                found = _lookup(q)
            except Exception:
                found = None
            _last_call[0] = time.time()
            if found:
                break
        if not found:
            for q in tries:
                try:
                    found = _lookup_census(q)
                except Exception:
                    found = None
                if found:
                    break
        cache = _read_cache()
        cache[key] = found
        _write_cache(cache)
        return found


# ---------- one result through every rule ----------

def normalize_stock(value):
    v = str(value or "").strip().lower().replace(" ", "_").replace("-", "_")
    return v if v in STOCK_ORDER else "unknown"


def check_result(result, wish, state, kid_id, extra_avoid=(), geocoder=None):
    """Run one search result through every rule. Returns the result plus ok, reason and route numbers."""
    out = dict(result)
    out["stock"] = normalize_stock(result.get("stock"))
    out["stock_rank"] = STOCK_ORDER[out["stock"]]

    def fail(reason):
        out.update(ok=False, reason=reason)
        return out

    if not str(result.get("store") or "").strip():
        return fail("no store name")
    ok, reason = match_product(wish, result.get("product"), extra_avoid)
    if not ok:
        return fail(reason)
    address = str(result.get("address") or "")
    if not (re.search(r"san francisco", address, re.I) or re.search(r"\b941\d\d\b", address)):
        return fail("address is not in San Francisco")
    spot = (geocoder or geocode)(address)
    if not spot:
        return fail("address not found on the map")
    if not in_sf(spot["lat"], spot["lng"]):
        return fail("store is outside San Francisco")
    plan = plan_insertion(state, kid_id, spot["lat"], spot["lng"])
    if not plan["ok"]:
        return fail(plan["reason"])
    out.update(ok=True, reason="", lat=spot["lat"], lng=spot["lng"],
               added_min=plan["added_min"], insert_before_stop_id=plan["insert_before_stop_id"])
    return out


def rank(passed):
    """Best first: strongest stock evidence, then fewest minutes added."""
    return sorted(passed, key=lambda r: (r["stock_rank"], r["added_min"]))
