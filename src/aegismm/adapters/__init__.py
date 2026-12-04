"""Environment adapters.

A concrete tournament adapter is **not** implemented in T0 and must
not be: no external tournament protocol is assumed. When the Yubi
tournament documentation is in hand, an adapter will implement
:class:`aegismm.core.protocols.TournamentAdapter` (deliberately
minimal) and map that environment's specifics onto the core types,
staying independent from the exchange simulator.
"""

__all__: list[str] = []
