from django.test import SimpleTestCase
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, Mock
import requests

class utils(SimpleTestCase):

    def test_process_datetime(self):
        from teams.utils.transfermarkt import process_datetime
        
        date_str = 'Sun 19/10/25'
        time_str = '2:45 PM'
        # CEST is UTC+2
        expected = datetime(2025, 10, 19, 12, 45, tzinfo=timezone.utc)
        self.assertEqual(process_datetime(date_str, time_str), expected)

        date_str = 'Sat 25/10/25'
        time_str = '5:30 PM'
        # CEST is UTC+2
        expected = datetime(2025, 10, 25, 15, 30, tzinfo=timezone.utc)
        self.assertEqual(process_datetime(date_str, time_str), expected)

        date_str = 'Thu 30/10/25'
        time_str = '9:00 PM'
        # On last Sunday of October, which is October 26th, it becomes
        # CET (UTC+1)
        expected = datetime(2025, 10, 30, 20, 00, tzinfo=timezone.utc)
        self.assertEqual(process_datetime(date_str, time_str), expected)


        date_str = 'Mon 03/11/25'
        time_str = '6:00 PM'
        # CET (UTC+1)
        expected = datetime(2025, 11, 3, 17, 0, tzinfo=timezone.utc)
        self.assertEqual(process_datetime(date_str, time_str), expected)

        date_str = 'Sun 09/11/25'
        time_str = '5:30 PM'
        # CET (UTC+1)
        expected = datetime(2025, 11, 9, 16, 30, tzinfo=timezone.utc)
        self.assertEqual(process_datetime(date_str, time_str), expected)


class TheSportsDBTests(SimpleTestCase):

    @patch('teams.utils.thesportsdb.requests.get')
    def test_search_teams_filters_soccer_and_maps_fields(self, mock_get):
        from teams.utils.thesportsdb import search_teams

        mock_resp = Mock()
        mock_resp.json.return_value = {
            'teams': [
                {
                    'idTeam': '135302',
                    'strTeam': 'Pogoń Szczecin',
                    'strSport': 'Soccer',
                    'strLeague': 'Polish Ekstraklasa',
                    'strBadge': 'https://example.com/pogon.png',
                },
                {
                    'idTeam': '999999',
                    'strTeam': 'Pogoń Basketball',
                    'strSport': 'Basketball',
                    'strLeague': 'PLK',
                    'strBadge': 'https://example.com/basket.png',
                },
            ]
        }
        mock_get.return_value = mock_resp

        results = search_teams('Pogon')

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0], {
            'name': 'Pogoń Szczecin',
            'url': 'https://www.thesportsdb.com/team/135302',
            'league': 'Polish Ekstraklasa',
            'logo': 'https://example.com/pogon.png',
        })
        mock_resp.raise_for_status.assert_called_once()

    @patch('teams.utils.thesportsdb.requests.get')
    def test_search_teams_handles_empty_or_null_results(self, mock_get):
        from teams.utils.thesportsdb import search_teams

        self.assertEqual(search_teams('   '), [])
        mock_get.assert_not_called()

        mock_resp = Mock()
        mock_resp.json.return_value = {'teams': None}
        mock_get.return_value = mock_resp
        self.assertEqual(search_teams('UnknownTeam'), [])

    @patch('teams.utils.thesportsdb.requests.get')
    def test_search_teams_raises_on_http_error(self, mock_get):
        from teams.utils.thesportsdb import search_teams

        mock_resp = Mock()
        mock_resp.raise_for_status.side_effect = requests.HTTPError('500 Server Error')
        mock_get.return_value = mock_resp

        with self.assertRaises(requests.HTTPError):
            search_teams('Barcelona')

    @patch('teams.utils.thesportsdb.time.sleep')
    @patch('teams.utils.thesportsdb.requests.get')
    def test_search_teams_retries_on_429(self, mock_get, mock_sleep):
        from teams.utils.thesportsdb import search_teams

        resp_429 = Mock(status_code=429, headers={'Retry-After': '1'})
        resp_200 = Mock(status_code=200)
        resp_200.json.return_value = {
            'teams': [{
                'idTeam': '133901',
                'strTeam': 'Poland',
                'strSport': 'Soccer',
                'strLeague': 'UEFA Nations League',
                'strBadge': '',
            }]
        }
        mock_get.side_effect = [resp_429, resp_200]

        results = search_teams('Poland')
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]['name'], 'Poland')
        mock_sleep.assert_called_once_with(1.0)


