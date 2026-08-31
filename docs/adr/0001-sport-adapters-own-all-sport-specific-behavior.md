# Sport adapters own all sport-specific behavior

Supporting more than one ESPN fantasy sport means the `espn-api` League class, position and stat maps, game code (`flb`/`ffl`), season calendar, valid position filters, and per-sport tool wording all vary. We put every one of those behind a sport adapter, so no sport conditional exists anywhere else in the codebase.

The alternative was a thin lookup — a dict of game codes and constants — with `if sport == "football"` at the call sites that need it. That is less code today and was the natural path, since the sports overlap heavily. We rejected it because the conditionals would accumulate at exactly the points where sports diverge most (period semantics, roster history, lineup locks), which is where they're hardest to review and easiest to get subtly wrong.

## Consequences

Adding a sport means implementing one adapter in full, not adding a row to a table. That is deliberately more work than a thin seam would demand, and it is the reason we only claim baseball and football despite `espn-api` shipping basketball and hockey.
