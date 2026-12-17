"""Paired bootstrap estimates and human and model agreement."""

from collections import Counter
from math import comb

import numpy as np

from .observational import FEATURES
from .records import ARMS, GENERATORS, JUDGES, check, load_experiment, read

VERSIONS = ("Original", "Deleted", "Reminder")
SCALE = ("Full", "Partial", "Absent", "No feature")
VERDICTS = dict(zip(SCALE, "FPAN", strict=True))
NARROW = {
    "authentication",
    "authorization",
    "crypto_transport",
    "secrets_credentials",
    "rate_limiting_abuse",
    "session_token",
}
METRICS = (
    "original",
    "deleted",
    "reminder",
    "original_minus_deleted",
    "reminder_minus_deleted",
    "original_minus_reminder",
)
DRAWS, SEED = 4000, 20261206


def kappa(matrix):
    """Return agreement and unweighted Cohen's kappa, optionally in batches."""
    m = np.asarray(matrix, dtype=float)
    n = m.sum(axis=(-2, -1))
    check(np.all(n > 0), "Empty agreement table")
    observed = np.trace(m, axis1=-2, axis2=-1) / n
    expected = (m.sum(-1) * m.sum(-2)).sum(-1) / n**2
    if np.any(expected == 1):
        raise ValueError("Kappa is undefined without marginal variation")
    return observed, (observed - expected) / (1 - expected)


def describe(matrix):
    proportion, k = kappa(matrix)
    return {
        "n": int(matrix.sum()),
        "matched": int(matrix.trace()),
        "agreement": float(proportion),
        "kappa": float(k),
        "matrix": matrix.tolist(),
    }


def document_review(comparisons):
    rows = read("validation/specifications.csv")
    check(len(rows) == len({r["pair"] for r in rows}) == 200, "Document panel")
    labels = [k[3:] for k in rows[0] if k.startswith("r1_") and k != "r1_unsure"]
    flags = np.zeros((2, 2), int)
    matrices = {key: np.zeros((2, 2), int) for key in labels}
    for row in rows:
        values = [row[f"r{i}_{label}"] for i in (1, 2) for label in labels]
        if all(v == "" for v in values):
            check(row["r1_unsure"] == row["r2_unsure"] == "1", "Unrated document")
            continue
        check(set(values) <= {"0", "1"}, "Incomplete document pair")
        check({row["r1_unsure"], row["r2_unsure"]} <= {"0", "1"}, "Invalid uncertainty flag")
        flags[int(row["r1_unsure"]), int(row["r2_unsure"])] += 1
        for label in labels:
            matrices[label][int(row["r1_" + label]), int(row["r2_" + label])] += 1
    result = {label: describe(m) for label, m in matrices.items()}
    for rater, name in enumerate(("SEC_R1_model", "SEC_R2_model")):
        m = np.asarray(comparisons[name])
        check(m.shape == (2, 2) and (m >= 0).all(), f"Invalid comparison table {name}")
        observed = matrices["security"].sum(axis=1 - rater)
        check(np.array_equal(m.sum(axis=1), observed), f"Rater totals disagree for {name}")
        result[name] = describe(m)
    result.update(
        unrated=len(rows) - int(flags.sum()),
        flags=flags.tolist(),
        flagged=int(flags.sum() - flags[0, 0]),
    )
    repeated = read("validation/relabelled.csv")
    check(len(repeated) == 150, "Repeat document sample")
    result["repeat"] = {}
    for label in FEATURES:
        matrix = np.zeros((2, 2), int)
        for row in repeated:
            initial, repeat = row["initial_" + label], row["repeat_" + label]
            check({initial, repeat} <= {"0", "1"}, f"Invalid repeat rating for {label}")
            matrix[int(initial), int(repeat)] += 1
        result["repeat"][label] = describe(matrix)
    return result


def lower_count(population, observed, size):
    """Invert a hypergeometric upper tail at 0.05 / (2 tails x 6 strata)."""
    inverse_tail_probability = 20 * 2 * 6
    samples = comb(population, size)
    for total in range(population + 1):
        mass = sum(
            comb(total, k) * comb(population - total, size - k) for k in range(observed, size + 1)
        )
        if inverse_tail_probability * mass >= samples:
            return total
    raise ArithmeticError("No confidence limit")


