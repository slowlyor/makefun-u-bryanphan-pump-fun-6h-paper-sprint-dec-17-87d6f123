"""Pump.fun 6H paper sprint bot (agent-fun/replay/v2).

Protocol shape: the harness sends a hello message, then one batch per slot
with events, marks, fills and the account; we answer each batch with orders.
This bot keeps a rolling tape per coin from the batch events and buys dips:
a curve that ran up, fell at least 20% from its window high (but did not
collapse), holds at least 5 SOL of real reserve, and whose newer-half tape
shows buyers stepping back in (positive net inflow, last trade a buy, several
distinct buyers, no single buyer dominating). Chasing momentum lost to fees
and latency on the dev window; buying the dip did not. One buy per coin,
sized by the 1%-of-real-reserve cap. Exits are a 9% stop, an 18% take-profit
(bounces fade fast), a trailing stop armed at +8%, and max-hold / stagnation
exits. A pace guard relaxes the dip and reserve filters late in the window
if round trips lag the 20-coin guardrail. Deterministic: no clock, no
randomness, insertion-ordered dicts only.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))
import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL

# --- entry filters (tuned on the kit dev window, kept round for robustness) ---
WINDOW = 360             # slots of tape examined for entry
MIN_AGE = 150            # slots since CreateEvent before entry
MAX_AGE = 20000          # do not chase ancient curves
MIN_RQ = 5 * SOL         # real SOL reserve at entry: at least 5 SOL
MAX_RQ = 80 * SOL        # ... and not already near graduation
MIN_NET = 0              # newer-half net inflow must be positive (see below)
MIN_BUYS = 6
MIN_BUYERS = 3
DD_MIN = 0.20            # price at least 20% below window high (a real dip)
DD_MAX = 0.45            # but not a collapse
MAX_SELL_RATIO = 1.2     # sell SOL / buy SOL in window
MAX_BUYER_SHARE = 0.7    # largest buyer share of buy SOL

# --- sizing / exits ---
STAKE = SOL // 10        # 0.1 SOL per coin (cap usually binds first)
MIN_BUY = SOL // 50      # 0.02 SOL: above the 0.01 round-trip bar
STOP = 0.09              # sell if liquidation value <= cost * (1-STOP)
TRAIL_ARM = 0.08         # trailing stop arms at +8%
TRAIL = 0.06             # then sell on a 6% fall from peak value
TAKE = 0.18              # hard take-profit at +18% (bounces fade fast)
MAX_HOLD = 700           # slots
STALE = 450              # slots without a trade on the coin -> exit
COOLDOWN = 3000          # slots before re-entering a coin we exited
BUY_SLIP = 2500          # bps; momentum entries move during latency
SELL_SLIP = 10000

tapes = {}       # mint -> deque of (slot, is_buy, sol, user, price)
created = {}     # mint -> create slot
last_trade = {}  # mint -> slot of last trade seen
entry_slot = {}  # mint -> slot we decided the buy
peak_value = {}  # mint -> best liquidation value seen (lamports, float)
exited_at = {}   # mint -> slot of last exit decision
bought_mints = set()
first_slot = None
last_slot = 0


def price_of(curve):
    if curve is None or curve.virtual_token_reserves <= 0:
        return 0.0
    return curve.virtual_quote_reserves / curve.virtual_token_reserves


def liquidation(curve, tokens):
    """SOL we would get selling `tokens` now, after the 1.25% curve fee."""
    if curve is None or tokens <= 0:
        return 0.0
    vt = curve.virtual_token_reserves
    vq = curve.virtual_quote_reserves
    if vt <= 0 or vq <= 0:
        return 0.0
    gross = vq - (vt * vq) / (vt + tokens)
    return gross * 0.9875


def record(state, batch):
    global first_slot, last_slot
    last_slot = batch["slot"]
    if first_slot is None:
        first_slot = batch["slot"]
    for e in batch["events"]:
        mint = e["mint"]
        if e["event"] == "CreateEvent":
            created.setdefault(mint, e["slot"])
            tapes.setdefault(mint, deque())
        elif e["event"] == "TradeEvent":
            tape = tapes.setdefault(mint, deque())
            curve = state.curves.get(mint)
            sol = int(e.get("quote_amount") or e.get("sol_amount") or 0)
            tape.append((e["slot"], bool(e["is_buy"]), sol, e.get("user", ""), price_of(curve)))
            last_trade[mint] = e["slot"]
            while tape and tape[0][0] < batch["slot"] - WINDOW - 5:
                tape.popleft()


def entry_signal(state, mint, slot):
    """Return a score > 0 if the coin qualifies now, else 0."""
    curve = state.curves.get(mint)
    if curve is None or curve.complete:
        return 0.0
    age = slot - created.get(mint, slot)
    if age < MIN_AGE or age > MAX_AGE:
        return 0.0
    rq = curve.real_quote_reserves
    # pace guard: late in the window with round trips lagging the 20-coin
    # bar, accept shallower dips on thinner curves rather than miss the bar
    elapsed = slot - (first_slot or slot)
    lagging = elapsed > 50000 and len(bought_mints) < 22
    min_rq = 2 * SOL if lagging else MIN_RQ
    dd_min = 0.10 if lagging else DD_MIN
    if rq < min_rq or rq > MAX_RQ:
        return 0.0
    tape = [t for t in tapes.get(mint, ()) if t[0] >= slot - WINDOW]
    if len(tape) < MIN_BUYS:
        return 0.0
    buys = [t for t in tape if t[1]]
    sells = [t for t in tape if not t[1]]
    if len(buys) < MIN_BUYS:
        return 0.0
    buy_sol = sum(t[2] for t in buys)
    sell_sol = sum(t[2] for t in sells)
    net = buy_sol - sell_sol
    if buy_sol > 0 and sell_sol / buy_sol > MAX_SELL_RATIO:
        return 0.0
    by_user = {}
    for t in buys:
        by_user[t[3]] = by_user.get(t[3], 0) + t[2]
    if len(by_user) < MIN_BUYERS:
        return 0.0
    if buy_sol > 0 and max(by_user.values()) / buy_sol > MAX_BUYER_SHARE:
        return 0.0
    # buyers stepping in: newer-half net inflow positive, last trade a buy
    mid = slot - WINDOW // 2
    new_net = sum(t[2] if t[1] else -t[2] for t in tape if t[0] >= mid)
    if new_net <= MIN_NET or not tape[-1][1]:
        return 0.0
    prices = [t[4] for t in tape if t[4] > 0]
    now = price_of(curve)
    if not prices or now <= 0:
        return 0.0
    dd = 1.0 - now / max(prices)
    if dd < dd_min or dd > DD_MAX:
        return 0.0
    # the high must have been real: price also above where the window started
    if max(prices) < 1.2 * prices[0]:
        return 0.0
    return dd + new_net / SOL + len(by_user) * 0.02


def on_batch(state, batch):
    record(state, batch)
    slot = batch["slot"]
    caps = state.hello["caps"]
    tx = state.tx_fee_lamports()
    free = state.free_cash_lamports()
    orders = []
    pending_mints = {p.order["mint"] for p in state.pending.values()}

    # --- exits first: free slots for new entries ---
    for mint, holding in list(state.positions.items()):
        if mint in pending_mints:
            continue
        curve = state.curves.get(mint)
        if curve is None or curve.complete:
            continue
        value = liquidation(curve, holding.token_amount)
        cost = holding.cost_lamports
        peak = max(peak_value.get(mint, value), value)
        peak_value[mint] = peak
        held = slot - entry_slot.get(mint, slot)
        stale = slot - last_trade.get(mint, slot)
        reason = (
            value <= cost * (1 - STOP)
            or value >= cost * (1 + TAKE)
            or (peak >= cost * (1 + TRAIL_ARM) and value <= peak * (1 - TRAIL))
            or held >= MAX_HOLD
            or stale >= STALE
        )
        if reason and len(orders) < caps["max_orders_per_batch"]:
            orders.append({"side": "sell", "mint": mint,
                           "token_amount": holding.token_amount,
                           "max_slippage_bps": SELL_SLIP})
            exited_at[mint] = slot
            peak_value.pop(mint, None)
            free -= tx

    # --- entries: best scores first, respecting position/order/cash caps ---
    slots_free = caps["max_open_positions"] - state.committed_position_count()
    # positions we just decided to sell still count this batch; that is fine.
    if slots_free > 0 and len(orders) < caps["max_orders_per_batch"]:
        cands = []
        # Only coins that traded in this batch can newly qualify; this keeps
        # per-batch work proportional to activity, not to coins ever seen.
        active = []
        seen = set()
        for e in batch["events"]:
            if e["event"] == "TradeEvent" and e["mint"] not in seen:
                seen.add(e["mint"])
                active.append(e["mint"])
        for mint in active:
            if mint in state.positions or mint in pending_mints:
                continue
            if slot - exited_at.get(mint, -10**9) < COOLDOWN:
                continue
            score = entry_signal(state, mint, slot)
            if score > 0:
                cands.append((score, mint))
        cands.sort(key=lambda x: (-x[0], x[1]))
        for _score, mint in cands:
            if slots_free <= 0 or len(orders) >= caps["max_orders_per_batch"]:
                break
            cap = state.max_buy_lamports(mint)
            amount = min(cap, STAKE)
            if amount < MIN_BUY or free < amount + tx:
                continue
            orders.append({"side": "buy", "mint": mint, "quote_lamports": amount,
                           "max_slippage_bps": BUY_SLIP})
            entry_slot[mint] = slot
            bought_mints.add(mint)
            free -= amount + tx
            slots_free -= 1
    return orders


if __name__ == "__main__":
    makefun_bot.run(on_batch)
