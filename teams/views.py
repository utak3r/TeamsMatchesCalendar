from django.shortcuts import render, redirect, get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST
from .utils import cookie_storage
from .forms import TeamSearchForm
from .utils.data_provider import search_teams, fetch_upcoming_matches_for_team, deduplicate_matches
from .utils.google_calendar import create_events_for_matches, ensure_credentials_for_user
from django.contrib import messages
import datetime
from django.utils import timezone

def team_list(request):
    teams = cookie_storage.get_teams(request)
    # Sort by name
    teams.sort(key=lambda x: x['name'])
    form = TeamSearchForm()
    return render(request, 'teams/team_list.html', {'teams': teams, 'form': form})

@require_POST
def tm_search(request):
    form = TeamSearchForm(request.POST)
    if not form.is_valid():
        return redirect('teams:list')
    q = form.cleaned_data['q']
    # search_teams returns a list of dicts:
    # [{'name':..., 'url':..., 'league':..., 'logo':...}, ...]
    results = search_teams(q)
    return render(request, 'teams/search_results.html', {'results': results, 'q': q})

@require_POST
def add_team_from_tm(request):
    # params from the add button on search_results: url, name, league, logo
    name = request.POST.get('name')
    url = request.POST.get('url')
    league = request.POST.get('league', '')
    logo = request.POST.get('logo', '')
    if not name:
        messages.error(request, 'Brak nazwy drużyny.')
        return redirect('teams:team_list')
    
    teams = cookie_storage.get_teams(request)
    new_team, created = cookie_storage.add_team(teams, name, url or '', league, logo)
    
    if created:
        messages.success(request, f'Dodano drużynę {new_team["name"]}')
    else:
        messages.info(request, f'Drużyna {new_team["name"]} już istnieje.')
        
    response = redirect('teams:team_list')
    cookie_storage.save_teams(response, teams)
    return response

def upcoming_matches(request):
    teams = cookie_storage.get_teams(request)
    matches = []
    for team in teams:
        try:
            team_matches = fetch_upcoming_matches_for_team(team)
            matches.extend(team_matches)
        except Exception as e:
            # log; continue
            print(f"Error fetching for {team}: {e}")
    # Each match dict should contain at least: 'home','away','datetime'(timezone-aware), 'url','team'...
    matches = sorted(deduplicate_matches(matches), key=lambda m: m['datetime'])
    calendar_id = request.COOKIES.get('calendar_id', '')
    return render(request, 'teams/upcoming_matches.html', {'matches': matches, 'calendar_id': calendar_id})

@require_POST
def add_matches_to_calendar(request):
    # This view will:
    # 1) ensure user has OAuth credentials (redirect to consent if needed)
    # 2) create events for the posted matches
    # For demo we'll accept a JSON payload with matches; in practice use server-side fetching / session flows.

    # Example: we'll fetch upcoming matches server-side and create events for them.
    teams = cookie_storage.get_teams(request)
    matches = []
    for team in teams:
        try:
            matches.extend(fetch_upcoming_matches_for_team(team))
        except Exception:
            pass
    matches = sorted(deduplicate_matches(matches), key=lambda m: m['datetime'])

    # Ensure credentials: this function should check for token in session and if not, return redirect URL
    creds_flow = ensure_credentials_for_user(request)
    if creds_flow.get('redirect'):
        return creds_flow['redirect']  # HttpResponseRedirect to Google consent

    credentials = creds_flow['credentials']
    
    calendar_id = request.POST.get('calendar_id')
    # If user provided an ID, use it. If empty string or None, fallback to 'primary' in the util function,
    # but here we just pass what we got or empty string.
    # Actually, let's clean it up.
    if not calendar_id:
        calendar_id = 'primary'
        
    created_events = create_events_for_matches(credentials, matches, calendar_id=calendar_id)
    
    messages.success(request, f'Added {len(created_events)} events to Google Calendar ({calendar_id}).')
    response = redirect('teams:upcoming')
    
    # Store the user's input in a cookie. If they used the default 'primary' by leaving it empty,
    # we might want to store empty string so the input remains empty next time?
    # Or store 'primary' if they explicitly typed it?
    # The requirement says "if user won't enter any calendar, then main default calendar should be used".
    # And "this Calendar ID should be stored in a cookie".
    # If they entered nothing, let's store nothing (or whatever they sent).
    user_input_calendar_id = request.POST.get('calendar_id', '')
    response.set_cookie('calendar_id', user_input_calendar_id, max_age=365*24*60*60)
    
    return response

@require_POST
def remove_team(request, team_id):
    teams = cookie_storage.get_teams(request)
    # Find team name for message (optional)
    team_name = "Unknown"
    for t in teams:
        if t.get('id') == team_id:
            team_name = t.get('name')
            break
            
    teams = cookie_storage.remove_team_by_id(teams, team_id)
    
    messages.success(request, f'Removed team {team_name}.')
    response = redirect('teams:team_list')
    cookie_storage.save_teams(response, teams)
    return response