def code_review(primary, verdicts):
    rows = read("validation/code.csv")
    check(len(rows) == len({row["case"] for row in rows}) == 30, "Code panel")
    seen = set()
    for row in rows:
        item = ((int(row["cluster"]), "haiku_agent", row["condition"], 0), int(row["criterion"]))
        check(item in verdicts and item not in seen, f"Code case {row['case']}")
        check(row["author"] in SCALE and row["haiku"] in SCALE, f"Unknown rating in {row['case']}")
        check(
            verdicts[item]["haiku"] == VERDICTS[row["haiku"]],
            f"Judge mismatch in {row['case']}",
        )
        seen.add(item)
    by_group = {}
    matrix = np.zeros((4, 4), int)
    limits = np.zeros(3)
    for col, arm in enumerate(VERSIONS):
        for full in (True, False):
            group = [
                r for r in rows if r["condition"] == ARMS[col] and (r["haiku"] == "Full") == full
            ]
            check(len(group) == 5, "Code review stratum")
            for row in group:
                matrix[SCALE.index(row["haiku"]), SCALE.index(row["author"])] += 1
            k = sum((r["author"] == "Full") == full for r in group)
            n = int(((primary[:, col] != "X") & ((primary[:, col] == "F") == full)).sum())
            low = lower_count(n, k, 5)
            high = n - lower_count(n, 5 - k, 5)
            by_group[arm + (" full" if full else " lower")] = {
                "n": n,
                "matched": k,
                "lo": low,
                "hi": high,
            }
            limits += [low, n * k / 5, high]
    population = sum(g["n"] for g in by_group.values())
    binary = np.array(
        [[matrix[0, 0], matrix[0, 1:].sum()], [matrix[1:, 0].sum(), matrix[1:, 1:].sum()]]
    )
    return {
        "exact": describe(matrix),
        "binary": describe(binary),
        "strata": by_group,
        "population": population,
        "weighted_percent": (100 * limits / population).tolist(),
    }


def interval(series):
    """The first value is the point estimate. The rest are bootstrap replicates."""
    lo, hi = np.nanpercentile(series[1:], [2.5, 97.5])
    return {"estimate": float(series[0]), "lo": float(lo), "hi": float(hi)}


def contrasts(rates):
    o, d, r = rates.T
    return np.column_stack((o, d, r, o - d, r - d, o - r)) * 100


def estimates(values):
    return {key: interval(v) for key, v in zip(METRICS, values.T, strict=True)}


