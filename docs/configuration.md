# Configuration

`ESPN_SPORT` selects `baseball` (default, `flb`) or `football` (`ffl`). Unknown values fail before connecting. Configure one sport per server process; there is no per-tool sport override. `ESPN_SEASON_YEAR` still defaults to 2024 for compatibility: set it explicitly for a current league.

`ESPN_TEAM_ID` is the legacy **1-based team list selector**, not the ESPN URL team ID. Use `get_standings` and its `team_id` to select a team; `espn_team_id` exposes the actual ESPN ID. For example, teams with ESPN IDs `[42, 7]` have selectors `[1, 2]`. Zero, negative and out-of-range selectors are rejected. Writes resolve the selected team’s actual ID.

Keep authentication in a private runtime environment or secret manager. Do not put actual cookies in chat, checked-in files, shell arguments/history, or shared MCP configurations. SWID supplies the authenticated member ID; ESPN_S2 and ESPN_SWID cookies authenticate requests.

See [sport support](sport-support.md) for lineup restrictions and validation evidence.

## Installation Scopes

`claude mcp add` supports three scopes. Choose based on whether you want credentials private to you or shared with a team.

### User scope (recommended for personal use)

Stored globally in your user account. Available in all projects.

```bash
claude mcp add --scope user --transport stdio espn-fantasy \
  --env ESPN_S2=your_espn_s2_cookie \
  --env ESPN_SWID={your_espn_swid_cookie} \
  --env ESPN_LEAGUE_ID=your_league_id \
  --env ESPN_TEAM_ID=your_team_id \
  --env ESPN_SEASON_YEAR=2026 \
  -- uvx espn-fantasy-mcp
```

### Local scope

Stored in `.claude.json` in your current directory. Private to you (gitignored).

```bash
claude mcp add --transport stdio espn-fantasy \
  --env ESPN_S2=your_espn_s2_cookie \
  --env ESPN_SWID={your_espn_swid_cookie} \
  --env ESPN_LEAGUE_ID=your_league_id \
  --env ESPN_TEAM_ID=your_team_id \
  --env ESPN_SEASON_YEAR=2026 \
  -- uvx espn-fantasy-mcp
```

### Project scope

Stored in `.mcp.json` in your repo root. Can be committed and shared. **Do not include `ESPN_S2` or `ESPN_SWID` here** — provide those via local scope or environment variables.

```bash
claude mcp add --scope project --transport stdio espn-fantasy \
  --env ESPN_LEAGUE_ID=your_league_id \
  --env ESPN_TEAM_ID=your_team_id \
  --env ESPN_SEASON_YEAR=2026 \
  -- uvx espn-fantasy-mcp
```

---

## Manual Configuration

If you prefer to edit config files directly instead of using `claude mcp add`:

**User/local** (`.claude.json`):
```json
{
  "mcpServers": {
    "espn-fantasy": {
      "command": "uvx",
      "args": ["espn-fantasy-mcp"],
      "env": {
        "ESPN_S2": "your_espn_s2_cookie",
        "ESPN_SWID": "{your_espn_swid_cookie}",
        "ESPN_LEAGUE_ID": "your_league_id",
        "ESPN_TEAM_ID": "your_team_id",
        "ESPN_SEASON_YEAR": "2026"
      }
    }
  }
}
```

**Project** (`.mcp.json`, omit credentials):
```json
{
  "mcpServers": {
    "espn-fantasy": {
      "command": "uvx",
      "args": ["espn-fantasy-mcp"],
      "env": {
        "ESPN_LEAGUE_ID": "your_league_id",
        "ESPN_TEAM_ID": "your_team_id",
        "ESPN_SEASON_YEAR": "2026"
      }
    }
  }
}
```

---

## Troubleshooting

**"Authentication required" error**
- Verify `ESPN_S2` and `ESPN_SWID` are set correctly
- Cookies expire — re-login to ESPN and copy fresh values
- Ensure `SWID` includes curly braces: `{XXXXXXXX-...}`

**"League not found" error**
- Verify `ESPN_LEAGUE_ID` is correct (found in the league URL)
- Confirm your account has access to that league
