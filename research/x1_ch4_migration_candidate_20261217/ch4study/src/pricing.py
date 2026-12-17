"""Verbatim components from X1 Ch4 round3/solver.py, round4/quality.py and round5/policy5.py."""
from dataclasses import dataclass,replace
import numpy as np
class MappingCost:
    """Dual of a fractional activity/occupancy relaxation at the entry temperature."""

    def __init__(self, case, plant, initial, jobs, px):
        self.width = case["scene_s"] * 10000
        self.classes = len(case["counts"][0])
        self.scenes = len(case["counts"])
        self.labels = self.classes * (jobs[:, 0] // self.width) + jobs[:, 1]
        self.tables = []
        tick = px.dur / 10000
        for device, indices in enumerate((np.arange(8), np.arange(8, 12))):
            minimum = indices[0]
            duration = tick[:, indices]
            energy = duration * (px.act[:, indices] + px.idle[indices] - px.idle[minimum]
                                 + plant.beta * initial[device+1] * (px.bs[:, indices] - px.ib[minimum]))
            limits = (case["scene_s"] + case["deadline_ms"] / 1000)
            delta = duration[:, :, None] - duration[:, None, :]
            difference = energy[:, None, :] - energy[:, :, None]
            with np.errstate(divide="ignore", invalid="ignore"):
                prices = difference[delta != 0] / delta[delta != 0]
            prices = np.unique(np.r_[0., prices[prices > 0]])
            # Every observed order can finish with its seed frequencies.
            # Prices are only used to rank mappings, never to reject them.
            costs = (energy[None] + prices[:, None, None] * duration[None]).min(axis=2).T
            self.tables.append((costs, prices * limits))

    def score(self, mapping, *, price_capacity=True):
        labels = self.labels + mapping.astype(np.int64) * (self.scenes * self.classes)
        counts = np.bincount(labels, minlength=2 * self.scenes * self.classes)
        counts = counts.reshape(2, self.scenes, self.classes)
        if not price_capacity:
            return float(sum((n @ values[:, 0]).sum() for n, (values, _) in zip(counts, self.tables)))
        return float(sum((n @ values - penalty).max(axis=1).sum()
                         for n, (values, penalty) in zip(counts, self.tables)))


@dataclass
class Candidate:
    plan: np.ndarray
    key: str
    mapping: str
    forecast: float
    origin: tuple



def priority(pool, visited):
    """Anchor on the native rank, alternate relaxed rank, prefer new maps thereafter."""
    if not pool:
        return []
    by_proxy = sorted(enumerate(pool), key=lambda item: (item[1].forecast, item[0]))
    order = [p for pair in zip(pool, (p for _, p in by_proxy)) for p in pair]
    unique = dict.fromkeys(visited)
    novelty, remainder = [], []
    included = set()
    anchor = pool[0]
    for p in (anchor, *order):
        if p.key in included:
            continue
        included.add(p.key)
        (novelty if p.mapping not in unique or p is anchor else remainder).append(p)
        unique[p.mapping] = None
    return novelty + remainder



class ObservedCost:
    """Last measured per-work-unit cost from earlier solves in this worker."""

    def __init__(self):
        self.cert_rate = None
        self.tune_rate = None

    def estimate(self, count, width, warm):
        cert = (self.cert_rate or .00005) * count
        if self.tune_rate is not None:
            tune = max(cert, self.tune_rate * count * width)
        else:
            tune = 4 * cert + (0 if warm else 2.5)
        return cert, tune



@dataclass(frozen=True)
class Options:
    priced_slots: int = 1
    order: str = "complementary"
    trigger: int = 2
    price_capacity: bool = True
    estimate: str = "observed"
    cold_specialization_s: float = 2.5
    reuse: bool = True
    reduce_dp: bool = True
    preserve_fixed: bool = False



def costs(observations, count, width, warm, cert_times, tune_times, options):
    if options.estimate == "boundary":
        return 0., 0.
    history = observations if options.estimate == "observed" else ObservedCost()
    cert, tune = history.estimate(count, width, warm)
    if cert_times:
        cert = max(cert_times[1:] or ([cert_times[0]] if warm else [cert]))
    if tune_times:
        tune = max(tune_times[1:] or tune_times)
    elif history.tune_rate is None:
        tune = 4 * cert + (0. if warm else options.cold_specialization_s)
    return cert, tune