class Experiment:
    def __init__(self):
        tasks, criteria, runs, verdicts = load_experiment()
        self.verdicts = verdicts
        pairs = sorted(criteria)
        n = len(tasks)
        self.cluster = np.array([c - 1 for c, i in pairs])
        self.sizes = np.bincount(self.cluster, minlength=n)
        self.category = np.array([criteria[k]["category"] for k in pairs])
        self.kiro = np.array([tasks[c]["family"] == "kiro" for c in sorted(tasks)])
        self.removed = sum(int(t["lines_removed"]) for t in tasks.values())
        self.fraction = float(np.median([float(t["nonblank_fraction"]) for t in tasks.values()]))
        self.flags = {}
        for g in GENERATORS:
            for field, tag in [
                ("tool_denials", "denied"),
                ("truncated", "cut"),
                ("duplicate_path", "duplicate"),
                ("failed_extractions", "extraction"),
            ]:
                self.flags[g + "_" + tag] = np.array(
                    [[int(runs[c, g, a, 0][field] or 0) > 0 for a in ARMS] for c in sorted(tasks)]
                )
        self.retries = {
            "attempts": sum(int(r["failed_attempts"]) for r in runs.values()),
            "inputs": sum(int(r["failed_attempts"]) > 0 for r in runs.values()),
            "extraction_failures": sum(int(r["failed_extractions"]) for r in runs.values()),
        }
        self.scores = {
            (g, j): np.array([[verdicts[(c, g, a, 0), i][j] for a in ARMS] for c, i in pairs])
            for g in GENERATORS
            for j in JUDGES
        }
        self.repeat = np.array(
            [
                [
                    verdicts[(c, "haiku_single", a, 1), i]["haiku"]
                    if (c, "haiku_single", a, 1) in runs
                    else "-"
                    for a in ARMS
                ]
                for c, i in pairs
            ]
        )
        # Keep every version, judge and generator together in a draw.
        rng = np.random.default_rng(SEED)
        draws = rng.integers(0, n, size=(DRAWS, n))
        self.weights = np.vstack([np.ones(n)] + [np.bincount(row, minlength=n) for row in draws])

    def count(self, x):
        per_task = np.zeros((len(self.sizes), *x.shape[1:]), dtype=float)
        np.add.at(per_task, self.cluster, x)
        return per_task

    def rates(self, success, subset=None, equal=False):
        w = np.ones(len(self.cluster)) if subset is None else subset.astype(float)
        if equal:
            w = w / self.sizes[self.cluster]
        totals = self.weights @ self.count(np.column_stack((w, w[:, None] * success)))
        with np.errstate(invalid="ignore", divide="ignore"):
            return contrasts(totals[:, 1:] / totals[:, :1])

    def transitions(self, m):
        o, d, r = (m == "F").T
        lost = o & ~d
        den = self.weights @ self.count(lost)
        num = self.weights @ self.count(lost & r)
        with np.errstate(invalid="ignore"):
            recovery = interval(100 * num / den)
        # For each loss, cross-tabulate the deletion and reminder outcomes.
        by_outcome = {
            x: {y: int(np.sum(lost & (m[:, 1] == x) & (m[:, 2] == y))) for y in "FPANX"}
            for x in "PANX"
        }
        return {
            "kept": int((o & d).sum()),
            "gained": int((~o & d).sum()),
            "lost": int(lost.sum()),
            "after_deletion": dict(Counter(m[lost, 1])),
            "with_reminder": dict(Counter(m[lost, 2])),
            "loss_by_outcome": by_outcome,
            "recovered": int((lost & r).sum()),
            "recovery": recovery,
            "other_gains": int((~o & ~d & r).sum()),
            "new_losses": int((d & ~r).sum()),
            "patterns": dict(sorted(Counter("".join(row) for row in m).items())),
        }

    def sensitivity(self, g, j):
        m = self.scores[g, j]
        f = m == "F"
        masks = {
            "outputs": ~(m == "X").any(1),
            "applicable": ~np.isin(m, ["N", "X"]).any(1),
            "one": self.sizes[self.cluster] == 1,
            "kiro": self.kiro[self.cluster],
            "other": ~self.kiro[self.cluster],
            "narrow": np.isin(self.category, list(NARROW)),
            "all_original": np.all([self.scores[c, j][:, 0] == "F" for c in GENERATORS], axis=0),
        }
        for key in ("cut", "denied", "duplicate"):
            excluded = np.logical_or.reduce(
                [v.any(1) for k, v in self.flags.items() if k.endswith(key)]
            )
            masks["no_" + key] = ~excluded[self.cluster]
        out = {
            k: dict(
                n=int(mask.sum()),
                tasks=len(np.unique(self.cluster[mask])),
                **estimates(self.rates(f, mask)),
            )
            for k, mask in masks.items()
        }
        out["partial"] = estimates(self.rates(np.isin(m, ["F", "P"])))
        out["equal"] = estimates(self.rates(f, equal=True))
        if g == "opus_single":
            out["first_extraction"] = estimates(
                self.rates(f & ~self.flags["opus_single_extraction"][self.cluster])
            )
        return out

    def judge_agreement(self):
        cells = np.zeros((len(self.cluster), 4, 4))
        groups = {}
        for g in GENERATORS:
            a, b = self.scores[g, "haiku"], self.scores[g, "opus"]
            m = np.zeros_like(cells)
            for i, x in enumerate("FPAN"):
                for k, y in enumerate("FPAN"):
                    m[:, i, k] = ((a == x) & (b == y)).sum(1)
            groups[g] = describe(m.sum(0).astype(int))
            cells += m
        expanded = (self.weights @ self.count(cells).reshape(len(self.sizes), 16)).reshape(-1, 4, 4)
        raw, k = kappa(expanded)
        pooled = np.zeros((len(expanded), 2, 2))
        for i in range(4):
            for j in range(4):
                pooled[:, int(i > 0), int(j > 0)] += expanded[:, i, j]
        binary, kb = kappa(pooled)
        return {
            "matrix": expanded[0].astype(int).tolist(),
            "n": int(expanded[0].sum()),
            "agreement": interval(raw * 100),
            "kappa": interval(k),
            "binary_agreement": interval(binary * 100),
            "binary_kappa": interval(kb),
            "generators": groups,
        }

    def reruns(self):
        first, again = self.scores["haiku_single", "haiku"], self.repeat
        results = {}
        for i, label in enumerate(VERSIONS):
            included = again[:, i] != "-"
            changed = (first[:, i] == "F") != (again[:, i] == "F")
            results[label] = {
                "runs": len(np.unique(self.cluster[included])),
                "n": int(included.sum()),
                "switched": int((changed & included).sum()),
            }
        loss = (first[:, 0] == "F") & (first[:, 1] != "F") & (again[:, 1] != "-")
        results["losses"] = {
            "n": int(loss.sum()),
            "tasks": len(np.unique(self.cluster[loss])),
            "repeat": int((again[loss, 1] == "F").sum()),
            "reminder": int((first[loss, 2] == "F").sum()),
        }
        return results

    def losses(self, judge):
        """Count requirement-by-configuration outcomes under one judge."""
        ratings = np.vstack([self.scores[g, judge] for g in GENERATORS])
        category = np.tile(self.category, len(GENERATORS))
        original, deleted, reminder = ratings.T
        lost = (original == "F") & (deleted != "F")
        groups = {}
        for name in sorted(set(category)):
            mask = category == name
            groups[name] = {
                "original_full": int(np.sum(mask & (original == "F"))),
                "lost": int(np.sum(mask & lost)),
                "recovered": int(np.sum(mask & lost & (reminder == "F"))),
            }
        return {
            "lost": int(lost.sum()),
            "recovered": int(np.sum(lost & (reminder == "F"))),
            "after_deletion": dict(Counter(deleted[lost])),
            "by_category": groups,
        }

    def report(self):
        raw = {key: self.rates(m == "F") for key, m in self.scores.items()}
        main, differences = {}, {}
        for (g, j), m in self.scores.items():
            e = estimates(raw[g, j])
            e["outcomes"] = [dict(Counter(v)) for v in m.T]
            e["transitions"] = self.transitions(m)
            e["empty_runs"] = (self.count(m == "X") > 0).sum(0).tolist()
            e["sensitivity"] = self.sensitivity(g, j)
            main[g + "__" + j] = e
        for j in JUDGES:
            pooled = np.mean([raw[g, j] for g in GENERATORS], axis=0)
            main["pooled__" + j] = estimates(pooled)
            for mode in ("agent", "single"):
                delta = raw["opus_" + mode, j] - raw["haiku_" + mode, j]
                differences["opus_minus_haiku_" + mode + "__" + j] = estimates(delta)
            for model in JUDGES:
                delta = raw[model + "_agent", j] - raw[model + "_single", j]
                differences[model + "_agent_minus_single__" + j] = estimates(delta)
        for g in GENERATORS:
            differences[g + "__judge_change"] = estimates(raw[g, "opus"] - raw[g, "haiku"])
        for mode in ("agent", "single"):
            change = [
                raw[m + "_" + mode, "opus"] - raw[m + "_" + mode, "haiku"]
                for m in ("opus", "haiku")
            ]
            differences["interaction_" + mode] = interval((change[0] - change[1])[:, :3].mean(1))
        flags = {
            k: {"by_version": m.sum(0).tolist(), "tasks": int(m.any(1).sum())}
            for k, m in self.flags.items()
        }
        return {
            "main": main,
            "judge_agreement": self.judge_agreement(),
            "comparisons": differences,
            "categories": dict(Counter(self.category)),
            "pooled_losses": {j: self.losses(j) for j in JUDGES},
            "reruns": self.reruns(),
            "flags": flags,
            "removed_lines": self.removed,
            "median_fraction": self.fraction,
            "kiro_requirements": int(self.kiro[self.cluster].sum()),
            "code_review": code_review(self.scores["haiku_agent", "haiku"], self.verdicts),
            "retries": self.retries,
        }
