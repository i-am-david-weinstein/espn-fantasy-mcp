"""ESPN Fantasy Baseball API client."""

import json
import requests
from datetime import datetime, timezone, timedelta
from typing import Optional, List, Dict, Tuple, Any
from urllib.parse import unquote
from rapidfuzz import process, fuzz
from espn_api.baseball import League
from espn_api.baseball.constant import STATS_MAP
from espn_fantasy_mcp.config import Config
from espn_fantasy_mcp.models import Team, Player, LeagueSettings, RosterStatus

# Module-level cache for player maps by league_id and year
_player_map_cache: Dict[Tuple[int, int], Dict] = {}

# ESPN API base URLs
ESPN_WRITES_BASE_URL = "https://lm-api-writes.fantasy.espn.com/apis/v3/games/flb"


class ESPNClient:
    """Client for interacting with ESPN Fantasy Baseball API."""

    def __init__(
        self,
        league_id: str,
        season_year: Optional[int] = None,
        espn_s2: Optional[str] = None,
        swid: Optional[str] = None,
    ):
        """Initialize ESPN client.

        Args:
            league_id: ESPN league ID
            season_year: Season year (defaults to config)
            espn_s2: ESPN S2 cookie (defaults to config, can be URL-encoded or decoded)
            swid: ESPN SWID cookie (defaults to config)
        """
        self.league_id = int(league_id)
        self.season_year = season_year or Config.get_default_season_year()

        # URL-decode espn_s2 if needed (handles both encoded and already-decoded cookies)
        raw_espn_s2 = espn_s2 or Config.ESPN_S2
        self.espn_s2 = unquote(raw_espn_s2) if raw_espn_s2 else None

        self.swid = swid or Config.ESPN_SWID

        # Initialize league connection
        self.league = self._connect()

    def _connect(self) -> League:
        """Connect to ESPN Fantasy Baseball league.

        Returns:
            League object
        """
        return League(
            league_id=self.league_id,
            year=self.season_year,
            espn_s2=self.espn_s2,
            swid=self.swid,
        )

    def _make_write_request(
        self, endpoint: str, data: Dict[str, Any], params: Optional[Dict[str, Any]] = None
    ) -> Dict[str, Any]:
        """Make a POST request to ESPN write API.

        Args:
            endpoint: API endpoint path (e.g., '/transactions/')
            data: JSON payload
            params: Optional query parameters

        Returns:
            Response JSON

        Raises:
            requests.HTTPError: If request fails
        """
        url = f"{ESPN_WRITES_BASE_URL}/seasons/{self.season_year}/segments/0/leagues/{self.league_id}{endpoint}"

        headers = {
            "Accept": "application/json",
            "Content-Type": "application/json",
            "X-Fantasy-Platform": "espn-fantasy-web",
            "X-Fantasy-Source": "kona",
        }

        cookies = {
            k: v for k, v in {"espn_s2": self.espn_s2, "SWID": self.swid}.items() if v is not None
        }

        response = requests.post(url, json=data, headers=headers, cookies=cookies, params=params)
        response.raise_for_status()
        result: Dict[str, Any] = response.json()
        return result

    @property
    def current_scoring_period(self) -> int:
        """ESPN's current scoring period, which is what write requests expect.

        A scoring period is a single day in baseball. It is not the same as
        ``currentMatchupPeriod``, which counts matchup weeks: in late August a
        baseball league is around matchup period 21 and scoring period 150.
        """
        period: int = self.league.current_week
        return period

    def modify_lineup(
        self, team_id: int, moves: List[Dict[str, Any]], scoring_period_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Modify team lineup by moving players between slots.

        Args:
            team_id: Team ID (1-based index for consistency with read operations)
            moves: List of move dictionaries, each containing:
                - player_id: ESPN player ID
                - from_slot: Current lineup slot ID
                - to_slot: Target lineup slot ID
            scoring_period_id: Scoring period for the changes (a day in baseball; defaults to current)

        Returns:
            Transaction response from ESPN API

        Example:
            # Move one player from bench (16) to starting lineup (0)
            client.modify_lineup(
                team_id=3,
                moves=[{"player_id": 12345, "from_slot": 16, "to_slot": 0}]
            )

            # Swap two players
            client.modify_lineup(
                team_id=3,
                moves=[
                    {"player_id": 12345, "from_slot": 0, "to_slot": 16},
                    {"player_id": 67890, "from_slot": 16, "to_slot": 0}
                ]
            )
        """
        # Default to current scoring period if not specified
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        # Get the actual ESPN team ID from the team object
        # team_id parameter is 1-based index, but ESPN API needs actual team_id
        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        # Build items array for the transaction
        items = []
        for move in moves:
            items.append(
                {
                    "playerId": move["player_id"],
                    "type": "LINEUP",
                    "fromLineupSlotId": move["from_slot"],
                    "toLineupSlotId": move["to_slot"],
                }
            )

        # Build transaction payload
        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,  # Use actual ESPN team ID, not array index
            "type": "ROSTER",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "EXECUTE",
            "items": items,
        }

        # Make the request
        return self._make_write_request("/transactions/", payload)

    def add_free_agent(
        self,
        team_id: int,
        add_player_id: int,
        drop_player_id: Optional[int] = None,
        scoring_period_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Add a free agent, optionally dropping a player.

        Args:
            team_id: Team ID (1-based index for consistency with read operations)
            add_player_id: ESPN player ID to add
            drop_player_id: Optional ESPN player ID to drop (required if roster is full)
            scoring_period_id: Scoring period for the transaction (a day in baseball; defaults to current)

        Returns:
            Transaction response from ESPN API

        Example:
            # Add player with drop
            client.add_free_agent(
                team_id=3,
                add_player_id=35066,
                drop_player_id=33481
            )

            # Add player only (roster must have space)
            client.add_free_agent(
                team_id=3,
                add_player_id=35066
            )
        """
        # Default to current scoring period if not specified
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        # Get the actual ESPN team ID from the team object
        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        # Build items array for the transaction
        items = []

        # Add the player
        items.append({"playerId": add_player_id, "type": "ADD", "toTeamId": actual_team_id})

        # Drop player if specified
        if drop_player_id is not None:
            items.append({"playerId": drop_player_id, "type": "DROP", "fromTeamId": actual_team_id})

        # Build transaction payload
        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,
            "type": "FREEAGENT",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "EXECUTE",
            "items": items,
        }

        # Make the request
        return self._make_write_request("/transactions/", payload)

    def drop_player(
        self, team_id: int, player_id: int, scoring_period_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Drop a player from the roster.

        Args:
            team_id: Team ID (1-based index for consistency with read operations)
            player_id: ESPN player ID to drop
            scoring_period_id: Scoring period for the transaction (a day in baseball; defaults to current)

        Returns:
            Transaction response from ESPN API

        Example:
            client.drop_player(
                team_id=3,
                player_id=33481
            )
        """
        # Default to current scoring period if not specified
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        # Get the actual ESPN team ID from the team object
        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        # Build items array for the transaction
        items = [{"playerId": player_id, "type": "DROP", "fromTeamId": actual_team_id}]

        # Build transaction payload
        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,
            "type": "FREEAGENT",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "EXECUTE",
            "items": items,
        }

        # Make the request
        return self._make_write_request("/transactions/", payload)

    def claim_waiver(
        self,
        team_id: int,
        add_player_id: int,
        drop_player_id: Optional[int] = None,
        bid_amount: Optional[int] = None,
        scoring_period_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Submit a waiver claim with optional FAAB bid.

        Args:
            team_id: Team ID (1-based index for consistency with read operations)
            add_player_id: ESPN player ID to claim off waivers
            drop_player_id: Optional ESPN player ID to drop (required if roster is full)
            bid_amount: FAAB bid amount (defaults to 0 for free waiver claim)
            scoring_period_id: Scoring period for the transaction (a day in baseball; defaults to current)

        Returns:
            Transaction response from ESPN API with isPending=True and transaction ID

        Example:
            # Claim player with FAAB bid and drop
            client.claim_waiver(
                team_id=3,
                add_player_id=33857,
                drop_player_id=34982,
                bid_amount=10
            )

            # Claim player with $0 bid (roster must have space)
            client.claim_waiver(
                team_id=3,
                add_player_id=33857
            )
        """
        # Default to current scoring period if not specified
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        # Get the actual ESPN team ID from the team object
        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        # Build items array for the transaction
        items = []

        # Add the player
        items.append({"playerId": add_player_id, "type": "ADD", "toTeamId": actual_team_id})

        # Drop player if specified
        if drop_player_id is not None:
            items.append({"playerId": drop_player_id, "type": "DROP", "fromTeamId": actual_team_id})

        # Build transaction payload
        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,
            "type": "WAIVER",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "EXECUTE",
            "items": items,
            "bidAmount": bid_amount,  # Can be None, will default to 0
        }

        # Make the request
        return self._make_write_request("/transactions/", payload)

    def cancel_waiver(
        self, team_id: int, transaction_id: str, scoring_period_id: Optional[int] = None
    ) -> Dict[str, Any]:
        """Cancel a pending waiver claim.

        Args:
            team_id: Team ID (1-based index for consistency with read operations)
            transaction_id: Transaction ID from the original waiver claim response
            scoring_period_id: Scoring period for the transaction (a day in baseball; defaults to current)

        Returns:
            Transaction response from ESPN API with status="CANCELED"

        Example:
            # First, submit a waiver claim
            response = client.claim_waiver(
                team_id=3,
                add_player_id=33857,
                drop_player_id=34982,
                bid_amount=10
            )
            transaction_id = response['id']

            # Then cancel it
            client.cancel_waiver(
                team_id=3,
                transaction_id=transaction_id
            )
        """
        # Default to current scoring period if not specified
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        # Get the actual ESPN team ID from the team object
        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        # Build transaction payload
        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,
            "type": "WAIVER",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "CANCEL",
            "relatedTransactionId": transaction_id,
        }

        # Make the request
        return self._make_write_request("/transactions/", payload)

    def get_pending_transactions(
        self,
        team_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Get pending waiver claims and trade proposals.

        Args:
            team_id: Optional team ID (1-based index) to filter to transactions
                     relevant to a specific team. If None, returns all pending.

        Returns:
            Dict with 'pending_waivers' and 'pending_trades' lists.
        """
        params = {
            "view": "mTransactions2",
            "scoringPeriodId": self.current_scoring_period,
        }
        filters = {
            "transactions": {"filterType": {"value": ["WAIVER", "TRADE_PROPOSAL", "TRADE_ACCEPT"]}}
        }
        headers = {"x-fantasy-filter": json.dumps(filters)}

        data = self.league.espn_request.league_get(params=params, headers=headers)

        if "transactions" not in data:
            return {"pending_waivers": [], "pending_trades": []}

        # Resolve actual ESPN team ID for filtering
        actual_team_id = None
        if team_id is not None:
            actual_team_id = self.league.teams[team_id - 1].team_id

        team_map = {t.team_id: t.team_name for t in self.league.teams}
        player_map = self._get_player_map()

        all_txns = data["transactions"]

        # Index by ID so TRADE_ACCEPT can look up the original proposal's items
        # (TRADE_ACCEPT itself carries no items).
        txn_by_id = {txn["id"]: txn for txn in all_txns}

        # Build a set of transaction IDs superseded by a later action
        # (cancellation, acceptance, or decline). Skip the originals to avoid
        # showing both "PENDING" and "CANCELED/ACCEPTED" for the same trade.
        superseded_ids = {
            txn["relatedTransactionId"] for txn in all_txns if txn.get("relatedTransactionId")
        }

        pending_waivers = []
        pending_trades = []

        for txn in all_txns:
            if txn.get("id") in superseded_ids:
                continue

            txn_type = txn.get("type")
            txn_team_id = txn.get("teamId")

            if txn_type == "WAIVER":
                if actual_team_id is not None and txn_team_id != actual_team_id:
                    continue

                items = txn.get("items", [])
                add_player = None
                drop_player = None
                for item in items:
                    pid = item.get("playerId")
                    name = player_map.get(pid, f"Player {pid}")
                    if item.get("type") == "ADD":
                        add_player = {"player_id": pid, "player_name": name}
                    elif item.get("type") == "DROP":
                        drop_player = {"player_id": pid, "player_name": name}

                pending_waivers.append(
                    {
                        "transaction_id": txn.get("id"),
                        "status": txn.get("status"),
                        "team_id": txn_team_id,
                        "team_name": team_map.get(txn_team_id, f"Team {txn_team_id}"),
                        "bid_amount": txn.get("bidAmount", 0),
                        "scoring_period_id": txn.get("scoringPeriodId"),
                        "add_player": add_player,
                        "drop_player": drop_player,
                    }
                )

            elif txn_type in ("TRADE_PROPOSAL", "TRADE_ACCEPT"):
                # TRADE_ACCEPT has no items — look them up on the original proposal.
                if txn_type == "TRADE_ACCEPT":
                    original = txn_by_id.get(txn.get("relatedTransactionId"))
                    items = original.get("items", []) if original else []
                    proposing_team_id = original.get("teamId") if original else None
                else:
                    items = txn.get("items", [])
                    proposing_team_id = txn_team_id

                if actual_team_id is not None:
                    involved = any(
                        item.get("fromTeamId") == actual_team_id
                        or item.get("toTeamId") == actual_team_id
                        for item in items
                    )
                    if not involved:
                        continue

                trade_items = []
                for item in items:
                    pid = item.get("playerId")
                    name = player_map.get(pid, f"Player {pid}")
                    from_id = item.get("fromTeamId")
                    to_id = item.get("toTeamId")
                    trade_items.append(
                        {
                            "player_id": pid,
                            "player_name": name,
                            "from_team_id": from_id,
                            "from_team_name": team_map.get(from_id, f"Team {from_id}"),
                            "to_team_id": to_id,
                            "to_team_name": team_map.get(to_id, f"Team {to_id}"),
                        }
                    )

                pending_trades.append(
                    {
                        "transaction_id": txn.get("id"),
                        "type": txn_type,
                        "status": txn.get("status"),
                        "is_pending_vote": txn_type == "TRADE_ACCEPT",
                        "proposing_team_id": proposing_team_id,
                        "proposing_team_name": (
                            team_map.get(proposing_team_id, f"Team {proposing_team_id}")
                            if proposing_team_id is not None
                            else None
                        ),
                        "scoring_period_id": txn.get("scoringPeriodId"),
                        "comment": txn.get("comment"),
                        "expiration_date": txn.get("expirationDate"),
                        "team_actions": txn.get("teamActions", {}),
                        "items": trade_items,
                    }
                )

        return {
            "pending_waivers": pending_waivers,
            "pending_trades": pending_trades,
        }

    def propose_trade(
        self,
        team_id: int,
        receiving_team_id: int,
        send_player_ids: List[int],
        receive_player_ids: List[int],
        expiration_days: int = 7,
        comment: Optional[str] = None,
        scoring_period_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Propose a trade with another team.

        Args:
            team_id: Proposing team ID (1-based index)
            receiving_team_id: Receiving team ID (1-based index)
            send_player_ids: Player IDs the proposing team is sending
            receive_player_ids: Player IDs the proposing team wants to receive
            expiration_days: Days until the trade offer expires (default 7)
            comment: Optional message to include with trade
            scoring_period_id: Scoring period (defaults to current)

        Returns:
            Transaction response with status="PENDING" and transaction ID
        """
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        proposing_team = self.league.teams[team_id - 1]
        proposing_actual_id = proposing_team.team_id

        receiving_team = self.league.teams[receiving_team_id - 1]
        receiving_actual_id = receiving_team.team_id

        items = []
        for player_id in send_player_ids:
            items.append(
                {
                    "playerId": player_id,
                    "type": "TRADE",
                    "fromTeamId": proposing_actual_id,
                    "toTeamId": receiving_actual_id,
                }
            )
        for player_id in receive_player_ids:
            items.append(
                {
                    "playerId": player_id,
                    "type": "TRADE",
                    "fromTeamId": receiving_actual_id,
                    "toTeamId": proposing_actual_id,
                }
            )

        expiration_date = (datetime.now(timezone.utc) + timedelta(days=expiration_days)).strftime(
            "%Y-%m-%dT%H:%M:%S.000Z"
        )

        payload = {
            "isLeagueManager": False,
            "teamId": proposing_actual_id,
            "type": "TRADE_PROPOSAL",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "EXECUTE",
            "items": items,
            "expirationDate": expiration_date,
        }
        if comment:
            payload["comment"] = comment

        return self._make_write_request("/transactions/", payload)

    def cancel_trade(
        self,
        team_id: int,
        transaction_id: str,
        scoring_period_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Cancel a pending trade proposal you sent.

        Args:
            team_id: Proposing team ID (1-based index)
            transaction_id: Transaction ID from the original trade proposal
            scoring_period_id: Scoring period (defaults to current)

        Returns:
            Transaction response with status="CANCELED"
        """
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,
            "type": "TRADE_PROPOSAL",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "CANCEL",
            "relatedTransactionId": transaction_id,
        }

        return self._make_write_request("/transactions/", payload)

    def accept_trade(
        self,
        team_id: int,
        transaction_id: str,
        scoring_period_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Accept a pending trade offer.

        Args:
            team_id: Receiving team ID (1-based index)
            transaction_id: Transaction ID of the trade proposal to accept
            scoring_period_id: Scoring period (defaults to current)

        Returns:
            Transaction response from ESPN API
        """
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,
            "type": "TRADE_ACCEPT",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "EXECUTE",
            "relatedTransactionId": transaction_id,
        }

        return self._make_write_request("/transactions/", payload)

    def decline_trade(
        self,
        team_id: int,
        transaction_id: str,
        comment: Optional[str] = None,
        scoring_period_id: Optional[int] = None,
    ) -> Dict[str, Any]:
        """Decline a trade offer.

        Args:
            team_id: Receiving team ID (1-based index)
            transaction_id: Transaction ID of the trade proposal to decline
            comment: Optional reason for declining
            scoring_period_id: Scoring period (defaults to current)

        Returns:
            Transaction response with status="EXECUTED"
        """
        if scoring_period_id is None:
            scoring_period_id = self.current_scoring_period

        espn_team = self.league.teams[team_id - 1]
        actual_team_id = espn_team.team_id

        payload = {
            "isLeagueManager": False,
            "teamId": actual_team_id,
            "type": "TRADE_DECLINE",
            "memberId": self.swid,
            "scoringPeriodId": scoring_period_id,
            "executionType": "EXECUTE",
            "relatedTransactionId": transaction_id,
        }
        if comment:
            payload["comment"] = comment

        return self._make_write_request("/transactions/", payload)

    def get_league_settings(self) -> LeagueSettings:
        """Get league settings and scoring categories.

        Returns:
            LeagueSettings object with league configuration
        """
        settings = self.league.settings

        # Fetch raw settings data from ESPN API
        raw_data = self.league.espn_request.get_league()
        raw_settings = raw_data.get("settings", {})

        # Build stat ID to name mapping from STATS_MAP
        stat_id_map = {str(stat_id): stat_name for stat_id, stat_name in STATS_MAP.items()}

        # Pitching stat names to identify them
        pitching_stat_names = {
            "GP",
            "GS",
            "OUTS",
            "TBF",
            "P_H",
            "P_BB",
            "WHIP",
            "P_R",
            "ER",
            "P_HR",
            "ERA",
            "K",
            "W",
            "L",
            "SV",
            "QS",
            "HLD",
            "BLSV",
            "K/BB",
            "SVHD",
            "WP",
            "BLK",
            "PK",
            "SVO",
            "CG",
            "WPCT",
            "OBA",
            "OOBP",
            "P_IBB",
            "SV%",
            "64",
        }

        # Parse actual scoring categories from scoringSettings.scoringItems
        batting_stats = []
        pitching_stats = []

        scoring_items = raw_settings.get("scoringSettings", {}).get("scoringItems", [])
        for item in scoring_items:
            stat_id = str(item.get("statId"))
            stat_name = stat_id_map.get(stat_id)

            if stat_name:
                if stat_name in pitching_stat_names:
                    pitching_stats.append(stat_name)
                else:
                    batting_stats.append(stat_name)

        stat_categories = {"batting": sorted(batting_stats), "pitching": sorted(pitching_stats)}

        return LeagueSettings(
            league_id=str(self.league_id),
            name=settings.name,
            season_year=self.season_year,
            team_count=settings.team_count,
            playoff_team_count=settings.playoff_team_count,
            reg_season_count=settings.reg_season_count,
            scoring_type=settings.scoring_type,
            # Raw settings objects from ESPN API
            acquisition_settings=raw_settings.get("acquisitionSettings", {}),
            draft_settings=raw_settings.get("draftSettings", {}),
            finance_settings=raw_settings.get("financeSettings", {}),
            roster_settings=raw_settings.get("rosterSettings", {}),
            schedule_settings=raw_settings.get("scheduleSettings", {}),
            scoring_settings=raw_settings.get("scoringSettings", {}),
            trade_settings=raw_settings.get("tradeSettings", {}),
            # Simple settings fields
            experience_type=raw_settings.get("experienceType"),
            is_public=raw_settings.get("isPublic", True),
            restriction_type=raw_settings.get("restrictionType"),
            # Computed fields
            stat_categories=stat_categories,
            stat_id_map=stat_id_map,
        )

    def get_team(self, team_id: int) -> Team:
        """Get specific team information.

        Args:
            team_id: Team ID (1-based index in teams list)

        Returns:
            Team object
        """
        espn_team = self.league.teams[team_id - 1]

        owners = getattr(espn_team, "owners", [])
        primary_owner = owners[0] if owners else "Unknown"

        return Team(
            team_id=team_id,
            team_name=espn_team.team_name,
            team_abbrev=espn_team.team_abbrev,
            owners=owners,
            primary_owner=primary_owner,
            wins=espn_team.wins,
            losses=espn_team.losses,
            ties=getattr(espn_team, "ties", 0),
            points_for=getattr(espn_team, "points_for", 0.0),
            points_against=getattr(espn_team, "points_against", 0.0),
            standing=espn_team.standing,
        )

    def get_standings(self) -> List[Team]:
        """Get current league standings.

        Returns:
            List of Team objects sorted by standing
        """
        teams = []
        for idx, espn_team in enumerate(self.league.teams):
            owners = getattr(espn_team, "owners", [])
            primary_owner = owners[0] if owners else "Unknown"

            teams.append(
                Team(
                    team_id=idx + 1,
                    team_name=espn_team.team_name,
                    team_abbrev=espn_team.team_abbrev,
                    owners=owners,
                    primary_owner=primary_owner,
                    wins=espn_team.wins,
                    losses=espn_team.losses,
                    ties=getattr(espn_team, "ties", 0),
                    points_for=getattr(espn_team, "points_for", 0.0),
                    points_against=getattr(espn_team, "points_against", 0.0),
                    standing=espn_team.standing,
                )
            )

        # Sort by standing
        teams.sort(key=lambda t: t.standing)
        return teams

    def get_roster(self, team_id: int) -> List[Player]:
        """Get roster for a team.

        Args:
            team_id: Team ID (1-based index in teams list)

        Returns:
            List of Player objects
        """
        espn_team = self.league.teams[team_id - 1]
        players = []

        for espn_player in espn_team.roster:
            players.append(
                Player(
                    player_id=espn_player.playerId,
                    name=espn_player.name,
                    team=getattr(espn_player, "proTeam", ""),
                    position=getattr(espn_player, "position", ""),
                    eligible_slots=getattr(espn_player, "eligibleSlots", []),
                    lineup_slot=getattr(espn_player, "lineupSlot", None),
                    injury_status=getattr(espn_player, "injuryStatus", "ACTIVE"),
                    stats=getattr(espn_player, "stats", {}),
                    roster_status=RosterStatus.ROSTERED,
                    fantasy_team_id=team_id,
                    fantasy_team_name=espn_team.team_name,
                    fantasy_team_abbrev=espn_team.team_abbrev,
                )
            )

        return players

    def get_free_agents(self, size: int = 50, position: Optional[str] = None) -> List[Player]:
        """Get available free agents.

        Args:
            size: Number of players to return
            position: Filter by position (e.g., 'C', '1B', 'OF', 'SP', 'RP')

        Returns:
            List of Player objects
        """
        espn_players = self.league.free_agents(size=size, position=position)
        players = []

        for espn_player in espn_players:
            # Determine if on waivers or free agent
            acquisition_type = getattr(espn_player, "acquisitionType", "")
            roster_status = (
                RosterStatus.WAIVERS if acquisition_type == "WAIVERS" else RosterStatus.FREE_AGENT
            )

            players.append(
                Player(
                    player_id=espn_player.playerId,
                    name=espn_player.name,
                    team=getattr(espn_player, "proTeam", ""),
                    position=getattr(espn_player, "position", ""),
                    eligible_slots=getattr(espn_player, "eligibleSlots", []),
                    lineup_slot=None,
                    injury_status=getattr(espn_player, "injuryStatus", "ACTIVE"),
                    stats=getattr(espn_player, "stats", {}),
                    roster_status=roster_status,
                    fantasy_team_id=None,
                    fantasy_team_name=None,
                    fantasy_team_abbrev=None,
                )
            )

        return players

    def _get_player_map(self) -> Dict:
        """Get cached player map or fetch if not cached.

        Returns:
            Dictionary mapping player names to IDs and vice versa
        """
        cache_key = (self.league_id, self.season_year)

        if cache_key not in _player_map_cache:
            # Cache the player_map from the league
            _player_map_cache[cache_key] = self.league.player_map

        return _player_map_cache[cache_key]

    def get_player_by_name(
        self, name: str, fuzzy_match: bool = True, fuzzy_threshold: int = 80
    ) -> Tuple[Optional[Player], List[str]]:
        """Look up a player by name.

        Args:
            name: Player name to search for
            fuzzy_match: Whether to use fuzzy matching if exact match fails
            fuzzy_threshold: Minimum score (0-100) for fuzzy matches

        Returns:
            Tuple of (Player object or None, list of suggestions if not found)
        """
        player_map = self._get_player_map()

        # Try exact match first
        if name in player_map:
            player_id = player_map[name]
            return self._find_player_by_id(player_id), []

        # If fuzzy matching is enabled, find close matches
        suggestions = []
        if fuzzy_match:
            # Get all player names (filter out numeric keys which are IDs)
            player_names = [k for k in player_map.keys() if isinstance(k, str)]

            # Use rapidfuzz to find close matches
            matches = process.extract(
                name, player_names, scorer=fuzz.WRatio, limit=5, score_cutoff=fuzzy_threshold
            )

            suggestions = [match[0] for match in matches]

        return None, suggestions

    def _find_player_by_id(self, player_id: int) -> Optional[Player]:
        """Find a player by their ID in rosters or free agents.

        Args:
            player_id: ESPN player ID

        Returns:
            Player object or None if not found
        """
        # Search in team rosters first (faster, smaller dataset)
        for team_idx, espn_team in enumerate(self.league.teams):
            for espn_player in espn_team.roster:
                if espn_player.playerId == player_id:
                    return Player(
                        player_id=espn_player.playerId,
                        name=espn_player.name,
                        team=getattr(espn_player, "proTeam", ""),
                        position=getattr(espn_player, "position", ""),
                        eligible_slots=getattr(espn_player, "eligibleSlots", []),
                        lineup_slot=getattr(espn_player, "lineupSlot", None),
                        injury_status=getattr(espn_player, "injuryStatus", "ACTIVE"),
                        stats=getattr(espn_player, "stats", {}),
                        roster_status=RosterStatus.ROSTERED,
                        fantasy_team_id=team_idx + 1,
                        fantasy_team_name=espn_team.team_name,
                        fantasy_team_abbrev=espn_team.team_abbrev,
                    )

        # If not found in rosters, search free agents
        # Use a large size to ensure we find the player
        espn_players = self.league.free_agents(size=1000)
        for espn_player in espn_players:
            if espn_player.playerId == player_id:
                # Determine if on waivers or free agent
                acquisition_type = getattr(espn_player, "acquisitionType", "")
                roster_status = (
                    RosterStatus.WAIVERS
                    if acquisition_type == "WAIVERS"
                    else RosterStatus.FREE_AGENT
                )

                return Player(
                    player_id=espn_player.playerId,
                    name=espn_player.name,
                    team=getattr(espn_player, "proTeam", ""),
                    position=getattr(espn_player, "position", ""),
                    eligible_slots=getattr(espn_player, "eligibleSlots", []),
                    lineup_slot=None,
                    injury_status=getattr(espn_player, "injuryStatus", "ACTIVE"),
                    stats=getattr(espn_player, "stats", {}),
                    roster_status=roster_status,
                    fantasy_team_id=None,
                    fantasy_team_name=None,
                    fantasy_team_abbrev=None,
                )

        return None
