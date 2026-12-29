# Two orders in a 72-hour reopen window

This synthetic export illustrates the [Recontact Ledger two-order field test](https://github.com/milddrunker/recontact-ledger/tree/05e494d6f740c805e0c43fc221d13741a34dfefc/field-test)
by [@milddrunker](https://github.com/milddrunker), discussed in [Verovo #166](https://github.com/roy-tong/Verovo/issues/166).
The rows use new identifiers and timestamps. They represent the result of a
review across queues. Verovo receives no raw tickets and performs no matching.

* **Order A** closed on October 1 at 08:00 UTC. The same customer contacted
  support 24 hours later about order B. Only the contact at +48 hours concerned
  the original issue. That confirmed event fails the buyer's standard even
  though observation stopped at +49 hours.
* **Order B** closed on October 2 at 08:15 UTC. Review covered the entire
  72 hours through October 5 at 08:15 UTC with no qualifying contact. That
  meets the standard. Removing the last timestamp leaves this row unprovable.

From the repository root, run

```sh
case_dir=conformance/external/recontact-ledger-001
python3 healthcheck/verovo recount --vendor generic \
  --export "$case_dir/reviewed.csv" --contract "$case_dir/contract.json"
```

Expect one failure, one pass and zero unprovable buyer outcomes. Both generic
vendor billing decisions remain `cannot_settle`.
