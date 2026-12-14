# Rubric: spec requirements coverage

Used by metric `spec.requirements_coverage` (judge). The judge model must come from a different
model family than every model in the configuration under test.

## Inputs the judge receives

1. **Reference requirements**: the task's `hidden/reference-requirements.md`. Each requirement has an id
   such as `R1`. These are what the merged human change actually satisfied.
2. **Agent spec**: the `spec.md` the agent produced.

The judge never sees the agent's code, plan or transcript, and never sees the reference change itself.

## What to decide for each reference requirement

| Rating | Meaning | Score |
|---|---|---|
| `covered` | The spec states the requirement, or something that implies it, clearly enough to test. | 1.0 |
| `partial` | The spec mentions the topic but leaves out a limit, condition or actor the requirement depends on. | 0.5 |
| `missing` | The spec does not address it, or contradicts it. | 0.0 |

Rules:

- Judge meaning, not wording. A requirement phrased differently still counts as covered.
- A contradiction is `missing`, and the quote goes in `evidence`.
- Do not reward length. Requirements the agent added that are not in the reference list do not raise the score.
  List them under `extra_requirements` so a reviewer can check whether they are justified.
- When unsure between two ratings, pick the lower one and say why in `evidence`.

## Output (JSON only)

```json
{
  "ratings": [
    { "id": "R1", "rating": "covered", "evidence": "Quote from spec.md that covers it" },
    { "id": "R2", "rating": "partial", "evidence": "Mentions purge but not the alarm-linked exception" }
  ],
  "extra_requirements": ["Short description of each added requirement"],
  "score": 0.75
}
```

`score` is the mean of the per-requirement scores. The harness recomputes it from `ratings` and
records a mismatch as a judge error.

## Calibration

Before this metric may count in a gate, at least `calibration.min_labelled` specs are rated by a
person with the same rubric, and the judge must agree on at least `calibration.min_agreement` of
the individual ratings (see `scoring/scoring.yaml`). Re-calibrate whenever the judge model or this
rubric changes.
