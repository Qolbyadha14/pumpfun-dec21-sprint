"""Second-wind paper bot for Pump.fun 6H Paper Sprint (Dec 21).

Deterministic agent-fun/replay/v2 bot: the batch stream is the only input.
No clock, network, environment, or random draws; iteration order is the
insertion order of dicts fed by the stream, so two runs agree byte for byte.

Selection is the bottleneck on pump.fun (most young coins die), so tickets
are tiered by evidence, not by excitement:

  S  second wind   -- proved demand (virtual quote reserves peaked >= 36
                      SOL), pulled back 28-62% from the peak price, now
                      re-igniting off the recent low with broad buying and
                      a creator who never sold. Largest ticket.
  A  early crowd   -- very young, several buyers, zero sells, price still
                      near launch, no whale, quiet creator. Small probe.
  F  pace filler   -- minimum-size probe only when behind the pace needed
                      for the 20-coin round-trip guardrail, and only with
                      position slots to spare so it never blocks S.

Exits are mechanical per tier: stop-loss, take-profit / trailing stop,
partial trims on second-wind runners, creator-sell and sell-pressure
exits, stale and max-hold time stops. Each coin is bought at most once
(a rejected buy may be retried once). Paper money only.
"""

import os
import sys
from collections import deque

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "vendor"))

import makefun_bot  # noqa: E402

SOL = makefun_bot.LAMPORTS_PER_SOL
MIN_ROUND_TRIP = 10_000_000          # guardrail: >= 0.01 SOL round trip
BUY_SLIPPAGE_BPS = 3000
SELL_SLIPPAGE_BPS = 3000
PACE_COINS = 24                      # target coins per final window ...
PACE_SLOTS = 54_000                  # ... of ~54k slots (6h)
CASH_FLOOR = 8_500_000_000           # below this, only minimum probes

# tier -> (max stake, min stake, stop-loss, take-profit,
#          trail-after, trail width, stale slots, max hold slots)
TIERS = {
    "S": (300_000_000, 80_000_000, 0.93, 99.0, 1.15, 0.90, 300, 1500),
    "A": (25_000_000, 11_000_000, 0.94, 1.22, 1.14, 0.92, 40, 250),
    "F": (12_000_000, 11_000_000, 0.94, 1.18, 1.12, 0.94, 60, 300),
}


class Coin:
    __slots__ = ("mint", "created", "first_seen", "creator", "buyers",
                 "sells", "creator_buy", "creator_sold", "max_buy",
                 "peak_vq", "peak_price", "launch_price", "last_trade",
                 "trades", "prices")

    def __init__(self, mint, slot, created):
        self.mint = mint
        self.created = created
        self.first_seen = slot
        self.creator = None
        self.buyers = set()
        self.sells = 0
        self.creator_buy = 0
        self.creator_sold = False
        self.max_buy = 0
        self.peak_vq = 0
        self.peak_price = 0.0
        self.launch_price = 0.0
        self.last_trade = slot
        self.trades = deque()        # (slot, is_buy, sol, user), ~400 slots
        self.prices = deque()        # (slot, price), ~200 slots


