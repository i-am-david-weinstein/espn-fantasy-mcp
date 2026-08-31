# CI never calls ESPN

Tests run entirely against mocks and recorded fixtures. No test in CI makes a network request to ESPN.

The alternative — a live suite against ESPN's free public leagues — would catch ESPN changing its API, which fixtures cannot. We rejected it because public leagues are owned by strangers and disappear when a season ends or an owner deletes them, so CI would start failing for reasons unrelated to any change in this repo. A test suite that fails for reasons the committer can't act on stops being read.

## Consequences

An ESPN API change will not break CI; it will break users. Read fixtures are therefore captured from real leagues (scrubbed of owner names, SWID GUIDs, and team names) across deliberately varied formats — PPR, superflex, IDP, 2-QB — so they at least encode real response shapes rather than our assumptions about them. Write payloads are asserted against hand-written expected JSON, since those test the request we construct rather than the response we parse. Write paths are verified by hand against a real league before release.
