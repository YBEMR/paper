"""Budget-matched simplifications of the frozen Chapter 3 candidate search."""
import json
from functools import partial
from pathlib import Path

from mapspace.search import MapSearch
from mapping_diversity import policy
from synthesis.routing import repeated_mix

PROFILE = json.loads((Path(__file__).resolve().parents[1] / "final_algorithm/frozen_profile.json").read_bytes())
FROZEN_RULE = PROFILE["map_rule"]

RULES = (FROZEN_RULE, "KeepAnchors", "Lean", "Unified", "SingleCap", "OneWindow", "Minimal", "Bracket", "Prefix", "Mixed", "MixedPrefix", "LeanPrefix")


def local_options(rule, capacity_grid):
    """Only the quota menu changes; hardware capacity and deadlines are frozen."""
    if rule == FROZEN_RULE:
        return {"capacities": tuple(PROFILE["capacities_ticks"])}
    if rule=="Bracket":
        return {"capacities":(max(capacity_grid),min(capacity_grid))}
    if rule in ("SingleCap", "OneWindow", "Minimal"):
        return {"capacities":(10000,), "minimal":rule=="Minimal"}
    return {}


class ForecastSearch(MapSearch):
    """Represent each local map once; retain lowest predicted post-DVFS energy."""
    def __init__(self, first_window=False):
        super().__init__("MapShared", spread=False)
        self.first_window = first_window

    def pool_capacity(self, seed_limit):
        return seed_limit if self.first_window else super().pool_capacity(seed_limit)

    def select_pool(self, pool, limit):
        if self.first_window:
            return pool
        return sorted(pool, key=lambda v: (v["forecast"], v["score"], v["path"]))[:limit]


class RecipeRepresentatives:
    """First pass admits one timing-feasible clock sequence per device mapping."""
    screen=staticmethod(policy.screen)
    potential=staticmethod(policy.potential)

    @staticmethod
    def choose(pool,unused,limit):
        return policy.choose(pool,"unique",limit)


class FrozenRecipeRepresentatives(RecipeRepresentatives):
    screen = staticmethod(partial(policy.screen, max_checks=PROFILE["max_checks"]))


def compact_policy(counts, *, frozen=False):
    """The deployed policy has a single structural decision for both dimensions."""
    if repeated_mix(counts):
        search = ForecastSearch(first_window=True)
        if frozen:
            search.max_checks = PROFILE["max_checks"]
        return search, {"route": "direct"}
    representatives = FrozenRecipeRepresentatives if frozen else RecipeRepresentatives
    return representatives, {"route": "recipe_representatives"}


def candidates(rule, inherited, counts):
    if rule == FROZEN_RULE:
        return compact_policy(counts, frozen=True)
    if rule=="MixedPrefix":
        return compact_policy(counts)
    if rule=="Mixed" and not repeated_mix(counts):
        return RecipeRepresentatives, {"route":"recipe_representatives"}
    if rule in ("Lean", "LeanPrefix", "KeepAnchors") and not repeated_mix(counts):
        return inherited, {"route": "inherited"}
    if rule=="KeepAnchors":
        return MapSearch("MapShared", spread=False), {"route": "direct"}
    return ForecastSearch(first_window=rule in ("OneWindow","Minimal","Prefix","LeanPrefix")), {"route": "direct"}
