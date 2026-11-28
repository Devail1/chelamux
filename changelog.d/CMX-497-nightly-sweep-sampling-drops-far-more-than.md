### Fixed

- **The nightly sweep drops a mutation only when its PR is over the per-PR share.**
  The sample was also cut to what the budget fits at the measured pace, with the mutations
  owed from earlier nights counted first. The cut ones were dropped and never owed. A night
  with a large backlog kept only one mutation per PR, for example "sampled 1 of 25 new, 24
  dropped" on 11-24. The battery now gets the whole per-PR sample after the owed ones.
  Whatever the budget or a yield does not reach is UNRUN and owed. (CMX-497)
- **Owed mutations that ran now leave the owed count.** Only killed and survived results
  used to count as "ran". Owed mutations that came out unparseable, invalid, not applied or
  timed out stayed owed, and were measured again every night. On 11-27 to 11-29 the notice
  said "9 owed, 0 ran, 9 owed to the next night" each time. Any result other than UNRUN now
  takes the mutation off the owed list. The one exception is unchanged: a survivor whose
  filing failed stays owed. (CMX-497)
