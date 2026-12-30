#!/usr/bin/env python3
"""Aggressive live paper-trading bot for predicted.gg forex race.

Auth: CT_API_KEY env var if set; otherwise the Muse dynamic-credentials
surrogate for custom.predicted-gg (key never stored in this repo).
Orders are tagged client_order_id=mf1.<commit8>.<n> as the bounty requires.
Dry-run by default; pass --live to actually place paper orders.
State (open positions, order counter) persists in state.json beside this file.

Slicing: one $16k slice per symbol per run (venue caps one opening order at
25% of equity), up to 4 slices/symbol and ~4.2x equity gross. Run every
15 minutes. Legacy positions from the pre-aggressive commit are closed on
the first live run under the new commit8 (3 fresh-tag orders), then rebuilt
as slices; live ordering is refused under the legacy commit8 so no more
old-tag orders can dilute the >=80% new-tag ratio.
"""
import argparse, json, os, sys, time, urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from strategy import (PAIRS, MAX_SYMBOLS, MAX_SLICES_PER_SYMBOL, MAX_GROSS_X,
                      SLICE_USD, LEGACY_COMMIT8, signal, exit_reason,
                      qty_for, scale_factor)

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

def kraken_closes(pair, interval=15):
    url = f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={interval}"
    with urllib.request.urlopen(url, timeout=30) as r:
        d = json.loads(r.read().decode())
    if d.get("error"):
        raise RuntimeError(d["error"])
    series = next(v for k, v in d["result"].items() if k != "last")
    return [float(c[4]) for c in series]  # closes

def load_state():
    if os.path.exists(STATE):
        s = json.load(open(STATE))
    else:
        s = {"counter": 0, "positions": {}}
    s.setdefault("loss_streak", 0)
    # Mark pre-aggressive positions (no slices field) as legacy.
    for pos in s["positions"].values():
        pos.setdefault("slices", 0)
        pos.setdefault("legacy", pos["slices"] == 0)
    return s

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

def usd_per_base(symbol, closes):
    if symbol.startswith("USD-"):
        return 1.0
    if symbol.endswith("-USD.MASSIVE_FX"):
        return closes[symbol][-1]
    if symbol == "EUR-GBP.MASSIVE_FX" and "EUR-USD.MASSIVE_FX" in closes:
        return closes["EUR-USD.MASSIVE_FX"][-1]
    return None

def gross_usd(state, closes):
    total = 0.0
    for symbol, pos in state["positions"].items():
        upb = usd_per_base(symbol, closes) if symbol in closes else None
        if upb:
            total += abs(float(pos["qty"])) * upb
    return total

def close_position(state, symbol, pos, closes, live, why):
    close_side = "sell" if pos["side"] == "buy" else "buy"
    place(state, symbol, close_side, pos["qty"], live, "close")
    price = closes[symbol][-1] if symbol in closes else pos["entry_price"]
    move = (price - pos["entry_price"]) / pos["entry_price"]
    if pos["side"] == "sell":
        move = -move
    state["loss_streak"] = state["loss_streak"] + 1 if move < 0 else 0
    print(symbol, "exit", why, f"move={move:+.4%}", "loss_streak", state["loss_streak"])
    del state["positions"][symbol]

def run_once(live):
    state = load_state()
    now = datetime.now(timezone.utc)
    print(f"== {now.isoformat()} live={live} commit8={COMMIT8}")
    if live and COMMIT8 in (LEGACY_COMMIT8, "pending0"):
        print("REFUSING live orders under legacy/pending commit8; "
              "update commit8.txt to the aggressive commit first")
        return
    acct = api("GET", "/v1/account")
    data = acct.get("data", acct)
    equity = float(data.get("equity") or 100000)
    print("equity", equity, "cash", data.get("cash"))
    closes = {}
    for symbol, pair in PAIRS:
        try:
            closes[symbol] = kraken_closes(pair)
        except Exception as e:
            print(symbol, "quote error", e)
    # 1) close legacy positions first (fresh-tag orders, then rebuild sliced)
    for symbol, pos in list(state["positions"].items()):
        if pos.get("legacy"):
            close_position(state, symbol, pos, closes, live, "legacy_rebuild")
    # 2) exits: stop/take/max-hold, plus signal flip against the position
    sigs = {}
    for symbol, _ in PAIRS:
        if symbol in closes:
            sigs[symbol] = signal(symbol, closes[symbol])
    for symbol, pos in list(state["positions"].items()):
        if symbol not in closes:
            continue
        price = closes[symbol][-1]
        held = (now.timestamp() - pos["opened_at"]) / 3600
        why = exit_reason(pos["entry_price"], price, pos["side"], held)
        s = sigs.get(symbol)
        if not why and s and s.side != "flat" and s.side != pos["side"] and s.strength >= 0.6:
            why = "signal_flip"
        if why:
            close_position(state, symbol, pos, closes, live, why)
    # 3) entries/adds: one slice per symbol per run, strongest first
    scale = scale_factor(equity, state["loss_streak"])
    print("scale", scale, "gross_usd", round(gross_usd(state, closes)))
    ranked = sorted((s for s in sigs.values() if s.side != "flat"),
                    key=lambda s: -s.strength)
    for s in ranked:
        print(s.symbol, s.side, round(s.strength, 2), s.reason)
    if scale > 0:
        for s in ranked:
            pos = state["positions"].get(s.symbol)
            if pos and pos["side"] != s.side:
                continue
            if not pos and len(state["positions"]) >= MAX_SYMBOLS:
                continue
            if pos and pos["slices"] >= MAX_SLICES_PER_SYMBOL:
                continue
            if gross_usd(state, closes) + SLICE_USD * scale > MAX_GROSS_X * equity:
                print("gross cap reached")
                break
            price = closes[s.symbol][-1]
            qty = qty_for(s.symbol, price, SLICE_USD * scale,
                          usd_per_base(s.symbol, closes))
            place(state, s.symbol, s.side, qty, live, "open")
            if pos:
                old_qty = float(pos["qty"])
                pos["entry_price"] = (pos["entry_price"] * old_qty
                                      + price * float(qty)) / (old_qty + float(qty))
                pos["qty"] = str(int(old_qty + float(qty)))
                pos["slices"] += 1
            else:
                state["positions"][s.symbol] = {
                    "side": s.side, "qty": qty, "entry_price": price,
                    "opened_at": now.timestamp(), "reason": s.reason,
                    "slices": 1, "legacy": False}
    save_state(state)
    print("open positions:", {k: (v["side"], v["qty"], v["slices"])
                              for k, v in state["positions"].items()})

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
