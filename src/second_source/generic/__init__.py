"""Generic authorized-HTTP-API reconstruction (v1 real-app layer).

Pipeline: GenericScope -> probe plan -> observations -> inferred
BehavioralSpec -> candidate runtime -> differential verification on
held-out scenarios -> emitted runnable project + evidence report.

The deterministic NON_AI path needs no model key. Optional BYOK model
patches are admitted only on measured verification improvement.
"""
from .scope import GenericScope, ScopeViolation

__all__ = ["GenericScope", "ScopeViolation"]
