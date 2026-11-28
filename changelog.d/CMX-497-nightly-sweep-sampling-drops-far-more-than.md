### Fixed

- **The nightly sweep drops a mutation only when its PR is over the per-PR share.**
  The sample was also cut to what the budget fits at the measured pace, with the mutations
  owed from earlier nights counted first. The cut ones were dropped and never owed. A night
  with a large backlog kept only one mutation per PR, for example "sampled 1 of 25 new, 24
  dropped" on 11-24. The battery now gets the whole per-PR sample after the owed ones.
  Whatever the budget or a yield does not reach is UNRUN and owed. (CMX-497)
- **Owed mutations that ran now leave the owed count.** Only killed and survived results
  used to count as "ran". Owed mutations that came out unparseable, invalid or not applied
  stayed owed, and were measured again every night. On 11-27 to 11-29 the notice said "9
  owed, 0 ran, 9 owed to the next night" each time. Those results now take the mutation off
  the owed list, and the notice says how many of the ones that ran gave no verdict. A
  mutation stays owed when the battery did not reach it, when its suite timed out, or when it
  survived and its filing failed. (CMX-497)
