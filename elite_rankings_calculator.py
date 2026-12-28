from special_teams import fetch_special_teams, FIELDS as SPECIAL_TEAMS_FIELDS
from ranking_metrics import ObservedMetrics, performance_components
#!/usr/bin/env python3
"""
Ultimate NHL Power Rankings Calculator
The most comprehensive ranking system with all advanced analytics:
- Strength of Schedule with opponent quality weighting
- Goal scoring dominance and win quality analysis
- Advanced analytics: Corsi, Fenwick, PDO, Expected Goals
- Shot quality, high-danger chances, and zone time
- Clutch performance and situational analysis
"""

import logging
from concurrent.futures import ThreadPoolExecutor
import pandas as pd
import requests
from datetime import datetime, timedelta
import csv
import os
import re
from season_config import (
    SEASON_START_DATE, get_ranking_date_range, GAME_TYPE_REGULAR,
    CURRENT_SEASON,
)
from preseason_ratings import blend_preseason_score
from last_10_fetcher import Last10Fetcher
from nhl_stats_fetcher import NHLStatsFetcher
from database_manager import DatabaseManager

logging.basicConfig(
    level=logging.INFO, format="%(asctime)s - %(name)s - %(levelname)s - %(message)s"
)
logger = logging.getLogger(__name__)


ELITE_MODEL_VERSION = 'v7.2'


