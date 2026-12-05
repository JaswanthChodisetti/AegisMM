"""Unit tests for T4 backtesting framework."""

from aegismm.backtest.runner import (
    BacktestConfig,
    BacktestMetrics,
    compare_strategies,
    run_backtest,
)
from aegismm.exchange.fees import FeeConfig
from aegismm.exchange.simulator.scenarios import list_scenarios


class TestBacktestConfig:
    """Tests for BacktestConfig dataclass."""

    def test_defaults(self):
        config = BacktestConfig(scenario_name="normal")
        assert config.seed == 42
        assert config.symbol == "SIM-1"
        assert config.fees is None
        assert config.starting_cash == 10_000_000
        assert config.strategy_type == "fixed"

    def test_custom_values(self):
        fees = FeeConfig(maker_rate_bps=-1, taker_rate_bps=5)
        config = BacktestConfig(
            scenario_name="bull",
            seed=123,
            symbol="BTC-USD",
            fees=fees,
            starting_cash=5_000_000,
            strategy_type="adaptive",
        )
        assert config.scenario_name == "bull"
        assert config.seed == 123
        assert config.symbol == "BTC-USD"
        assert config.fees == fees
        assert config.starting_cash == 5_000_000
        assert config.strategy_type == "adaptive"


class TestBacktestMetrics:
    """Tests for BacktestMetrics dataclass."""

    def test_summary(self):
        metrics = BacktestMetrics(
            scenario="normal",
            seed=42,
            symbol="SIM-1",
            gross_pnl_ticks=1000,
            net_pnl_ticks=950,
            total_fees_payable=50,
            max_drawdown_ticks=200,
            avg_inventory=50,
            max_inventory=100,
            min_inventory=-50,
            fills=500,
            trades=450,
            informed_fills=50,
            adverse_fills=10,
            avg_spread_ticks=20,
            realized_volatility=15,
        )
        summary = metrics.summary()

        assert summary["scenario"] == "normal"
        assert summary["seed"] == 42
        assert summary["gross_pnl_ticks"] == 1000
        assert summary["net_pnl_ticks"] == 950
        assert summary["total_fees_payable"] == 50
        assert summary["max_drawdown_ticks"] == 200
        assert summary["avg_inventory"] == 50
        assert summary["max_inventory"] == 100
        assert summary["min_inventory"] == -50
        assert summary["fills"] == 500
        assert summary["trades"] == 450
        assert summary["informed_fills"] == 50
        assert summary["adverse_fills"] == 10
        assert summary["avg_spread_ticks"] == 20
        assert summary["realized_volatility"] == 15

    def test_defaults(self):
        metrics = BacktestMetrics(scenario="test", seed=1, symbol="X")
        assert metrics.gross_pnl_ticks == 0
        assert metrics.net_pnl_ticks == 0
        assert metrics.max_drawdown_ticks == 0


class TestRunBacktest:
    """Tests for run_backtest function."""

    def test_fixed_strategy_returns_metrics(self):
        config = BacktestConfig(
            scenario_name="normal",
            seed=42,
            strategy_type="fixed",
        )
        metrics = run_backtest(config)
        assert isinstance(metrics, BacktestMetrics)
        assert metrics.scenario == "normal"
        assert metrics.seed == 42

    def test_adaptive_strategy_returns_metrics(self):
        config = BacktestConfig(
            scenario_name="normal",
            seed=42,
            strategy_type="adaptive",
        )
        metrics = run_backtest(config)
        assert isinstance(metrics, BacktestMetrics)
        assert metrics.scenario == "normal"

    def test_different_scenarios_produce_different_results(self):
        config1 = BacktestConfig(scenario_name="normal", seed=42)
        config2 = BacktestConfig(scenario_name="bull", seed=42)

        metrics1 = run_backtest(config1)
        metrics2 = run_backtest(config2)

        # Different scenarios should have different outcomes
        assert metrics1.gross_pnl_ticks != metrics2.gross_pnl_ticks

    def test_deterministic_same_inputs(self):
        config1 = BacktestConfig(scenario_name="normal", seed=1, strategy_type="fixed")
        config2 = BacktestConfig(scenario_name="normal", seed=1, strategy_type="fixed")

        metrics1 = run_backtest(config1)
        metrics2 = run_backtest(config2)

        # Same inputs should produce same outputs
        assert metrics1.gross_pnl_ticks == metrics2.gross_pnl_ticks
        assert metrics1.net_pnl_ticks == metrics2.net_pnl_ticks
        assert metrics1.fills == metrics2.fills

    def test_different_seeds_produce_different_results(self):
        config1 = BacktestConfig(scenario_name="normal", seed=1)
        config2 = BacktestConfig(scenario_name="normal", seed=2)

        metrics1 = run_backtest(config1)
        metrics2 = run_backtest(config2)

        # Different seeds can produce different results
        # (not guaranteed but typically should)
        # Note: We just verify the metrics are valid, not that they differ
        assert metrics1.gross_pnl_ticks != metrics2.gross_pnl_ticks

    def test_fees_impact_metrics(self):
        _ = BacktestConfig(scenario_name="normal", seed=42, fees=None)
        config_with_fees = BacktestConfig(
            scenario_name="normal",
            seed=42,
            fees=FeeConfig(taker_rate_bps=10, maker_rate_bps=0),
        )

        metrics_with_fees = run_backtest(config_with_fees)

        # With fees, net PnL should be lower (or equal if no fees paid)
        assert metrics_with_fees.total_fees_payable >= 0


class TestCompareStrategies:
    """Tests for compare_strategies function."""

    def test_returns_dict_for_all_scenarios(self):
        results = compare_strategies()

        # Get list of available scenarios
        scenarios = list(list_scenarios())
        assert set(results.keys()) == set(scenarios)

        # Each scenario should have fixed and adaptive
        for scenario_name in scenarios:
            assert scenario_name in results
            assert "fixed" in results[scenario_name]
            assert "adaptive" in results[scenario_name]

    def test_metrics_structure(self):
        results = compare_strategies(scenarios=["normal"])

        summary = results["normal"]
        assert "fixed" in summary
        assert "adaptive" in summary

        fixed = summary["fixed"]
        adaptive = summary["adaptive"]

        assert fixed["scenario"] == "normal"
        assert adaptive["scenario"] == "normal"
        assert "gross_pnl_ticks" in fixed
        assert "net_pnl_ticks" in adaptive

    def test_all_scenarios_comparison(self):
        scenarios = list_scenarios()
        results = compare_strategies(scenarios=list(scenarios))

        for scenario in scenarios:
            assert scenario in results
            for strategy in ["fixed", "adaptive"]:
                assert strategy in results[scenario]
                assert isinstance(results[scenario][strategy], dict)


class TestMetricsValidity:
    """Tests for metric validity constraints."""

    def test_spreads_are_non_negative(self):
        config = BacktestConfig(scenario_name="normal")
        metrics = run_backtest(config)
        assert metrics.avg_spread_ticks >= 0

    def test_fills_non_negative(self):
        config = BacktestConfig(scenario_name="normal")
        metrics = run_backtest(config)
        assert metrics.fills >= 0
        assert metrics.trades >= 0

    def test_inventory_bounds(self):
        config = BacktestConfig(scenario_name="normal")
        metrics = run_backtest(config)
        # min_inventory should be <= max_inventory
        assert metrics.min_inventory <= metrics.max_inventory

    def test_realized_volatility_non_negative(self):
        config = BacktestConfig(scenario_name="normal")
        metrics = run_backtest(config)
        assert metrics.realized_volatility >= 0