"""Per-run data collection settings."""
from dataclasses import asdict, dataclass, fields

from alzgraph.config import (MAX_SEEDS, PAPERS_PER_GENE, PARTNERS_PER_SEED, SEED_MIN_SCORE,
                             STRING_MIN_SCORE)

# field -> (min, max, type)
_RANGES = {
    "seed_min_score": (0.05, 1.0, float),
    "max_seeds": (30, 600, int),
    "partners_per_seed": (5, 50, int),
    "string_min_score": (400, 950, int),
    "papers_per_gene": (1, 20, int),
}


@dataclass(frozen=True)
class CollectSettings:
    seed_min_score: float = SEED_MIN_SCORE
    max_seeds: int = MAX_SEEDS
    partners_per_seed: int = PARTNERS_PER_SEED
    string_min_score: int = STRING_MIN_SCORE
    include_kegg: bool = True     # the pathways agent also fetches KEGG (web platform only)
    papers_per_gene: int = PAPERS_PER_GENE

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "CollectSettings":
        known = {f.name for f in fields(cls)}
        unknown = sorted(set(d) - known)
        if unknown:
            raise ValueError(f"unknown collection settings: {', '.join(unknown)}")
        return cls(**d)

    def diff(self, other: "CollectSettings") -> dict:
        a, b = self.to_dict(), other.to_dict()
        return {k: [a[k], b[k]] for k in a if a[k] != b[k]}

    def validate(self) -> None:
        for name, (lo, hi, typ) in _RANGES.items():
            v = getattr(self, name)
            ok = (isinstance(v, (int, float)) if typ is float else isinstance(v, int)) \
                and not isinstance(v, bool)
            if not ok:
                raise ValueError(f"{name} must be a {typ.__name__}, got {v!r}")
            if not lo <= v <= hi:
                raise ValueError(f"{name} must be between {lo} and {hi}, got {v}")
        if not isinstance(self.include_kegg, bool):
            raise ValueError(f"include_kegg must be a bool, got {self.include_kegg!r}")
