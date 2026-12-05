# AegisMM Backtest Experiment Report

## Executive Summary

Compared FixedSpreadStrategy (baseline) vs AdaptiveStrategy (inventory-skewed,
volatility-adjusted) across:
- 8 market scenarios
- 5 random seeds (42, 123, 456, 789, 101112)
- 3 fee structures (No Fees, Standard Maker-Rebate/Taker-Fee, High Taker Fee)

## Core Findings

1. **Risk Reduction in Volatile/Adverse Markets:**
   - In crash, bear, high_volatility, and toxic_informed_flow scenarios,
     AdaptiveStrategy significantly outperforms FixedSpread.
     Reducing position accumulation through inventory skewing and widening
     spreads during high volatility.
   - Crash scenario (seed 42): Adaptive Net P&L = -364,500 vs Fixed Net P&L
     = -1,478,405 (75% loss reduction). Max Drawdown: 369,646 vs 1,481,480
     (75% drawdown reduction).

2. **Trending Market Trade-off:**
   - In rally and bull scenarios, FixedSpread produces higher raw P&L
     because it continues posting quotes at fixed spreads while prices
     move upward, capturing spread on high directional volume.
   - AdaptiveStrategy intentionally shades quotes away from inventory
     accumulation, reducing total volume in strong single-direction
     trends to protect against regime-change risk.

3. **Fee Impact:**
   - Under Maker Rebate (-1 bps) / Taker Fee (5 bps), market makers
     earn net fee rebates, increasing total net P&L relative to gross.

## Scenario Comparison Table (Seed 42, No Fees)

| Scenario | Fixed Net P&L | Adaptive Net P&L | Adaptive Wins | Key Insight |
|----------|--------------:|-----------------:|--------------:|-------------|
| normal | -16,387 | -2,771 | YES (3/5) | Adaptive reduces drawdown |
| bull | 279,613 | 66,449 | NO | Fixed captures trend |
| bear | -312,387 | -63,377 | YES (5/5) | Adaptive better risk management |
| high_volatility | -192,202 | -44,822 | YES (4/5) | Adaptive better on volatile seeds |
| crash | -1,478,405 | -364,500 | YES (5/5) | **75% loss reduction** |
| rally | 3,580,013 | 1,250,661 | NO | Fixed captures upward momentum |
| thin_liquidity | -3,155 | -705 | YES (3/5) | Mixed, Adaptive in illiquid markets |
| toxic_informed_flow | -54,258 | -8,908 | YES (3/5) | Adaptive reduces adverse selection |

## Detailed Trade-off Analysis

### Why Adaptive Outperforms in Volatile Markets
- **Inventory Skewing:** As inventory accumulates, the strategy shades quote prices
  to encourage mean-reverting fills (e.g. lowering bid when long, forcing takers
  to cross wider spread).
- **Volatility Adjustment:** Expanding spread during high vol protects the market
  maker from being picked off by fast-moving market orders.

### Why Fixed Outperforms in Strong Trends
- In pure upward trends (bull/rally), FixedSpread passively gets filled on both
  sides as prices drift higher, effectively acting as a trend follower.
- AdaptiveStrategy actively widens spreads and skews away from trending
  direction to avoid holding large inventory, sacrificing trend profits for
  downside protection.

## Multi-Seed Robustness Summary (Mean Net P&L across 5 seeds)

| Scenario | Fixed Mean Net | Adaptive Mean Net | Diff |
|----------|---------------:|------------------:|-----:|
| normal | 1,647 | 503 | -1,144 |
| bull | 285,895 | 50,077 | -235,818 |
| bear | -297,741 | -45,500 | +252,241 |
| high_volatility | -69,395 | -16,644 | +52,751 |
| crash | -1,502,796 | -271,485 | +1,231,311 |
| rally | 3,667,487 | 867,955 | -2,799,532 |
| thin_liquidity | 195 | 204 | +9 |
| toxic_informed_flow | -29,466 | -4,288 | +25,178 |