# Leagues are configured in a file, not environment variables

A user may have several leagues across several sports, each with its own league ID, team ID, and season year. That is a structured collection, and the existing scalar environment variables (`ESPN_LEAGUE_ID`, `ESPN_TEAM_ID`, `ESPN_SEASON_YEAR`) cannot express it. Leagues are configured in a JSON file at `ESPN_CONFIG_PATH`, keyed by user-chosen alias. Credentials stay in the environment.

The alternative was a JSON object stuffed into a single environment variable. We rejected it on two counts: single-line JSON with quotes and braces is miserable to type into a `claude mcp add --env` command or a Smithery text box, and supporting both a file and an env var would force users to learn a precedence rule to explain behavior they didn't expect.

## Consequences

Hosted deployments that can only supply environment variables — Smithery in particular, whose `commandFunction` passes `env` and nothing else — cannot use aliases. This is acceptable because ad-hoc addressing is unrestricted: any tool can be called with an explicit `sport` and `league_id` and needs no configuration at all. Aliases are a convenience for local users, not a requirement for access.
