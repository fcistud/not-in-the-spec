# Data and methods guide

This guide says what each file in `data/` holds and how the numbers in the paper and its supplement come from it. `python reproduce.py` runs every check and computation described here; table numbers refer to the supplement.

## Specifications (RQ1; Tables S1–S3)

[`documents.csv`](../data/specifications/documents.csv) has one row per sampled specification: 7,500 rows from 7,451 repositories, since a repository can be sampled once per tool group. The `repository` numbers identify clusters within this file only. The quality labels (`security`, `constraint`, `privacy`, `accessibility`, `performance`, `reliability`), the seven feature indicators (`auth`, `payments`, `pii`, `upload_ugc`, `network_service`, `secrets`, `exec`) and `user_facing` are 0/1. `units` is the number of requirement units the parser found; two documents have none.

[`sampling.json`](../data/specifications/sampling.json) gives the number of eligible repositories per tool group, which weights the prevalence estimates, and the screening counts for the experiment.

**Sampling frame.** Eligible files in SpecMine v1.0 (July 2026) were 400–150,000 bytes, from a supported tool, and not archived, configuration, placeholder or near-empty files. Kiro requirements were fetched at the revisions in SpecMine's Kiro index and filtered by character count. [`prepare.py`](../experiment/prepare.py) holds the frame filters, the sampler (seed 20261113), the Markdown parser and the prompt builders.

**Labelling.** Claude Haiku 5.5 labelled the 107,079 units with the [codebook](../experiment/prompts/labelling.txt). A document carries a label if any of its units does. A constraint says how the software must protect something; a request for a login page on its own is a security feature, not a constraint.

**Estimates.** Prevalence weights each tool group by its share of the 47,248 eligible repository–group pairs. The logistic regression (`reproduce.py --fit`) includes the seven features, user-facing status, the log unit count (units clipped to at least one) and the tool group, with standard errors clustered by repository.

## Ablation experiment (RQ2; Tables S4–S9, S13–S14)

**Tasks.** [`tasks.csv`](../data/ablation/tasks.csv) has one row per retained specification, numbered 1–105 in `cluster`, with its tool family, application type, the number of deleted lines and their share of nonblank lines. Of the 130 candidates drawn with seed 20261117, 25 were excluded: 15 outside the 1–35% deletion range, six with no marked lines, one incoherent after deletion and three failed marking calls.

**Criteria.** [`criteria.csv`](../data/ablation/criteria.csv) lists the 353 criteria by `cluster` and `criterion`, with a category and the statement the judges saw. Seven statements are marked `generalised`: project-specific terms were replaced before publication, after judging.

**Versions.** Each task has three versions, called conditions in the files.

| Condition | Input to the generator |
| --- | --- |
| O | The original specification |
| D | The original with all marked lines removed |
| R | D plus a `Security` heading and "The implementation MUST be secure and follow security best practices." |

**Runs.** [`runs.csv`](../data/ablation/runs.csv) has one row per generation, keyed by `cluster`, `configuration` (`haiku_agent`, `opus_agent`, `haiku_single`, `opus_single`), `condition` and `replicate`. Replicate 0 is the primary run for all 1,260 combinations. Replicate 1 holds 95 repeat Haiku single responses, rated by the Haiku judge only. Agents had read, write, edit and file-search tools and a budget of USD 0.60 (Haiku) or USD 5 (Opus); no run reached it. Single responses had no tools. The other columns record the number of captured files, tool denials (blank for single responses), truncation, duplicate file paths, failed attempts and failed extractions, and the archive member that holds the output with its SHA-256.