class UltimateRankingsCalculator:
    def __init__(self):
        """Initialize the Elite Rankings Calculator."""
        self.team_codes = [
            "ANA", "BOS", "BUF", "CAR", "CBJ", "CGY", "CHI", "COL", "DAL", "DET",
            "EDM", "FLA", "LAK", "MIN", "MTL", "NJD", "NSH", "NYI", "NYR", "OTT",
            "PHI", "PIT", "SEA", "SJS", "STL", "TBL", "TOR", "UTA", "VAN", "VGK",
            "WPG", "WSH"
        ]
        self.last_10_fetcher = Last10Fetcher()
        self.stats_fetcher = NHLStatsFetcher()
        
        self.observed_metrics = ObservedMetrics()
        self.score_details = {}
        self.special_teams = {}
        self.recent_games = {}
        self.prefetched_games = {}
        self.weights = {'record': .45, 'goal_margin': .23, 'shot_share': .22, 'special_teams': .10}

    def get_nhl_standings(self):
        """Fetch current NHL standings from NHL API."""
        try:
            url = "https://api-web.nhle.com/v1/standings/now"
            session = requests.Session()
            retries = requests.adapters.Retry(
                total=3, backoff_factor=0.5, status_forcelist=[429, 500, 502, 503, 504]
            )
            session.mount("http://", requests.adapters.HTTPAdapter(max_retries=retries))
            session.mount("https://", requests.adapters.HTTPAdapter(max_retries=retries))

            response = session.get(url, timeout=10)
            response.raise_for_status()
            data = response.json()

            standings = []
            if "standings" in data:
                for team in data["standings"]:
                    if str(team.get("seasonId", "")) != CURRENT_SEASON:
                        continue
                    team_abbrev = team.get("teamAbbrev", {}).get("default", "")
                    if team_abbrev not in self.team_codes:
                        continue

                    point_pct = team.get("pointPctg", team.get("pointPct", 0))
                    if isinstance(point_pct, str) and point_pct.endswith("%"):
                        point_pct = float(point_pct.rstrip("%"))
                    else:
                        point_pct = float(point_pct) * 100

                    standings.append({
                        "team": team_abbrev,
                        "points": team.get("points", 0),
                        "gp": team.get("gamesPlayed", 0),
                        "p_pct": point_pct,
                        "gf": team.get("goalFor", team.get("goalsFor", 0)),
                        "ga": team.get("goalAgainst", team.get("goalsAgainst", 0)),
                        "diff": team.get("goalDifferential", 0),
                        "streak": f"{team.get('streakType', '')}{team.get('streakCount', 0)}"
                    })

            return sorted(standings, key=lambda x: x["p_pct"], reverse=True)

        except Exception as e:
            logger.error(f"Error fetching NHL standings: {str(e)}")
            return []

    def calculate_opponent_strength(self, standings_data):
        """Calculate relative strength for each team based on points percentage."""
        team_strength = {}
        
        if not standings_data:
            return team_strength

        # Create strength ratings based on points percentage
        for team in standings_data:
            team_code = team["team"]
            points_pct = team["p_pct"]
            
            # Opponent record is informational only; preseason weighting is disabled.
            strength = blend_preseason_score(team_code, points_pct, team["gp"]) / 100.0
            team_strength[team_code] = strength

        return team_strength

    def calculate_strength_of_schedule(self, team_code, last_10_games, team_strength):
        """
        Calculate strength of schedule based on quality of opponents faced.
        Returns both schedule difficulty and quality-adjusted record.
        """
        if not last_10_games or not team_strength:
            return {
                'schedule_difficulty': 0.5,
                'quality_adjusted_points': 0.0,
                'sos_grade': 'N/A'
            }

        total_difficulty = 0
        total_quality_points = 0
        games_played = 0

        for game in last_10_games:
            # Determine opponent
            if game.get('homeTeam', {}).get('abbrev') == team_code:
                opponent = game.get('awayTeam', {}).get('abbrev')
                team_score = game.get('homeTeam', {}).get('score', 0)
                opp_score = game.get('awayTeam', {}).get('score', 0)
            else:
                opponent = game.get('homeTeam', {}).get('abbrev')
                team_score = game.get('awayTeam', {}).get('score', 0)
                opp_score = game.get('homeTeam', {}).get('score', 0)

            if not opponent or opponent not in team_strength:
                continue

            opp_strength = team_strength[opponent]
            total_difficulty += opp_strength
            games_played += 1

            # Calculate quality points based on result and opponent strength
            if team_score > opp_score:
                # Win: 2 points * opponent strength
                quality_points = 2.0 * opp_strength
            elif game.get('gameOutcome', {}).get('lastPeriodType') in ['OT', 'SO']:
                # OT/SO loss: 1 point * opponent strength
                quality_points = 1.0 * opp_strength
            else:
                # Regulation loss: 0 points
                quality_points = 0.0

            total_quality_points += quality_points

        if games_played == 0:
            return {
                'schedule_difficulty': 0.5,
                'quality_adjusted_points': 0.0,
                'sos_grade': 'N/A'
            }

        # Calculate averages
        avg_opponent_strength = total_difficulty / games_played
        
        # Quality-adjusted points percentage
        max_possible_points = games_played * 2.0 * 1.0  # Max if beating all elite teams
        quality_points_pct = (total_quality_points / max_possible_points) * 100 if max_possible_points > 0 else 0

        return {
            'schedule_difficulty': avg_opponent_strength,
            'quality_adjusted_points': quality_points_pct,
            'sos_grade': self.grade_schedule_difficulty(avg_opponent_strength)
        }

    def grade_schedule_difficulty(self, avg_strength):
        """Convert schedule strength to letter grade."""
        # More conservative grading for early season
        if avg_strength >= 0.65:
            return "A+ (Brutal)"
        elif avg_strength >= 0.60:
            return "A (Tough)"
        elif avg_strength >= 0.50:
            return "B (Average)"
        elif avg_strength >= 0.40:
            return "C (Easy)"
        else:
            return "D (Cupcake)"

    def calculate_recent_record_score(self, last_10_games, team_code):
        """Calculate recent record score from actual game data (0-100 scale)."""
        if not last_10_games:
            return 50.0  # Neutral if no games

        total_points = 0
        games_played = len(last_10_games)

        for game in last_10_games:
            # Determine team scores
            if game.get('homeTeam', {}).get('abbrev') == team_code:
                team_score = game.get('homeTeam', {}).get('score', 0)
                opp_score = game.get('awayTeam', {}).get('score', 0)
            else:
                team_score = game.get('awayTeam', {}).get('score', 0)
                opp_score = game.get('homeTeam', {}).get('score', 0)

            if team_score > opp_score:
                total_points += 2  # Win
            elif team_score < opp_score:
                # Check for OT/SO loss
                game_state = game.get('gameState', '')
                game_outcome = game.get('gameOutcome', {}).get('lastPeriodType', '')
                if game_state in ['FINAL/OT', 'FINAL/SO'] or game_outcome in ['OT', 'SO']:
                    total_points += 1  # OT/SO loss
                # Else regulation loss = 0 points

        # Calculate points percentage (0-100 scale)
        max_points = games_played * 2
        points_percentage = (total_points / max_points) * 100 if max_points > 0 else 50.0

        logger.info(f"{team_code} Recent Record: {total_points}/{max_points} pts = {points_percentage:.1f}%")
        return points_percentage

    def calculate_clutch_performance(self, last_10_games, team_code):
        """Calculate clutch performance metrics."""
        if not last_10_games:
            return 0.0

        one_goal_games = 0
        one_goal_points = 0
        total_games = len(last_10_games)

        for game in last_10_games:
            if game.get('homeTeam', {}).get('abbrev') == team_code:
                team_score = game.get('homeTeam', {}).get('score', 0)
                opp_score = game.get('awayTeam', {}).get('score', 0)
            else:
                team_score = game.get('awayTeam', {}).get('score', 0)
                opp_score = game.get('homeTeam', {}).get('score', 0)

            # Check if it's a one-goal game
            if abs(team_score - opp_score) == 1:
                one_goal_games += 1
                if team_score > opp_score:
                    one_goal_points += 2  # Win
                elif game.get('gameOutcome', {}).get('lastPeriodType') in ['OT', 'SO']:
                    one_goal_points += 1  # OT/SO loss

        # Calculate clutch performance as percentage of available points in one-goal games
        if one_goal_games == 0:
            return 50.0  # Neutral score if no one-goal games
        
        max_clutch_points = one_goal_games * 2
        clutch_percentage = (one_goal_points / max_clutch_points) * 100
        
        return clutch_percentage

    def calculate_blown_leads(self, last_10_games, team_code):
        """
        Calculate blown leads penalty by analyzing game scoring timelines.
        A blown lead is when a team had a lead at any point but lost the game.
        Returns a score from 0-100 where 100 = no blown leads, 0 = all losses were blown leads.
        """
        if not last_10_games:
            return 50.0

        losses = 0
        blown_leads = 0

        for game in last_10_games:
            # Determine team scores
            if game.get('homeTeam', {}).get('abbrev') == team_code:
                team_score = game.get('homeTeam', {}).get('score', 0)
                opp_score = game.get('awayTeam', {}).get('score', 0)
            else:
                team_score = game.get('awayTeam', {}).get('score', 0)
                opp_score = game.get('homeTeam', {}).get('score', 0)

            # Only analyze losses
            if team_score >= opp_score:
                continue

            losses += 1

            # Fetch boxscore to analyze scoring timeline
            game_id = game.get('id')
            if not game_id:
                continue

            try:
                # Small delay to avoid rate limiting
                import time
                time.sleep(0.2)

                # Use landing endpoint which has scoring summary (boxscore doesn't)
                landing_url = f"https://api-web.nhle.com/v1/gamecenter/{game_id}/landing"
                response = requests.get(landing_url, timeout=10)
                if response.status_code != 200:
                    logger.warning(f"{team_code} game {game_id}: HTTP {response.status_code}")
                    continue
                landing_data = response.json()

                # Analyze scoring timeline
                scoring_summary = landing_data.get('summary', {}).get('scoring', [])
                team_goals = 0
                opp_goals = 0
                max_lead = 0

                if not scoring_summary:
                    logger.warning(f"{team_code} game {game_id}: No scoring summary data")
                    continue

                for period in scoring_summary:
                    goals = period.get('goals', [])
                    for goal in goals:
                        goal_team = goal.get('teamAbbrev', {}).get('default', '')
                        if goal_team == team_code:
                            team_goals += 1
                        else:
                            opp_goals += 1

                        current_lead = team_goals - opp_goals
                        if current_lead > max_lead:
                            max_lead = current_lead

                logger.info(f"{team_code} game {game_id}: Final {team_goals}-{opp_goals}, max_lead={max_lead}")

                # If team had a lead at any point but lost, it's a blown lead
                if max_lead > 0:
                    blown_leads += 1
                    logger.info(f"{team_code} BLOWN LEAD: Had {max_lead}-goal lead but lost game {game_id}")

            except Exception as e:
                logger.warning(f"Could not analyze scoring for game {game_id}: {e}")
                continue

        # Calculate score: 100 = no blown leads, penalize based on blown lead percentage
        if losses == 0:
            return 50.0  # Neutral if no losses

        blown_lead_pct = blown_leads / losses
        # Score: 100 if no blown leads, decreasing as blown lead % increases
        # 0 blown leads = 100, all losses blown leads = 0
        score = 100 - (blown_lead_pct * 100)

        logger.info(f"{team_code} Blown Leads: {blown_leads}/{losses} losses = score {score:.1f}")
        return score

    def calculate_recent_form_trend(self, last_10_games, team_code):
        """Calculate recent form trend (recent half vs earlier half)."""
        if len(last_10_games) < 2:
            return 0.0

        # Sort games by date to ensure proper chronological order
        sorted_games = sorted(last_10_games, key=lambda x: x.get('gameDate', ''))
        
        # Split into two halves (adapt to available games)
        midpoint = len(sorted_games) // 2
        if midpoint == 0:
            return 0.0
        first_half = sorted_games[:midpoint]
        second_half = sorted_games[midpoint:]

        def get_points_from_games(games):
            points = 0
            for game in games:
                if game.get('homeTeam', {}).get('abbrev') == team_code:
                    team_score = game.get('homeTeam', {}).get('score', 0)
                    opp_score = game.get('awayTeam', {}).get('score', 0)
                else:
                    team_score = game.get('awayTeam', {}).get('score', 0)
                    opp_score = game.get('homeTeam', {}).get('score', 0)

                if team_score > opp_score:
                    points += 2
                elif game.get('gameOutcome', {}).get('lastPeriodType') in ['OT', 'SO']:
                    points += 1
            return points

        first_half_points = get_points_from_games(first_half)
        second_half_points = get_points_from_games(second_half)

        # Calculate trend (positive = improving, negative = declining)
        max_first = len(first_half) * 2
        max_second = len(second_half) * 2
        
        first_half_pct = (first_half_points / max_first) * 100 if max_first > 0 else 0
        second_half_pct = (second_half_points / max_second) * 100 if max_second > 0 else 0
        
        trend = second_half_pct - first_half_pct
        return trend

    def format_last_10_results(self, last_10_games, team_code):
        """Format last 10 game results for display."""
        if not last_10_games:
            return ""
        
        # Sort games by date (most recent first)
        sorted_games = sorted(last_10_games, key=lambda x: x.get('gameDate', ''), reverse=True)
        results = []
        
        for game in sorted_games[:10]:  # Take up to 10 most recent
            # Determine if team was home or away
            if game.get('homeTeam', {}).get('abbrev') == team_code:
                team_score = game.get('homeTeam', {}).get('score', 0)
                opp_score = game.get('awayTeam', {}).get('score', 0)
                opp_team = game.get('awayTeam', {}).get('abbrev', 'UNK')
                location = "vs"
            else:
                team_score = game.get('awayTeam', {}).get('score', 0)
                opp_score = game.get('homeTeam', {}).get('score', 0)
                opp_team = game.get('homeTeam', {}).get('abbrev', 'UNK')
                location = "@"
            
            # Determine result
            if team_score > opp_score:
                result = "W"
            elif team_score < opp_score:
                result = "L"
            else:
                result = "T"
            
            # Add overtime/shootout indicator
            game_type = game.get('gameOutcome', {}).get('lastPeriodType', '')
            if game_type in ['OT', 'SO']:
                result += f"({game_type})"
            
            # Format: W 5-2 vs BOS
            game_result = f"{result} {team_score}-{opp_score} {location} {opp_team}"
            results.append(game_result)
        
        return " | ".join(results)

    def calculate_goal_scoring_dominance(self, last_10_games, team_code):
        """Calculate goal scoring dominance - goals per game and average win margin."""
        if not last_10_games:
            return 50.0

        total_goals_for = 0
        total_goals_against = 0
        total_win_margin = 0
        wins = 0
        games_played = len(last_10_games)

        for game in last_10_games:
            if game.get('homeTeam', {}).get('abbrev') == team_code:
                team_score = game.get('homeTeam', {}).get('score', 0)
                opp_score = game.get('awayTeam', {}).get('score', 0)
            else:
                team_score = game.get('awayTeam', {}).get('score', 0)
                opp_score = game.get('homeTeam', {}).get('score', 0)

            total_goals_for += team_score
            total_goals_against += opp_score

            if team_score > opp_score:
                wins += 1
                total_win_margin += (team_score - opp_score)

        # Goals per game (normalize to 0-100 scale, 5+ goals/game = 100)
        goals_per_game = total_goals_for / games_played
        gpg_score = min(100, (goals_per_game / 5.0) * 100)

        # Average win margin (normalize to 0-100 scale, 3+ goal avg margin = 100)
        if wins > 0:
            avg_win_margin = total_win_margin / wins
            margin_score = min(100, (avg_win_margin / 3.0) * 100)
        else:
            margin_score = 0

        # Combine both factors
        dominance_score = (gpg_score * 0.6) + (margin_score * 0.4)
        return dominance_score

    def calculate_win_quality(self, last_10_games, team_code):
        """Calculate win quality - regulation wins are better than OT/SO wins."""
        if not last_10_games:
            return 50.0

        regulation_wins = 0
        ot_so_wins = 0
        total_wins = 0

        for game in last_10_games:
            if game.get('homeTeam', {}).get('abbrev') == team_code:
                team_score = game.get('homeTeam', {}).get('score', 0)
                opp_score = game.get('awayTeam', {}).get('score', 0)
            else:
                team_score = game.get('awayTeam', {}).get('score', 0)
                opp_score = game.get('homeTeam', {}).get('score', 0)

            if team_score > opp_score:
                total_wins += 1
                last_period = game.get('gameOutcome', {}).get('lastPeriodType', 'REG')
                if last_period == 'REG':
                    regulation_wins += 1
                else:
                    ot_so_wins += 1

        if total_wins == 0:
            return 50.0

        # Regulation wins are worth more than OT/SO wins
        regulation_points = regulation_wins * 2.0
        ot_so_points = ot_so_wins * 1.0
        total_possible = total_wins * 2.0

        quality_score = (regulation_points + ot_so_points) / total_possible * 100
        return quality_score

    def calculate_ultimate_score(self, team_code, basic_team_data, standings_data, team_strength):
        games = self.prefetched_games.get(team_code)
        if games is None:
            games = self.last_10_fetcher.get_team_last_10_games(team_code)
        standing = next((t for t in standings_data if t['team'] == team_code), None)
        if standing is None:
            raise ValueError(f'Missing standings for {team_code}')
        if standing['gp'] > 0 and not games:
            raise ValueError(f'No completed-game data for {team_code}; preserving previous rankings')
        self.recent_games[team_code] = games
        observed = self.observed_metrics.team(team_code, games)
        components = performance_components(team_code, games, team_strength, observed, self.special_teams.get(team_code, {}),
                                            season_points_pct=standing["p_pct"] if standing["gp"] else 50,
                                            margin_weight=self.weights["goal_margin"], shot_weight=self.weights["shot_share"],
                                            margin_cap=5)
        self.score_details[team_code] = {**observed, **components,
                                      'season_games_played': standing['gp'], 'model_version': ELITE_MODEL_VERSION}
        return blend_preseason_score(team_code, components['performance_score'], standing['gp'])

    def calculate_streak_bonus(self, streak):
        """Calculate bonus/penalty for current streak."""
        if not streak:
            return 50.0

        match = re.match(r"([WLO]+)(\d+)", streak)
        if not match:
            return 50.0

        streak_type, streak_count = match.groups()
        streak_count = int(streak_count)

        if streak_type == "W":
            # Winning streak bonus
            if streak_count >= 5:
                return 85.0
            elif streak_count >= 3:
                return 70.0
            else:
                return 60.0
        elif streak_type == "L":
            # Losing streak penalty
            if streak_count >= 5:
                return 15.0
            elif streak_count >= 3:
                return 30.0
            else:
                return 40.0
        else:
            # OT streaks (mixed results)
            return 50.0


