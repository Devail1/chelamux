### Fixed

- **`chela doctor` no longer prints a stale 5h/7d limit as a ✓ value.** It printed the newest
  sample at any age, so a 25-day-old 5h reading showed as `✓ limits: 5h 3% (…, 35878 min ago)`
  while the Cost tab called it unknown. Doctor and the Cost tab now share one staleness rule,
  and doctor gives each limit its own line: `i limits: 5h unknown (last seen 25 days ago)`.
  When recent snapshots carry a 7d limit but no 5h one, both say the source isn't sending a
  5h limit (a `!` line in doctor). (CMX-498)
