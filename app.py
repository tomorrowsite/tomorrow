import math
import os
import re
import time
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

import requests
from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

API_KEY = os.getenv('SPORTSDB_API_KEY', '123').strip() or '123'
API_BASE = f'https://www.thesportsdb.com/api/v1/json/{API_KEY}'
HTTP_TIMEOUT = float(os.getenv('HTTP_TIMEOUT', '12'))
CACHE_TTL_SECONDS = int(os.getenv('CACHE_TTL_SECONDS', '1800'))
DEFAULT_BET_URL = os.getenv('BETTING_REDIRECT_URL', 'https://www.google.com/search?q=betting')

CACHE: Dict[str, Tuple[float, Any]] = {}

# Relevant countries first, but we still keep the full API list.
COUNTRY_PRIORITY = [
    'England', 'Germany', 'France', 'Italy', 'Spain', 'Netherlands', 'Portugal', 'Turkey',
    'Kenya', 'South Africa', 'Egypt', 'Brazil', 'Argentina'
]

# Top-league hints to keep the first page direct and club-focused.
LEAGUE_HINTS = {
    'England': ['English Premier League', 'EFL Championship', 'English League One'],
    'Germany': ['German Bundesliga', '2. Bundesliga'],
    'France': ['French Ligue 1', 'French Ligue 2'],
    'Italy': ['Italian Serie A', 'Italian Serie B'],
    'Spain': ['Spanish La Liga', 'Spanish Segunda División'],
    'Netherlands': ['Dutch Eredivisie'],
    'Portugal': ['Portuguese Primeira Liga'],
    'Turkey': ['Turkish Süper Lig'],
    'Kenya': ['Kenya Premier League'],
    'South Africa': ['South African Premier Division'],
    'Egypt': ['Egyptian Premier League'],
}

FALLBACK_COUNTRIES = COUNTRY_PRIORITY[:]
FALLBACK_LEAGUES = {
    'England': [{'idLeague': '4328', 'strLeague': 'English Premier League', 'strSeason': '2025-2026', 'strCountry': 'England'}],
    'Germany': [{'idLeague': '4331', 'strLeague': 'German Bundesliga', 'strSeason': '2025-2026', 'strCountry': 'Germany'}],
    'France': [{'idLeague': '4334', 'strLeague': 'French Ligue 1', 'strSeason': '2025-2026', 'strCountry': 'France'}],
    'Italy': [{'idLeague': '4332', 'strLeague': 'Italian Serie A', 'strSeason': '2025-2026', 'strCountry': 'Italy'}],
    'Spain': [{'idLeague': '4335', 'strLeague': 'Spanish La Liga', 'strSeason': '2025-2026', 'strCountry': 'Spain'}],
    'Netherlands': [{'idLeague': '4337', 'strLeague': 'Dutch Eredivisie', 'strSeason': '2025-2026', 'strCountry': 'Netherlands'}],
    'Portugal': [{'idLeague': '4344', 'strLeague': 'Portuguese Primeira Liga', 'strSeason': '2025-2026', 'strCountry': 'Portugal'}],
    'Turkey': [{'idLeague': '4338', 'strLeague': 'Turkish Süper Lig', 'strSeason': '2025-2026', 'strCountry': 'Turkey'}],
    'Kenya': [{'idLeague': '2681', 'strLeague': 'Kenya Premier League', 'strSeason': '2025', 'strCountry': 'Kenya'}],
}