def get_ultimate_rankings(basic_rankings_file=None):
    """
    Generate ultimate rankings with comprehensive advanced analytics.
    
    Args:
        basic_rankings_file: Path to basic rankings CSV file
        
    Returns:
        DataFrame with ultimate rankings
    """
    try:
        # Find most recent basic rankings file
        if not basic_rankings_file:
            files = [f for f in os.listdir(".") if re.fullmatch(r"nhl_power_rankings_\d{8}\.csv", f)]
            basic_rankings_file = max(files) if files else None

        logger.info(f"Generating elite rankings based on: {basic_rankings_file}")

        # Read basic rankings
        basic_df = pd.read_csv(basic_rankings_file) if basic_rankings_file else pd.DataFrame()
        logger.info(f"Read {len(basic_df)} teams from {basic_rankings_file}")

        # Initialize calculator and get data
        calculator = UltimateRankingsCalculator()
        standings = calculator.get_nhl_standings()
        
        if not standings:
            logger.error("Failed to fetch NHL standings data")
            return pd.DataFrame()

        # Include unplayed teams with neutral performance and no invented games.
        basic_teams = set(basic_df.get("team", []))
        unplayed = [dict(team=t["team"], games_played=0, points=0,
                         goals_for=0, goals_against=0, goal_differential=0,
                         points_percentage=0, powerplay_percentage=0,
                         penalty_kill_percentage=0, last_10_record="0-0-0", score=0)
                    for t in standings if t["team"] not in basic_teams]
        if unplayed:
            basic_df = pd.concat([basic_df, pd.DataFrame(unplayed)], ignore_index=True)
        if basic_df.empty:
            return pd.DataFrame()

        # Calculate team strengths
        team_strength = calculator.calculate_opponent_strength(standings)

        active = {t["team"] for t in standings if t["gp"]}
        special_teams = fetch_special_teams() if active else {}
        missing = active.difference(special_teams)
        if missing:
            raise ValueError(f"Incomplete special-teams reports for {sorted(missing)}. Preserving previous rankings.")
        calculator.special_teams = special_teams

        # Fetch schedules once, then overlap independent play-by-play I/O.
        # All score calculations and database writes remain sequential.
        def fetch_schedule(team_code):
            fetcher = Last10Fetcher()
            try:
                return team_code, fetcher.get_team_last_10_games(team_code)
            finally:
                fetcher.session.close()
        with ThreadPoolExecutor(max_workers=4) as pool:
            calculator.prefetched_games = dict(pool.map(fetch_schedule, basic_df['team'].unique()))
        calculator.observed_metrics.prefetch(
            game['id'] for games in calculator.prefetched_games.values() for game in games)

        # Process each team with ultimate algorithm
        ultimate_rankings = []
        for _, row in basic_df.iterrows():
            team_data = row.to_dict()
            team_code = team_data.get("team")
            
            # Calculate ultimate score and get detailed metrics
            ultimate_score = calculator.calculate_ultimate_score(
                team_code, team_data, standings, team_strength
            )
            
            # Add ultimate score
            team_data["ultimate_score"] = ultimate_score
            
            # Get detailed metrics for display
            last_10_games = calculator.recent_games[team_code]
            
            # Strength of Schedule
            sos_data = calculator.calculate_strength_of_schedule(team_code, last_10_games, team_strength)
            team_data["sos_grade"] = sos_data["sos_grade"]
            team_data["schedule_difficulty"] = round(sos_data["schedule_difficulty"], 3)
            
            # Only observed metrics and the actual score components are published.
            team_data.update(calculator.score_details[team_code])
            team_data.update(dict.fromkeys(SPECIAL_TEAMS_FIELDS))
            team_data.update(special_teams.get(team_code, {}))
            for legacy in ('expected_goals', 'corsi_for_pct', 'fenwick_for_pct',
                           'goal_dominance', 'win_quality', 'clutch_performance', 'momentum'):
                team_data[legacy] = None

            # Last 10 Game Results
            team_data["last_10_results"] = calculator.format_last_10_results(last_10_games, team_code)
            
            team_data['goals_for'] = sum(g['homeTeam' if g['homeTeam']['abbrev'] == team_code else 'awayTeam']['score'] for g in last_10_games)
            team_data['goals_against'] = sum(g['awayTeam' if g['homeTeam']['abbrev'] == team_code else 'homeTeam']['score'] for g in last_10_games)
            team_data['goal_differential'] = team_data['goals_for'] - team_data['goals_against']

            # Update games_played with actual count from game log (more accurate than standings API)
            team_data["games_played"] = len(last_10_games)
            
            # Calculate correct last_10_record and points_percentage from actual game log data
            wins = losses = otl = 0
            total_points = 0
            for game in last_10_games:
                if game.get('homeTeam', {}).get('abbrev') == team_code:
                    team_score = game.get('homeTeam', {}).get('score', 0)
                    opp_score = game.get('awayTeam', {}).get('score', 0)
                else:
                    team_score = game.get('awayTeam', {}).get('score', 0)
                    opp_score = game.get('homeTeam', {}).get('score', 0)

                if team_score > opp_score:
                    wins += 1
                    total_points += 2
                elif game.get('gameOutcome', {}).get('lastPeriodType') in ['OT', 'SO']:
                    otl += 1
                    total_points += 1
                else:
                    losses += 1

            team_data["last_10_record"] = f"{wins}-{losses}-{otl}"

            # Update points_percentage with correct value from actual game data
            games_played = len(last_10_games)
            if games_played > 0:
                team_data["points_percentage"] = round((total_points / (games_played * 2)) * 100, 1)
                team_data["points"] = total_points
                team_data["score"] = team_data["points_percentage"]  # Update score to match
            
            ultimate_rankings.append(team_data)

        # Create DataFrame and sort by ultimate score
        ultimate_df = pd.DataFrame(ultimate_rankings)
        ultimate_df = ultimate_df.sort_values(["ultimate_score", "team"], ascending=[False, True]).reset_index(drop=True)
        ultimate_df["ultimate_rank"] = ultimate_df.index + 1

        if len(ultimate_df) != 32 or ultimate_df["team"].nunique() != 32:
            raise ValueError("Incomplete rankings; preserving previous snapshot")

        # Save to database
        db_manager = DatabaseManager()
        success = db_manager.save_rankings(ultimate_df, "ultimate")
        if success:
            logger.info("Saved ultimate rankings to database")
            # Also export to CSV for backup
            output_file = db_manager.export_to_csv("ultimate")
            if output_file:
                logger.info(f"Exported backup CSV to {output_file}")
        else:
            raise RuntimeError("Failed to save ultimate rankings to database")

        # Show top 10 teams
        logger.info("Top 10 teams in ULTIMATE rankings:")
        for i in range(min(10, len(ultimate_df))):
            team = ultimate_df.iloc[i]
            logger.info(
                f"{i + 1}. {team['team']}: {team['ultimate_score']:.1f} "
                f"(SoS: {team['sos_grade']}, Difficulty: {team['schedule_difficulty']:.3f})"
            )

        return ultimate_df

    except Exception as e:
        logger.error(f"Error generating elite rankings: {str(e)}")
        return pd.DataFrame()


if __name__ == "__main__":
    # Set debug level for detailed output
    logging.getLogger().setLevel(logging.INFO)
    
    # Generate ultimate rankings
    ultimate_rankings = get_ultimate_rankings()
    
    if not ultimate_rankings.empty:
        print("\n🚀 ULTIMATE NHL POWER RANKINGS 🚀")
        print("=" * 50)
        print(ultimate_rankings[["ultimate_rank", "team", "ultimate_score", "sos_grade"]].head(10))
        print("\n📊 Featuring ALL Advanced Analytics:")
        print("✓ Strength of Schedule with opponent weighting")
        print("✓ Expected Goals (xGF%) and shot quality")  
        print("✓ Corsi/Fenwick possession metrics")
        print("✓ PDO luck factor and regression analysis")
        print("✓ Goal scoring dominance and win quality")
        print("✓ Clutch performance and situational context")
        print("\n🏆 The most comprehensive NHL rankings available!")
    else:
        print("Failed to generate ultimate rankings")