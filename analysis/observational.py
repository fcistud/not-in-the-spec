"""Specification prevalence and within-repository warning rates."""

import json
from collections import Counter

import numpy as np

from .records import DATA, check, read

FEATURES = ("auth", "payments", "pii", "upload_ugc", "network_service", "secrets", "exec")
LABELS = ("security", "constraint", "privacy", "accessibility", "performance", "reliability")


def specifications(fit=False):
    rows = read("specifications/documents.csv")
    design = json.loads((DATA / "specifications/sampling.json").read_bytes())
    counts = design["eligible_repositories"]
    check(
        len(rows) == 7500 and len({row["repository"] for row in rows}) == 7451,
        "Unexpected document sample",
    )
    check(
        len({(r["repository"], r["tool"]) for r in rows}) == len(rows),
        "Duplicate repository within a tool group",
    )
    check(all(int(row["units"]) >= 0 for row in rows), "Negative unit count")
    check(sum(int(row["units"]) for row in rows) == 107079, "Parsed unit count")
    check(
        all(row[k] in {"0", "1"} for row in rows for k in (*LABELS, *FEATURES, "user_facing")),
        "Invalid document field",
    )
    check(
        all(row["constraint"] <= row["security"] for row in rows),
        "Constraint without security label",
    )
    groups = {g: [row for row in rows if row["tool"] == g] for g in counts}
    sizes = np.array(list(counts.values()))
    drawn = np.array([len(group) for group in groups.values()])
    check(
        sizes.sum() == 47248
        and drawn.sum() == len(rows)
        and (drawn > 1).all()
        and (drawn <= sizes).all(),
        "Invalid sampling frame",
    )
    w = sizes / sizes.sum()
    estimates = {}
    for label in LABELS:
        positive = np.array([sum(int(r[label]) for r in group) for group in groups.values()])
        p = positive / drawn
        estimate = w @ p
        variance = np.sum(w**2 * (1 - drawn / sizes) * p * (1 - p) / (drawn - 1))
        half = 1.96 * np.sqrt(variance)
        estimates[label] = {
            "positive": int(positive.sum()),
            "estimate": 100 * estimate,
            "lo": 100 * (estimate - half),
            "hi": 100 * (estimate + half),
            "by_tool": {
                g: {"n": len(groups[g]), "positive": int(n)}
                for g, n in zip(groups, positive, strict=True)
            },
        }
    features = {}
    for name in FEATURES:
        exposed = [r for r in rows if r[name] == "1"]
        missing = sum(r["constraint"] == "0" for r in exposed)
        features[name] = {
            "n": len(exposed),
            "without": missing,
            "without_percent": 100 * missing / len(exposed),
        }
    by_count = Counter(
        (min(3, sum(int(row[k]) for k in FEATURES)), int(row["constraint"])) for row in rows
    )
    by_feature_count = {
        str(i) if i < 3 else "3+": {
            "n": by_count[i, 0] + by_count[i, 1],
            "with_constraint": by_count[i, 1],
        }
        for i in range(4)
    }
    if fit:
        import pandas as pd
        import statsmodels.api as sm

        df = pd.DataFrame(rows)
        design_matrix = df[[*FEATURES, "user_facing"]].astype(float)
        design_matrix["log_units"] = np.log(df.units.astype(int).clip(lower=1))
        tool = pd.get_dummies(df.tool, drop_first=True, dtype=float)
        predictors = sm.add_constant(pd.concat([design_matrix, tool], axis=1))
        result = sm.GLM(df.constraint.astype(int), predictors, family=sm.families.Binomial()).fit(
            cov_type="cluster", cov_kwds={"groups": df.repository}
        )
        check(result.converged, "Logistic fit did not converge")
        for name in FEATURES:
            lo, hi = np.exp(result.conf_int().loc[name])
            features[name].update(odds=np.exp(result.params[name]), lo=lo, hi=hi)
    return {
        "prevalence": estimates,
        "features": features,
        "by_feature_count": by_feature_count,
        "design": design,
    }


def pull_requests(fit=False):
    rows = read("repository/pull_requests.csv")
    check(
        len(rows) == 4339 and len({r["repository"] for r in rows}) == 510,
        "Unexpected pull request sample",
    )
    for row in rows:
        for key in row.keys() - {"language"}:
            row[key] = int(row[key])
        check(row["added_lines"] > 0 and row["code_files"] >= 1, "Missing exposure")
        check(
            0 <= row["higher_confidence"] <= row["warnings"]
            and 0 <= row["collapsed"] <= row["warnings"],
            "Invalid warning counts",
        )
        check(
            all(
                row[k] in (0, 1)
                for k in ("security", "constraint", "sensitive_path", "agent_trailer")
            ),
            "Invalid PR flag",
        )
        check(row["constraint"] <= row["security"], "Constraint without a security label on PR")
    out = {"n": len(rows), "positive": sum(r["warnings"] > 0 for r in rows), "raw": {}}
    for i, group in enumerate(["no_security", "security"]):
        selected = [r for r in rows if r["security"] == i]
        n = sum(r["warnings"] for r in selected)
        lines = sum(r["added_lines"] for r in selected)
        out["raw"][group] = {
            "prs": len(selected),
            "lines": lines,
            "warnings": n,
            "per_1000": 1000 * n / lines,
        }
    if not fit:
        return out

    import pandas as pd
    import pyfixest as pf

    d = pd.DataFrame(rows)
    d["log_files"] = np.log(d.code_files)
    d["log_lines"] = np.log(d.added_lines)
    out["models"] = {}
    for name, x, y in [
        ("security", "security", "warnings"),
        ("constraint", "constraint", "warnings"),
        ("collapsed", "security", "collapsed"),
        ("higher_confidence", "security", "higher_confidence"),
    ]:
        model = pf.fepois(
            f"{y} ~ {x} + log_files + sensitive_path + agent_trailer | repository + language",
            data=d,
            vcov={"CRV1": "repository"},
            offset="log_lines",
        )
        check(model.convergence, f"Poisson fit did not converge for {name}")
        # Both singleton and separated rows are excluded from the reported sample.
        sample = model.sample_info
        used = d.drop(index=sample.dropped_row_index)
        check(len(used) == sample.n_obs, f"Inconsistent estimation sample for {name}")
        ratio, lo, hi = np.exp(
            model.tidy().loc[x, ["Estimate", "2.5%", "97.5%"]].to_numpy(dtype=float)
        )
        out["models"][name] = {
            "n": len(used),
            "repositories": int(used.repository.nunique()),
            "ratio": ratio,
            "lo": lo,
            "hi": hi,
        }
    return out