class APIFootballTests(SimpleTestCase):

    @patch.dict('os.environ', {'APIFOOTBALL_API_KEY': 'test-key'})
    @patch('teams.utils.apifootball.requests.get')
    def test_search_teams_maps_club_and_national_teams(self, mock_get):
        from teams.utils.apifootball import search_teams

        mock_resp = Mock()
        mock_resp.json.return_value = {
            'errors': [],
            'response': [
                {
                    'team': {
                        'id': 33,
                        'name': 'Manchester United',
                        'country': 'England',
                        'national': False,
                        'logo': 'https://media.api-sports.io/football/teams/33.png',
                    }
                },
                {
                    'team': {
                        'id': 24,
                        'name': 'Poland',
                        'country': 'Poland',
                        'national': True,
                        'logo': 'https://media.api-sports.io/football/teams/24.png',
                    }
                },
            ],
        }
        mock_get.return_value = mock_resp

        results = search_teams('test')
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0], {
            'name': 'Manchester United',
            'url': 'https://v3.football.api-sports.io/team/33',
            'league': 'England',
            'logo': 'https://media.api-sports.io/football/teams/33.png',
        })
        self.assertEqual(results[1]['league'], 'National Team (Poland)')
        mock_get.assert_called_once()
        self.assertEqual(mock_get.call_args.kwargs['headers'], {'x-apisports-key': 'test-key'})

    @patch.dict('os.environ', {'APIFOOTBALL_API_KEY': ''})
    def test_search_teams_missing_api_key_raises(self):
        from teams.utils.apifootball import search_teams

        with self.assertRaises(ValueError):
            search_teams('Poland')

    @patch.dict('os.environ', {'APIFOOTBALL_API_KEY': 'test-key'})
    @patch('teams.utils.apifootball.requests.get')
    def test_search_teams_api_errors_field_raises(self, mock_get):
        from teams.utils.apifootball import search_teams

        mock_resp = Mock()
        mock_resp.json.return_value = {'errors': {'token': 'Error/Missing application key'}, 'response': []}
        mock_get.return_value = mock_resp

        with self.assertRaises(RuntimeError):
            search_teams('Poland')

    @patch.dict('os.environ', {'APIFOOTBALL_API_KEY': 'test-key'})
    @patch('teams.utils.apifootball.requests.get')
    def test_fetch_upcoming_matches_filters_range_and_status(self, mock_get):
        from teams.utils.apifootball import fetch_upcoming_matches_for_team

        now = datetime.now(timezone.utc)
        in_range = (now + timedelta(days=10)).replace(microsecond=0)
        too_far = (now + timedelta(days=75)).replace(microsecond=0)

        mock_resp = Mock()
        mock_resp.json.return_value = {
            'errors': [],
            'response': [
                {
                    'fixture': {
                        'id': 1001,
                        'date': in_range.isoformat(),
                        'status': {'short': 'NS'},
                    },
                    'league': {'name': 'Ekstraklasa'},
                    'teams': {
                        'home': {'name': 'Pogon Szczecin'},
                        'away': {'name': 'Legia Warszawa'},
                    },
                },
                {
                    'fixture': {
                        'id': 1002,
                        'date': in_range.isoformat(),
                        'status': {'short': 'PST'},
                    },
                    'league': {'name': 'Ekstraklasa'},
                    'teams': {
                        'home': {'name': 'Pogon Szczecin'},
                        'away': {'name': 'Postponed FC'},
                    },
                },
                {
                    'fixture': {
                        'id': 1003,
                        'date': too_far.isoformat(),
                        'status': {'short': 'NS'},
                    },
                    'league': {'name': 'Ekstraklasa'},
                    'teams': {
                        'home': {'name': 'Pogon Szczecin'},
                        'away': {'name': 'Far FC'},
                    },
                },
            ],
        }
        mock_get.return_value = mock_resp

        matches = fetch_upcoming_matches_for_team({
            'name': 'Pogon Szczecin',
            'url': 'https://v3.football.api-sports.io/team/340',
        })
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['home'], 'Pogon Szczecin')
        self.assertEqual(matches[0]['away'], 'Legia Warszawa')
        self.assertEqual(matches[0]['league'], 'Ekstraklasa')
        self.assertEqual(matches[0]['datetime'], in_range)
        self.assertEqual(matches[0]['team_id'], '340')

    @patch('teams.utils.apifootball.requests.get')
    def test_fetch_upcoming_matches_invalid_url_returns_empty(self, mock_get):
        from teams.utils.apifootball import fetch_upcoming_matches_for_team

        self.assertEqual(
            fetch_upcoming_matches_for_team({'name': 'Poland', 'url': 'https://www.transfermarkt.com/polen/startseite/verein/3442'}),
            [],
        )
        self.assertEqual(fetch_upcoming_matches_for_team({'name': 'Empty', 'url': ''}), [])
        mock_get.assert_not_called()


