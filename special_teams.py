"""Official season-to-date special teams, for the live rankings."""
import logging
import requests
from season_config import CURRENT_SEASON
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
TEAM_IDS = dict(zip([1,2,3,4,5,6,7,8,9,10,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,28,29,30,52,54,55,68],
                   'NJD NYI NYR PHI PIT BOS BUF MTL OTT TOR CAR FLA TBL WSH CHI DET NSH STL CGY COL EDM VAN ANA DAL LAK SJS CBJ MIN WPG VGK SEA UTA'.split()))
FIELDS = ('official_pp_pct','official_net_pp_pct','official_pk_pct','official_net_pk_pct','pp_opportunities','pk_opportunities','special_teams_games')

def parse_reports(pp, pk):
    result = {}
    kills = {r['teamId']: r for r in pk if str(r.get('seasonId')) == CURRENT_SEASON}
    for row in pp:
        code = TEAM_IDS.get(row['teamId']); kill = kills.get(row['teamId'])
        if not code or not kill or str(row.get('seasonId')) != CURRENT_SEASON or row['gamesPlayed'] != kill['gamesPlayed']:
            continue
        opportunities, short = row['ppOpportunities'], kill['timesShorthanded']
        result[code] = dict(official_pp_pct=100*row['powerPlayGoalsFor']/opportunities if opportunities else None,
            official_net_pp_pct=100*(row['powerPlayGoalsFor']-row['shGoalsAgainst'])/opportunities if opportunities else None,
            official_pk_pct=100*(1-kill['ppGoalsAgainst']/short) if short else None,
            official_net_pk_pct=100*(1-(kill['ppGoalsAgainst']-kill['shGoalsFor'])/short) if short else None,
            pp_opportunities=opportunities,pk_opportunities=short,special_teams_games=row['gamesPlayed'])
    return result

def fetch_special_teams():
    session=requests.Session()
    session.mount('https://',HTTPAdapter(max_retries=Retry(total=2,backoff_factor=1,status_forcelist=[429,500,502,503,504])))
    try:
        reports=[]
        for report in ('powerplay','penaltykill'):
            response=session.get('https://api.nhle.com/stats/rest/en/team/'+report,params={
                'isAggregate':'false','isGame':'false','start':0,'limit':100,
                'sort': '[{"property":"teamId","direction":"ASC"}]',
                'cayenneExp': f'gameTypeId=2 and seasonId<={CURRENT_SEASON} and seasonId>={CURRENT_SEASON}'},timeout=20)
            response.raise_for_status();reports.append(response.json()['data'])
        return parse_reports(*reports)
    except (requests.RequestException,ValueError,KeyError,TypeError) as exc:
        logging.warning('Special teams unavailable: %s',exc)
        return {}
    finally:
        session.close()


def combined_special_teams(stats):
    """Equal PP/PK influence, smoothed with 20 neutral opportunities per unit.

    20% net PP and 80% net PK are fixed heuristic anchors, not claimed league
    averages. Missing units contribute their neutral anchor, never a zero rate.
    """
    import math
    adjusted = []
    raw = []
    for key, count_key, baseline in [('official_net_pp_pct', 'pp_opportunities', 20),
                                      ('official_net_pk_pct', 'pk_opportunities', 80)]:
        rate, count = stats.get(key), stats.get(count_key)
        valid = (isinstance(rate, (int, float)) and math.isfinite(rate) and
                 isinstance(count, (int, float)) and math.isfinite(count) and count > 0)
        raw.append(rate if valid else None)
        adjusted.append((rate * count + baseline * 20) / (count + 20) if valid else baseline)
    combined = sum(adjusted)
    return dict(net_special_teams_combined=sum(raw) if all(x is not None for x in raw) else None,
                net_special_teams_smoothed=combined,
                special_teams_score=max(0, min(100, 50 + 2 * (combined - 100))))
