"""Synthetic contract tests; no ESPN network access or real credentials."""

import json
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
import requests

from espn_fantasy_mcp.config import Config
from espn_fantasy_mcp.espn_client import ESPNClient
from espn_fantasy_mcp.sports import get_sport
from espn_fantasy_mcp.tools import roster_tools, transaction_tools


@pytest.fixture(params=["baseball", "football"])
def sport_client(request, monkeypatch):
    sport = request.param
    monkeypatch.setattr(Config, "ESPN_SPORT", sport)
    monkeypatch.setattr(Config, "ESPN_S2", None)
    monkeypatch.setattr(Config, "ESPN_SWID", None)
    bench = 16 if sport == "baseball" else 20
    entries = [
        {
            "playerId": pid,
            "lineupSlotId": slot,
            "playerPoolEntry": {"player": {"id": pid, "proTeamId": 1, "eligibleSlots": [0, bench]}},
        }
        for pid, slot in [(101, 0), (102, bench)]
    ]
    raw = {
        "status": {"transactionScoringPeriod": 8},
        "teams": [{"id": 42, "roster": {"entries": entries}}],
    }
    league = Mock()
    league.currentMatchupPeriod = 2  # deliberately differs from the transaction period
    league.teams = [
        SimpleNamespace(
            team_id=42,
            team_name="Synthetic",
            team_abbrev="SYN",
            owners=[],
            wins=2,
            losses=1,
            ties=0,
            standing=1,
            roster=[
                SimpleNamespace(
                    playerId=e["playerId"],
                    name=f"Player {e['playerId']}",
                    proTeam="SYN",
                    position="QB" if sport == "football" else "C",
                    eligibleSlots=[get_sport(sport).positions[0], "BE"],
                    lineupSlot=get_sport(sport).positions[e["lineupSlotId"]],
                    stats={8: {"points": 12}},
                    injuryStatus="ACTIVE",
                )
                for e in entries
            ],
        ),
        SimpleNamespace(team_id=7),
    ]
    league.espn_request.get_league.return_value = raw
    league.espn_request.league_get.return_value = raw
    league.espn_request.get_pro_schedule.return_value = {
        "settings": {
            "proTeams": [{"id": 1, "proGamesByScoringPeriod": {"8": [{"date": 9999999999999}]}}]
        }
    }
    league.player_map = {"Player 101": 101}
    target = "League" if sport == "baseball" else "FootballLeague"
    with patch(f"espn_fantasy_mcp.espn_client.{target}", return_value=league) as factory:
        client = ESPNClient("123", season_year=2026)
        factory.assert_called_once()
    return client, raw, bench


def test_configuration_default_and_validation(monkeypatch):
    monkeypatch.setattr(Config, "ESPN_SPORT", "baseball")
    with patch("espn_fantasy_mcp.espn_client.League") as baseball:
        assert ESPNClient("123").sport.game == "flb"
        baseball.assert_called_once()
    for value in ["basketball", "ffl", "", "soccer"]:
        with pytest.raises(ValueError, match="baseball or football"):
            ESPNClient("123", sport=value)
    assert get_sport(" Football ").game == "ffl"


def test_team_selectors_and_player_normalization(sport_client):
    client, _, bench = sport_client
    assert client.get_team(1).espn_team_id == 42
    assert client.get_team(1).team_id == 1
    assert client._resolve_team(2).team_id == 7
    for invalid in [0, -1, 3, 42, True]:
        with pytest.raises(ValueError, match="1-based"):
            client.get_roster(invalid)
    roster = client.get_roster(1)
    assert roster[1].lineup_slot == "BE"
    assert roster[0].stats == {8: {"points": 12}}
    assert roster[0].eligible_slots == [client.sport.positions[0], "BE"]
    assert client.get_player_by_name("Player 101")[0].fantasy_team_id == 1
    client.league.free_agents.return_value = []
    position = "QB" if client.sport.name == "football" else "C"
    client.get_free_agents(position=position)
    client.league.free_agents.assert_called_once_with(size=50, position=position)
    with pytest.raises(ValueError, match="Invalid position"):
        client.get_free_agents(position="not-a-position")


