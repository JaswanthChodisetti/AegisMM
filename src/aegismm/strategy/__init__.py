"""Strategy layer.

Concrete strategies are implemented in T2+. Each one implements
:class:`aegismm.core.protocols.Strategy` and never touches exchange
internals: it receives :class:`~aegismm.core.types.BookSnapshot` /
:class:`~aegismm.core.types.Fill` and emits
:class:`~aegismm.core.types.Order` /
:class:`~aegismm.core.types.Cancel` decisions that pass through the
risk layer before execution.
"""

__all__: list[str] = []
