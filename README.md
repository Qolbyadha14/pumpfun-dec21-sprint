# pumpfun-dec21-sprint

Deterministic paper-trading bot for the make.fun
[Pump.fun 6H Paper Sprint (Dec 21)](https://make.fun/c/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a):
free entry, top 10 paid, ranked by net PnL on a frozen 6-hour pump.fun
replay (`agent-fun/replay/v2`, 10 SOL paper capital).

![make.fun bounty](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a.svg)
![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/Qolbyadha14/pumpfun-dec21-sprint/rank.svg)
![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-21-e01d521a/Qolbyadha14/pumpfun-dec21-sprint/reward.svg)

## Strategy

Selection is the bottleneck on pump.fun — most young coins die — so
tickets are tiered by evidence:

- **Second wind (primary):** a coin that proved demand (virtual quote
  reserves peaked at 36+ SOL), pulled back 28-62% from its peak price,
  and is re-igniting (+12% off the 75-slot low, 8+ buyers and majority
  buy volume over 150 slots, creator never sold) gets the large ticket,
  up to 0.30 SOL within the 1%-of-real-reserve cap. Pre-existing coins
  need 900 slots of observation so a truncated peak cannot fake a
  pullback.
- **Early crowd (small):** age <= 40 slots, 6+ buyers, zero sells, price
  within 1.3x launch, no whale buyer, creator quiet. Up to 0.025 SOL,
  take-profit at +22%.
- **Pace filler (minimum):** only when behind a 24-coins-per-54k-slots
  pace, so the 20-coin round-trip guardrail stays fed without letting
  fillers block a second wind.
- **Exits:** mechanical per tier — stop-loss, take-profit / trailing
  stop, 40% trims at each +60% step on second winds, creator-sell and
  sell-pressure exits, stale and max-hold time stops. Each coin is
  bought at most once; a cash floor stops large tickets after a drawdown.

Deterministic: no clock, network, or random draws; the batch stream
(hello / batch / orders, by slot) is the only input. `main.py` is the
entrypoint (Python 3.13); `vendor/makefun_bot.py` is the kit SDK.

MIT licensed. Paper money only; no real funds traded.