class DataProviderTests(SimpleTestCase):

    @patch.dict('os.environ', {'DATA_PROVIDER': 'TransferMarkt'})
    @patch('teams.utils.transfermarkt.fetch_upcoming_matches_for_team', return_value=[{'home': 'A'}])
    @patch('teams.utils.transfermarkt.search_transfermarkt', return_value=[{'name': 'Pogon'}])
    def test_selects_transfermarkt_provider(self, mock_search, mock_fetch):
        from teams.utils.data_provider import search_teams, fetch_upcoming_matches_for_team

        self.assertEqual(search_teams('Pogon'), [{'name': 'Pogon'}])
        self.assertEqual(fetch_upcoming_matches_for_team({'url': 'x'}), [{'home': 'A'}])
        mock_search.assert_called_once_with('Pogon')
        mock_fetch.assert_called_once_with({'url': 'x'})

    @patch.dict('os.environ', {'DATA_PROVIDER': 'TheSportsDB'})
    @patch('teams.utils.thesportsdb.fetch_upcoming_matches_for_team', return_value=[{'home': 'B'}])
    @patch('teams.utils.thesportsdb.search_teams', return_value=[{'name': 'Barcelona'}])
    def test_selects_thesportsdb_provider(self, mock_search, mock_fetch):
        from teams.utils.data_provider import search_teams, fetch_upcoming_matches_for_team

        self.assertEqual(search_teams('Barcelona'), [{'name': 'Barcelona'}])
        self.assertEqual(fetch_upcoming_matches_for_team({'url': 'y'}), [{'home': 'B'}])
        mock_search.assert_called_once_with('Barcelona')
        mock_fetch.assert_called_once_with({'url': 'y'})

    @patch.dict('os.environ', {'DATA_PROVIDER': 'API-Football'})
    @patch('teams.utils.apifootball.fetch_upcoming_matches_for_team', return_value=[{'home': 'C'}])
    @patch('teams.utils.apifootball.search_teams', return_value=[{'name': 'Arsenal'}])
    def test_selects_apifootball_provider(self, mock_search, mock_fetch):
        from teams.utils.data_provider import search_teams, fetch_upcoming_matches_for_team

        self.assertEqual(search_teams('Arsenal'), [{'name': 'Arsenal'}])
        self.assertEqual(fetch_upcoming_matches_for_team({'url': 'z'}), [{'home': 'C'}])
        mock_search.assert_called_once_with('Arsenal')
        mock_fetch.assert_called_once_with({'url': 'z'})

    @patch.dict('os.environ', {}, clear=False)
    @patch('teams.utils.thesportsdb.search_teams', return_value=[])
    def test_defaults_to_thesportsdb_when_unset(self, mock_search):
        import os
        from teams.utils.data_provider import search_teams

        os.environ.pop('DATA_PROVIDER', None)
        self.assertEqual(search_teams('Poland'), [])
        mock_search.assert_called_once_with('Poland')

    @patch.dict('os.environ', {'DATA_PROVIDER': 'UnknownSource'})
    def test_invalid_provider_raises_value_error(self):
        from teams.utils.data_provider import search_teams

        with self.assertRaises(ValueError):
            search_teams('Poland')

    @patch('teams.utils.thesportsdb.requests.get')
    def test_fetch_upcoming_matches_for_team_happy_path_and_filtering(self, mock_get):
        from teams.utils.thesportsdb import fetch_upcoming_matches_for_team

        now = datetime.now(timezone.utc)
        in_range = (now + timedelta(days=2)).replace(microsecond=0)
        past_event = (now - timedelta(hours=2)).replace(microsecond=0)
        too_far = (now + timedelta(days=45)).replace(microsecond=0)

        mock_resp = Mock()
        mock_resp.json.return_value = {
            'events': [
                {
                    'idEvent': '101',
                    'strHomeTeam': 'Romania',
                    'strAwayTeam': 'Poland',
                    'strLeague': 'UEFA Nations League',
                    'strTimestamp': in_range.strftime('%Y-%m-%dT%H:%M:%S'),
                },
                {
                    'idEvent': '102',
                    'strHomeTeam': 'Poland',
                    'strAwayTeam': 'Old Opponent',
                    'strLeague': 'UEFA Nations League',
                    'strTimestamp': past_event.strftime('%Y-%m-%dT%H:%M:%S'),
                },
                {
                    'idEvent': '103',
                    'strHomeTeam': 'Poland',
                    'strAwayTeam': 'Far Opponent',
                    'strLeague': 'Friendly',
                    'dateEvent': too_far.strftime('%Y-%m-%d'),
                    'strTime': too_far.strftime('%H:%M:%S'),
                },
            ]
        }
        mock_get.return_value = mock_resp

        matches = fetch_upcoming_matches_for_team({
            'name': 'Poland',
            'url': 'https://www.thesportsdb.com/team/133901',
        })

        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['home'], 'Romania')
        self.assertEqual(matches[0]['away'], 'Poland')
        self.assertEqual(matches[0]['league'], 'UEFA Nations League')
        self.assertEqual(matches[0]['datetime'], in_range)
        self.assertEqual(matches[0]['url'], 'https://www.thesportsdb.com/event/101')
        self.assertEqual(matches[0]['team_id'], '133901')
        self.assertEqual(matches[0]['team_name'], 'Poland')

    @patch('teams.utils.thesportsdb.requests.get')
    def test_fetch_upcoming_matches_fallback_date_time_and_invalid_url(self, mock_get):
        from teams.utils.thesportsdb import fetch_upcoming_matches_for_team

        # Invalid/legacy URL without /team/<id> returns [] without calling API
        self.assertEqual(
            fetch_upcoming_matches_for_team({'name': 'Poland', 'url': 'https://www.transfermarkt.com/polen/startseite/verein/3442'}),
            [],
        )
        mock_get.assert_not_called()

        # Fallback to dateEvent + strTime when strTimestamp is missing
        in_range = (datetime.now(timezone.utc) + timedelta(days=1)).replace(second=0, microsecond=0)
        mock_resp = Mock()
        mock_resp.json.return_value = {
            'events': [
                {
                    'idEvent': '202',
                    'strHomeTeam': 'Barcelona',
                    'strAwayTeam': 'Villarreal',
                    'strLeague': 'Spanish La Liga',
                    'dateEvent': in_range.strftime('%Y-%m-%d'),
                    'strTime': in_range.strftime('%H:%M:%S'),
                },
                {
                    'idEvent': '203',
                    'strHomeTeam': 'Barcelona',
                    'strAwayTeam': 'No Time FC',
                    'strLeague': 'Spanish La Liga',
                    'dateEvent': in_range.strftime('%Y-%m-%d'),
                    'strTime': '',
                },
            ]
        }
        mock_get.return_value = mock_resp

        matches = fetch_upcoming_matches_for_team('https://www.thesportsdb.com/team/133739')
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['datetime'], in_range)
        self.assertEqual(matches[0]['match_id'], 'thesportsdb:202')