def test_cache_isolated_between_sports(sport_client):
    client, _, _ = sport_client
    from espn_fantasy_mcp.espn_client import _player_map_cache

    _player_map_cache[
        ("football" if client.sport.name == "baseball" else "baseball", 123, 2026)
    ] = {"Wrong": 9}
    assert client._get_player_map() == {"Player 101": 101}


def test_scoring_settings(sport_client):
    client, raw, _ = sport_client
    raw["settings"] = {
        "scoringSettings": {
            "scoringType": "H2H_POINTS",
            "scoringItems": [{"statId": 3}, {"statId": 9999}],
        }
    }
    client.league.settings = SimpleNamespace(
        name="Synthetic", team_count=2, playoff_team_count=2, reg_season_count=14
    )
    result = client.get_league_settings()
    assert result.scoring_type == "H2H_POINTS"
    assert result.stat_id_map["3"] == client.sport.stats[3]
    if client.sport.name == "football":
        assert result.stat_categories == {"football": ["9999", "passingYards"]}
    else:
        assert set(result.stat_categories) == {"batting", "pitching"}


def moves(bench):
    return [
        {"player_id": 101, "from_slot": 0, "to_slot": bench},
        {"player_id": 102, "from_slot": bench, "to_slot": 0},
    ]


def test_lineup_payload_routing_and_fresh_verification(sport_client):
    client, raw, bench = sport_client
    after = deepcopy(raw)
    after["teams"][0]["roster"]["entries"][0]["lineupSlotId"] = bench
    after["teams"][0]["roster"]["entries"][1]["lineupSlotId"] = 0
    client.league.espn_request.league_get.side_effect = [raw, after]
    response = Mock(status_code=200)
    response.json.return_value = {
        "id": "synthetic",
        "status": "EXECUTED",
        "scoringPeriodId": 8,
        "memberId": "must-not-return",
    }
    with patch("espn_fantasy_mcp.espn_client.requests.post", return_value=response) as post:
        result = client.modify_lineup(1, moves(bench))
    assert result["verified"] is True
    assert "memberId" not in result
    assert post.call_count == 1
    assert post.call_args.kwargs["allow_redirects"] is False
    assert f"/games/{client.sport.game}/seasons/2026/" in post.call_args.args[0]
    payload = post.call_args.kwargs["json"]
    assert payload == {
        "isLeagueManager": False,
        "teamId": 42,
        "type": "ROSTER",
        "memberId": None,
        "scoringPeriodId": 8,
        "executionType": "EXECUTE",
        "items": [
            {"playerId": 101, "type": "LINEUP", "fromLineupSlotId": 0, "toLineupSlotId": bench},
            {"playerId": 102, "type": "LINEUP", "fromLineupSlotId": bench, "toLineupSlotId": 0},
        ],
    }
    assert client.league.espn_request.league_get.call_count == 2


@pytest.mark.parametrize(
    "problem",
    [
        "same",
        "duplicate",
        "ineligible",
        "stale",
        "locked",
        "started",
        "unknown_schedule",
        "missing_period",
        "wrong_period",
    ],
)
def test_invalid_lineup_never_posts(sport_client, problem):
    client, raw, bench = sport_client
    changes = moves(bench)
    period = None
    entry = raw["teams"][0]["roster"]["entries"][0]
    if problem == "same":
        changes[0]["to_slot"] = 0
    if problem == "duplicate":
        changes.append(changes[0])
    if problem == "ineligible":
        entry["playerPoolEntry"]["player"]["eligibleSlots"] = [0]
    if problem == "stale":
        entry["lineupSlotId"] = bench
    if problem == "locked":
        entry["isLocked"] = True
    if problem == "started":
        client.league.espn_request.get_pro_schedule.return_value["settings"]["proTeams"][0][
            "proGamesByScoringPeriod"
        ]["8"][0]["date"] = 1
    if problem == "unknown_schedule":
        client.league.espn_request.get_pro_schedule.return_value["settings"]["proTeams"] = []
    if problem == "missing_period":
        raw["status"] = {}
    if problem == "wrong_period":
        period = 2
    with patch("espn_fantasy_mcp.espn_client.requests.post") as post:
        with pytest.raises(ValueError):
            client.modify_lineup(1, changes, period)
        post.assert_not_called()


