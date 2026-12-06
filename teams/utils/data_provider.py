import os
import re

from . import apifootball, thesportsdb, transfermarkt

PROVIDERS = {
    "transfermarkt": (transfermarkt.search_transfermarkt, transfermarkt.fetch_upcoming_matches_for_team),
    "thesportsdb": (thesportsdb.search_teams, thesportsdb.fetch_upcoming_matches_for_team),
    "apifootball": (apifootball.search_teams, apifootball.fetch_upcoming_matches_for_team),
}

DEFAULT_PROVIDER = "thesportsdb"


def _get_provider_functions():
    """Return (search_fn, fetch_fn) for the configured DATA_PROVIDER."""
    raw = os.environ.get("DATA_PROVIDER", DEFAULT_PROVIDER)
    key = re.sub(r"[\s_-]+", "", raw.strip().lower())
    if key not in PROVIDERS:
        raise ValueError(
            f"Unsupported DATA_PROVIDER: {raw!r}. Supported values: TransferMarkt, TheSportsDB, APIFootball"
        )
    return PROVIDERS[key]


def search_teams(query, *args, **kwargs):
    """Search for teams using the configured DATA_PROVIDER."""
    search_fn, _ = _get_provider_functions()
    return search_fn(query, *args, **kwargs)


def fetch_upcoming_matches_for_team(team, *args, **kwargs):
    """Fetch upcoming matches for a team using the configured DATA_PROVIDER."""
    _, fetch_fn = _get_provider_functions()
    return fetch_fn(team, *args, **kwargs)


def deduplicate_matches(matches):
    """Remove duplicate matches, matching primarily by match_id (with url/tuple fallback)."""
    seen = set()
    unique = []
    for m in matches:
        match_id = m.get("match_id")
        if match_id:
            key = ("id", str(match_id))
        elif m.get("url"):
            key = ("url", m["url"])
        else:
            key = ("fallback", m.get("datetime"), m.get("home"), m.get("away"))
        if key in seen:
            continue
        seen.add(key)
        unique.append(m)
    return unique