class MatchDeduplicationTests(SimpleTestCase):

    def test_deduplicate_matches_by_match_id_with_different_team_names(self):
        from teams.utils.data_provider import deduplicate_matches

        dt = datetime(2026, 4, 15, 19, 0, tzinfo=timezone.utc)
        matches = [
            {
                'match_id': 'transfermarkt:4123456',
                'home': 'Arsenal FC',
                'away': 'Real Madrid',
                'datetime': dt,
                'url': 'https://www.transfermarkt.com/arsenal-fc_real-madrid/index/spielbericht/4123456',
            },
            {
                'match_id': 'transfermarkt:4123456',
                'home': 'Arsenal',
                'away': 'Real Madrid',
                'datetime': dt,
                'url': 'https://www.transfermarkt.com/arsenal_real-madrid/index/spielbericht/4123456',
            },
            {
                'match_id': 'transfermarkt:9999999',
                'home': 'Arsenal FC',
                'away': 'Chelsea FC',
                'datetime': dt + timedelta(days=3),
                'url': 'https://www.transfermarkt.com/spielbericht/index/spielbericht/9999999',
            },
        ]

        result = deduplicate_matches(matches)
        self.assertEqual(len(result), 2)
        self.assertEqual(result[0]['match_id'], 'transfermarkt:4123456')
        self.assertEqual(result[1]['match_id'], 'transfermarkt:9999999')

    def test_deduplicate_matches_fallbacks_and_empty(self):
        from teams.utils.data_provider import deduplicate_matches

        self.assertEqual(deduplicate_matches([]), [])

        dt = datetime(2026, 4, 15, 19, 0, tzinfo=timezone.utc)
        matches = [
            {'home': 'A', 'away': 'B', 'datetime': dt, 'url': 'https://example.com/m/1'},
            {'home': 'A FC', 'away': 'B', 'datetime': dt, 'url': 'https://example.com/m/1'},
            {'home': 'C', 'away': 'D', 'datetime': dt, 'url': ''},
            {'home': 'C', 'away': 'D', 'datetime': dt, 'url': ''},
        ]
        result = deduplicate_matches(matches)
        self.assertEqual(len(result), 2)

    @patch('teams.utils.transfermarkt._safe_get')
    def test_transfermarkt_extracts_match_id(self, mock_get):
        from teams.utils.transfermarkt import fetch_upcoming_matches_for_team

        future = datetime.now(timezone.utc) + timedelta(days=5)
        date_str = future.strftime('Wed %d/%m/%y')
        mock_get.return_value = f"""
        <html><body>
          <div class="data-header__headline-container"><h1>Arsenal FC</h1></div>
          <div class="responsive-table">
            <table><tbody>
              <tr><td><img title="Champions League"/></td></tr>
              <tr>
                <td>QF</td>
                <td>{date_str}</td>
                <td>8:00 PM</td>
                <td>H</td>
                <td>1</td>
                <td><img></td>
                <td><a href="/real-madrid/verein/418">Real Madrid</a></td>
                <td>4-3-3</td>
                <td>-</td>
                <td><a title="Match preview" href="/arsenal-fc_real-madrid/index/spielbericht/4123456">-:-</a></td>
              </tr>
            </tbody></table>
          </div>
        </body></html>
        """

        matches = fetch_upcoming_matches_for_team({
            'name': 'Arsenal FC',
            'url': 'https://www.transfermarkt.com/fc-arsenal/startseite/verein/11',
        })
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['match_id'], 'transfermarkt:4123456')

    @patch.dict('os.environ', {'APIFOOTBALL_API_KEY': 'test-key'})
    @patch('teams.utils.apifootball.requests.get')
    def test_apifootball_sets_match_id(self, mock_get):
        from teams.utils.apifootball import fetch_upcoming_matches_for_team

        in_range = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0)
        mock_resp = Mock()
        mock_resp.json.return_value = {
            'errors': [],
            'response': [{
                'fixture': {'id': 55501, 'date': in_range.isoformat(), 'status': {'short': 'NS'}},
                'league': {'name': 'UCL'},
                'teams': {'home': {'name': 'Arsenal'}, 'away': {'name': 'Real Madrid'}},
            }],
        }
        mock_get.return_value = mock_resp

        matches = fetch_upcoming_matches_for_team({
            'name': 'Arsenal',
            'url': 'https://v3.football.api-sports.io/team/42',
        })
        self.assertEqual(len(matches), 1)
        self.assertEqual(matches[0]['match_id'], 'apifootball:55501')


