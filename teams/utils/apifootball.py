import os
import re
from datetime import datetime, timedelta, timezone

import requests

BASE_URL = "https://v3.football.api-sports.io"
REQUEST_TIMEOUT = 10


def _get_api_key():
    api_key = os.environ.get("APIFOOTBALL_API_KEY", "").strip()
    if not api_key:
        raise ValueError("APIFOOTBALL_API_KEY environment variable is not set.")
    return api_key


def _get_json(endpoint, params=None):
    """Fetch JSON from an API-Football v3 endpoint."""
    url = f"{BASE_URL}/{endpoint}"
    headers = {"x-apisports-key": _get_api_key()}
    response = requests.get(url, headers=headers, params=params, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    data = response.json()
    if data.get("errors"):
        raise RuntimeError(f"API-Football error: {data['errors']}")
    return data


def _extract_team_id(team):
    """Extract numeric API-Football team ID from a team dict, object, URL, or ID string."""
    if isinstance(team, dict):
        raw = team.get("url") or team.get("id") or ""
    elif hasattr(team, "url"):
        raw = team.url or ""
    else:
        raw = str(team or "")

    match = re.search(r"/team/(\d+)", str(raw))
    if match:
        return match.group(1)
    if str(raw).strip().isdigit():
        return str(raw).strip()
    return None


def _parse_fixture_datetime(fixture):
    """Parse fixture kickoff time into a UTC-aware datetime."""
    date_str = (fixture.get("date") or "").strip()
    if date_str:
        try:
            dt = datetime.fromisoformat(date_str.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            pass

    ts = fixture.get("timestamp")
    if ts is not None:
        try:
            return datetime.fromtimestamp(int(ts), tz=timezone.utc)
        except (TypeError, ValueError):
            pass

    return None


def search_teams(query, max_results=10):
    """Search API-Football for teams matching `query`."""
    if not query or not query.strip():
        return []

    data = _get_json("teams", params={"search": query.strip()})
    items = data.get("response") or []

    results = []
    for item in items:
        team = item.get("team") or {}
        team_id = team.get("id")
        name = team.get("name")
        if not team_id or not name:
            continue

        if team.get("national"):
            league = f"National Team ({team.get('country')})" if team.get("country") else "National Team"
        else:
            league = team.get("country") or ""

        results.append({
            "name": name,
            "url": f"https://v3.football.api-sports.io/team/{team_id}",
            "league": league,
            "logo": team.get("logo") or "",
        })
        if len(results) >= max_results:
            break

    return results


def fetch_upcoming_matches_for_team(team, days_ahead=60):
    """Return upcoming matches for a team from API-Football within `days_ahead` days."""
    team_id = _extract_team_id(team)
    if not team_id:
        return []

    data = _get_json("fixtures", params={"team": team_id, "next": 20})
    items = data.get("response") or []

    if isinstance(team, dict):
        original_team_name = team.get("name", "")
    else:
        original_team_name = getattr(team, "name", "")

    now = datetime.now(timezone.utc)
    max_delta = timedelta(days=days_ahead)
    ignored_statuses = {"FT", "AET", "PEN", "PST", "CANC", "ABD", "AWD", "WO"}
    matches = []

    for item in items:
        fixture = item.get("fixture") or {}
        status_short = (fixture.get("status") or {}).get("short") or ""
        if status_short in ignored_statuses:
            continue

        dt = _parse_fixture_datetime(fixture)
        if not dt:
            continue
        delta = dt - now
        if not (timedelta(0) <= delta <= max_delta):
            continue

        teams_info = item.get("teams") or {}
        league_info = item.get("league") or {}
        fixture_id = fixture.get("id")

        matches.append({
            "match_id": f"apifootball:{fixture_id}" if fixture_id is not None else None,
            "home": (teams_info.get("home") or {}).get("name") or "",
            "away": (teams_info.get("away") or {}).get("name") or "",
            "league": league_info.get("name") or "",
            "datetime": dt,
            "url": "",
            "team_id": team_id,
            "team_name": original_team_name,
        })

    matches.sort(key=lambda m: m["datetime"])
    return matches
