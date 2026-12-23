# Not in the Spec, Not in the Code?

**What Coding Agents Build Without Security Requirements**

This is the replication package for a study of security requirements in spec-driven development, built on [SpecMine v1.0](https://doi.org/10.5281/zenodo.22102780). The study asks three questions:

- **RQ1:** How often do agent specifications state security requirements, and which features do they leave without a protective constraint?
- **RQ2:** When stated security requirements are deleted, how many of them does a coding agent still implement, and can a generic security reminder replace them?
- **RQ3:** Do we find fewer static-analysis warnings in repository code linked to specifications that state security?

## Contents

| Directory | What it holds |
| --- | --- |
| [`data/specifications`](data/specifications) | Labels and features for the 7,500 sampled specifications (RQ1) |
| [`data/ablation`](data/ablation) | The 105 tasks, 353 criteria, 1,260 primary and 95 repeat generations, and both judges' ratings (RQ2) |
| [`data/validation`](data/validation) | Two raters' labels for 200 specifications, one author's ratings of 30 criteria, and a relabelling run on 150 specifications |
| [`data/repository`](data/repository) | Warning counts for 4,339 pull requests and the linked-file estimates (RQ3) |
| [`analysis`](analysis) | Scripts that produce every table from the data above |
| [`experiment`](experiment) | The prompts and the runner used for marking, generation and judging |
| [`docs`](docs) | A [guide to the data and methods](docs/methods.md), the [analysis plan](docs/analysis-plan.md) and the paper's [technical supplement](docs/supplement.pdf) |

## Reproduce the results

You need Python 3.12 or later. From the repository root:

```sh
python -m pip install -r requirements.txt
python reproduce.py
python reproduce.py --fit --json > results.json
python -m unittest discover -s tests
```

`reproduce.py` checks the data files and prints the main results. With `--fit` it also refits the logistic regression (RQ1) and the pull-request Poisson models (RQ3), and `--json` writes the full report. Everything runs offline and calls no model, and the tests take about ten seconds.

The printed results should include these two lines, one per judge. O, D and R are the original, deleted and reminder versions.

```
Pooled (haiku) O / D / R: 79.7% / 52.5% / 61.1%. O-R: 18.6 [13.4, 23.6]. Recovered: 140/441
Pooled (opus) O / D / R: 89.2% / 60.7% / 67.8%. O-R: 21.4 [15.0, 27.5]. Recovered: 127/441
```

## Generated code

The archives in [`data/ablation/outputs`](data/ablation/outputs) hold the generated files that the judges rated. To print one output without writing its files to disk:

```sh
python -m analysis.records 16 opus_agent D
```

Treat the generated code as untrusted and do not run it. In 78 runs, the shared copies mask contact details, hostnames and one module prefix. The judges saw the unmasked files, and [`data/ablation/masking.csv`](data/ablation/masking.csv) lists every change.

## Use of AI

AI tools (Anthropic Claude and OpenAI ChatGPT) helped write the analysis code and this documentation. The authors verified all code and results. Claude models are also part of the method, as labellers, generators and judges.

## License

[MIT](LICENSE).
