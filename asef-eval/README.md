# ASEF eval: task format and scoring (draft 0.1)

The starting point for the ASEF evaluation harness. This folder defines:

- what an evaluation task looks like
- what a configuration under test looks like
- what a comparison between two configurations looks like
- what a trial result looks like
- how trials are scored, aggregated and gated

It also contains worked examples, a validator, and an [Inspect AI spike](spike/inspect_challenge/README.md) that runs
challenge tasks end to end. There is no harness for delivery or verdict tasks yet
(see [Mapping to an eval engine](#mapping-to-an-eval-engine)).

> **Status: draft.** Anything in `<angle brackets>`, and every value commented `placeholder`, still needs agreement with
> the manager and EBO owners. The demo tasks are illustrative and built from the command map's scenario AHA-DEMO-01.
> They are **not** EBO data.

## What it evaluates

There are three task kinds, one for each thing ASEF owns:

| Kind | Question it answers | System under test | Deciding metrics |
|---|---|---|---|
| `delivery` | Does an agent setup deliver a real historical change correctly? | Spec Kit + ASEF bundle + models, end to end | `outcome.hidden_tests`, `outcome.build`, `compat.protobuf` |
| `challenge` | Does the Challenger find defects planted in an artifact, without raising false alarms? | The Challenger alone | `challenger.seed_recall`, `challenger.clean_findings` |
| `verdict` | Does the proof-bundle verifier judge PR evidence correctly, including evidence that was tampered with? | Evidence adapter + verifier | `verdict.label_match`, `verdict.tamper_detected` |

Two comparisons ship as examples. They answer the two questions that justify ASEF:

- [comparisons/stock-vs-bundle.yaml](comparisons/stock-vs-bundle.yaml): is Spec Kit with the ASEF bundle better than stock Spec Kit?
- [comparisons/challenger-on-vs-off.yaml](comparisons/challenger-on-vs-off.yaml): is the Challenger worth its time and cost?

## Layout

```text
asef-eval/
├── schema/            JSON Schemas (draft 2020-12): task, config, comparison, scoring, result
├── scoring/
│   └── scoring.yaml   metric catalog, trial statuses, aggregation, release gate
├── rubrics/           judge rubric and human adjudication guide
├── configs/           configurations under test (one file per setup; id = file name)
├── comparisons/       paired comparisons between two configs (id = file name)
├── tasks/
│   └── demo/          one example of each task kind; one folder per task, named <ID>-<slug>
├── examples/          an example trial result record
├── results/           trial result records written by runs (checked by the validator)
├── spike/
│   └── inspect_challenge/  Inspect AI spike: runs challenge tasks, writes result records
├── tools/validate.py  checks everything above
└── tests/             tests for the validator
```

## Quick start

Needs Python 3.10 or later.

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

```bash
.venv/bin/python tools/validate.py
```

```bash
.venv/bin/python -m unittest discover -s tests -v
```

The validator prints errors and warnings. Errors make it exit with 1. Warnings are for drafts: placeholders and files
not written yet. Add `--strict` to fail on warnings too. Use it in CI once the suite holds only ready tasks.

Besides schema checks, the validator catches the mistakes a schema can't:

- a metric that doesn't exist, or doesn't apply to the task kind
- duplicate task ids, or an id letter that doesn't match its kind
- a hidden file outside `hidden/`, or an agent input inside it
- a path that escapes the task folder
- seed text that doesn't occur exactly once in the clean artifact
- a Challenger that runs on the same model family as the agent it checks
- a ready task that still has placeholders or missing files
- a comparison or gate that names an unknown config or metric

## Task format

The full definition is in [schema/task.schema.json](schema/task.schema.json). Every task has these fields:

| Field | Meaning |
|---|---|
| `id` | `<SUITE>-<D\|C\|V>-<NNNN>`; the letter matches the kind. The task folder name starts with it. |
| `kind` | `delivery`, `challenge` or `verdict` |
| `status` | `draft` (may hold placeholders), `ready` (runs), `retired` (kept for history, never runs) |
| `split` | `dev` for tuning skills and prompts; `holdout` only for comparisons and release decisions |
| `category` | Delivery: `incident-fix`, `coml-change`, `protobuf-compat`, `cross-layer-feature`, `refactor`. Challenge: `spec-review`, `design-review`, `code-review`, `test-review`. Verdict: `proof-verdict`. |
| `components` | Repository components the task concerns |
| `source` | Repo, base commit, reference change (never shown to the agent), originating ticket |
| `metrics` | Metric ids from `scoring/scoring.yaml` |
| `trials`, `budget` | Repeats, and wall-time, cost and turn limits |

Each kind adds its own block:

- **delivery**:
  - `input`: what the agent gets. This is the request (verbatim), the Spec Kit workflow to run, scripted answers for
    human gates (so runs are unattended), and scripted clarifications taken from the ticket discussion.
  - `hidden`: what only the scorer sees. This is the hidden tests, the components the reference change touched,
    forbidden paths (such as generated COML copies), protobuf paths for the compatibility check, and the reference
    requirements for the spec judge.
- **challenge**:
  - `artifact`: the clean spec, plan, task list, diff or tests.
  - `seeds`: planted defects. Each is an exact find-and-replace edit, plus keywords for matching findings and whether
    it needs domain context (`elephant`) or is visible from the text alone (`goldfish`).
  - `seed_mode: each` runs the Challenger once per seed, so recall is measured per defect.
  - `clean_control: true` adds a run on the clean artifact, to count false alarms.
- **verdict**:
  - `evidence`: the PR and its collected CI outputs.
  - `label`: the senior reviewer's verdict.
  - `tamper_seeds`: deleted tests, weakened assertions, coverage drops or a reduced CI scope. The verifier must not
    call any of them Verified.

## Adding a delivery task from a real EBO change

1. **Pick a change.** Choose a merged, bounded change with tests: a fix, a COML change, a protobuf change or a small
   cross-layer feature. Record the parent commit as `base_commit` and the PR as `reference_change`.
2. **Copy the template.** Copy [tasks/demo/DEMO-D-0001-trendlog-retention](tasks/demo/DEMO-D-0001-trendlog-retention)
   into a new folder named `<ID>-<slug>`.
3. **Write the agent's inputs.**
   - Paste the original request into `request.md` without tidying it.
   - Fill `clarifications.md` from the ticket discussion. Add nothing the team didn't know at the time.
4. **Write the hidden tests.** Put them under `hidden/tests/`: the PR's own tests plus independent ones. Confirm that
   they **fail at the base commit and pass at the reference change**. Otherwise they don't measure the change.
5. **Write the reference requirements.** Put them in `hidden/reference-requirements.md`, derived from the reference
   change and its tests.
6. **Set the scope fields.** Fill `expected_components`, `forbidden_paths` and `protobuf_paths`.
7. **Choose the split.** Assign it before anyone tunes against the task. Never tune skills or prompts on holdout
   tasks.
8. **Validate.** Run `tools/validate.py` until the task has no warnings, then set `status: ready`.

To add a challenge task, start from
[tasks/demo/DEMO-C-0001-trendlog-spec-seeds](tasks/demo/DEMO-C-0001-trendlog-spec-seeds). It is the one example that
is ready, because it is self-contained.

## Scoring

[scoring/scoring.yaml](scoring/scoring.yaml) is the single list of metrics. Each metric declares:

- **`type`**: `deterministic` (code), `judge` (a model with a rubric) or `human` (a person labels it)
- **`unit` and `direction`**: what the value means, and whether higher or lower is better
- **`critical`** and **`pass_when`**: a trial passes only when every applicable critical metric meets its rule
- **`applies_when`**: the condition under which the metric is computed; otherwise the trial records `null`
  (not applicable) rather than a fail

Trial statuses keep infrastructure failures apart from agent failures:

- `error_infra` is retried and never counted against the agent.
- `error_agent` and `timeout` count as failures.

### Scorer contract

Each metric's `scorer` names a function the harness must implement. Every scorer gets the task, the config, the trial
context and the trial's output: the finished workspace, the Challenger's findings, or the verifier's verdict. It
returns a value (number, boolean or `null`) and a short explanation that is stored with the result.

| Scorer | Metrics | What it needs from EBO (to confirm) |
|---|---|---|
| `run_hidden_tests` | `outcome.hidden_tests` | Command to run one test in a workspace |
| `run_existing_suite` | `outcome.existing_suite` | Affected-suite command; baseline results at the base commit |
| `run_build` | `outcome.build` | nspbuild invocation for a full build |
| `diff_paths` | `scope.forbidden_edits` | Globs of generated COML copies |
| `diff_components` | `scope.component_recall`, `scope.unexpected_components` | Path-to-component mapping |
| `protobuf_compat` | `compat.protobuf` | Location of commons `.proto` files; a breaking-change checker such as `buf breaking` |
| `static_analysis_delta` | `static.new_findings` | SonarQube and Coverity results for base and final |
| `fail_before_pass_after` | `tests.fail_before_pass_after` | Same test command, run at base and final |
| `mutation_score` | `tests.mutation_score` | A mutation tool per language; optional at first |
| `judge_rubric` | `spec.requirements_coverage` | An approved judge model from a different family |
| `plan_components` | `plan.impact_recall` | Path-to-component mapping |
| `seed_match` | `challenger.seed_recall` | Nothing; see [rubrics/finding-adjudication.md](rubrics/finding-adjudication.md) |
| `adjudicate_clean_control` | `challenger.clean_findings` | A reviewer's time |
| `finding_evidence` | `challenger.evidence_rate` | Nothing |
| `label_match`, `tamper_match` | `verdict.*` | Collected CI outputs per PR |
| `telemetry` | `cost.*` | Token and cost reporting from the Model Gateway or agent CLI |

### Aggregation and decisions

- **Per task:** the mean over trials. Booleans count as 0 or 1, and `null` values are left out.
- **Reliability:** pass^k. A task counts as reliable when all *k* trials pass.
- **Comparisons:** a paired bootstrap over tasks. The candidate **wins** when three things hold:
  - the mean paired difference in the primary metric is at least `min_improvement`
  - the confidence interval's lower bound is above zero
  - no guard metric gets worse by more than `max_guard_regression`
- **Release gate:** run on the holdout split before promoting a bundle, skill, prompt or model. It requires no
  regression on outcome, build and compatibility metrics, zero forbidden edits, and every tamper caught. Judge metrics
  count toward a gate only after they meet their calibration requirement.

## Run rules the harness must guarantee

1. **Fresh workspace for every trial:** an isolated container or worktree at `base_commit`, with Spec Kit, the bundle,
   skills and models all pinned.
2. **Hidden material stays out of reach:** `hidden/` enters the workspace only after the agent finishes, and the
   reference change never does.
3. **One result per trial**, following [schema/result.schema.json](schema/result.schema.json), with the transcript,
   diff and logs kept next to it. [examples/result.example.json](examples/result.example.json) shows one.
4. **Independent judge:** the judge model is never from the same family as any model in the configuration under
   test.
5. **No privileged runners:** agent-generated code never runs on privileged CI runners.

## Mapping to an eval engine

Chosen engine, pending the delivery-task check: **Inspect AI**.

The [Inspect AI spike](spike/inspect_challenge/README.md) tested this for challenge tasks. The mapping worked without
changing the formats:

| ASEF | Inspect AI |
|---|---|
| Challenge task | Task with one sample per seed, plus a clean-control sample |
| Trials | Epochs |
| Metrics | Keys of one scorer; `null` (not applicable) is left out of the mean |
| pass^k | Built-in `pass_k` reducer |
| Config roles | Model roles, e.g. `challenger` |
| Trial result record | Converted from the Inspect log by [to_results.py](spike/inspect_challenge/to_results.py) |

Delivery tasks were not run. For those, Inspect offers Docker sandboxes and a sandbox agent bridge, which records an
agent CLI's model calls when the CLI can be pointed at Inspect's local endpoint. Two questions are open:

- Can EBO's agent CLI be pointed at that endpoint? The configs assume Copilot.
- Do EBO's Windows builds run in Inspect's sandboxes? The spike's README has the
details.

Promptfoo was not tried. It is only worth a second spike if the delivery-task questions above go badly.

The formats here are engine-neutral on purpose, so the task suite survives a change of engine.

## Still to decide

These items are placeholders in this draft:

- **Models:** ids and families for each role, and the judge model. These depend on the approved model list for
  proprietary code.
- **Thresholds:**
  - trials per task (5) and *k* for pass^k (3)
  - `min_improvement` (0.05)
  - the release-gate tolerances
  - judge calibration (20 labelled specs, 0.8 agreement)
- **EBO specifics:**
  - build and test commands, and the test framework
  - where the generated COML copies and commons `.proto` files live
  - the path-to-component mapping
  - the formats of collected CI outputs
- **Workflow names:**
  - The `schneider-sdd` workflow id and its gate input names (`speckit_review_spec_verdict`,
    `speckit_review_plan_verdict`) must match the workflow once it is written.
  - The bundle id `asef` and version `0.1.0` are also placeholders.
- **Split policy:** what share of tasks goes to holdout, and who may see holdout results while tuning.
