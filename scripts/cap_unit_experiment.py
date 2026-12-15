#!/usr/bin/env python3
"""Open-interest cap experiment on Hyperliquid TESTNET builder-deployed perp dexes.

Question: is the published per-coin cap (perpDexLimits.coinToOiCap, in notional) compared with
the two-sided open interest that the `openInterest` field reports, or with one side of it?

Method: two accounts trade with each other in a market that has a small cap, in small steps,
until an order that would open more is refused. Every step is appended to the file named by
CAP_TEST_LOG (default: steps.json in the current directory), which holds account addresses and
is not meant to be published; scripts/check_cap_unit.py --reduce turns it into the stored form.

This is the script behind data/processed/cap_unit_testnet.json. It is not needed to reproduce
any number: scripts/check_cap_unit.py works from the stored log. It needs the packages
hyperliquid-python-sdk and eth-account, which are not dependencies of this repository.

Keys. Account A is read from the environment variable CAP_TEST_KEY_A. Account B is a
throwaway key stored in the file named by CAP_TEST_KEYFILE_B (created by `setup`, to be deleted
after the experiment). No key is printed, logged or written anywhere else. The script talks to
the testnet endpoints only and refuses any other base URL.

Commands:
  setup                         create the throwaway key if missing; print the two addresses
  fund <usdc>                   A sends spot USDC to B
  unify                         put B in unifiedAccount mode
  lev <coin> <leverage>         set cross leverage for both accounts
  snap <coin> [note]            record market, limits and both accounts
  cross <coin> <sz> <px> <A|B>  the named account buys sz from the other at px
  probe <coin> <sz> <px> <A|B> <buy|sell> [ioc]
                                one order alone (to read a rejection text); cancelled if it rests
  cancelall <coin>              cancel open orders of both accounts in that coin
  back                          B sends its spot USDC back to A
  quote <coin> <bid px> <ask px> <size> <polls> [keep]
                                rest a reduce-only bid (B) and ask (A; 0 for none) away from the
                                oracle and record the mark, so that mark and oracle differ and a
                                later step can tell which price the cap test uses
"""
import json
import os
import sys
import time

import eth_account
from hyperliquid.exchange import Exchange
from hyperliquid.info import Info
from hyperliquid.utils import constants

BASE = constants.TESTNET_API_URL
assert BASE == "https://api.hyperliquid-testnet.xyz", "testnet only"
LOG = os.environ.get("CAP_TEST_LOG", "steps.json")


def load_accounts(create=False):
    main_key = os.environ["CAP_TEST_KEY_A"]
    a = eth_account.Account.from_key(main_key)
    path = os.environ["CAP_TEST_KEYFILE_B"]
    if not os.path.exists(path):
        if not create:
            raise SystemExit("throwaway key file missing; run setup")
        fresh = eth_account.Account.create()
        with open(path, "w") as f:
            f.write(fresh.key.hex())
    with open(path) as f:
        b = eth_account.Account.from_key(f.read().strip())
    return a, b


def retry(fn, *args, **kwargs):
    err = None
    for attempt in range(6):
        try:
            return fn(*args, **kwargs)
        except Exception as e:  # network drop or rate limit
            err = e
            time.sleep(2 + 2 * attempt)
    raise err


def log(entry):
    entry["time"] = int(time.time() * 1000)
    data = []
    if os.path.exists(LOG):
        with open(LOG, encoding="utf-8") as f:
            data = json.load(f)
    data.append(entry)
    with open(LOG, "w", encoding="utf-8", newline="\n") as f:
        json.dump(data, f, indent=1)
    return entry


def market(info, coin):
    dex = coin.split(":")[0]
    mc = retry(info.post, "/info", {"type": "metaAndAssetCtxs", "dex": dex})
    ctx = None
    for u, c in zip(mc[0]["universe"], mc[1]):
        if u["name"] == coin:
            ctx = {k: c.get(k) for k in ("openInterest", "markPx", "oraclePx", "midPx", "premium", "dayNtlVlm")}
            ctx["universe"] = u
    lim = retry(info.post, "/info", {"type": "perpDexLimits", "dex": dex})
    cap = dict(lim.get("coinToOiCap", [])).get(coin)
    atcap = retry(info.post, "/info", {"type": "perpsAtOpenInterestCap", "dex": dex})
    dex_ntl = None
    try:
        dex_ntl = sum(float(c["openInterest"]) * float(c["markPx"]) for c in mc[1])
    except Exception:
        pass
    return {
        "coin": coin, "ctx": ctx, "coinToOiCap": cap, "totalOiCap": lim.get("totalOiCap"),
        "oiSzCapPerPerp": lim.get("oiSzCapPerPerp"), "perpsAtOpenInterestCap": atcap,
        "dexSumOiTimesMark": dex_ntl,
        "oiTimesMark": float(ctx["openInterest"]) * float(ctx["markPx"]) if ctx else None,
        "oiTimesOracle": float(ctx["openInterest"]) * float(ctx["oraclePx"]) if ctx else None,
    }


