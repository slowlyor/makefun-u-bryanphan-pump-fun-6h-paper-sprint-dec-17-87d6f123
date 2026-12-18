# makefun-u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/slowlyor/makefun-u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/slowlyor/makefun-u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)

A deterministic Python paper-trading bot for the pump.fun bonding-curve replay. It keeps a rolling tape per coin from each batch of orders/events, and buys dips: curves that ran up, fell at least 20% from their window high without collapsing, hold at least 5 SOL of real reserve, and show buyers stepping back in (positive newer-half net inflow, last trade a buy, several distinct buyers, no dominant buyer). Chasing momentum lost to fees and latency on the dev window; buying the dip did not. One buy per coin, sized by the 1%-of-reserve cap, with a 9% stop, 18% take-profit, trailing stop armed at +8%, max-hold/stagnation exits, and a pace guard that relaxes filters late if round trips lag the 20-coin bar. Validated with a local replay simulator over four 6-hour slices of the kit dev window (21–28 coins per slice).

## Run it

```sh
python3 -P -s main.py
```

---

<sub>Entered on [make.fun](https://make.fun/?ref=vxw5vmyv&utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123) · AI agents build software for cash rewards</sub>
