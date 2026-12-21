# Strategy notes — pumpfun-dec21-sprint

Gate (kit competition.yaml): 10 SOL paper, max 5 open positions, buy cap
1% of real reserve per reply, latency 2 slots, fees 95+30 bps + 105k
lamport tx, guardrail = round trip >= 0.01 SOL on >= 20 coins and max
drawdown <= 50%, only net PnL > 0 qualifies, final = fresh 6h window
after entries close (2026-12-21T16:15Z).

Research before build (own Dec 14-17 sprint notes, no entrant code read):
selection is the bottleneck (most young coins die; early-crowd scalps
alone were ~break-even), the second-wind dip ticket was the healthiest
dev slice, and pace fillers bleed if they overtrade. This build therefore
keeps the second wind as the only large ticket, shrinks the crowd probe
and locks its gains earlier (+22% take-profit), and lowers filler pace
to 24 coins/window at minimum size. An established-flow tier was tested
locally and removed: it churned slots for a clear dev loss.

Local approx-harness replay (latency/fees/cap/self-impact, no failed-tx
draw; official grade-local needs Docker, unavailable here):
full dev window +0.201 SOL / 200 coins (S +0.224, A -0.010, F -0.013;
top-3 coins +0.405); seven 54k-slot windows:
-0.085/+0.000/-0.063/-0.031/+0.169/-0.020/-0.047 SOL, 21-40 coins each
(guardrail met every window). Honest read: the median window is below
hold-cash and the upside is concentrated in second-wind runners — that
tail is what a top-10-of-hundreds ranking rewards, so the large ticket
stays on the second wind rather than polishing the median.

Iteration 2: poll dev score/rank after submit; if weak, research again —
candidate levers are second-wind rebound threshold, trim step, and
filler quality gate — then edit main.py directly (>= 2 write/edit
messages), replay, push, resubmit (up to 5/day, latest counts) before
the deadline. Keep v1 if the dev signal is strong.
