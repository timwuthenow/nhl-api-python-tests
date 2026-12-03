from datetime import datetime, timezone
import os
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from matchup_forecasts import fixture_key, refresh_forecasts


class ScheduledTiebreakTests(unittest.TestCase):
    def test_refresh_only_executes_new_current_pregame_splits(self):
        game = dict(id=1, gameDate="2026-12-03", startTimeUTC="2026-12-04T00:00:00Z",
                    awayTeam={"abbrev":"NYI"}, homeTeam={"abbrev":"PHI"}, gameState="PRE")
        games = [game, dict(game,id=2,gameState="LIVE"), dict(game,id=3),
                 dict(game,id=4,gameScheduleState="PPD"), dict(game,id=5,startTimeUTC="2026-12-03T18:00:00Z")]
        snapshot = dict(games=games, season="20262027")
        records = {fixture_key(g):("saved",{}) for g in games}
        row = dict(game_id=1,recorded="saved",observed="quote",start_utc=game["startTimeUTC"],
                   split_picks=True,superseded=False,graded=False,model_p=.45,market_p=.51,
                   goalie={"candidate":{"home_win":.45}},tiebreak=None)
        rows = [dict(row,game_id=g["id"]) for g in games]
        rows[2]["recorded"] = "old fixture"
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.dict(os.environ, AITYX_API_KEY="test-key", MATCHUP_DATABASE_URL="",
                                     DATABASE_URL="", MATCHUP_FORECAST_DB=folder+"/db"))
        load = self.enterContext(patch("matchup_forecasts.load_games",return_value=(snapshot,False)))
        self.enterContext(patch("matchup_forecasts.forecast_records",return_value=records))
        self.enterContext(patch("matchup_forecasts.capture_market"))
        self.enterContext(patch("matchup_goalies.run_slate"))
        self.enterContext(patch("matchup_nightly_totals.capture"))
        self.enterContext(patch("forecast_store.history_report",return_value={
            "split_picks":{"rows":[{"game":r} for r in rows]}}))
        clock = self.enterContext(patch("matchup_tiebreak.datetime", wraps=datetime))
        clock.now.return_value = datetime(2026,12,3,20,tzinfo=timezone.utc)
        response = Mock(text="{}",json=lambda:dict(answers={"home_win":{"number":.48},"pick_home":{"number":0}},
                             receipt={"decisions":{"home_win":{"value":.48},"pick_home":{"value":0}}}))
        provider = self.enterContext(patch("matchup_tiebreak.requests.post",return_value=response))
        load.return_value = (snapshot,True)
        refresh_forecasts()
        provider.assert_not_called()
        load.return_value = (snapshot,False)
        refresh_forecasts()
        refresh_forecasts()
        provider.assert_called_once()
