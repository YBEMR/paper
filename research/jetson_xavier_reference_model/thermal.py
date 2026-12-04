"""Reciprocal RC network with exact constant-input propagation."""
from pathlib import Path
import csv
import gzip
import io
import json

import numpy as np
from scipy.linalg import eigh, expm


HERE = Path(__file__).resolve().parent


def read_json(name):
    return json.loads((HERE / name).read_text(encoding="utf-8-sig"))


def write_json(name, data):
    (HERE / name).write_text(json.dumps(data, ensure_ascii=False, allow_nan=False,
                                      indent=2) + "\n", encoding="utf-8", newline="\n")


def write_csv(name, header, rows):
    if name.endswith(".gz"):
        lines = io.StringIO(newline="")
        writer = csv.writer(lines, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)
        (HERE / name).write_bytes(gzip.compress(lines.getvalue().encode("utf-8"), mtime=0))
        return
    with (HERE / name).open("w", newline="", encoding="utf-8") as stream:
        writer = csv.writer(stream, lineterminator="\n")
        writer.writerow(header)
        writer.writerows(rows)


class Network:
    def __init__(self, nodes, capacity, links):
        self.nodes = tuple(nodes)
        self.c = np.asarray(capacity, dtype=float)
        self.links = links
        n = len(nodes)
        if (len(set(nodes)) != n or self.c.shape != (n,)
                or not np.all(np.isfinite(self.c) & (self.c > 0))):
            raise ValueError("Expected distinct nodes with positive, finite capacities.")
        self.k = np.zeros((n, n))
        self.g = np.zeros(n)
        for a, b, g, _evidence in links:
            if a == b or not np.isfinite(g) or g <= 0:
                raise ValueError("Each included link must be positive, finite and non-self.")
            i = self.nodes.index(a)
            self.k[i, i] += g
            if b == "ambient":
                self.g[i] += g
            else:
                j = self.nodes.index(b)
                self.k[j, j] += g
                self.k[i, j] -= g
                self.k[j, i] -= g
        self.root = np.sqrt(self.c)
        self.lam, self.u = eigh(self.k / np.outer(self.root, self.root))
        if np.min(self.lam) <= 0:
            raise ValueError("A positive ambient path is required for each component.")
        self.dc = np.linalg.inv(self.k)

    def form(self, p, beta=None):
        p = np.asarray(p, dtype=float)
        if p.shape != self.c.shape or not np.all(np.isfinite(p)):
            raise ValueError("Expected one finite heat input per node.")
        if beta is None:
            return self.dc @ p, self.lam, self.u
        k_eff = self.k - np.diag(beta)
        lam, u = eigh(k_eff / np.outer(self.root, self.root))
        if min(lam) <= 0:
            raise ValueError("The affine power law destabilizes the network.")
        return np.linalg.solve(k_eff, p), lam, u

    def trajectory(self, x, heat, seconds, beta=None):
        """Temperature rises at given times under zero-order held heat."""
        eq, lam, u = self.form(heat, beta)
        times = np.atleast_1d(seconds).astype(float)
        if not np.all(np.isfinite(times) & (times >= 0)):
            raise ValueError("Expected finite nonnegative times.")
        mode = u.T @ (self.root * (x - eq))
        return eq + ((np.exp(-np.outer(times, lam)) * mode) @ u.T) / self.root

    def step_and_balance(self, x, heat, seconds, beta=None):
        """Return exact endpoint and residual in deposited-outgoing-stored heat."""
        eq, lam, u = self.form(heat, beta)
        mode = u.T @ (self.root * (x - eq))
        change = -np.expm1(-lam * seconds)
        end = eq + u @ ((1 - change) * mode) / self.root
        integral = seconds * eq + u @ (change * mode / lam) / self.root
        heat_in = seconds * sum(heat)
        if beta is not None:
            heat_in += np.dot(beta, integral)
        residual = heat_in - np.dot(self.g, integral) - np.dot(self.c, end - x)
        return end, residual, heat_in

    def independent_step(self, x, heat, seconds, beta=None):
        n = len(self.nodes)
        aug = np.zeros((n + 1, n + 1))
        aug[:n, :n] = -self.k / self.c[:, None]
        if beta is not None:
            aug[:n, :n] += np.diag(beta / self.c)
        aug[:n, n] = heat / self.c
        return (expm(aug * seconds) @ np.r_[x, 1.])[:n]

    def payload(self):
        return {"nodes": self.nodes, "C_J_K": self.c.tolist(),
                "links": [{"from": a, "to": b, "G_W_K": g, "R_K_W": 1/g, "evidence": evidence}
                          for a, b, g, evidence in self.links]}


def from_payload(payload):
    return Network(payload["nodes"], payload["C_J_K"],
                   [(x["from"], x["to"], x["G_W_K"], x["evidence"]) for x in payload["links"]])

if __name__ == "__main__":
    from argparse import ArgumentParser

    parser = ArgumentParser(description="Propagate a constant heat vector from ambient equilibrium.")
    parser.add_argument("model")
    parser.add_argument("--heat", type=float, nargs="+", required=True,
                        help="Deposited watts in the model's stored node order")
    parser.add_argument("--seconds", type=float, nargs="+", required=True)
    parser.add_argument("--ambient", type=float, default=35.)
    args = parser.parse_args()
    all_models = read_json("models.json")
    if args.model not in all_models:
        parser.error("Choose a model listed in models.json.")
    if any(w < 0 for w in args.heat):
        parser.error("Deposited heat must be nonnegative.")
    model = from_payload(all_models[args.model])
    temperatures = args.ambient + model.trajectory(np.zeros(len(model.nodes)), args.heat, args.seconds)
    print(json.dumps({"nodes": model.nodes, "seconds": args.seconds,
                      "temperature_C": temperatures.tolist()}, indent=2, allow_nan=False))
