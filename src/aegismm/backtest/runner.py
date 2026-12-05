"""T4 Backtesting framework for strategy evaluation.

Runs the exchange simulator with a strategy and computes metrics:
- Gross P&L (unrealized + realized)
- Net P&L after fees
- Drawdown
- Inventory trajectory
- Fill rate

Design rules:
- Integer arithmetic only
- Deterministic output for same seed/scenario/strategy
- Strategy wrapper handles order/cancel decisions via RiskGate
- Fills are applied to ledger for accurate P&L tracking
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import TYPE_CHECKING

from aegismm.backtest.markout import MarkoutTracker
from aegismm.core.protocols import Cancel as CancelType
from aegismm.core.types import (
    Order,
    OrderType,
    Side,
    TimeInForce,
)
from aegismm.exchange.fees import FeeConfig
from aegismm.exchange.simulator.scenarios import get_scenario, list_scenarios
from aegismm.risk.engine import RiskConfig, RiskEngine
from aegismm.strategies.adaptive import AdaptiveConfig, AdaptiveStrategy, RiskGate
from aegismm.strategies.baseline import FixedConfig, FixedSpreadStrategy

if TYPE_CHECKING:
    pass

__all__ = ["BacktestConfig", "BacktestMetrics", "run_backtest", "compare_strategies"]

_BPS = 10_000
_FLOW_ID = "flow"


@dataclass(frozen=True)
class BacktestConfig:
    """Configuration for a backtest run."""

    scenario_name: str
    seed: int = 42
    symbol: str = "SIM-1"
    fees: FeeConfig | None = None
    starting_cash: int = 10_000_000
    strategy_type: str = "fixed"  # "fixed" or "adaptive"
    # Max-loss kill switch: when > 0, trading stops for the
    # rest of the run once engine PnL drops to or below -max_loss_limit_ticks.
    # 5% of starting_cash (500,000 ticks) is a safe default that allows
    # reasonable drawdown without spurious latching in adverse scenarios.
    # Set to 0 to disable. Applies to both Fixed and Adaptive strategies.
    max_loss_limit_ticks: int = 500_000
    # Maker-fill markouts (adaptive only): when True, every maker fill is
    # revalued at the mid of tick t+h (h in 1/5/20) and negative
    # resolutions feed the strategy toxicity counter.
    # False = disabled (default).
    use_markout: bool = False


@dataclass
class BacktestMetrics:
    """Performance metrics from a backtest run.

    All values are integers where applicable (ticks, counts, basis points).
    """

    scenario: str
    seed: int
    symbol: str

    # P&L metrics
    gross_pnl_ticks: int = 0  # unrealized + realized PnL before fees
    net_pnl_ticks: int = 0  # after fees
    total_fees_payable: int = 0

    # Risk metrics
    max_drawdown_ticks: int = 0  # peak-to-trough in PnL
    avg_inventory: int = 0
    max_inventory: int = 0
    min_inventory: int = 0
    sharpe_ratio: float = 0.0  # sqrt(dur) * mean / std of tick returns (integer ticks)

    # Fill metrics
    fills: int = 0
    trades: int = 0
    informed_fills: int = 0
    adverse_fills: int = 0  # fills that moved price against us

    # Execution metrics
    avg_spread_ticks: int = 0
    realized_volatility: int = 0

    # Kill switch (adaptive with max_loss_limit_ticks > 0)
    kill_switch_latched: bool = False
    kill_switch_at_tick: int = -1
    # Toxicity (adaptive with use_markout=True): adverse h=5 markout count
    toxicity_count: int = 0

    def summary(self) -> dict:
        """Return metrics as a plain dict for serialization."""
        return {
            "scenario": self.scenario,
            "seed": self.seed,
            "symbol": self.symbol,
            "gross_pnl_ticks": self.gross_pnl_ticks,
            "net_pnl_ticks": self.net_pnl_ticks,
            "total_fees_payable": self.total_fees_payable,
            "max_drawdown_ticks": self.max_drawdown_ticks,
            "avg_inventory": self.avg_inventory,
            "max_inventory": self.max_inventory,
            "min_inventory": self.min_inventory,
            "fills": self.fills,
            "trades": self.trades,
            "informed_fills": self.informed_fills,
            "adverse_fills": self.adverse_fills,
            "avg_spread_ticks": self.avg_spread_ticks,
            "realized_volatility": self.realized_volatility,
            "sharpe_ratio": self.sharpe_ratio,
            "kill_switch_latched": self.kill_switch_latched,
            "kill_switch_at_tick": self.kill_switch_at_tick,
            "toxicity_count": self.toxicity_count,
        }


def _rate_fires(rng: random.Random, rate_bps: int) -> bool:
    """Check if an event fires based on rate in basis points."""
    return rng.random() * _BPS < rate_bps


def run_backtest(config: BacktestConfig) -> BacktestMetrics:
    """Run a single backtest with a strategy.

    Args:
        config: Backtest configuration

    Returns:
        BacktestMetrics with performance results
    """
    from aegismm.core.ledger import FIFOLedger
    from aegismm.exchange.engine import ExchangeEngine

    # Get scenario
    scenario = get_scenario(config.scenario_name)

    # Create strategy instance
    if config.strategy_type == "fixed":
        strat_config = FixedConfig(quote_size=10, spread_ticks=20)
        strategy = FixedSpreadStrategy(strat_config)
        mm_id = strategy.name  # "fixed_spread"
    else:  # adaptive
        strat_config = AdaptiveConfig(
            base_spread_ticks=10,
            vol_window=20,
            max_order_qty=50,
            skew_coeff=2,
        )
        risk_engine = RiskEngine(RiskConfig(max_order_qty=50))
        gate = RiskGate(risk_engine)
        strategy_ledger = FIFOLedger(starting_cash_ticks=config.starting_cash)
        strategy = AdaptiveStrategy(strat_config, gate, strategy_ledger)
        mm_id = strategy.name  # "adaptive_mm"

    # Create engine with fees
    engine = ExchangeEngine(symbol=config.symbol, fees=config.fees)
    engine.register_participant(mm_id, config.starting_cash)
    engine.register_participant(_FLOW_ID, config.starting_cash)

    # Track inventory and PnL history
    inventory_history: list[int] = []
    mid_history: list[int] = []
    spread_history: list[int] = []
    tick_pnl_history: list[int] = []  # per-tick P&L changes (int ticks) for Sharpe

    # Pre-generate volatility path
    rng = random.Random(config.seed)
    vol_draws = [
        rng.randint(-scenario.volatility, scenario.volatility) for _ in range(scenario.duration)
    ]

    def move_at(i: int) -> int:
        m = vol_draws[i]
        if scenario.regime_shift_at is not None:
            if i == scenario.regime_shift_at:
                m += scenario.regime_shift_jump
            if i > scenario.regime_shift_at:
                m += scenario.regime_shift_drift
        else:
            m += scenario.drift
        return m

    # Seed the book - place initial MM quotes centered at starting_mid
    half = scenario.spread_ticks // 2
    mid = scenario.starting_mid
    mm_resting: list[str] = []
    order_seq = 0

    for i in range(scenario.depth_levels):
        bid_px = max(0, mid - half - i)
        ask_px = max(0, mid + half + i)
        for side, px in ((Side.BUY, bid_px), (Side.SELL, ask_px)):
            oid = f"q{order_seq}"
            order_seq += 1
            order = Order(
                client_order_id=oid,
                strategy_id=mm_id,
                symbol=config.symbol,
                side=side,
                order_type=OrderType.LIMIT,
                price_ticks=px,
                quantity=scenario.level_size,
                created_at=0,
            )
            engine.submit_order(order)
            mm_resting.append(oid)

    # Track informed fills
    informed_fills = 0
    adverse_fills = 0

    # Maker-fill cursor for exactly-once delivery to strategy ledger
    maker_fill_cursor = 0

    # Sticky max-loss kill switch (adaptive, when limit enabled)
    kill_latched = False
    kill_latch_tick = -1

    # Markout tracking (adaptive only, when enabled): every maker fill is
    # scheduled for resolution at horizons 1/5/20 ticks. Negative h=5
    # resolutions bump the strategy's toxicity counter (Phase 1.4 wiring).
    markout = None
    if config.strategy_type == "adaptive" and config.use_markout:
        markout = MarkoutTracker(scenario.duration)

    for tick in range(scenario.duration):
        move = move_at(tick)
        mid += move
        mid_history.append(mid)

        # Resolve any maker-fill markouts due at this tick (event order:
        # after the mid move, before this tick's new fills are recorded).
        if markout is not None:
            for h, value in markout.on_tick(tick, mid):
                if h == 5:
                    strategy.on_markout(value)

        # Sticky max-loss kill switch: when engine PnL (realized + unrealized
        # at the current mid) drops to or below -max_loss_limit_ticks, cancel
        # every resting MM order and stop all further quoting. The engine
        # stays live: flow keeps arriving, metrics keep accruing.
        # Applies to both Fixed and Adaptive strategies.
        # A limit of 0 disables it entirely.
        if (
            not kill_latched
            and config.max_loss_limit_ticks > 0
        ):
            led = engine.ledger(mm_id)
            pnl_now = led.realized_pnl + led.unrealized_pnl(config.symbol, max(0, mid))
            if pnl_now <= -config.max_loss_limit_ticks:
                for oid in mm_resting:
                    engine.cancel(oid)
                mm_resting.clear()
                kill_latched = True
                kill_latch_tick = tick

        # Liquidity withdrawal at regime shift
        if (
            scenario.regime_shift_at == tick
            and scenario.liquidity_withdrawal_bps > 0
            and mm_resting
        ):
            drop = (len(mm_resting) * scenario.liquidity_withdrawal_bps) // _BPS
            for oid in mm_resting[:drop]:
                engine.cancel(oid)
            mm_resting = mm_resting[drop:]

        # Get book snapshot for strategy
        snapshot = engine.book_snapshot(config.symbol)

        # Ask strategy for decisions based on config (suppressed after the
        # kill switch; no new MM orders are ever submitted once latched)
        decisions = [] if kill_latched else strategy.on_book(snapshot)

        # Execute decisions
        for decision in decisions:
            if isinstance(decision, Order):
                engine.submit_order(decision)
            elif isinstance(decision, CancelType):
                engine.cancel(decision.client_order_id)

        # Market arrival events (from T1 simulator flow)
        if _rate_fires(rng, scenario.arrival_rate_bps):
            oid = f"f{order_seq}"
            order_seq += 1
            size = rng.randint(scenario.size_min, scenario.size_max)
            next_move = move_at(tick + 1) if tick + 1 < scenario.duration else 0
            is_informed = rng.random() * _BPS < scenario.informed_fraction_bps
            if is_informed:
                with_signal = rng.random() * _BPS < scenario.signal_quality_bps
                if next_move >= 0:
                    flow_side = Side.BUY if with_signal else Side.SELL
                else:
                    flow_side = Side.SELL if with_signal else Side.BUY
            else:
                flow_side = Side.BUY if rng.random() < 0.5 else Side.SELL

            flow_order = Order(
                client_order_id=oid,
                strategy_id=_FLOW_ID,
                symbol=config.symbol,
                side=flow_side,
                order_type=OrderType.MARKET,
                price_ticks=None,
                quantity=size,
                created_at=tick,
                time_in_force=TimeInForce.IOC,
            )
            fills_before = len(engine.fills)
            engine.submit_order(flow_order)
            new_fills = engine.fills[fills_before:]

            # Track informed fills and adverse selection
            for fill in new_fills:
                if fill.client_order_id == oid:
                    informed_fills += 1
                    # Check if adverse
                    if (flow_side is Side.BUY and next_move > 0) or (
                        flow_side is Side.SELL and next_move < 0
                    ):
                        adverse_fills += 1

            # Deliver maker fills to the strategy ledger, exactly once each, in engine
            # execution order (monotonic cursor). All maker fills in this
            # runner belong to the MM participant: flow orders are IOC
            # takers, so they never rest. Duplicate-delivery is guarded by
            # FIFOLedger.seen_fill_ids.
            new_maker_fills = engine.maker_fills[maker_fill_cursor:]
            for mf in new_maker_fills:
                strategy.on_fill(mf)
                if markout is not None:
                    markout.record_fill(mf, tick)
            maker_fill_cursor = len(engine.maker_fills)

            # Quote refresh (from T1 simulator); suppressed once the kill
            # switch has latched — no new MM orders are posted for the rest of
            # the run.
            if not kill_latched and _rate_fires(rng, scenario.quote_rate_bps):
                if mm_resting:
                    engine.cancel(mm_resting.pop(0))
                for side, px_offset in (
                    (Side.BUY, -scenario.spread_ticks),
                    (Side.SELL, scenario.spread_ticks),
                ):
                    order_px = max(0, mid + px_offset)
                    oid = f"q{order_seq}"
                    order_seq += 1
                    order = Order(
                        client_order_id=oid,
                        strategy_id=mm_id,
                        symbol=config.symbol,
                        side=side,
                        order_type=OrderType.LIMIT,
                        price_ticks=order_px,
                        quantity=scenario.level_size,
                        created_at=tick,
                    )
                    engine.submit_order(order)
                    mm_resting.append(oid)

        # Random cancel
        if mm_resting and _rate_fires(rng, scenario.cancel_rate_bps):
            idx = rng.randrange(len(mm_resting))
            oid = mm_resting.pop(idx)
            engine.cancel(oid)

        # Track inventory and spread
        ledger = engine.ledger(mm_id)
        pos = ledger.position(config.symbol).net
        inventory_history.append(pos)
        spread_history.append(engine.market_state(config.symbol).spread_ticks)

        # Track P&L for Sharpe: tick unrealized PnL change
        unrealized_t = ledger.unrealized_pnl(config.symbol, max(0, mid))
        tick_pnl_history.append(unrealized_t)

    # Compute final metrics from engine ledger
    ledger = engine.ledger(mm_id)
    final_mid = max(0, mid)  # Clamp to non-negative for P&L calculation
    unrealized_final = ledger.unrealized_pnl(config.symbol, final_mid)
    total_fees = ledger.total_fees
    rebates = engine.rebates_owed(mm_id)
    realized = ledger.realized_pnl
    gross_pnl = unrealized_final + realized
    net_pnl = gross_pnl - total_fees + rebates

    # Calculate drawdown from unrealized PnL trajectory
    max_drawdown = 0
    peak = 0
    for i in range(len(mid_history)):
        current_unrealized = ledger.unrealized_pnl(config.symbol, max(0, mid_history[i]))
        if current_unrealized > peak:
            peak = current_unrealized
        drawdown = peak - current_unrealized
        if drawdown > max_drawdown:
            max_drawdown = drawdown

    # Calculate max/min inventory from history
    max_inv = max(inventory_history) if inventory_history else 0
    min_inv = min(inventory_history) if inventory_history else 0
    avg_inv = sum(inventory_history) // len(inventory_history) if inventory_history else 0

    # Realized volatility
    realized_vol = 0
    if len(mid_history) > 1:
        realized_vol = sum(
            abs(mid_history[i] - mid_history[i - 1]) for i in range(1, len(mid_history))
        ) // (len(mid_history) - 1)

    # Average spread
    avg_spread = sum(spread_history) // len(spread_history) if spread_history else 0

    # Sharpe ratio: sqrt(dur) * mean_tick_return / std_tick_return
    # Using realized_vol as proxy for std: mean return is net_pnl / duration
    if tick_pnl_history and len(tick_pnl_history) > 1:
        mean_ret = net_pnl / len(tick_pnl_history)
        # population std of tick returns (integer arithmetic)
        var = sum((r - mean_ret) ** 2 for r in tick_pnl_history) // len(tick_pnl_history)
        if var > 0:
            import math
            sharpe = math.sqrt(len(tick_pnl_history)) * mean_ret / (var ** 0.5)
        else:
            sharpe = 0.0
    else:
        sharpe = 0.0

    return BacktestMetrics(
        scenario=config.scenario_name,
        seed=config.seed,
        symbol=config.symbol,
        gross_pnl_ticks=gross_pnl,
        net_pnl_ticks=net_pnl,
        total_fees_payable=total_fees,
        max_drawdown_ticks=max_drawdown,
        avg_inventory=avg_inv,
        max_inventory=max_inv,
        min_inventory=min_inv,
        fills=len(engine.fills),
        trades=len(engine.trades),
        informed_fills=informed_fills,
        adverse_fills=adverse_fills,
        avg_spread_ticks=avg_spread,
        realized_volatility=realized_vol,
        sharpe_ratio=sharpe,
        kill_switch_latched=kill_latched,
        kill_switch_at_tick=kill_latch_tick,
        toxicity_count=getattr(strategy, "toxicity_count", 0),
    )


def compare_strategies(
    scenarios: list[str] | None = None,
    seeds: list[int] | None = None,
    fees: FeeConfig | None = None,
    starting_cash: int = 10_000_000,
) -> dict[str, dict]:
    """Compare fixed vs adaptive strategy across scenarios.

    Returns a nested dict: {scenario: {strategy: metrics_dict}}
    """
    if scenarios is None:
        scenarios = list(list_scenarios())

    if seeds is None:
        seeds = [42]

    results = {}

    for scenario_name in scenarios:
        results[scenario_name] = {}

        # Fixed strategy
        fixed_config = BacktestConfig(
            scenario_name=scenario_name,
            seed=seeds[0],
            fees=fees,
            starting_cash=starting_cash,
            strategy_type="fixed",
        )
        fixed_metrics = run_backtest(fixed_config)
        results[scenario_name]["fixed"] = fixed_metrics.summary()

        # Adaptive strategy
        adaptive_config = BacktestConfig(
            scenario_name=scenario_name,
            seed=seeds[0],
            fees=fees,
            starting_cash=starting_cash,
            strategy_type="adaptive",
        )
        adaptive_metrics = run_backtest(adaptive_config)
        results[scenario_name]["adaptive"] = adaptive_metrics.summary()

    return results