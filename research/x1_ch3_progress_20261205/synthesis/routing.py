"""Select exactly one candidate generator before replay or electrothermal certification."""
from collections import Counter
from math import log2, prod

from mapping_diversity import policy
from mapspace.search import MapSearch

RULES = ("Adaptive", "Parent", "ParentNoRecovery", "NoDirect", "NoLink", "NoSpread", "NoPotential",
         "NoRecovery", "RecipePool", "NoLinkSpread", "MapEnergy", "MapPotential", "MapSpread", "MapShared")


def repeated_mix(counts):
    distinct = len(set(map(tuple, counts)))
    return 1 < distinct < len(counts)


def select(rule, fallback, menus, modes, counts, nominations=4):
    from compact.search import RULES as compact_rules, candidates
    if rule in compact_rules:
        return candidates(rule,fallback,counts)
    if rule not in RULES:
        raise ValueError(rule)
    if rule.startswith("Map"):
        return MapSearch(rule), {"route": rule}
    if rule in ("Parent", "ParentNoRecovery", "NoDirect") or not repeated_mix(counts):
        return fallback, {"route": "inherited"}
    # Labels are task-release ordered. Concentration uses the collision probability
    # of two independently sampled recipes, including sampling the same recipe.
    hist = [Counter(policy.signature(stage[q]) for q in menu)
            for menu, stage in zip(menus, modes)]
    sizes = [len(h) for h in hist]
    freq_counts = list(map(len, menus))
    collision = [sum(n*n for n in h.values()) / total**2 if total else 0.
                 for h, total in zip(hist, freq_counts)]
    meta = dict(local_maps=sizes, local_recipes=freq_counts, collision=collision)
    # One spare nomination is rarely worth searching a different full-flow space.
    # Trigger only if at least four assignments exist and clock multiplicity
    # doubles full-flow collision probability relative to distinct recipes.
    concentrated = all(freq_counts) and sum(log2(h*n) for h,n in zip(collision,freq_counts)) >= 1
    if prod(sizes) < nominations or not concentrated:
        return fallback, dict(meta, route="inherited")
    if rule == "RecipePool":
        return RecipePool(), dict(meta, route="recipe_pool")
    linked = rule not in ("NoLink", "NoLinkSpread")
    spread = rule not in ("NoSpread", "NoLinkSpread")
    search = MapSearch("MapShared" if linked else "MapSpread", linked=linked, spread=spread)
    return search, dict(meta, route="direct", link_enabled=linked, spread_enabled=spread)


class RecipePool:
    """Hold selection and nomination fixed while reverting the generator to frequency products."""
    potential = staticmethod(policy.potential)

    def map_candidates(self, menus, modes, jobs, horizon, entry, plant, initial, case, limit, deadline):
        import numpy as np
        from evaluate import rank_pairs
        from multirank import rank_scenes
        from platform_x1 import cm, px
        rank = rank_pairs if len(menus) == 2 else rank_scenes
        paths, _ = rank(menus, plant, initial, case["scene_s"], "Proposed")
        if len(menus) > 2:
            paths = paths.iter_until(deadline)
        pool, attempts = policy.screen(paths, menus, modes, jobs, horizon, entry, cm.replay, deadline)
        unique = {}
        thermal = plant.beta*np.repeat(initial[1:3],[8,4])
        for v in pool:
            if v["bits"] not in unique:
                v["path"] = tuple(v["path"])
                credit = policy.potential(jobs,v["plan"],case["scene_s"]*10000,len(menus),thermal,px)
                unique[v["bits"]] = dict(v, forecast=v["score"]-credit)
        selected = MapSearch("MapSpread").select_pool(list(unique.values()), limit)
        return selected, dict(screen_attempts=attempts, screened=len(pool), screened_maps=len(unique))