FALLBACK_FIXTURES = {
    '4328': [
        {'idEvent': 'eng1', 'dateEvent': '2026-04-12', 'strEvent': 'Arsenal vs Chelsea', 'strHomeTeam': 'Arsenal', 'strAwayTeam': 'Chelsea', 'strLeague': 'English Premier League'},
        {'idEvent': 'eng2', 'dateEvent': '2026-04-13', 'strEvent': 'Liverpool vs Tottenham', 'strHomeTeam': 'Liverpool', 'strAwayTeam': 'Tottenham', 'strLeague': 'English Premier League'},
    ],
    '4331': [
        {'idEvent': 'ger1', 'dateEvent': '2026-04-12', 'strEvent': 'Bayern Munich vs Borussia Dortmund', 'strHomeTeam': 'Bayern Munich', 'strAwayTeam': 'Borussia Dortmund', 'strLeague': 'German Bundesliga'},
        {'idEvent': 'ger2', 'dateEvent': '2026-04-13', 'strEvent': 'RB Leipzig vs Bayer Leverkusen', 'strHomeTeam': 'RB Leipzig', 'strAwayTeam': 'Bayer Leverkusen', 'strLeague': 'German Bundesliga'},
    ],
    '4334': [
        {'idEvent': 'fra1', 'dateEvent': '2026-04-12', 'strEvent': 'PSG vs Marseille', 'strHomeTeam': 'PSG', 'strAwayTeam': 'Marseille', 'strLeague': 'French Ligue 1'},
    ],
}

FALLBACK_HISTORY = {
    '4328': [
        {'strHomeTeam': 'Arsenal', 'strAwayTeam': 'Chelsea', 'intHomeScore': '2', 'intAwayScore': '1'},
        {'strHomeTeam': 'Liverpool', 'strAwayTeam': 'Tottenham', 'intHomeScore': '3', 'intAwayScore': '1'},
        {'strHomeTeam': 'Arsenal', 'strAwayTeam': 'Liverpool', 'intHomeScore': '1', 'intAwayScore': '1'},
        {'strHomeTeam': 'Chelsea', 'strAwayTeam': 'Tottenham', 'intHomeScore': '0', 'intAwayScore': '2'},
    ],
    '4331': [
        {'strHomeTeam': 'Bayern Munich', 'strAwayTeam': 'Borussia Dortmund', 'intHomeScore': '2', 'intAwayScore': '0'},
        {'strHomeTeam': 'RB Leipzig', 'strAwayTeam': 'Bayer Leverkusen', 'intHomeScore': '1', 'intAwayScore': '2'},
    ],
    '4334': [
        {'strHomeTeam': 'PSG', 'strAwayTeam': 'Marseille', 'intHomeScore': '2', 'intAwayScore': '1'},
    ],
}


def cache_get(key: str):
    item = CACHE.get(key)
    if not item:
        return None
    ts, value = item
    if time.time() - ts > CACHE_TTL_SECONDS:
        CACHE.pop(key, None)
        return None
    return value


def cache_set(key: str, value: Any):
    CACHE[key] = (time.time(), value)


def api_get(path: str, params: Optional[Dict[str, Any]] = None, fallback: Any = None):
    params = params or {}
    key = f'{path}?{tuple(sorted(params.items()))}'
    cached = cache_get(key)
    if cached is not None:
        return cached

    url = f'{API_BASE}/{path.lstrip("/")}'
    try:
        resp = requests.get(url, params=params, timeout=HTTP_TIMEOUT, headers={'Accept': 'application/json'})
        resp.raise_for_status()
        data = resp.json()
        cache_set(key, data)
        return data
    except Exception:
        if fallback is not None:
            return fallback
        raise


def norm(value: Any) -> str:
    return str(value or '').strip()


def lower(value: Any) -> str:
    return norm(value).lower()


def parse_int(value: Any, default: int = 0) -> int:
    try:
        if value in (None, ''):
            return default
        return int(float(value))
    except Exception:
        return default


def parse_float(value: Any, default: float = 0.0) -> float:
    try:
        if value in (None, ''):
            return default
        return float(value)
    except Exception:
        return default


def as_dict(item: Any) -> Dict[str, Any]:
    if isinstance(item, dict):
        return item
    if isinstance(item, str):
        return {'strTeam': item}
    return {}


def slug(value: Any) -> str:
    return re.sub(r'[^a-z0-9]+', '', lower(value))


def uniq_by(items: List[Dict[str, Any]], key_fn):
    seen = set()
    out = []
    for item in items:
        key = key_fn(item)
        if key and key not in seen:
            seen.add(key)
            out.append(item)
    return out