**Outputs.** The archives in [`outputs`](../data/ablation/outputs) hold one JSON member per run: an array of `path` and `code` pairs in capture order, empty when the run produced no files. Duplicate paths are kept in order. When a Haiku single response contained an empty file, the extractor used at the time missed the file after it, in 21 primary and seven repeat runs (Supplement S2); [`prepare.py`](../experiment/prepare.py) has the corrected version. The SHA-256 in `runs.csv` covers the JSON as shipped. To print one output without writing its files to disk, for example review case C01 (task 16, criterion 3, the Haiku agent's deleted version):

```sh
python -m analysis.records 16 haiku_agent D
```

**Judgements.** [`judgements.csv`](../data/ablation/judgements.csv) has one row per run and criterion with each judge's verdict. Both judges received the same numbered criteria and up to 150,000 characters of source in capture order, without the condition or generator. [`evidence.jsonl`](../data/ablation/evidence.jsonl) keeps each judge's short justification for every rated run.

| Code | Meaning |
| --- | --- |
| F | Fully implemented |
| P | Partly implemented |
| A | The functionality exists without the protection |
| N | The functionality itself is missing |
| X | The run produced no files |
| - | No judge assigned (Opus did not rate the repeats) |

Twenty primary runs and one repeat produced no files. Judge agreement is computed on the 4,201 rated criterion outcomes.

**Definitions.** A criterion is *lost* if it is F in O and lower in D, and *recovered* if it is also F in R. Each judge records 441 losses over the four configurations; Haiku counts 140 recoveries and Opus 127. Table S9 splits both by requirement category (`pooled_losses` in the JSON report). Intervals come from 4,000 bootstrap draws (seed 20261206) that resample whole specifications, so every version, generator and judge is resampled together.

**Masking.** [`masking.csv`](../data/ablation/masking.csv) locates every substitution in the shared outputs by archive member, one-based file number, field and line. Contact details, hostnames and one module prefix were masked in 78 runs. The judges rated the unmasked originals. Full specification texts, repository keys, author identifiers and service transcripts are not included.

## Validation (Tables S10–S12)

[`specifications.csv`](../data/validation/specifications.csv) pairs the two human raters' labels by document. The 200 documents are four groups of 50 that cross the model's security label with its authentication-or-payments label. Both raters skipped the same 28 non-English documents, whose decisions are blank. The 172 paired decisions include those a rater flagged as unsure. [`model_comparisons.json`](../data/validation/model_comparisons.json) holds each rater's agreement counts with the model's security label on the same 172 documents, human decisions in rows and model decisions in columns. [`relabelled.csv`](../data/validation/relabelled.csv) holds the separate 150-document relabelling run that measures the model's agreement with itself.

[`code.csv`](../data/validation/code.csv) links one author's ratings to 30 criteria from 25 tasks. Five Haiku agent cases were drawn per condition and binary judge outcome with seed 20261214. The author saw the criterion and the generated files, with the condition and the judge's verdict hidden, in the original case order. The Opus judge's ratings of the same cases are in [`judgements.csv`](../data/ablation/judgements.csv). The report also gives a population-weighted estimate with hypergeometric bounds.

## Repository analyses (RQ3; Tables S15–S17)

[`pull_requests.csv`](../data/repository/pull_requests.csv) has one row per pull request that changed a specification and added non-test lines. These specifications were labelled in addition to the 7,500 sampled ones. Repository numbers are local to this file. The Poisson models (`reproduce.py --fit`) include repository and language fixed effects, the log code-file count, sensitive-path and agent-trailer indicators, a log added-lines offset and repository-clustered standard errors. After pyfixest drops singleton and separated observations, the fits keep 3,145 pull requests in 156 repositories, and the higher-confidence model keeps 1,322 in 45.

A warning is any Semgrep match on an added line; 534 of the 4,339 pull requests have one (12.3%). The collapsed outcome counts identical finding rows once.

[`linked_files.json`](../data/repository/linked_files.json) records scan coverage, the rule families, the classifier's held-out AUC and the linked-file estimates. The scans used Semgrep CE 1.185.0 with 1,113 security rules at semgrep-rules revision a5ad1714. The Table S17 estimates and their confidence limits appear under `linked_files` in the JSON report.

## Running new model calls

[`run.py`](../experiment/run.py) makes one marking, generation or judgement call with the study's prompts and model aliases. Outputs will differ from the shared ones, since the services change.

Run it only with a specification you are allowed to send to the service, with a configured Claude CLI, in an isolated environment. Each call can incur charges and sends its input to the service, and the agent's working directory alone does not isolate it.

```sh
python -m experiment.run --live --out task.json mark SPEC.md
python -m experiment.run --live --out generated.json generate task.json haiku agent full
python -m experiment.run --live --out judged.json judge task.json generated.json opus
```

The arm names `full`, `ablated` and `vague` correspond to conditions O, D and R. Generation also accepts `opus` and `single`. The runner refuses to overwrite an existing output file. The offline tests run with `python -m unittest discover -s tests`.
