"""Map a fast system to the unchanged native Taylor proof by binary time dilation."""

from fractions import Fraction
import math

import numpy as np


def envelope(spec, states):
    """Conservatively bound all independent combinations of legal node states."""
    g = [[Fraction(float(a)) for a in row] for row in spec["G_W_K"]]
    c = [Fraction(float(a)) for a in spec["C_J_K"]]
    initial = [Fraction(float(x)) for x in spec["initial_C"]]
    beta = Fraction(spec["beta_factor"])
    cooling = min(sum(g[i])-max(Fraction(s[3])*beta for s in node)
                  for i,node in enumerate(states))
    assert cooling>0 and min(c)>0
    norm_exact = affine_exact = largest_power = largest_beta = Fraction(0)
    minimum_power = None
    power_envelope = []
    residual = []
    for i, node in enumerate(states):
        assert all(g[i][j]<0 for j in range(4) if i!=j)
        worst_watts = Fraction(0)
        for clock,stage,p,b in node:
            watts,slope = Fraction(p),Fraction(b)*beta
            norm = (abs(g[i][i]-slope)-sum(g[i][j] for j in range(4) if i!=j))/c[i]
            affine = abs(35*sum(g[i])+watts-35*slope)/c[i]
            largest_power = max(largest_power,abs(watts))
            largest_beta = max(largest_beta,abs(slope))
            norm_exact = max(norm_exact,norm)
            affine_exact = max(affine_exact,affine)
            low = min(watts+(t-35)*slope for t in (20,100))
            minimum_power = low if minimum_power is None else min(minimum_power,low)
            worst_watts = max(worst_watts,abs(watts)+185*abs(slope))
            if clock==0 and stage=="idle":
                residual.append(abs(sum(a*(x-35) for a,x in zip(g[i],initial))-
                                    slope*(initial[i]-35)-watts))
        power_envelope.append(worst_watts)
    assert largest_beta<=Fraction(1,10) and largest_power<=12 and minimum_power>=0
    idle_error = max(residual)/cooling
    assert idle_error<=Fraction(2,10**12)
    v = 1
    while norm_exact/v >= 5 or affine_exact/v >= 400:
        v *= 2
    assert v<=8
    # Even a ledger cut at every 0.1 ms tick has at most one native
    # panel per tick because this study uses factors no larger than 8.
    panels, duration = 163010, Fraction(163010,10000)
    unit = Fraction(1,2**53)
    gamma = (panels+12)*unit/(1-(panels+12)*unit)
    total_w = sum(power_envelope)+Fraction(3,10)
    sum_beta = sum(max(abs(Fraction(s[3])*beta) for s in node) for node in states)
    t_bound = Fraction(2,10**12)+panels*Fraction(3,10**12)
    e_bound = (duration*sum_beta*t_bound +
               (panels*Fraction(2,10**12)+Fraction(1,10**10))/v +
               4*gamma*duration*total_w + Fraction(1,10**10))
    if v>1:
        assert e_bound<Fraction(1,10**6)
    return dict(clock_factor=v, full_norm_per_s=float(norm_exact), full_affine_K_per_s=float(affine_exact),
                virtual_norm_per_s=float(norm_exact/v),virtual_affine_K_per_s=float(affine_exact/v),
                model_range_C=[20,100],minimum_state_power_W=float(minimum_power),
                minimum_conductance_row_margin_W_K=float(cooling), idle_steady_error_upper_C=float(idle_error),
                maximum_abs_watts_over_proof_domain=float(total_w), maximum_panels=panels,
                terminal_temperature_roundoff_upper_C=float(t_bound),
                full_horizon_energy_error_upper_J=float(e_bound),
                physical_state_guard_C=150,virtual_derivative_guard_K_s=1000)


def checked_virtual_clock(native, factor):
    """Preserve the time, temperature, energy and trace conventions at the boundary."""
    if factor not in (2,4,8):
        raise ValueError("unsupported binary virtual time factor")

    def integrate(events, initial, g, cap, ambient, resets, rigorous):
        if len(events)==0 or ambient!=35 or np.max(events[:,:2])>163010:
            raise ValueError("event units or horizon outside the extended proof")
        expanded = events.copy()
        expanded[:,:2] *= factor
        out = list(native(expanded,initial,g,cap*factor,ambient,resets*factor,rigorous))
        out[5] = out[5]/factor
        for j in (0,6,7,8,9):
            out[j] /= factor
        out[10][:,12:16] /= factor
        # Additional allowance after converting back to physical quantities.
        # Cover accumulation plus the terminal sum at the complete horizon.
        # A state guard limits |T-35| to 185 K for the absolute power bound.
        p = np.max(np.abs(events[:,2:6])+185*np.abs(events[:,6:10]),axis=0).sum()+.3
        u = 2.**-53
        count = int(out[11])
        gamma = (count+12)*u/(1-(count+12)*u)
        absolute = p*events[-1,1]/10000.
        out[6] += 4*gamma*absolute+1e-10
        if not (math.isfinite(out[6]) and out[6]<=1e-6):
            raise ValueError("extended accumulated energy error exceeds native allowance")
        return tuple(out)

    return integrate
