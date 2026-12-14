# Reference requirements (illustrative)

What the merged human change actually satisfied. Input to the `spec.requirements_coverage` judge.
Write one testable requirement per line, with an id. Derive them from the reference change and its
tests, not from the request.

- R1: An administrator can set a retention period, in days, for each trend log.
- R2: A scheduled purge deletes records older than the trend log's retention period.
- R3: Records linked to an alarm are never purged.
- R4: The purge does not block runtime database writes.
- R5: A user can export a trend log's records for a chosen time range to CSV.
- R6: Export includes only trend logs the user has read permission for.
- R7: The retention setting is carried in the shared protobuf definitions without breaking existing clients.