def account(info, address, coin):
    dex = coin.split(":")[0]
    st = retry(info.post, "/info", {"type": "clearinghouseState", "user": address, "dex": dex})
    pos = [p["position"] for p in st.get("assetPositions", []) if p["position"]["coin"] == coin]
    oo = retry(info.post, "/info", {"type": "openOrders", "user": address, "dex": dex})
    spot = retry(info.post, "/info", {"type": "spotClearinghouseState", "user": address})
    return {
        "address": address,
        "position": [{k: p.get(k) for k in ("szi", "entryPx", "positionValue", "marginUsed", "leverage")} for p in pos],
        "dexAccountValue": st.get("marginSummary", {}).get("accountValue"),
        "openOrders": [{k: o.get(k) for k in ("coin", "side", "limitPx", "sz", "oid")} for o in oo],
        "spotUsdc": [b["total"] for b in spot.get("balances", []) if b["coin"] == "USDC"],
        "mode": retry(info.post, "/info", {"type": "userAbstraction", "user": address}),
    }


def snapshot(info, a, b, coin):
    return {"market": market(info, coin), "A": account(info, a.address, coin), "B": account(info, b.address, coin)}


def main():
    cmd = sys.argv[1]
    a, b = load_accounts(create=(cmd == "setup"))
    info = Info(BASE, skip_ws=True)
    if cmd == "setup":
        print("A", a.address)
        print("B", b.address)
        return
    dexs = [""]
    coin = sys.argv[2] if len(sys.argv) > 2 and ":" in sys.argv[2] else None
    if coin:
        dexs.append(coin.split(":")[0])
    ex = {"A": Exchange(a, BASE, perp_dexs=dexs), "B": Exchange(b, BASE, perp_dexs=dexs)}
    acct = {"A": a, "B": b}

    if cmd == "fund":
        amount = float(sys.argv[2])
        r = ex["A"].send_asset(b.address, "spot", "spot", "USDC", amount)
        print(json.dumps(log({"cmd": cmd, "amount": amount, "response": r})))
    elif cmd == "back":
        spot = retry(info.post, "/info", {"type": "spotClearinghouseState", "user": b.address})
        total = [float(x["total"]) - float(x["hold"]) for x in spot.get("balances", []) if x["coin"] == "USDC"]
        amount = float(sys.argv[2]) if len(sys.argv) > 2 else (int(total[0] * 1e6) / 1e6 if total else 0.0)
        r = ex["B"].send_asset(a.address, "spot", "spot", "USDC", amount) if amount > 0 else "nothing to send"
        print(json.dumps(log({"cmd": cmd, "amount": amount, "response": r})))
    elif cmd == "unify":
        r = ex["B"].user_set_abstraction(b.address, "unifiedAccount")
        print(json.dumps(log({"cmd": cmd, "response": r, "mode": retry(info.post, "/info", {"type": "userAbstraction", "user": b.address})})))
    elif cmd == "lev":
        lev = int(sys.argv[3])
        r = {k: ex[k].update_leverage(lev, coin, True) for k in ("A", "B")}
        print(json.dumps(log({"cmd": cmd, "coin": coin, "leverage": lev, "response": r})))
    elif cmd == "snap":
        e = log({"cmd": cmd, "note": " ".join(sys.argv[3:]), **snapshot(info, a, b, coin)})
        print(json.dumps(e))
    elif cmd == "cross":
        sz, px, buyer = float(sys.argv[3]), float(sys.argv[4]), sys.argv[5]
        seller = "B" if buyer == "A" else "A"
        before = snapshot(info, a, b, coin)
        rest = ex[seller].order(coin, False, sz, px, {"limit": {"tif": "Gtc"}})
        entry = {"cmd": cmd, "coin": coin, "sz": sz, "px": px, "buyer": buyer, "seller": seller, "before": before, "sellResponse": rest}
        log(dict(entry, stage="after resting sell"))
        take = None
        time.sleep(float(os.environ.get("CAP_TEST_WAIT", "0")))  # optional pause so the mark settles
        pre = market(info, coin)  # market state with the sell resting, just before the taker
        entry["marketJustBeforeTaker"] = pre
        if "error" not in json.dumps(rest):
            take = ex[buyer].order(coin, True, sz, px, {"limit": {"tif": "Ioc"}})
        time.sleep(1.5)
        mid = snapshot(info, a, b, coin)
        cancels = []
        for o in mid[seller]["openOrders"]:
            if o["coin"] == coin and o["side"] == "A" and float(o["limitPx"]) == px:
                cancels.append(ex[seller].cancel(coin, o["oid"]))
        time.sleep(1.0)
        after = snapshot(info, a, b, coin)
        e = log(dict(entry, stage="done", buyResponse=take, cancels=cancels, after=after))
        m0, m1 = before["market"], after["market"]
        print(json.dumps({"sell": rest, "buy": take, "cancels": cancels, "preTaker": [pre["ctx"]["markPx"], pre["ctx"]["oraclePx"], pre["ctx"]["openInterest"]],
                          "oi": [m0["ctx"]["openInterest"], m1["ctx"]["openInterest"]],
                          "oiTimesMark": [m0["oiTimesMark"], m1["oiTimesMark"]], "mark": m1["ctx"]["markPx"], "oracle": m1["ctx"]["oraclePx"],
                          "cap": m1["coinToOiCap"], "atCap": m1["perpsAtOpenInterestCap"],
                          "posA": after["A"]["position"], "posB": after["B"]["position"]}))
    elif cmd == "probe":
        sz, px, who, side = float(sys.argv[3]), float(sys.argv[4]), sys.argv[5], sys.argv[6]
        tif = "Ioc" if len(sys.argv) > 7 and sys.argv[7] == "ioc" else "Gtc"
        before = snapshot(info, a, b, coin)
        r = ex[who].order(coin, side == "buy", sz, px, {"limit": {"tif": tif}})
        time.sleep(1.0)
        mid = snapshot(info, a, b, coin)
        cancels = [ex[who].cancel(coin, o["oid"]) for o in mid[who]["openOrders"] if o["coin"] == coin]
        after = snapshot(info, a, b, coin)
        log({"cmd": cmd, "coin": coin, "sz": sz, "px": px, "who": who, "side": side, "tif": tif, "before": before, "response": r, "cancels": cancels, "after": after})
        print(json.dumps({"response": r, "cancels": cancels, "oiTimesMark": before["market"]["oiTimesMark"], "atCap": before["market"]["perpsAtOpenInterestCap"]}))
    elif cmd == "cancelall":
        s = snapshot(info, a, b, coin)
        r = [ex[k].cancel(coin, o["oid"]) for k in ("A", "B") for o in s[k]["openOrders"] if o["coin"] == coin]
        print(json.dumps(log({"cmd": cmd, "coin": coin, "response": r})))
    elif cmd == "quote":
        bid, ask, sz, polls = float(sys.argv[3]), float(sys.argv[4]), float(sys.argv[5]), int(sys.argv[6])
        keep = len(sys.argv) > 7 and sys.argv[7] == "keep"
        # A is long and sells (reduces); B is short and buys (reduces). Neither order opens.
        ra = ex["A"].order(coin, False, sz, ask, {"limit": {"tif": "Alo"}}, reduce_only=True) if ask > 0 else "no ask requested"
        rb = ex["B"].order(coin, True, sz, bid, {"limit": {"tif": "Alo"}}, reduce_only=True)
        series = []
        for _ in range(polls):
            time.sleep(5)
            m = market(info, coin)
            series.append({"t": int(time.time() * 1000), "markPx": m["ctx"]["markPx"], "oraclePx": m["ctx"]["oraclePx"],
                           "midPx": m["ctx"]["midPx"], "openInterest": m["ctx"]["openInterest"], "atCap": m["perpsAtOpenInterestCap"]})
        cancels = []
        if not keep:
            s = snapshot(info, a, b, coin)
            cancels = [ex[k].cancel(coin, o["oid"]) for k in ("A", "B") for o in s[k]["openOrders"] if o["coin"] == coin]
        log({"cmd": "quote_watch", "coin": coin, "bid": bid, "ask": ask, "sz": sz, "askResponse": ra, "bidResponse": rb,
             "series": series, "cancels": cancels, "kept": keep})
        print(json.dumps({"ask": ra, "bid": rb, "cancels": cancels})[:600])
    else:
        raise SystemExit("unknown command")


if __name__ == "__main__":
    main()
