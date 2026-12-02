"""Replacement-only fixer for Tibetan particles (genitive and agentive, quote, inclusive, ending, question).

    from tibetan_particles import fix_particles, particle_edits

    particle_edits("བོད་གྱི་སྐད།")   # [Edit(start=4, end=7, found='གྱི', expected='ཀྱི')]
    fix_particles("བོད་གྱི་སྐད།")    # "བོད་ཀྱི་སྐད།"

Importing this package does not import torch or any model code.
"""
from .particles import (Edit, Report, fix_genitive_particles, fix_particles, fix_with_report,
                        genitive_edits, particle_edits)
from .protect import Span, protected_spans
from .rules import (AGENTIVE, DEFAULT_GROUPS, GENITIVE, GENITIVE_FORM, GROUP_SPECS, GROUPS,
                    GROUPS_NEED_BOTOK, SAFE_WHITELIST, Group, Variant)
from .segment import (HAS_BOTOK, HAS_BOTOK_PY, HAS_BOTOK_RS, Tok, active_backend,
                      tokenize)

__version__ = "0.2.0"
__all__ = [
    "fix_particles", "particle_edits", "fix_with_report", "Edit", "Report",
    "protected_spans", "Span",
    "GROUPS", "DEFAULT_GROUPS", "GROUPS_NEED_BOTOK", "GROUP_SPECS", "Group", "Variant",
    "AGENTIVE", "GENITIVE", "GENITIVE_FORM", "SAFE_WHITELIST",
    "HAS_BOTOK", "HAS_BOTOK_PY", "HAS_BOTOK_RS", "Tok", "active_backend", "tokenize",
    "fix_genitive_particles", "genitive_edits",
]
