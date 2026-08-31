# ESPN Fantasy MCP

An MCP server that reads and writes ESPN Fantasy leagues on a user's behalf. It exposes ESPN's data and transactions as tools; it does not make fantasy decisions.

ESPN's own API is inconsistent across sports, and several of its terms mean different things depending on the sport. This glossary fixes the meanings we use.

## Language

### Leagues and identity

**Sport**:
One of ESPN's fantasy games (baseball, football). Determines the API game code, position and stat maps, and season calendar.
_Avoid_: game, league type

**League**:
A single ESPN fantasy league, identified by sport, league ID, and season year. League IDs are namespaced per sport, so the same ID can name a different league in each sport.

**Alias**:
A user-chosen name for a league they've configured. Resolves to a sport and league ID, so a caller supplying an alias never also supplies a sport.
_Avoid_: nickname, key, label

**Season year**:
The year ESPN labels a season. Baseball's is calendar-aligned; football's 2026 season runs into January 2027.
_Avoid_: year, season

### Time

**Scoring period**:
ESPN's smallest unit of scoring. A day in baseball, a week in football. This is the value ESPN's write API expects as `scoringPeriodId`.
_Avoid_: week, period, day

**Matchup period**:
The span one head-to-head matchup covers. A week in both sports. Equal to the scoring period in football, and very much not equal in baseball.
_Avoid_: week, matchup

**Lock**:
The point at which a player can no longer be moved in or out of the lineup, set by their real game's start. Per player at kickoff in football; daily and uniform in baseball.
_Avoid_: freeze, cutoff

**Bye week**:
A football-only scoring period in which a player's pro team does not play. No baseball equivalent.

### Teams and players

**Fantasy team**:
A team within a fantasy league, owned by a league member. Identified by a team ID that is only unique within its league.
_Avoid_: team (unqualified), roster, franchise

**Pro team**:
The real-world team a player plays for. Distinct from the fantasy team that rosters them.
_Avoid_: team (unqualified), MLB team, NFL team

**Player**:
A real athlete, or in football a pro team's defense/special teams unit, that a fantasy team can roster.

**Position**:
A player's primary real-world position. A property of the player, not of where they're currently playing.
_Avoid_: slot, role

**Eligible slots**:
Every lineup slot a player may legally occupy. Broader than position: a football running back is eligible for RB and FLEX.

**Lineup slot**:
The slot a player currently occupies on a fantasy roster, including bench and injured reserve. Where they are, as opposed to what they are.
_Avoid_: position, spot

**Roster**:
The set of players a fantasy team holds at a point in time. Football rosters are retained per scoring period; baseball's are current-only.

### Acquiring players

**Free agent**:
An unrostered player who can be added immediately.

**Waivers**:
An unrostered player who can only be claimed through a claim that processes later. A player is on waivers or a free agent, never both.

**Waiver claim**:
A request to add a player off waivers, processed at the next waiver run rather than immediately. Pending until then.
_Avoid_: waiver pickup, claim (unqualified)

**FAAB bid**:
The amount of a league's free agent acquisition budget committed to a waiver claim. Zero in leagues that use claim priority instead of a budget.
_Avoid_: bid (unqualified), budget
