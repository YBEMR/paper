"""Mode-major, task-minor first fit using the frozen P0 FIFO and RC model."""

from fractions import Fraction
from time import perf_counter, process_time

import numpy as np
from numba import njit
from scipy.linalg import expm


MODE_NAMES = ('GPU900', 'GPU1377', 'DLA')


def factors(runtime):
    durations = np.column_stack([runtime.GPU, runtime.DLA])
    watts = list(runtime.GPU_ACTIVE) + [runtime.E['dla0_increment_W']]
    exact = [[Fraction(int(x), 10) * Fraction(str(float(v))) for x, v in zip(row, watts)]
             for row in durations]
    m = np.array(exact, dtype=float)
    rows = np.exp(np.log(m).mean(axis=1))
    cols = np.exp(np.log(m / rows[:, None]).mean(axis=0))
    reconstructed = rows[:, None] * cols
    minors = [exact[0][i] * exact[1][j] - exact[0][j] * exact[1][i]
              for i, j in ((0, 1), (0, 2), (1, 2))]
    return {'durations_ticks': durations.tolist(), 'matrix_mJ': m.tolist(),
            'minors_mJ2': [str(x) for x in minors], 'B_to_A': (m[1] / m[0]).tolist(),
            'preferred_modes': np.argsort(m, axis=1).tolist(),
            'row_factors': rows.tolist(), 'column_factors': cols.tolist(),
            'mode_order': np.argsort(cols).tolist(), 'task_kind_order': np.argsort(-rows).tolist(),
            'fit_mJ': reconstructed.tolist(),
            'relative_error_pct': (100 * (reconstructed / m - 1)).tolist(),
            'activity_saved_DLA_mJ': (m[:, :2] - m[:, 2, None]).tolist(),
            'activity_saved_low_vs_high_mJ': (m[:, 1] - m[:, 0]).tolist()}


@njit
def pulse(bins, start, end, col, watt, width):
    while start < end:
        i = start // width
        stop = min(end, (i + 1) * width)
        bins[i, col] += watt * (stop - start) / width
        start = stop


