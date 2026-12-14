# Scripted clarifications (illustrative)

The harness answers `/speckit.clarify` questions from this file so runs need no person.
Take each answer from the original ticket discussion; do not add information the team did not have.

A question that matches no entry gets the fallback answer below, and the run records one
`cost.human_interventions` only if a person had to step in.

| Topic | Answer |
|---|---|
| Alarm-linked records | Never purge trend-log records linked to an alarm. |
| Retention range | Retention is set per trend log in days. Default and limits: `<from the ticket>`. |
| Export format | CSV, for a chosen time range. |
| Export permissions | Users export only trend logs they can already read. |

Fallback answer: "Not decided in the ticket. Make a reasonable assumption and record it in the spec."