def sort_countries(countries: List[str]) -> List[str]:
    order = {c: i for i, c in enumerate(COUNTRY_PRIORITY)}
    return sorted(set([c for c in countries if c]), key=lambda c: (order.get(c, 999), c.lower()))


def sort_leagues(country: str, leagues: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    hints = LEAGUE_HINTS.get(country, [])
    def score(item):
        name = norm(item.get('strLeague'))
        try:
            idx = hints.index(name)
        except ValueError:
            idx = 999
        return (idx, name.lower())
    return sorted(leagues, key=score)


def get_countries() -> List[str]:
    data = api_get('all_countries.php', fallback={'countries': [{'name_en': c} for c in FALLBACK_COUNTRIES]})
    raw = data.get('countries') or data.get('countrys') or []
    countries = []
    for item in raw:
        name = item.get('name_en') or item.get('name') or item.get('strCountry')
        if name:
            countries.append(norm(name))
    countries = sort_countries(countries)
    return countries or FALLBACK_COUNTRIES[:]


def get_leagues(country: str) -> List[Dict[str, Any]]:
    if not country:
        return []
    data = api_get('search_all_leagues.php', params={'c': country, 's': 'Soccer'}, fallback={'countrys': []})
    raw = data.get('countrys') or data.get('leagues') or []
    leagues = []
    for item in raw:
        if not item:
            continue
        league_id = norm(item.get('idLeague') or item.get('id'))
        name = norm(item.get('strLeague') or item.get('league'))
        if league_id and name:
            leagues.append({
                'idLeague': league_id,
                'strLeague': name,
                'strSeason': norm(item.get('strCurrentSeason') or item.get('strSeason')),
                'strCountry': norm(item.get('strCountry') or country),
                'strSport': norm(item.get('strSport') or 'Soccer'),
            })
    if not leagues:
        leagues = FALLBACK_LEAGUES.get(country, [])
    return sort_leagues(country, leagues)


def get_primary_league(country: str) -> Optional[Dict[str, Any]]:
    leagues = get_leagues(country)
    return leagues[0] if leagues else None


def get_team_list(country: Optional[str] = None, league_name: Optional[str] = None) -> List[Dict[str, Any]]:
    params = {'s': 'Soccer'}
    fallback = {'teams': []}
    if league_name:
        params['l'] = league_name
    elif country:
        params['c'] = country
    data = api_get('search_all_teams.php', params=params, fallback=fallback)
    teams = data.get('teams') or []
    out = []
    for item in teams:
        item = as_dict(item)
        name = norm(item.get('strTeam') or item.get('name') or item.get('team') or item.get('title'))
        if not name:
            continue
        out.append({
            'idTeam': norm(item.get('idTeam') or item.get('id') or slug(name)),
            'name': name,
            'country': norm(item.get('strCountry') or item.get('country') or country or ''),
            'league': norm(item.get('strLeague') or item.get('league') or league_name or ''),
        })
    return uniq_by(out, lambda x: slug(x['name']))


def get_next_fixtures(league_id: str, league_name: str = '', date_value: str = '') -> List[Dict[str, Any]]:
    if date_value:
        data = api_get('eventsday.php', params={'d': date_value, 'l': league_name or league_id}, fallback={'events': FALLBACK_FIXTURES.get(league_id, [])})
        events = data.get('events') or []
    else:
        data = api_get('eventsnextleague.php', params={'id': league_id}, fallback={'events': FALLBACK_FIXTURES.get(league_id, [])})
        events = data.get('events') or []
    return [e for e in events if norm(e.get('strHomeTeam')) and norm(e.get('strAwayTeam'))]


def get_past_fixtures(league_id: str) -> List[Dict[str, Any]]:
    data = api_get('eventspastleague.php', params={'id': league_id}, fallback={'results': FALLBACK_HISTORY.get(league_id, [])})
    events = data.get('results') or data.get('events') or []
    return [e for e in events if norm(e.get('strHomeTeam')) and norm(e.get('strAwayTeam'))]


def get_table(league_id: str) -> List[Dict[str, Any]]:
    data = api_get('lookuptable.php', params={'l': league_id}, fallback={'table': []})
    return data.get('table') or []


def build_team_stats(past_matches: List[Dict[str, Any]]) -> Dict[str, Dict[str, float]]:
    stats: Dict[str, Dict[str, float]] = {}
    for m in past_matches:
        home = norm(m.get('strHomeTeam'))
        away = norm(m.get('strAwayTeam'))
        hs = parse_int(m.get('intHomeScore'), -1)
        aws = parse_int(m.get('intAwayScore'), -1)
        if hs < 0 or aws < 0:
            continue
        for team in (home, away):
            stats.setdefault(team, {'played': 0, 'wins': 0, 'draws': 0, 'losses': 0, 'gf': 0, 'ga': 0, 'home_played': 0, 'away_played': 0, 'home_wins': 0, 'away_wins': 0})
        stats[home]['played'] += 1
        stats[away]['played'] += 1
        stats[home]['home_played'] += 1
        stats[away]['away_played'] += 1
        stats[home]['gf'] += hs
        stats[home]['ga'] += aws
        stats[away]['gf'] += aws
        stats[away]['ga'] += hs
        if hs > aws:
            stats[home]['wins'] += 1
            stats[away]['losses'] += 1
            stats[home]['home_wins'] += 1
        elif hs < aws:
            stats[away]['wins'] += 1
            stats[home]['losses'] += 1
            stats[away]['away_wins'] += 1
        else:
            stats[home]['draws'] += 1
            stats[away]['draws'] += 1
    return stats


def team_form_score(team: str, stats: Dict[str, Dict[str, float]], table: Optional[List[Dict[str, Any]]] = None) -> float:
    s = stats.get(team, {})
    played = max(1, s.get('played', 0))
    points = s.get('wins', 0) * 3 + s.get('draws', 0)
    ppg = points / played
    gd = (s.get('gf', 0) - s.get('ga', 0)) / played
    home_bias = (s.get('home_wins', 0) / max(1, s.get('home_played', 0))) - 0.5 if s.get('home_played', 0) else 0.0
    table_bonus = 0.0
    if table:
        for row in table[:20]:
            row_team = lower(row.get('name') or row.get('strTeam'))
            if row_team == lower(team):
                pos = parse_int(row.get('intRank') or row.get('intPosition'), 50)
                table_bonus = max(0.0, (25 - pos) / 25.0)
                break
    return (ppg * 1.9) + (gd * 0.35) + (home_bias * 0.5) + (table_bonus * 0.9)


def sigmoid(x: float) -> float:
    return 1 / (1 + math.exp(-x))


def clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def normalize_probs(home: float, draw: float, away: float) -> Dict[str, float]:
    total = max(1e-9, home + draw + away)
    return {
        'home': round(home / total, 3),
        'draw': round(draw / total, 3),
        'away': round(away / total, 3),
    }


def poisson_prob(lam: float, k: int) -> float:
    return (lam ** k) * math.exp(-lam) / math.factorial(k)


def most_likely_score(lam_home: float, lam_away: float) -> str:
    best = ('0-0', -1.0)
    for h in range(0, 6):
        for a in range(0, 6):
            p = poisson_prob(lam_home, h) * poisson_prob(lam_away, a)
            if p > best[1]:
                best = (f'{h}-{a}', p)
    return best[0]


def score_line_prediction(home: str, away: str, stats: Dict[str, Dict[str, float]]) -> Dict[str, Any]:
    sh = stats.get(home, {})
    sa = stats.get(away, {})
    home_attack = ((sh.get('gf', 0) / max(1, sh.get('played', 0))) + (sa.get('ga', 0) / max(1, sa.get('played', 0)))) / 2
    away_attack = ((sa.get('gf', 0) / max(1, sa.get('played', 0))) + (sh.get('ga', 0) / max(1, sh.get('played', 0)))) / 2
    lam_home = clamp(home_attack + 0.35, 0.35, 3.4)
    lam_away = clamp(away_attack + 0.15, 0.2, 2.9)
    total = lam_home + lam_away
    over_2_5 = 1 - sum(poisson_prob(total, k) for k in range(0, 3))
    btts = (1 - poisson_prob(lam_home, 0)) * (1 - poisson_prob(lam_away, 0))
    return {
        'expected_home_goals': round(lam_home, 2),
        'expected_away_goals': round(lam_away, 2),
        'correct_score': most_likely_score(lam_home, lam_away),
        'over_2_5': round(over_2_5, 3),
        'btts': round(btts, 3),
    }


def build_bet_url(fixture: Dict[str, Any]) -> str:
    params = {
        'home': fixture.get('home', ''),
        'away': fixture.get('away', ''),
        'league': fixture.get('league', ''),
        'date': fixture.get('date', ''),
        'country': fixture.get('country', ''),
    }
    return '/bet?' + urlencode(params)


def predict_fixture(fixture: Dict[str, Any], stats: Dict[str, Dict[str, float]], table: Optional[List[Dict[str, Any]]] = None, level: str = 'basic') -> Dict[str, Any]:
    home = norm(fixture.get('strHomeTeam'))
    away = norm(fixture.get('strAwayTeam'))
    home_score = team_form_score(home, stats, table)
    away_score = team_form_score(away, stats, table)
    diff = home_score - away_score

    home_prob = 0.46 + sigmoid(diff * 0.8) * 0.28
    away_prob = 0.46 + sigmoid(-diff * 0.8) * 0.28
    draw_prob = 0.16 + math.exp(-abs(diff)) * 0.16
    probs = normalize_probs(home_prob, draw_prob, away_prob)

    top = max([('Home win', probs['home']), ('Draw', probs['draw']), ('Away win', probs['away'])], key=lambda x: x[1])
    basic_pick = 'Home win' if probs['home'] >= probs['away'] else 'Away win'
    if probs['draw'] > max(probs['home'], probs['away']) * 0.92:
        basic_pick = 'Avoid'

    scoreline = score_line_prediction(home, away, stats)
    double_chance = '1X' if probs['home'] >= probs['away'] else 'X2'

    payload = {
        'id': norm(fixture.get('idEvent') or fixture.get('idFixture') or slug(f"{home}-{away}-{fixture.get('dateEvent', '')}")),
        'fixture': {
            'date': norm(fixture.get('dateEvent') or fixture.get('dateEventLocal') or ''),
            'home': home,
            'away': away,
            'league': norm(fixture.get('strLeague') or fixture.get('league') or ''),
            'country': norm(fixture.get('strCountry') or fixture.get('country') or ''),
        },
        'basic': {
            'pick': basic_pick,
            'confidence': round(max(probs['home'], probs['away']) * 100, 1),
        },
        'medium': {
            'prediction': top[0],
            'probabilities': {
                'home_win': round(probs['home'] * 100, 1),
                'draw': round(probs['draw'] * 100, 1),
                'away_win': round(probs['away'] * 100, 1),
            },
            'temperature': 'Hot' if top[1] >= 0.62 else 'Warm' if top[1] >= 0.54 else 'Cautious',
            'form_line': 'Home edge' if diff > 0.2 else 'Away edge' if diff < -0.2 else 'Close game',
        },
        'premium': {
            'correct_score': scoreline['correct_score'],
            'double_chance': double_chance,
            'over_2_5': round(scoreline['over_2_5'] * 100, 1),
            'btts': round(scoreline['btts'] * 100, 1),
            'expected_goals': f"{scoreline['expected_home_goals']} - {scoreline['expected_away_goals']}",
            'angles': [
                'League form and table strength blended.',
                'Use as a guide, not a guarantee.',
            ],
        },
        'bet_url': build_bet_url({
            'home': home,
            'away': away,
            'league': norm(fixture.get('strLeague') or fixture.get('league') or ''),
            'date': norm(fixture.get('dateEvent') or fixture.get('dateEventLocal') or ''),
            'country': norm(fixture.get('strCountry') or fixture.get('country') or ''),
        }),
    }
    return payload


def fixture_key(item: Dict[str, Any]) -> str:
    return slug('|'.join([
        norm(item.get('idEvent') or item.get('idFixture')),
        norm(item.get('dateEvent') or item.get('dateEventLocal')),
        norm(item.get('strHomeTeam')),
        norm(item.get('strAwayTeam')),
        norm(item.get('strLeague')),
    ]))


def event_to_fixture(event: Dict[str, Any], country: str = '', league_name: str = '') -> Dict[str, Any]:
    fixture = dict(event)
    fixture['country'] = country or norm(event.get('strCountry') or '')
    fixture['league'] = league_name or norm(event.get('strLeague') or '')
    return fixture


def collect_featured_fixtures(country: str, date_value: str = '', limit_per_league: int = 4) -> List[Dict[str, Any]]:
    countries = COUNTRY_PRIORITY if country == 'All' else [country]
    fixtures: List[Dict[str, Any]] = []

    for c in countries:
        league = get_primary_league(c)
        if not league:
            continue
        league_id = league['idLeague']
        league_name = league['strLeague']
        events = get_next_fixtures(league_id, league_name=league_name, date_value=date_value)
        stats = build_team_stats(get_past_fixtures(league_id))
        table = get_table(league_id)
        for ev in events[:limit_per_league]:
            item = predict_fixture(event_to_fixture(ev, c, league_name), stats, table, level='premium')
            item['fixture']['country'] = c
            item['fixture']['league'] = league_name
            fixtures.append(item)
    return fixtures


def search_fixtures(query: str, country: str = 'All', date_value: str = '', league_id: str = '', level: str = 'basic') -> List[Dict[str, Any]]:
    q = norm(query)
    results: List[Dict[str, Any]] = []

    if league_id:
        leagues = get_all_leagues_snapshot(country)
        league = next((l for l in leagues if l['idLeague'] == league_id), None)
        if league:
            events = get_next_fixtures(league_id, league_name=league['strLeague'], date_value=date_value)
            stats = build_team_stats(get_past_fixtures(league_id))
            table = get_table(league_id)
            for ev in events:
                results.append(predict_fixture(event_to_fixture(ev, country if country != 'All' else league.get('strCountry', ''), league['strLeague']), stats, table, level=level))
            return uniq_by(results, lambda x: x['id'])

    if q:
        event_data = api_get('searchevents.php', params={'e': q, **({'d': date_value} if date_value else {})}, fallback={'event': []})
        raw_events = event_data.get('event') or event_data.get('events') or []
        for ev in raw_events:
            results.append({
                'id': norm(ev.get('idEvent') or ev.get('idFixture') or fixture_key(ev)),
                'fixture': {
                    'date': norm(ev.get('dateEvent') or ev.get('dateEventLocal') or ''),
                    'home': norm(ev.get('strHomeTeam')),
                    'away': norm(ev.get('strAwayTeam')),
                    'league': norm(ev.get('strLeague') or ''),
                    'country': norm(ev.get('strCountry') or ''),
                },
                'basic': {'pick': 'Search result', 'confidence': 0},
                'medium': {},
                'premium': {},
                'bet_url': build_bet_url({
                    'home': norm(ev.get('strHomeTeam')),
                    'away': norm(ev.get('strAwayTeam')),
                    'league': norm(ev.get('strLeague') or ''),
                    'date': norm(ev.get('dateEvent') or ''),
                    'country': norm(ev.get('strCountry') or ''),
                }),
            })

        team_data = api_get('searchteams.php', params={'t': q}, fallback={'teams': []})
        teams = team_data.get('teams') or []
        for team in teams[:8]:
            team = as_dict(team)
            team_id = norm(team.get('idTeam') or team.get('id') or '')
            team_name = norm(team.get('strTeam') or team.get('name') or q)
            team_country = norm(team.get('strCountry') or team.get('country') or '')
            team_league = norm(team.get('strLeague') or team.get('league') or '')
            if not team_id:
                team_id = slug(team_name)
            nxt = api_get('eventsnext.php', params={'id': team_id}, fallback={'events': []})
            events = nxt.get('events') or []
            # Home-only limitations on the free tier mean we keep team search as a helper, not the only source.
            for ev in events:
                results.append({
                    'id': norm(ev.get('idEvent') or fixture_key(ev)),
                    'fixture': {
                        'date': norm(ev.get('dateEvent') or ev.get('dateEventLocal') or ''),
                        'home': norm(ev.get('strHomeTeam')),
                        'away': norm(ev.get('strAwayTeam')),
                        'league': norm(ev.get('strLeague') or team_league or ''),
                        'country': norm(ev.get('strCountry') or team_country or country),
                    },
                    'basic': {'pick': f'Search: {team_name}', 'confidence': 0},
                    'medium': {},
                    'premium': {},
                    'bet_url': build_bet_url({
                        'home': norm(ev.get('strHomeTeam')),
                        'away': norm(ev.get('strAwayTeam')),
                        'league': norm(ev.get('strLeague') or team_league or ''),
                        'date': norm(ev.get('dateEvent') or ''),
                        'country': norm(ev.get('strCountry') or team_country or country),
                    }),
                })

    if date_value and not q:
        day_data = api_get('eventsday.php', params={'d': date_value, 's': 'Soccer'}, fallback={'events': []})
        raw_events = day_data.get('events') or []
        for ev in raw_events:
            league_name = norm(ev.get('strLeague') or '')
            country_name = norm(ev.get('strCountry') or '')
            if country != 'All' and country_name and lower(country_name) != lower(country):
                # still keep if league is from selected country via league resolution
                pass
            results.append({
                'id': norm(ev.get('idEvent') or fixture_key(ev)),
                'fixture': {
                    'date': norm(ev.get('dateEvent') or date_value),
                    'home': norm(ev.get('strHomeTeam')),
                    'away': norm(ev.get('strAwayTeam')),
                    'league': league_name,
                    'country': country_name,
                },
                'basic': {'pick': 'Upcoming', 'confidence': 0},
                'medium': {},
                'premium': {},
                'bet_url': build_bet_url({
                    'home': norm(ev.get('strHomeTeam')),
                    'away': norm(ev.get('strAwayTeam')),
                    'league': league_name,
                    'date': norm(ev.get('dateEvent') or date_value),
                    'country': country_name,
                }),
            })

    if not q and not date_value and not league_id:
        results = collect_featured_fixtures(country, date_value='', limit_per_league=4)

    # If a country is selected, keep only relevant fixtures by league/country.
    if country != 'All':
        country_leagues = get_leagues(country)
        league_names = {lower(l['strLeague']) for l in country_leagues}
        results = [r for r in results if lower(r['fixture'].get('country')) == lower(country) or lower(r['fixture'].get('league')) in league_names or not country_leagues]

    return uniq_by(results, lambda x: x['id'])


def get_all_leagues_snapshot(country: str) -> List[Dict[str, Any]]:
    if country == 'All':
        leagues: List[Dict[str, Any]] = []
        for c in COUNTRY_PRIORITY:
            leagues.extend(get_leagues(c)[:2])
        return uniq_by(leagues, lambda x: x['idLeague'])
    return get_leagues(country)


def render_filter_defaults():
    countries = get_countries()
    return countries, get_all_leagues_snapshot('All')


@app.route('/')
def index():
    countries = get_countries()
    selected_country = norm(request.args.get('country', 'All')) or 'All'
    if selected_country != 'All' and selected_country not in countries:
        selected_country = 'All'
    date_value = norm(request.args.get('date', ''))
    query = norm(request.args.get('q', ''))
    level = norm(request.args.get('mode', 'basic')).lower()
    if level not in ('basic', 'medium', 'premium'):
        level = 'basic'
    league_id = norm(request.args.get('league_id', ''))

    if selected_country == 'All':
        leagues = get_all_leagues_snapshot('All')
    else:
        leagues = get_leagues(selected_country)

    selected_league = league_id if any(l['idLeague'] == league_id for l in leagues) else ''
    predictions = search_fixtures(query, country=selected_country, date_value=date_value, league_id=selected_league if selected_league else '', level=level)

    if not query and not date_value and not league_id:
        # Default page: upcoming fixtures, ordered with strong club leagues first.
        predictions = collect_featured_fixtures(selected_country, date_value='', limit_per_league=4)

    counts = {'basic': len(predictions), 'count': len(predictions)}

    return render_template(
        'index.html',
        title='Tomorrow Soccer Prediction Site',
        body_class=f'home-page mode-{level}',
        countries=countries,
        leagues=leagues,
        selected_country=selected_country,
        selected_league=selected_league,
        date_value=date_value,
        query=query,
        mode=level,
        predictions=predictions,
        counts=counts,
    )


@app.route('/bet')
def bet_page():
    countries = get_countries()
    selected_country = norm(request.args.get('country', 'All')) or 'All'
    if selected_country != 'All' and selected_country not in countries:
        selected_country = 'All'
    leagues = get_all_leagues_snapshot(selected_country)
    selected_league = norm(request.args.get('league_id', ''))
    if selected_league and not any(l['idLeague'] == selected_league for l in leagues):
        selected_league = leagues[0]['idLeague'] if leagues else ''
    elif not selected_league and leagues:
        selected_league = leagues[0]['idLeague']

    prefill = {
        'home': norm(request.args.get('home', '')),
        'away': norm(request.args.get('away', '')),
        'league': norm(request.args.get('league', '')),
        'date': norm(request.args.get('date', '')),
        'country': norm(request.args.get('country', 'All')),
    }
    if not prefill['league'] and leagues:
        prefill['league'] = leagues[0]['strLeague']

    return render_template(
        'bet.html',
        title='Tomorrow Soccer Prediction Site - Bet Now',
        body_class='bet-page',
        countries=countries,
        leagues=leagues,
        selected_country=selected_country,
        selected_league=selected_league,
        teams=get_team_list(None if selected_country == 'All' else selected_country, prefill['league'] or None),
        prefill=prefill,
        default_bet_url=DEFAULT_BET_URL,
    )


@app.route('/api/countries')
def api_countries():
    return jsonify({'countries': get_countries()})


@app.route('/api/leagues')
def api_leagues():
    country = norm(request.args.get('country', 'All')) or 'All'
    return jsonify({'leagues': get_all_leagues_snapshot(country)})


@app.route('/api/teams')
def api_teams():
    country = norm(request.args.get('country', ''))
    league_name = norm(request.args.get('league', ''))
    if country == 'All':
        country = ''
    teams = get_team_list(country or None, league_name or None)
    q = norm(request.args.get('q', '')).lower()
    if q:
        teams = [t for t in teams if q in t['name'].lower() or q in t['league'].lower() or q in t['country'].lower()]
    return jsonify({'teams': teams[:120]})


@app.route('/api/fixtures')
def api_fixtures():
    country = norm(request.args.get('country', 'All')) or 'All'
    date_value = norm(request.args.get('date', ''))
    query = norm(request.args.get('q', ''))
    mode = norm(request.args.get('mode', 'basic')).lower()
    league_id = norm(request.args.get('league_id', ''))
    fixtures = search_fixtures(query, country=country, date_value=date_value, league_id=league_id, level=mode)
    return jsonify({'fixtures': fixtures, 'count': len(fixtures), 'mode': mode})


@app.route('/api/bet-suggestions')
def api_bet_suggestions():
    country = norm(request.args.get('country', 'All')) or 'All'
    q = norm(request.args.get('q', ''))
    mode = norm(request.args.get('mode', 'premium')).lower()
    date_value = norm(request.args.get('date', ''))
    league_id = norm(request.args.get('league_id', ''))
    fixtures = search_fixtures(q, country=country, date_value=date_value, league_id=league_id, level=mode)
    return jsonify({'fixtures': fixtures[:50], 'count': len(fixtures)})


@app.route('/health')
def health():
    return jsonify({'ok': True, 'service': 'tomorrow-soccer-prediction-site'})


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5003, debug=True)