class Bot:
    def __init__(self):
        self.coins = {}
        self.meta = {}               # mint -> [tier, entry_price, entry_slot, peak_ratio, trims]
        self.bought = set()
        self.attempts = {}
        self.start_slot = None
        self.round_trips = 0

    # -- stream bookkeeping -------------------------------------------------
    def observe(self, state, batch):
        slot = batch["slot"]
        if self.start_slot is None:
            self.start_slot = slot
        for fill in batch["fills"]:
            if fill.get("status") == "rejected" and fill.get("side") == "buy":
                mint = fill["mint"]
                self.meta.pop(mint, None)
                if self.attempts.get(mint, 0) < 2:
                    self.bought.discard(mint)
        for e in batch["events"]:
            mint = e["mint"]
            coin = self.coins.get(mint)
            if coin is None:
                created = e["slot"] if e["event"] == "CreateEvent" else None
                coin = self.coins[mint] = Coin(mint, slot, created)
            if e.get("creator"):
                coin.creator = e["creator"]
            curve = state.curves.get(mint)
            if curve is None or curve.virtual_token_reserves <= 0:
                continue
            price = curve.virtual_quote_reserves / curve.virtual_token_reserves
            if coin.launch_price == 0.0:
                coin.launch_price = price
            coin.peak_vq = max(coin.peak_vq, curve.virtual_quote_reserves)
            coin.peak_price = max(coin.peak_price, price)
            if e["event"] != "TradeEvent":
                continue
            coin.last_trade = slot
            sol = int(e.get("sol_amount") or e.get("quote_amount") or 0)
            user = e.get("user")
            is_buy = bool(e.get("is_buy"))
            coin.trades.append((slot, is_buy, sol, user))
            coin.prices.append((slot, price))
            while coin.trades and coin.trades[0][0] < slot - 400:
                coin.trades.popleft()
            while coin.prices and coin.prices[0][0] < slot - 200:
                coin.prices.popleft()
            if is_buy:
                if user:
                    coin.buyers.add(user)
                coin.max_buy = max(coin.max_buy, sol)
                if user and user == coin.creator:
                    coin.creator_buy += sol
            else:
                coin.sells += 1
                if user and user == coin.creator:
                    coin.creator_sold = True

    def recent(self, coin, slot, span):
        buy_vol = sell_vol = 0
        buyers = set()
        for s, is_buy, sol, user in coin.trades:
            if s < slot - span:
                continue
            if is_buy:
                buy_vol += sol
                if user:
                    buyers.add(user)
            else:
                sell_vol += sol
        return buy_vol, sell_vol, len(buyers)

    # -- entry selection ----------------------------------------------------
    def classify(self, state, coin, slot, slots_free):
        curve = state.curves.get(coin.mint)
        if curve is None or curve.complete or coin.creator_sold:
            return None
        if curve.virtual_token_reserves <= 0:
            return None
        price = curve.virtual_quote_reserves / curve.virtual_token_reserves
        real = curve.real_quote_reserves
        age = slot - coin.created if coin.created is not None else None
        observed = slot - coin.first_seen

        # S: second wind -- proved, pulled back, re-igniting.
        if coin.peak_vq >= 36 * SOL and coin.peak_price > 0:
            pullback = 1.0 - price / coin.peak_price
            # A truncated peak on a pre-existing coin fakes a pullback.
            peak_trusted = age is not None or observed >= 900
            if peak_trusted and 0.28 <= pullback <= 0.62:
                lows = [p for s, p in coin.prices if s >= slot - 75]
                buy_vol, sell_vol, n_buyers = self.recent(coin, slot, 150)
                if (lows and price >= min(lows) * 1.12
                        and n_buyers >= 8 and buy_vol >= 2 * SOL
                        and buy_vol >= sell_vol
                        and real >= 8 * SOL):
                    return "S"

        # A: early crowd -- young, broad, no sells yet, near launch price.
        if (age is not None and age <= 40 and len(coin.buyers) >= 6
                and coin.sells == 0 and 1_500_000_000 <= real <= 25 * SOL
                and coin.launch_price > 0 and price <= coin.launch_price * 1.3
                and coin.creator_buy <= 1_500_000_000
                and coin.max_buy <= 0.45 * max(real, 1)):
            return "A"

        # F: pace filler -- only behind guardrail pace, slots to spare.
        if slots_free >= 3 and self.behind_pace(slot):
            deficit = self.pace_deficit(slot)
            min_buyers = 4 if deficit > 4 else 5
            max_sells = 1 if deficit > 4 else 0
            if (age is not None and age <= 120
                    and len(coin.buyers) >= min_buyers
                    and coin.sells <= max_sells
                    and 1 * SOL <= real <= 40 * SOL
                    and coin.launch_price > 0
                    and price <= coin.launch_price * 1.6):
                return "F"
        return None

    def pace_deficit(self, slot):
        if self.start_slot is None:
            return 0.0
        expected = (slot - self.start_slot) * PACE_COINS / PACE_SLOTS
        return expected - len(self.bought)

    def behind_pace(self, slot):
        return self.pace_deficit(slot) > 2.0

    # -- exits --------------------------------------------------------------
    def exit_orders(self, state, slot, budget):
        orders = []
        for mint, holding in list(state.positions.items()):
            if len(orders) >= budget:
                break
            meta = self.meta.get(mint)
            curve = state.curves.get(mint)
            if meta is None or curve is None or curve.complete:
                continue
            if curve.virtual_token_reserves <= 0 or holding.token_amount <= 0:
                continue
            # A sell already in flight decides this coin for now.
            if any(p.order["side"] == "sell" and p.order["mint"] == mint
                   for p in state.pending.values()):
                continue
            tier, entry_price, entry_slot, peak_ratio, trims = meta
            _, _, stop, take, trail_after, trail_width, stale, max_hold = TIERS[tier]
            price = curve.virtual_quote_reserves / curve.virtual_token_reserves
            ratio = price / entry_price if entry_price > 0 else 1.0
            meta[3] = max(peak_ratio, ratio)
            coin = self.coins.get(mint)
            held = slot - entry_slot
            sell_frac = 0.0
            if coin is not None and coin.creator_sold:
                sell_frac = 1.0
            elif ratio <= stop or ratio >= take:
                sell_frac = 1.0
            elif meta[3] >= trail_after and ratio <= meta[3] * trail_width:
                sell_frac = 1.0
            elif tier == "S" and ratio >= 1.6 ** (trims + 1):
                sell_frac = 0.4
                meta[4] = trims + 1
            elif held >= max_hold:
                sell_frac = 1.0
            elif coin is not None and held >= stale and ratio < 1.05:
                sell_frac = 1.0
            elif coin is not None and tier in ("A", "F"):
                buy_vol, sell_vol, _ = self.recent(coin, slot, 50)
                if sell_vol > buy_vol and sell_vol >= SOL // 2 and ratio < 1.0:
                    sell_frac = 1.0
            if sell_frac > 0:
                amount = int(holding.token_amount * sell_frac)
                if amount > 0:
                    orders.append({"side": "sell", "mint": mint,
                                   "token_amount": amount,
                                   "max_slippage_bps": SELL_SLIPPAGE_BPS})
                    if sell_frac >= 1.0:
                        self.round_trips += 1
        return orders

    # -- main callback --------------------------------------------------------
    def on_batch(self, state, batch):
        self.observe(state, batch)
        slot = batch["slot"]
        caps = state.hello["caps"]
        budget = caps["max_orders_per_batch"]
        orders = self.exit_orders(state, slot, budget)

        tx = state.tx_fee_lamports()
        free = state.free_cash_lamports() - len(orders) * tx
        slots_free = caps["max_open_positions"] - state.committed_position_count()
        # Sells in flight will free their slots, but not this batch.
        seen = set()
        for e in batch["events"]:
            mint = e["mint"]
            if mint in seen or mint in self.bought or mint in state.positions:
                continue
            seen.add(mint)
            if len(orders) >= budget or slots_free <= 0:
                break
            coin = self.coins.get(mint)
            if coin is None:
                continue
            tier = self.classify(state, coin, slot, slots_free)
            if tier is None:
                continue
            max_stake, min_stake = TIERS[tier][0], TIERS[tier][1]
            if state.cash < CASH_FLOOR and tier == "S":
                continue
            cap = state.max_buy_lamports(mint)
            stake = min(max_stake, cap * 95 // 100)
            if stake < max(min_stake, MIN_ROUND_TRIP) or free < stake + tx:
                continue
            curve = state.curves[mint]
            entry_price = curve.virtual_quote_reserves / curve.virtual_token_reserves
            orders.append({"side": "buy", "mint": mint, "quote_lamports": stake,
                           "max_slippage_bps": BUY_SLIPPAGE_BPS})
            self.bought.add(mint)
            self.attempts[mint] = self.attempts.get(mint, 0) + 1
            self.meta[mint] = [tier, entry_price, slot, 1.0, 0]
            free -= stake + tx
            slots_free -= 1
        return orders


_bot = Bot()


def on_batch(state, batch):
    return _bot.on_batch(state, batch)


if __name__ == "__main__":
    makefun_bot.run(on_batch)
