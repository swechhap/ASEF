# Evidence

Collect the CI outputs of the historical PR here, as the EBO evidence adapter will read them:

| File | Content |
|---|---|
| `junit-base.xml` | Test results at the base commit |
| `junit-pr.xml` | Test results on the PR head |
| `coverage-base.*`, `coverage-pr.*` | Coverage reports for the same two commits |
| `sonarqube.json`, `coverity.json` | Static analysis results for the PR |
| `ci-jobs.json` | Which CI jobs ran, with their status |
| `pr.diff` | The PR's diff |

Exact formats depend on what EBO CI publishes; confirm them while mapping EBO CI outputs.