class GoogleCalendarDeduplicationTests(SimpleTestCase):

    @patch('teams.utils.google_calendar.build')
    def test_deduplicates_same_batch_by_match_id_and_stores_extended_property(self, mock_build):
        from teams.utils.google_calendar import create_events_for_matches

        service = Mock()
        events_api = service.events.return_value
        events_api.list.return_value.execute.return_value = {'items': []}
        events_api.insert.return_value.execute.return_value = {'id': 'gcal-1'}
        mock_build.return_value = service

        dt = datetime(2026, 4, 15, 19, 0, tzinfo=timezone.utc)
        matches = [
            {
                'match_id': 'transfermarkt:4123456',
                'home': 'Arsenal FC',
                'away': 'Real Madrid',
                'league': 'Champions League',
                'datetime': dt,
                'url': 'https://www.transfermarkt.com/spielbericht/index/spielbericht/4123456',
            },
            {
                'match_id': 'transfermarkt:4123456',
                'home': 'Arsenal',
                'away': 'Real Madrid',
                'league': 'Champions League',
                'datetime': dt,
                'url': 'https://www.transfermarkt.com/spielbericht/index/spielbericht/4123456',
            },
        ]

        result = create_events_for_matches(Mock(), matches, calendar_id='primary')

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['action'], 'created')
        events_api.insert.assert_called_once()
        inserted_body = events_api.insert.call_args.kwargs['body']
        self.assertEqual(
            inserted_body['extendedProperties'],
            {'private': {'match_id': 'transfermarkt:4123456'}},
        )

    @patch('teams.utils.google_calendar.build')
    def test_matches_existing_calendar_event_by_match_id_despite_different_summary(self, mock_build):
        from teams.utils.google_calendar import create_events_for_matches

        dt = datetime(2026, 4, 15, 19, 0, tzinfo=timezone.utc)
        service = Mock()
        events_api = service.events.return_value
        events_api.list.return_value.execute.return_value = {
            'items': [{
                'id': 'gcal-existing',
                'summary': 'Arsenal FC - Real Madrid',
                'start': {'dateTime': dt.isoformat()},
                'end': {'dateTime': (dt + timedelta(hours=2)).isoformat()},
                'extendedProperties': {'private': {'match_id': 'transfermarkt:4123456'}},
            }]
        }
        mock_build.return_value = service

        matches = [{
            'match_id': 'transfermarkt:4123456',
            'home': 'Arsenal',
            'away': 'Real Madrid',
            'league': 'Champions League',
            'datetime': dt,
            'url': 'https://www.transfermarkt.com/spielbericht/index/spielbericht/4123456',
        }]

        result = create_events_for_matches(Mock(), matches, calendar_id='primary')

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['action'], 'skipped')
        events_api.insert.assert_not_called()
        events_api.update.assert_not_called()
        events_api.list.assert_called_once_with(
            calendarId='primary',
            privateExtendedProperty='match_id=transfermarkt:4123456',
            singleEvents=True,
        )

    @patch('teams.utils.google_calendar.build')
    def test_updates_existing_event_matched_by_match_id_when_time_changes(self, mock_build):
        from teams.utils.google_calendar import create_events_for_matches

        old_dt = datetime(2026, 4, 15, 19, 0, tzinfo=timezone.utc)
        new_dt = datetime(2026, 4, 16, 20, 0, tzinfo=timezone.utc)
        service = Mock()
        events_api = service.events.return_value
        events_api.list.return_value.execute.return_value = {
            'items': [{
                'id': 'gcal-existing',
                'summary': 'Arsenal FC - Real Madrid',
                'start': {'dateTime': old_dt.isoformat()},
                'end': {'dateTime': (old_dt + timedelta(hours=2)).isoformat()},
            }]
        }
        events_api.update.return_value.execute.return_value = {'id': 'gcal-existing'}
        mock_build.return_value = service

        matches = [{
            'match_id': 'transfermarkt:4123456',
            'home': 'Arsenal',
            'away': 'Real Madrid',
            'league': 'Champions League',
            'datetime': new_dt,
            'url': 'https://www.transfermarkt.com/spielbericht/index/spielbericht/4123456',
        }]

        result = create_events_for_matches(Mock(), matches, calendar_id='primary')

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['action'], 'updated')
        events_api.insert.assert_not_called()
        events_api.update.assert_called_once()
        updated_body = events_api.update.call_args.kwargs['body']
        self.assertEqual(updated_body['start'], {'dateTime': new_dt.isoformat()})

    @patch('teams.utils.google_calendar.build')
    def test_falls_back_to_summary_for_legacy_events_and_skips_missing_datetime(self, mock_build):
        from teams.utils.google_calendar import create_events_for_matches

        dt = datetime(2026, 4, 15, 19, 0, tzinfo=timezone.utc)
        service = Mock()
        events_api = service.events.return_value
        # First call (privateExtendedProperty) returns empty; second call (summary) returns legacy event
        events_api.list.return_value.execute.side_effect = [
            {'items': []},
            {'items': [{
                'id': 'gcal-legacy',
                'summary': 'Arsenal FC - Real Madrid',
                'start': {'dateTime': dt.isoformat()},
            }]},
        ]
        mock_build.return_value = service

        matches = [
            {'match_id': 'transfermarkt:1', 'home': 'No Date', 'away': 'FC', 'datetime': None},
            {
                'match_id': 'transfermarkt:4123456',
                'home': 'Arsenal FC',
                'away': 'Real Madrid',
                'league': 'Champions League',
                'datetime': dt,
                'url': '',
            },
        ]

        result = create_events_for_matches(Mock(), matches, calendar_id='primary')

        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]['action'], 'skipped')
        events_api.insert.assert_not_called()
