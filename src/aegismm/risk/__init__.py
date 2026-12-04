"""Risk layer.

Risk validation sits between the strategy and execution: every order
must carry a :class:`aegismm.core.types.RiskVerdict` from a
:class:`aegismm.core.protocols.RiskCheck` implementation before it may
reach the exchange. The concrete risk engine (limits, VaR, adverse
selection heuristics) is implemented in T3+; this package documents
the boundary in the meantime.
"""

__all__: list[str] = []
