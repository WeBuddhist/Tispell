"""Replacement-only fixer for Tibetan genitive / agentive particles.

    from tibetan_particles import fix_genitive_particles, genitive_edits

    genitive_edits("བོད་གྱི་སྐད།")          # [Edit(start=4, end=7, found='གྱི', expected='ཀྱི')]
    fix_genitive_particles("བོད་གྱི་སྐད།")   # "བོད་ཀྱི་སྐད།"

Importing this package does not import torch or any model code.
"""
from .particles import (AGENTIVE, GENITIVE, GENITIVE_FORM, SAFE_WHITELIST, Edit, Report,
                        fix_genitive_particles, fix_with_report, genitive_edits)
from .protect import Span, protected_spans
from .segment import (HAS_BOTOK, HAS_BOTOK_PY, HAS_BOTOK_RS, Tok, active_backend,
                      tokenize)

__version__ = "0.1.0"
__all__ = [
    "AGENTIVE", "GENITIVE", "GENITIVE_FORM", "SAFE_WHITELIST", "Edit",
    "fix_genitive_particles", "genitive_edits", "fix_with_report", "Report",
    "protected_spans", "Span",
    "HAS_BOTOK", "HAS_BOTOK_PY", "HAS_BOTOK_RS", "Tok", "active_backend", "tokenize",
]
