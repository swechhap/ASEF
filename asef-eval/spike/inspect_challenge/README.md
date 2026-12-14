# Spike: ASEF challenge tasks on Inspect AI

**Question:** does Inspect AI fit the ASEF formats well enough to build the harness on it, starting with
the Challenger?

**Short answer:** yes for challenge tasks, which were tested end to end here. Delivery tasks look feasible
but were not run. They depend on whether EBO's agent CLI can be routed through Inspect's sandbox agent
bridge.

Tested with Inspect AI **0.3.297** and Python 3.12, on 2026-12-13.

## What was built

| File | Purpose |
|---|---|
| [asef_challenge.py](asef_challenge.py) | Inspect task. Reads an ASEF challenge task and config, builds one sample per seed plus a clean-control sample, runs the Challenger and scores it. |
| [prompts/challenger-goldfish.md](prompts/challenger-goldfish.md) | Challenger prompt for the goldfish strategy (the artifact only, no project context). In the product it would live in the Challenger Spec Kit extension. |
| [stub_model.py](stub_model.py) | Scripted stand-in Challenger (`asef-stub/scripted`), so the pipeline can run without an API key. It finds S2–S4, always misses S1, and adds one unlocated suggestion. |
| [to_results.py](to_results.py) | Converts an Inspect log into ASEF result records (`schema/result.schema.json`). |
| [run_spike.py](run_spike.py) | Runs the eval, writes result records, validates them and prints a summary. |
| [tests/test_spike.py](tests/test_spike.py) | 18 tests, including a real end-to-end Inspect run with the stub. |

## How to run

From the `asef-eval` folder:

```bash
python3 -m venv .venv && .venv/bin/pip install -r spike/inspect_challenge/requirements.txt
```

```bash
.venv/bin/python spike/inspect_challenge/run_spike.py
```

```bash
.venv/bin/python -m unittest discover -s spike/inspect_challenge/tests -v
```

To run with a real Challenger, pass an Inspect model name and set that provider's key in the environment,
e.g. `ANTHROPIC_API_KEY` for `anthropic/...` or `OPENAI_API_KEY` for `openai/...`. Use only a model
approved for this content:

```bash
.venv/bin/python spike/inspect_challenge/run_spike.py --model <provider/model>
```

To browse transcripts, scores and findings for every sample, open the Inspect log viewer:

```bash
.venv/bin/inspect view --log-dir spike/inspect_challenge/logs
```

## Result of the stub run

The stub is scripted, so these numbers check the pipeline, not a Challenger. The expected values are known
in advance: S1 is missed every time, so seed recall is 3 of 4 = 0.75.

```text
sample   trials  pass  pass^3  findings per trial
S1            3     0    0.00  1, 1, 1
S2            3     3    1.00  2, 2, 2
S3            3     3    1.00  2, 2, 2
S4            3     3    1.00  2, 2, 2
clean         3     3    1.00  1, 1, 1

seed recall (mean over seeded trials): 0.75
evidence rate (mean over trials with findings): 0.30
findings awaiting human adjudication: 15
trial statuses: fail 3, pass 12
```

The 15 result records are under `results/<run_id>/DEMO-C-0001/asef-bundle/`, and they pass the suite
validator.

## Findings

### What fits well

1. **The task format maps directly onto Inspect:**
   - each seed (plus the clean control) becomes a sample
   - ASEF trials become Inspect epochs
   - ASEF metrics become keys of one scorer
   - task and config ids travel in the log's metadata
   - No ASEF format had to change, apart from the small fixes listed below.
2. **Not-applicable values work.** A scorer key set to `None` is left out of Inspect's mean, so seed recall
   ignores the clean-control sample. The output was checked: 0.75, not 0.6.
3. **Built-in features match the scoring design:**
   - pass^k is built in (`pass_k` reducer), matching `aggregation.reliability` in `scoring.yaml`.
   - Named model roles (`model_roles={"challenger": ...}`) map to the config's `roles`, so the Challenger
     can run on a different model from the agent under test without extra code.
