"""Reproduce the study tables from the archived observations, without any model calls."""

import argparse
import json

from analysis.ablation import DRAWS, METRICS, SEED, Experiment, document_review
from analysis.observational import pull_requests, specifications
from analysis.records import DATA, JUDGES


def results(fit=False):
    comparisons = json.loads((DATA / "validation/model_comparisons.json").read_bytes())
    report = Experiment().report()
    report.update(
        document_review=document_review(comparisons), bootstrap={"draws": DRAWS, "seed": SEED}
    )
    report.update(specifications(fit))
    report["pull_requests"] = pull_requests(fit)
    report["archived"] = json.loads((DATA / "repository/archived.json").read_bytes())
    return report


def show(results):
    security = results["prevalence"]["security"]
    print(
        f"Weighted security prevalence: {security['estimate']:.1f}% "
        f"[{security['lo']:.1f}, {security['hi']:.1f}]"
    )
    print("Full ratings per 353 criteria and paired changes (percentage points)")
    print("O = original, D = deleted, R = reminder")
    print(
        f"{'Generator / judge':25} {'O':>4} {'D':>4} {'R':>4}  {'O-D':>6} {'R-D':>6} {'O-R':>6}  Recovered/lost"
    )
    for key, e in results["main"].items():
        if "outcomes" not in e:
            continue
        counts = " ".join(f"{col['F']:4}" for col in e["outcomes"])
        gap = " ".join(f"{e[k]['estimate']:6.1f}" for k in METRICS[3:])
        t = e["transitions"]
        print(f"{key:25} {counts}  {gap}  {t['recovered']}/{t['lost']}")
    for j in JUDGES:
        pooled = results["main"]["pooled__" + j]
        rates = " / ".join(f"{pooled[k]['estimate']:.1f}%" for k in METRICS[:3])
        gap = pooled["original_minus_reminder"]
        losses = results["pooled_losses"][j]
        print(
            f"Pooled ({j}) O / D / R: {rates}. O-R: "
            f"{gap['estimate']:.1f} [{gap['lo']:.1f}, {gap['hi']:.1f}]. "
            f"Recovered: {losses['recovered']}/{losses['lost']}"
        )
    print(
        f"Exact agreement between judges: {results['judge_agreement']['agreement']['estimate']:.1f}%"
    )
    for key in ("security", "constraint"):
        pair = results["document_review"][key]
        print(f"Two raters ({key}): {pair['matched']}/{pair['n']}, kappa {pair['kappa']:.2f}")
    for key in ("binary", "exact"):
        pair = results["code_review"][key]
        print(f"Author and Haiku ({key}): {pair['matched']}/{pair['n']}")

    pr = results["pull_requests"]
    print(
        f"Pull requests with warnings: {pr['positive']}/{pr['n']} ({100 * pr['positive'] / pr['n']:.1f}%)"
    )
    if "models" in pr:
        for name, row in pr["models"].items():
            print(f"{name} rate ratio: {row['ratio']:.2f} [{row['lo']:.2f}, {row['hi']:.2f}]")
        for name, row in results["features"].items():
            print(f"{name} odds ratio: {row['odds']:.2f} [{row['lo']:.2f}, {row['hi']:.2f}]")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="write results to standard output as JSON"
    )
    parser.add_argument(
        "--fit", action="store_true", help="also refit the logistic and Poisson regressions"
    )
    args = parser.parse_args()
    report = results(args.fit)
    if args.json:
        print(json.dumps(report, indent=2, allow_nan=False))
    else:
        show(report)