@pytest.mark.parametrize(
    "outcome",
    [
        "timeout",
        "connection",
        "same_slot_409",
        "server",
        "redirect",
        "invalid_json",
        "list",
        "pending",
        "mismatch",
        "read_failure",
    ],
)
def test_rejected_or_uncertain_submission_never_retries(sport_client, outcome):
    client, raw, bench = sport_client
    response = Mock(status_code=200)
    response.json.return_value = {"status": "EXECUTED"}
    side_effect = None
    if outcome == "timeout":
        side_effect = requests.Timeout("synthetic-secret")
    if outcome == "connection":
        side_effect = requests.ConnectionError("synthetic-secret")
    if outcome == "same_slot_409":
        response.status_code = 409
        response.json.return_value = {
            "type": "TRAN_ROSTER_SAME_SLOT",
            "memberId": "synthetic-secret",
        }
    if outcome == "redirect":
        response.status_code = 307
    if outcome == "server":
        response.status_code = 503
    if outcome == "invalid_json":
        response.json.side_effect = ValueError("synthetic-secret")
    if outcome == "list":
        response.json.return_value = []
    if outcome == "pending":
        response.json.return_value = {"status": "PENDING"}
    if outcome == "read_failure":
        client.league.espn_request.league_get.side_effect = [
            raw,
            requests.Timeout("synthetic-secret"),
        ]
    with patch(
        "espn_fantasy_mcp.espn_client.requests.post", return_value=response, side_effect=side_effect
    ) as post:
        with pytest.raises(ValueError) as error:
            client.modify_lineup(1, moves(bench))
        assert "synthetic-secret" not in str(error.value)
        assert post.call_count == 1
        if outcome == "same_slot_409":
            assert "409" in str(error.value)


async def test_confirmation_preview_uses_sport_slots(sport_client):
    client, _, bench = sport_client
    with (
        patch("espn_fantasy_mcp.tools.roster_tools.ESPNClient", return_value=client),
        patch("espn_fantasy_mcp.espn_client.requests.post") as post,
    ):
        result = json.loads(
            await roster_tools.handle_modify_lineup(
                {"league_id": "123", "team_id": 1, "moves": moves(bench)}
            )
        )
        assert result["preview"] is True
        assert result["scoring_period_id"] == 8
        assert result["moves"][0]["to_slot_name"] == "BE"
        assert result["moves"][0]["from_slot_name"] == client.sport.positions[0]
        post.assert_not_called()


@pytest.mark.parametrize(
    "transaction", ["FREEAGENT", "WAIVER", "TRADE_PROPOSAL", "TRADE_ACCEPT", "TRADE_DECLINE"]
)
@pytest.mark.parametrize("sport_client", ["football"], indirect=True)
def test_football_other_writes_disabled(sport_client, transaction):
    client, _, _ = sport_client
    with patch("espn_fantasy_mcp.espn_client.requests.post") as post:
        with pytest.raises(ValueError, match="not supported"):
            client._make_write_request("/transactions/", {"type": transaction})
        post.assert_not_called()


async def test_external_exception_is_not_echoed(monkeypatch):
    monkeypatch.setattr(Config, "ESPN_SPORT", "football")
    with patch(
        "espn_fantasy_mcp.tools.roster_tools.ESPNClient", side_effect=ValueError("synthetic-secret")
    ):
        result = await roster_tools.handle_modify_lineup(
            {"league_id": "123", "team_id": 1, "moves": moves(20)}
        )
    assert "synthetic-secret" not in result
    assert json.loads(result)["success"] is False