4. **The transcript viewer comes free.** `inspect view` shows every prompt, answer and score. That covers the
   "transcripts are kept" run rule and helps human adjudication.
5. **Converting to ASEF records is about 120 lines.** The harness can keep ASEF result records as its
   engine-neutral output, with Inspect logs as the detailed trace.

### Limits found

1. **Custom model providers need packaging.** The `inspect` CLI resolves the model before it loads the task
   file, so a provider defined in a Python file (like the stub) fails from the CLI with "Model API … not
   recognized". It works through the Python API (`run_spike.py`). If your Model Gateway needs a custom
   provider, package it with an entry point. If the gateway speaks the OpenAI API, Inspect's OpenAI-compatible
   provider may be enough: confirm with the gateway owner.
2. **Cost depends on the provider.** Inspect's usage record has a `total_cost` field, and the converter uses it
   when it is filled. The stub fills nothing, so `cost.usd` is `null`. The result schema now allows `null`
   there.
3. **Errors are classified coarsely:**
   - Any sample error becomes `error_infra`. A bug in the harness itself would be counted as infrastructure
     and retried rather than reported.
   - The runner stops on a failed eval instead of converting partial results.
   - Both need refining in the real harness.

### Delivery tasks: not run, findings from Inspect's source

1. **Sandboxes:**
   - Inspect 0.3.297 has `docker` and `local` sandboxes built in.
   - Docker was not running on this machine, so no sandbox was started.
   - EBO builds include Windows sandboxes (per the screenshots in the handoff). A Linux container may not
     build them, so delivery tasks may need Windows runners or a custom sandbox provider. **To confirm.**
2. **The agent bridge:**
   - `sandbox_agent_bridge` runs a proxy inside the sandbox that serves the OpenAI, Anthropic and Google APIs.
   - An agent CLI pointed at it (via `OPENAI_BASE_URL`, `ANTHROPIC_BASE_URL` or `GOOGLE_GEMINI_BASE_URL`)
     has every model call recorded and counted by Inspect.
   - The separate `inspect-swe` package (0.3.5 on PyPI) builds agents such as Claude Code on this bridge.
     It was not installed or run here.
3. **The biggest open question.** The configs assume the `copilot` Spec Kit integration. The bridge can only
   capture GitHub Copilot's calls if the Copilot CLI can be pointed at a custom endpoint, which was not
   checked. If it can't, Inspect can still run the Spec Kit workflow in the sandbox as one command and score
   the result. It would lose per-call transcripts and token counts for those runs.

### Not tested

- A real model as Challenger. No API key was configured, and which models are approved is still open.
- The elephant strategy, which needs project context from the knowledge layer.
- `seed_mode: all`, time limits, and retries after infrastructure errors.
- Promptfoo. Inspect fits challenge tasks well enough that a second spike is only worth doing if the
  delivery-task bridge fails.

## Changes made to the ASEF formats

- `schema/result.schema.json`: `cost.usd` may be `null` when no cost is reported.
- `rubrics/finding-adjudication.md`: the automatic match rule now describes what is implemented. Keywords
  match case-insensitively, and section names match as whole phrases, so "Functional requirements" does not
  match "Non-functional requirements".
- `DEMO-C-0001`: S1 is relabelled `detectable_by: [any]`. Deleting FR-03 leaves AC-03 testing a rule that
  no longer exists, which is visible from the text alone. A true elephant-only seed needs two edits
  (requirement and criterion), which one find-and-replace cannot express yet.

## Recommendation

1. **Build the harness on Inspect AI, starting with challenge tasks.** The pieces here (task loader, scorer,
   result converter) are the first slice.
2. **Next, run one real approved model** on DEMO-C-0001 to check the prompt and the keyword matching against
   real answers.
3. **Before committing to delivery tasks,** spend a day on one question: can EBO's agent CLI run inside an
   Inspect sandbox, through the bridge, on the platform EBO builds on?
