# Sport support and validation

## Scope and configuration

Set `ESPN_SPORT=football` for ESPN Fantasy Football (`ffl`). The default remains
`baseball` (`flb`). Reads use the corresponding `espn_api` League implementation;
write routing, position labels, scoring labels and player-map caching are sport-aware.
Run separate server configurations for separate sports. Unknown sports fail before
connecting. Explicitly configure the league and season; the legacy season default
remains 2024.

Football supports settings, standings, teams, rosters, player lookup, free-agent
browsing, pending transaction reads and confirmed lineup changes. Football add/drop,
waiver and trade mutations, including cancellations, are disabled at both the tool
preview boundary and the write transport boundary. They are not verified features.
Baseball retains its transaction tools.

The dependency minimum is now `espn-api>=0.46.0`, the version tested here. Testing
0.30.0 exposed missing football roster lineup slots and missing reverse baseball
position mappings (which also prevented effective string free-agent filters).
The dependency upgrade avoids maintaining incomplete legacy parsers.

## Compatibility and normalization

- `team_id` remains the documented 1-based selector into the league team list,
  including `ESPN_TEAM_ID`. Zero and negative selectors now fail instead of selecting
  from the end of the array. Team responses add `espn_team_id` for the actual ESPN ID.
  All transaction builders and pending-transaction filters resolve the actual ID.
  For ESPN IDs `[42, 7]`, selectors remain `[1, 2]`; use standings to discover them.
- Team owner dictionaries are reduced to display names, withholding member IDs.
- Player stats retain the dependency's native shape: football uses scoring-period
  keys and actual/projected points and breakdowns. Baseball stats remain unchanged.
  Football scoring categories use a `football` group and football stat labels;
  baseball retains `batting` and `pitching`. Raw scoring settings retain scoring
  weights and overrides; this server does not calculate league fantasy points.
- Free-agent filters use sport-specific positions, including football `FLEX`,
  `D/ST` and IDP positions. Unknown positions are rejected. Name lookup preserves
  exact/fuzzy behavior and the existing 1,000-free-agent fallback search limit.
- Mutation defaults now use fresh `status.transactionScoringPeriod`, not matchup
  period (which can span several scoring periods). Lineup previews use this same
  source. Other baseball mutation previews also use the transaction period.
- Untrusted exception text and write response bodies are not returned to tools.
  Write responses expose only transaction ID, status, scoring period and pending
  flag, plus lineup verification. `raw_response` in tools is therefore sanitized.

## Lineup guarantees and limits

Preview remains the default; `confirm=true` submits. Validation reads a fresh
roster and professional schedule at preview and again at execution. It checks
integer IDs, roster membership, exact source slot, eligibility, duplicate players,
same-slot moves, explicit lock flags and scheduled game start times.

Only the current transaction scoring period is supported for lineup changes.
Baseball periods are daily; football periods are weekly. The game-start guard is
conservative: it rejects games that have started, even if custom league rules
might allow a move. Missing team/schedule/period data also blocks submission. An
explicit empty games list is accepted as no scheduled game; an absent period is
not assumed to be a bye. This may block bye-week or offseason changes when ESPN
omits schedule data. ESPN remains authoritative for capacity, IR rules and any
additional league locks; changes between validation and submission may be rejected.

A successful lineup response requires `status=EXECUTED` and a new roster read
showing every requested destination slot. A 409 is a rejection, including
`TRAN_ROSTER_SAME_SLOT`. Network errors, timeouts, 5xx, malformed responses,
non-EXECUTED status or failed verification are not successful-write evidence.
The client makes one POST with a 30-second timeout and never follows redirects or automatically retries
mutations. Inspect a fresh roster or ESPN transaction history before resubmitting
an uncertain operation. Verification can fail if ESPN reads lag behind execution.
Non-lineup baseball writes retain their existing status handling and are not
newly verified by fresh reads in this change.

## Evidence

Automated tests use synthetic league, player, roster and schedule data with mocked
network boundaries. They cover both sport routes, configuration, actual team IDs,
stat normalization, free-agent filters, player-map isolation, lineup payloads,
transaction periods, eligibility, game locks, confirmation, fresh verification,
409 rejection, timeouts, connection failures, 5xx, malformed/pending responses and
verification failures. A contract test also runs the actual football Player parser.
Baseball regression coverage includes its eight non-lineup mutation builders and
trade counterpart IDs, alongside the existing suite.

Local checks on Python 3.14.7 with espn-api 0.46.0: `pytest` passed 200 tests;
`black --check src tests` (25.1.0), `mypy src tests`, and `git diff --check` passed.
The existing CI matrix covers Python 3.11–3.14; only 3.14 was run locally.

No live ESPN reads or mutations were performed for this PR. The requester reports
a prior live 2026 football QB/bench swap using `ffl`: HTTP 200, `EXECUTED`, followed
by a fresh roster confirming both destinations. That is user-reported validation
of the transaction shape, not live validation of this implementation. The reported
same-slot HTTP 409 is rejection evidence only. Football waivers, add/drop and trades
have no live validation and remain disabled.

## Basketball follow-up

Basketball is intentionally not enabled. Adding a route alone would not validate
its daily periods, slot eligibility, locks, settings/stat normalization or writes.
A follow-up should inspect `espn_api.basketball`, verify `fba` routing and add real
parser contract tests plus synthetic basketball roster/schedule fixtures before
exposing support. Live mutation validation would require separate authorization.
