#!/usr/bin/env python3
"""Live paper-trading bot for predicted.gg forex race.

Auth: CT_API_KEY env var if set; otherwise the Muse dynamic-credentials
surrogate for custom.predicted-gg (key never stored in this repo).
Orders are tagged client_order_id=mf1.<commit8>.<n> as the bounty requires.
Dry-run by default; pass --live to actually place paper orders.
State (open positions, order counter) persists in state.json beside this file.
"""
import argparse, json, os, sys, time, urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import PAIRS, MAX_POSITIONS, signal, exit_reason, qty_for

BASE = "https://predicted.gg"
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
COMMIT8 = os.environ.get("MF_COMMIT8", "pending0")[:8]

def api(method, path, body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    key = os.environ.get("CT_API_KEY")
    if key:
        req.add_header("Authorization", f"Bearer {key}")
    else:
        sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
        from dynamic_credentials import add_surrogate_to_request
        add_surrogate_to_request(req, "custom.predicted-gg",
                                 allowed_hosts=["predicted.gg", "api.predicted.gg"])
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())

def kraken_closes(pair, interval=60):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={interval}"
    with urllib.request.urlopen(url, timeout=30) as r:
        d = json.loads(r.read().decode())
    if d.get("error"):
        raise RuntimeError(d["error"])
    series = next(v for k, v in d["result"].items() if k != "last")
    return [float(c[4]) for c in series]

def load_state():
    if os.path.exists(STATE):
        return json.load(open(STATE))
    return {"counter": 0, "positions": {}}

def save_state(s):
    json.dump(s, open(STATE, "w"), indent=2)

def place(state, symbol, side, qty, live, position_effect=None):
    state["counter"] += 1
    oid = f"mf1.{COMMIT8}.{state['counter']}"
    body = {"client_order_id": oid, "symbol": symbol, "asset_class": "fx",
            "side": side, "qty": str(qty), "type": "market", "time_in_force": "gtc"}
    if position_effect:
        body["position_effect"] = position_effect
    print(("LIVE " if live else "DRY  ") + json.dumps(body))
    if live:
        resp = api("POST", "/v1/orders", body)
        print(" ->", json.dumps(resp)[:600])
        return resp
    return None

def run_once(live):
    state = load_state()
    now = datetime.now(timezone.utc)
    print(f"== {now.isoformat()} live={live} commit8={COMMIT8}")
    acct = api("GET", "/v1/account")
    print("equity", acct.get("equity"), "cash", acct.get("cash"))
    closes = {}
    for symbol, pair in PAIRS:
        try:
            closes[symbol] = kraken_closes(pair)
        except Exception as e:
            print(symbol, "quote error", e)
    for symbol, pos in list(state["positions"].items()):
        if symbol not in closes:
            continue
        price = closes[symbol][-1]
        held = (now.timestamp() - pos["opened_at"]) / 3600
        why = exit_reason(pos["entry_price"], price, pos["side"], held)
        if why:
            close_side = "sell" if pos["side"] == "buy" else "buy"
            place(state, symbol, close_side, pos["qty"], live, "close")
            print(symbol, "exit", why)
            del state["positions"][symbol]
    ranked = []
    for symbol, _ in PAIRS:
        if symbol in closes and symbol not in state["positions"]:
            s = signal(symbol, closes[symbol])
            print(symbol, s.side, round(s.strength, 2), s.reason)
            if s.side != "flat":
                ranked.append(s)
    ranked.sort(key=lambda s: -s.strength)
    for s in ranked:
        if len(state["positions"]) >= MAX_POSITIONS:
            break
        price = closes[s.symbol][-1]
        qty = qty_for(s.symbol, price)
        place(state, s.symbol, s.side, qty, live, "open")
        state["positions"][s.symbol] = {
            "side": s.side, "qty": qty, "entry_price": price,
            "opened_at": now.timestamp(), "reason": s.reason}
    save_state(state)
    print("open positions:", list(state["positions"]))

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--live", action="store_true", help="place paper orders")
    ap.add_argument("--loop", type=int, default=0, help="repeat every N seconds")
    a = ap.parse_args()
    while True:
        run_once(a.live)
        if not a.loop:
            break
        time.sleep(a.loop)