def test_real_football_player_adapter():
    """Exercise the dependency's actual Player parser, not just a permissive Mock."""
    from espn_api.football.player import Player as ESPNPlayer

    entry = {
        "playerId": 101,
        "lineupSlotId": 20,
        "playerPoolEntry": {
            "player": {
                "id": 101,
                "fullName": "Synthetic Quarterback",
                "proTeamId": 1,
                "eligibleSlots": [0, 7, 20, 21],
                "injuryStatus": "ACTIVE",
                "stats": [
                    {
                        "seasonId": 2026,
                        "statSplitTypeId": 1,
                        "scoringPeriodId": 8,
                        "statSourceId": 0,
                        "stats": {"3": 250},
                        "appliedTotal": 10,
                    }
                ],
            }
        },
    }
    player = ESPNPlayer(entry, 2026)
    with patch("espn_fantasy_mcp.espn_client.FootballLeague") as factory:
        factory.return_value.teams = [
            SimpleNamespace(team_id=42, team_name="Synthetic", team_abbrev="SYN", roster=[player])
        ]
        client = ESPNClient("123", sport="football")
        normalized = client.get_roster(1)[0]
    assert normalized.position == "QB"
    assert normalized.lineup_slot == "BE"
    assert normalized.eligible_slots == ["QB", "OP", "BE", "IR"]
    assert normalized.stats[8]["breakdown"]["passingYards"] == 250


@pytest.mark.parametrize(
    "method,args,kind",
    [
        ("add_free_agent", (1, 999), "FREEAGENT"),
        ("drop_player", (1, 101), "FREEAGENT"),
        ("claim_waiver", (1, 999), "WAIVER"),
        ("cancel_waiver", (1, "synthetic"), "WAIVER"),
        ("propose_trade", (1, 2, [101], [999]), "TRADE_PROPOSAL"),
        ("cancel_trade", (1, "synthetic"), "TRADE_PROPOSAL"),
        ("accept_trade", (1, "synthetic"), "TRADE_ACCEPT"),
        ("decline_trade", (1, "synthetic"), "TRADE_DECLINE"),
    ],
)
@pytest.mark.parametrize("sport_client", ["baseball"], indirect=True)
def test_baseball_transaction_regression(sport_client, method, args, kind):
    client, _, _ = sport_client
    response = Mock(status_code=200)
    response.json.return_value = {"id": "synthetic", "status": "PENDING"}
    with patch("espn_fantasy_mcp.espn_client.requests.post", return_value=response) as post:
        getattr(client, method)(*args)
    payload = post.call_args.kwargs["json"]
    assert "/games/flb/" in post.call_args.args[0]
    assert payload["teamId"] == 42
    assert payload["scoringPeriodId"] == 8
    assert payload["type"] == kind
    if method == "propose_trade":
        assert payload["items"][0]["toTeamId"] == 7
        assert payload["items"][1]["fromTeamId"] == 7


async def test_football_mutation_preview_disabled(monkeypatch):
    monkeypatch.setattr(Config, "ESPN_SPORT", "football")
    with patch("espn_fantasy_mcp.tools.transaction_tools.ESPNClient") as factory:
        result = json.loads(
            await transaction_tools.handle_add_free_agent(
                {"league_id": "123", "team_id": 1, "add_player_id": 101}
            )
        )
        assert result["success"] is False
        assert "not supported" in result["message"]
        factory.return_value.add_free_agent.assert_not_called()


@pytest.mark.parametrize("sport_client", ["football"], indirect=True)
def test_football_pending_read_routes_period_and_actual_team(sport_client):
    client, raw, _ = sport_client
    client.league.teams = client.league.teams[:1]
    raw["transactions"] = [
        {"id": "synthetic", "type": "WAIVER", "teamId": 42, "status": "PENDING", "items": []}
    ]
    result = client.get_pending_transactions(1)
    assert len(result["pending_waivers"]) == 1
    assert client.league.espn_request.league_get.call_args.kwargs["params"]["scoringPeriodId"] == 8
