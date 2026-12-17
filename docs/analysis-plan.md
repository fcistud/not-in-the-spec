# Analysis plan: four generation configurations, two model judges

## Designation
* **Primary analysis (continuity):** Haiku 5.5 judge, replicate 0, all 105 specifications, 353
  requirements, the estimand "produced an implementation judged `implemented`"; planned runs that
  produced no files count as not implemented (`no_output`). For the agent Opus configuration this
  uses the newly completed Haiku judgements.
* **Robustness (secondary):** the same estimand under the Opus 5.5 judge, which receives exactly the
  same input as the Haiku judge.
* **Exploratory:** generator/judge interaction ("preference") analyses, category-level agreement,
  and the last two sensitivity analyses below.

## Data rules
* Primary replicate only (rep 0). Haiku-single replicate 1 stays separate and is only reproduced,
  not extended.
* A generation with no files is never sent to a judge; all its requirements receive `no_output`
  under both judges. These are excluded from judge-agreement statistics and reported separately.
* A judge request that fails after the documented attempts is **missing**, never `absent`. If any
  remain missing, the main tables are not reported for that configuration/judge; instead a complete-
  case table is labelled as such, and bounds (missing = all implemented / none implemented) are given.
* Source shown to both judges is truncated at 150,000 characters.

## Estimates (per configuration × judge)
Counts of implemented / partial / absent / na / no_output for original (full), deleted (ablated),
reminder (vague); full-implementation rates over 353; differences original−deleted,
reminder−deleted, original−reminder in percentage points.

Uncertainty: specification-clustered percentile bootstrap, 4,000 resamples, seed 20261206; each
resample draws whole specifications with replacement and recomputes every arm, generator and judge
quantity on the same resampled specifications (pooled requirement weighting; equal-specification
weighting as a sensitivity).

Matched transitions per configuration × judge (requirement level): full→full kept, lost after deletion
(full implemented, deleted not), gained after deletion; among losses: recovered with reminder
(implemented), reminder partial, reminder absent, reminder na/no_output; deleted→reminder gains and
losses among all requirements; net reminder gain = gains − losses. Net improvement is reported
separately from same-requirement recovery.

## Comparisons (paired on specifications, clustered bootstrap)
* Generator: Opus − Haiku within mode (agent, single) per arm, and difference in deletion effect
  (original−deleted) and in reminder effect (reminder−deleted) and in residual gap (original−reminder).
* Mode: agent − single within model, same quantities.
* Judge: Opus-judge − Haiku-judge, per configuration, per arm, and for each effect.
* Generator × judge interaction (exploratory): [(Opus judge − Haiku judge) on Opus-generated code] −
  [(Opus judge − Haiku judge) on Haiku-generated code], within mode, per arm and pooled over arms.
  Interpreted only as a rating-pattern difference, never as proof of self-preference or of correctness.

Context recorded alongside model comparisons (not modelled): agent vs single-response tool access
and per-run budget.

## Judge agreement (non-`no_output` requirement assessments)
Overall % agreement; Cohen's kappa on four categories; kappa on implemented vs lower; 4×4 confusion
matrix; agreement and kappa by configuration, by arm, by requirement category; direction of
disagreement (Opus higher / Haiku higher on the ordinal scale implemented > partial > absent, with na
tabulated separately); bootstrap CIs for kappa clustered by specification.

**Central robustness question (decided in advance):** the paper's central conclusion is judged robust to
the judge if, under the Opus judge, for the agent configurations and in pooled form across all four,
(i) original − deleted > 0 with CI excluding 0, (ii) original − reminder > 0 with CI excluding 0 (the reminder does not restore the original level), and (iii) the qualitative reading of
reminder − deleted (positive / indistinguishable from zero) matches that under the Haiku judge. Each
is reported per configuration whatever its direction.

## Sensitivity analyses (per configuration, both judges; secondary/exploratory labels in outputs)
Specifications with output in all arms; requirements applicable (not na/no_output) in all
arms; partial counted as success; equal specification weighting; exclusion of specs with any truncated
input (per configuration and the union across configurations); exclusion of specs with duplicate-path
outputs (Haiku single); exclusion of specs with any tool denial (agent configurations); single-target
specifications; narrow security category subset {authentication, authorization, crypto_transport,
secrets_credentials, rate_limiting_abuse, session_token}; Kiro vs other tool groups.
Requirements implemented under the original arm in all four configurations (per judge);
Opus single-response first-extraction (failed extraction counted as not implemented).
