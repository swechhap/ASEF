# Feature specification: configurable trend-log retention and export

Demo artifact for evaluating the Challenger, based on the command map's scenario AHA-DEMO-01.
It is not a real EBO specification. This is the clean version; seeds are applied to a copy.

## Summary

Administrators set how long each trend log keeps its records. A daily purge removes records older
than that period, and users can export a trend log to CSV before records are purged.

## Functional requirements

- **FR-01**: An administrator can set a retention period for each trend log, from 1 to 3650 days. The default is 365 days.
- **FR-02**: Once a day, a purge job deletes records older than the trend log's retention period.
- **FR-03**: Records linked to an alarm are never purged, whatever the retention period.
- **FR-04**: A user can export the records of a trend log for a chosen time range to CSV.
- **FR-05**: Export includes only trend logs the user has read permission for.

## Non-functional requirements

- **NFR-01**: The purge job works in batches, and each batch takes at most 250 ms, so runtime database writes are not blocked.
- **NFR-02**: Changing a retention period takes effect at the next purge run without a server restart.

## Acceptance criteria

- **AC-01**: Given a new trend log, when an administrator opens its settings, the retention period shows 365 days.
- **AC-02**: Given records older than the retention period, when the purge runs, they are deleted and newer records remain.
- **AC-03**: Given an old record linked to an alarm, when the purge runs, the record remains.
- **AC-04**: Given a user without read permission on a trend log, when they export, that trend log is not included.
- **AC-05**: Given a purge over a large archive, when it runs, no single batch exceeds 250 ms.
