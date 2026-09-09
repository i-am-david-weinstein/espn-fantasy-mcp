"""Small sport adapter: ESPN routes, slots and scoring labels."""

from espn_fantasy_mcp.errors import ClientError
from dataclasses import dataclass
from espn_api.baseball.constant import POSITION_MAP as BASEBALL_POSITIONS, STATS_MAP
from espn_api.football.constant import POSITION_MAP as FOOTBALL_POSITIONS, PLAYER_STATS_MAP


@dataclass(frozen=True)
class Sport:
    name: str
    game: str
    positions: dict
    stats: dict


SPORTS = {
    "baseball": Sport("baseball", "flb", BASEBALL_POSITIONS, STATS_MAP),
    "football": Sport("football", "ffl", FOOTBALL_POSITIONS, PLAYER_STATS_MAP),
}


def get_sport(name: str) -> Sport:
    try:
        return SPORTS[name.strip().lower()]
    except (KeyError, AttributeError):
        raise ClientError("ESPN_SPORT must be baseball or football") from None