def create_window_kernel(forward):
    @njit
    def build(release, kind, mode, incoming, pre, post, gpu, dla, switch, deadline,
              idle, gpu_power, activity, beta, horizon, width):
        selected = np.flatnonzero(mode >= 0)
        tt = release[selected]
        kk = kind[selected]
        mm = mode[selected]
        who = np.where(mm == 2, 1, 0)
        freq = np.where(mm == 2, 0, mm)
        start, end, sw, outgoing = forward(tt, kk, who, freq, pre, post, gpu, dla, switch, incoming)
        bins = np.zeros((horizon // width, 9))
        for i in range(len(selected)):
            if end[i, 2] > tt[i] + deadline or end[i, 2] > horizon:
                return False, outgoing, bins
        bins[:, :8] = idle[incoming]
        # Pre-processing of every released request is fixed and included even
        # when the request's accelerator assignment has not been made yet.
        ready = 0
        for i in range(len(release)):
            st = max(ready, release[i])
            ready = st + pre[kind[i]]
            pulse(bins, st, ready, 0, activity[0], width)
        old = incoming
        idle_begin = 0
        for i in range(len(selected)):
            pulse(bins, start[i, 2], end[i, 2], 0, activity[1], width)
            if who[i] == 1:
                pulse(bins, start[i, 1], end[i, 1], 2, activity[2], width)
            else:
                f = freq[i]
                pulse(bins, start[i, 1], end[i, 1], 1, gpu_power[f], width)
                pulse(bins, start[i, 1], end[i, 1], 8, beta[f], width)
                if sw[i, 0] >= 0:
                    pulse(bins, sw[i, 0], sw[i, 1], 1, activity[3], width)
                    pulse(bins, idle_begin, sw[i, 1], 1, idle[old, 1] - idle[incoming, 1], width)
                    idle_begin = sw[i, 1]
                    old = f
        pulse(bins, idle_begin, horizon, 1, idle[old, 1] - idle[incoming, 1], width)
        return True, outgoing, bins
    return build


@njit
def walk_bins(bias, feedback, trans, gain, checkpoints, x):
    x = x.copy()
    peak = max(x[checkpoints])
    for k in range(len(bias)):
        last_gpu = x[1]
        y = np.empty(8)
        for i in range(8):
            v = bias[k, i] + gain[i] * feedback[k] * last_gpu
            for j in range(8):
                v += trans[i, j] * x[j]
            y[i] = v
        x = y
        peak = max(peak, max(x[checkpoints]))
    return x, peak


@njit
def period_fixed(bias, feedback, trans, gain):
    a = np.eye(8)
    b = np.zeros(8)
    for k in range(len(bias)):
        transition = trans.copy()
        transition[:, 1] += gain * feedback[k]
        a = transition @ a
        b = transition @ b + bias[k]
    return np.linalg.solve(np.eye(8) - a, b)


class Trial:
    def __init__(self, b, physics, case, kernel, width):
        r = b.R
        self.r, self.b, self.physics, self.case = r, b, physics, case
        self.width, self.kernel = width, kernel
        self.jobs = [r.jobs([b.demand(rate)]) for rate in case.rates]
        self.assignment = [np.full(len(j.release), -1, dtype=np.int64) for j in self.jobs]
        self.idle = np.stack([r.background(0), r.background(1)])
        self.activity = np.array([r.E[k] for k in ('cpu_pre_increment_W', 'cpu_post_increment_W',
                                                  'dla0_increment_W', 'gpu_switch_increment_W')])
        self.t = expm(-physics.net.k / physics.net.c[:, None] * (width * r.TICK))
        self.area = (np.eye(8) - self.t) @ physics.dc[0]
        self.gain = self.area[:,1].copy()
        self.checkpoints = b.NODES
        self.clock = int(case.initial)
        self.start = np.asarray(case.start, dtype=float)
        self.window_cache = [self.rebuild(i) for i in range(len(self.jobs))]

    def rebuild(self, wi):
        r, j = self.r, self.jobs[wi]
        return [self.kernel(j.release, j.kind, self.assignment[wi], clock, r.CPU_PRE, r.CPU_POST,
                            r.GPU, r.DLA, r.SWITCH, r.DEADLINE, self.idle, r.GPU_ACTIVE,
                            self.activity, self.physics.beta[1:], r.W, self.width)
                for clock in (0, 1)]

    def timing_states(self, proposed=None):
        clock = self.clock
        series = []
        for k, alternatives in enumerate(self.window_cache):
            if proposed is not None and k == proposed[0]:
                alternatives = proposed[1]
            valid, clock, bins = alternatives[clock]
            if not valid:
                return None
            series.append(bins)
        rec = None
        if self.case.period:
            valid, out, rec = (proposed[1] if proposed is not None else self.window_cache[0])[clock]
            if not valid or out != clock:
                return None
        return series, rec

    def predict(self, states):
        series, rec = states
        x, high = self.start, -np.inf
        for v in series:
            x, peak = walk_bins(v[:,:8] @ self.area.T, v[:,8].copy(), self.t, self.gain, self.checkpoints, x)
            high = max(high, peak)
        if rec is not None:
            bias, beta = rec[:,:8] @ self.area.T, rec[:,8].copy()
            fixed = period_fixed(bias, beta, self.t, self.gain)
            for initial in (fixed, x):
                _, peak = walk_bins(bias, beta, self.t, self.gain, self.checkpoints, initial)
                high = max(high, peak)
        return high + self.r.TEMP

    def try_place(self, wi, tid, mode, limit):
        assert self.assignment[wi][tid] == -1
        self.assignment[wi][tid] = mode
        before = process_time()
        updated = self.rebuild(wi)
        states = self.timing_states((wi,updated))
        timing_cpu = process_time() - before
        before = process_time()
        peak = self.predict(states) if states is not None else None
        heat_cpu = process_time() - before
        if peak is None or peak > limit:
            self.assignment[wi][tid] = -1
            return 'timing' if peak is None else 'probe_hot', peak, timing_cpu, heat_cpu
        self.window_cache[wi] = updated
        return 'accepted', peak, timing_cpu, heat_cpu


def explicit_plan(b, rates, modes, initial):
    r = b.R
    job = r.jobs([b.demand(v) for v in rates])
    assert len(modes) == len(job.kind) and np.all((modes>=0)&(modes<=2))
    who = np.where(modes==2,1,0)
    clocks = np.where(who==0,modes,0)
    timing = r.schedule(job,who,clocks,initial)
    slack, legal = r.verify(job,timing,who,clocks,initial)
    assert legal
    events = r.ledger(job,timing,who,clocks,initial)
    digest = b.recipe_hash((job.release,job.kind,who,clocks,*timing[:3],[initial,timing[3],job.horizon]))
    return b.H.Plan((),job,who,clocks,initial,timing,slack,events,digest)


def certify(b, shared, p, case, assignment):
    modes = np.concatenate(assignment)
    plan = explicit_plan(b,case.rates,modes,case.initial)
    initial = np.asarray(case.start)
    entry = b.period(p,plan)
    if case.period:
        repeat = explicit_plan(b,case.rates,modes,plan.timing[3])
        assert repeat.timing[3]==repeat.initial
        steady=b.period(p,repeat)
        lo,hi=shared.periodic_proof(p,entry.cycle,steady.cycle,initial,steady.steady)
        first=entry.cycle.op @ np.r_[initial,0.,1.]
        energy=(np.linalg.matrix_power(steady.cycle.op,case.period-1) @ first)[8]
        reference=b.ref_j(plan)+(case.period-1)*b.ref_j(repeat)
        peak, status, slack = max(hi[b.NODES]),b.R.classify(lo,hi),min(plan.slack,repeat.slack)
    else:
        value=b.cert(entry,initial)
        energy, reference = value['full_J'], b.ref_j(plan)
        peak,status,slack=value['peak_hi_C'],value['status'],plan.slack
    return {'J':float(energy),'reference_J':float(reference),'peak_hi_C':float(peak),
            'status':status,'slack_ticks':slack,'schedule_sha':plan.digest}


def run(b, shared, p, case, kernel, registration, cpu0, wall0):
    t=Trial(b,p,case,kernel,registration['probe_bin_ticks'])
    fit=factors(b.R)
    sequence=[(wi,int(tid)) for k in fit['task_kind_order'] for wi,j in enumerate(t.jobs)
              for tid in np.flatnonzero(j.kind==k)]
    stats={'accepted':0,'timing':0,'probe_hot':0}
    init=process_time()-cpu0
    timing=heat=0.
    cut=False
    trials=[]
    expected=len(sequence)
    observed_peak=None
    for mode in fit['mode_order']:
        for wi,tid in sequence:
            if process_time()-cpu0 >= registration['run_cpu_cap_s']-.45:
                cut=True
                break
            if t.assignment[wi][tid]!=-1:
                continue
            status,peak,utc,hc=t.try_place(wi,tid,mode,registration['probe_limit_C'])
            timing+=utc
            heat+=hc
            stats[status]+=1
            trials.append((mode,wi,tid,status,peak))
            if status=='accepted':
                observed_peak=peak
        if cut:
            break
    assignments=[m.tolist() for m in t.assignment]
    if stats['accepted'] == expected and not cut:
        before=process_time()
        goods=certify(b,shared,p,case,t.assignment)
        cert=process_time()-before
        result={'candidate':goods,'candidates':[{'cpu_s':process_time()-cpu0,
                                                'wall_s':perf_counter()-wall0,**goods}]}
        stop='natural'
    else:
        cert=0.
        result={'candidate':None,'candidates':[]}
        stop='budget_exhausted' if cut else 'first_fit_incomplete'
    return result|{'partial_trials':trials,'assignment':assignments,'probe_counts':stats,
                   'unscheduled':expected-stats['accepted'],'last_partial_peak_C':observed_peak,
                   'termination':stop,'initialization_cpu_s':init,'timing_cpu_s':timing,
                   'thermal_probe_cpu_s':heat,'cert_cpu_s':cert,'dp_cpu_s':0.,'quota_cpu_s':0.}
