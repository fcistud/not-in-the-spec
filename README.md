# Not in the Spec, Not in the Code?

**What Coding Agents Build Without Security Requirements**

Replication package for a study of security requirements in spec-driven development, built on [SpecMine v1.0](https://doi.org/10.5281/zenodo.22102780). The study asks how often agent specifications state security requirements (RQ1), what a coding agent still builds when those requirements are deleted and whether a generic security reminder can replace them (RQ2), and whether stating security goes with fewer static-analysis warnings in linked repository code (RQ3).

## Contents

| Directory | What it holds |
| --- | --- |
| [`data/specifications`](data/specifications) | Labels and features for the 7,500 sampled specifications (RQ1) |
| [`data/ablation`](data/ablation) | The 105 tasks, 353 criteria, 1,260 primary and 95 repeat generations, and both judges' ratings (RQ2) |
| [`data/validation`](data/validation) | Two raters' labels for 200 specifications, one author's ratings of 30 implementations, and a 150-specification relabelling run |
| [`data/repository`](data/repository) | Warning counts for 4,339 pull requests and the archived linked-file estimates (RQ3) |
| [`analysis`](analysis) | Scripts that recompute every table from the data above |
| [`experiment`](experiment) | The prompts and the runner used for marking, generation and judging |
| [`docs`](docs) | A [guide to the data and methods](docs/methods.md), the [analysis plan](docs/analysis-plan.md) and the paper's [technical supplement](docs/supplement.pdf) |

## Reproduce the results

Python 3.12 or later, from the repository root:

```sh
python -m pip install -r requirements.txt
python reproduce.py
python reproduce.py --fit --json > results.json
python -m unittest discover -s tests
```

Everything runs offline and calls no model. The first command checks the data files and prints the main results. The second also refits the logistic and Poisson regressions and writes the full report. The tests take about ten seconds.

## Generated code

The archives in [`data/ablation/outputs`](data/ablation/outputs) hold the files each generator wrote. To print one output without writing its files to disk:

```sh
python -m analysis.records 16 opus_agent D
```

Treat the generated code as untrusted and do not run it. The judges rated the original captures; the shared copies mask contact details, hostnames and one module prefix in 78 runs, listed in [`data/ablation/masking.csv`](data/ablation/masking.csv).

## License

[MIT](LICENSE).
