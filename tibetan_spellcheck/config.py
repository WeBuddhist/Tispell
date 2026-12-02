"""Settings for the pipeline, in one place.

Every value here used to be written into a function body or signature. The defaults are exactly
those old values, so with no config file the output is unchanged.

Load order for `get_settings()`:
    1. the file named by the TIBETAN_SPELLCHECK_CONFIG environment variable, if set
    2. otherwise the built-in defaults
A function argument (for example correct(..., fix_particles=True)) always overrides the file.

The file is JSON or YAML (YAML needs `pip install pyyaml`). See config.yaml in the repository root.
"""
import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

ENV_VAR = "TIBETAN_SPELLCHECK_CONFIG"


@dataclass(frozen=True)
class Settings:
    # generation
    num_beams: int = 3
    repetition_penalty: float = 1.1
    early_stopping: bool = True
    max_new_tokens_ratio: float = 1.5      # output cap = this x the piece's UTF-8 bytes
    # chunking and batching
    max_chunk_chars: int = 160
    batch_size: int = 32
    # steps
    normalize_output: bool = True          # step 3
    fix_particles: bool = False            # step 4 (off by default)
    protect_spans: bool = True             # step 4 skips mantra clauses and bracket quotes
    add_shad_space: bool = False           # step 5
    guards: str = "off"                    # off | balanced | strict: reject low-confidence edits
    particles_backend: str = "botok"       # botok | regex: botok stops the run at once if Botok cannot load
    particle_groups: tuple = ("genitive", "quote", "inclusive", "ending", "question")   # step 4 rules

    def __post_init__(self):
        for name, kind in (("num_beams", int), ("max_chunk_chars", int), ("batch_size", int),
                           ("repetition_penalty", float), ("max_new_tokens_ratio", float),
                           ("early_stopping", bool), ("normalize_output", bool),
                           ("fix_particles", bool), ("protect_spans", bool), ("add_shad_space", bool)):
            v = getattr(self, name)
            if kind is float and isinstance(v, int) and not isinstance(v, bool):
                object.__setattr__(self, name, float(v))
            elif not isinstance(v, kind) or (kind is int and isinstance(v, bool)):
                raise ValueError(f"{name} must be {kind.__name__}, got {v!r}")
        if not isinstance(self.guards, str) or self.guards not in ("off", "balanced", "strict"):
            raise ValueError(f"guards must be 'off', 'balanced' or 'strict', got {self.guards!r}")
        groups = self.particle_groups
        if isinstance(groups, str) or not isinstance(groups, (list, tuple)):
            raise ValueError(f"particle_groups must be a list of group names, got {groups!r}")
        from tibetan_particles import GROUPS
        bad = [g for g in groups if g not in GROUPS]
        if bad or not groups:
            raise ValueError(f"particle_groups must be a non-empty list from {list(GROUPS)}, got {list(groups)!r}")
        object.__setattr__(self, "particle_groups", tuple(groups))
        if self.particles_backend not in ("botok", "regex"):
            raise ValueError(f"particles_backend must be 'botok' or 'regex', got {self.particles_backend!r}")
        if self.num_beams < 1 or self.max_chunk_chars < 1 or self.batch_size < 1:
            raise ValueError("num_beams, max_chunk_chars and batch_size must be at least 1")
        if self.repetition_penalty <= 0 or self.max_new_tokens_ratio <= 0:
            raise ValueError("repetition_penalty and max_new_tokens_ratio must be positive")

    def replace(self, **changes):
        """A copy with some values changed. None values are ignored (meaning 'not given')."""
        return replace(self, **{k: v for k, v in changes.items() if v is not None})

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, data):
        if not isinstance(data, dict):
            raise ValueError("config must be a mapping of setting names to values")
        data = dict(data)
        if data.get("guards") is False:        # YAML reads an unquoted `off` as False
            data["guards"] = "off"
        known = set(cls.__dataclass_fields__)
        unknown = sorted(set(data) - known)
        if unknown:
            raise ValueError(f"unknown setting(s): {', '.join(unknown)}; known: {', '.join(sorted(known))}")
        return cls(**data)


def load_settings(path=None):
    """Read settings from `path`, or from $TIBETAN_SPELLCHECK_CONFIG, or return the defaults."""
    path = path or os.environ.get(ENV_VAR)
    if not path:
        return Settings()
    path = Path(path)
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as e:
            raise RuntimeError("reading a YAML config needs pyyaml: pip install pyyaml") from e
        data = yaml.safe_load(text) or {}
    else:
        data = json.loads(text) if text.strip() else {}
    return Settings.from_dict(data)


_cache = {}


def get_settings():
    """load_settings() for the environment, re-read only when the file changes."""
    path = os.environ.get(ENV_VAR)
    if not path:
        return Settings()
    key = (path, os.stat(path).st_mtime_ns)
    if key not in _cache:
        _cache.clear()
        _cache[key] = load_settings(path)
    return _cache[key]
