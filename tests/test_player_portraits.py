import base64
import unittest
from player_portraits import get_player_portraits


class PlayerPortraitTests(unittest.TestCase):
    def test_selected_players_have_embedded_pngs(self):
        for team in ('ANA BOS BUF CAR CBJ CGY CHI COL DAL DET EDM FLA LAK MIN MTL NJD NSH NYI NYR OTT PHI PIT SEA SJS STL TBL TOR UTA VAN VGK WPG WSH').split():
            players = get_player_portraits(team)
            self.assertEqual(len(players), 2 if team == 'FLA' else 1)
            for player in players:
                self.assertTrue(base64.b64decode(player['image'].split(',', 1)[1]).startswith(b'\x89PNG\r\n\x1a\n'))
                self.assertTrue(0 < player['eye_y'] < 100)
        self.assertEqual(get_player_portraits('UNKNOWN'), [])
