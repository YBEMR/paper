import json
from functools import partial
from pathlib import Path
from maps import MapSearch
import policy
PROFILE=json.loads((Path(__file__).resolve().parents[1]/"profile.json").read_bytes())
def repeated_mix(counts):
    distinct = len(set(map(tuple, counts)))
    return 1 < distinct < len(counts)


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



def select(rule,inherited,menus,modes,counts):
    assert rule==PROFILE["map_rule"]
    return compact_policy(counts,frozen=True)
