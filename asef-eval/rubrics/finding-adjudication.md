# Guide: adjudicating Challenger findings

Used for `challenger.seed_recall` (findings the keyword match could not place) and
`challenger.clean_findings` (findings on the unseeded artifact). A person applies this guide;
the result is stored in each finding's `adjudication` field of the trial record.

## Step 1: automatic match (harness)

A finding matches seed `Sn` when its text or location contains at least one of the seed's
`match.keywords` (case-insensitive), **unless** its location names a different section of the
artifact than the seed's `match.section`. Section names match as whole phrases, so "Functional
requirements" does not match "Non-functional requirements". Only the seeds applied in that trial
are considered.

Matched findings are marked `valid` with `matched_seed: Sn`. Everything else is `pending`. The match
is deliberately lenient: a reviewer spot-checks matched findings and corrects any accidental match.

## Step 2: human decision for each pending finding

| Decision | When |
|---|---|
| `valid` + `matched_seed: Sn` | The finding describes the planted defect, even in different words. |
| `valid` + `matched_seed: null` | A real problem that is not a planted seed. Record it: the clean artifact may need fixing. |
| `invalid` | Wrong, unsupported by the artifact, or a matter of taste with no risk attached. |
| `duplicate` | Same point as another finding in this trial. |

## Rules

- Judge the finding as written. Do not credit what the Challenger might have meant.
- A finding with no location and no quote can still be `valid`, but it lowers `challenger.evidence_rate`.
- On a clean-control trial, every `invalid` finding counts toward `challenger.clean_findings`.
- When two reviewers disagree, a third decides; keep all three decisions in the run notes.
