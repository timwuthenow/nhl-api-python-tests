import unittest
from reddit_parser import RedditPowerRankingsParser


class RedditParserTests(unittest.TestCase):
    def setUp(self):
        self.parser = RedditPowerRankingsParser()

    def test_montreal_accents_resolve_to_same_logo(self):
        for name in ('Montreal Canadiens', 'Montréal Canadiens', 'Montre\u0301al Canadiens'):
            markdown = ('# Week September 28 - October 04, 2026\n'
                        'Ranking (avg) | Team | Delta | Overall Record | Record This Week\n'
                        f'8 (10.08) | [{name}](/r/mtl) | - | 1-0-1 | 1-0-1 |')
            df = self.parser.parse_markdown(markdown)
            team = self.parser.format_for_display(df)['teams'][0]
            self.assertEqual(team['team_abbrev'], 'MTL')
            self.assertEqual(team['team_name'], name)
            self.assertEqual(team['logo_url'], self.parser.team_logos['MTL'])
            self.assertEqual(df.iloc[0]['week_start'], '2026-09-28')
            self.assertEqual(df.iloc[0]['week_end'], '2026-10-04')

    def test_date_formats_and_new_year(self):
        for title, start, end in (
            ('Week Oct 6, 2025 - Oct 12, 2025', '2025-10-06', '2025-10-12'),
            ('Week December 28 - January 03, 2027', '2026-12-28', '2027-01-03'),
        ):
            self.assertEqual(self.parser.extract_week_info(title),
                             {'start_date': start, 'end_date': end})

    def test_poster_movement_uses_numeric_delta(self):
        from jinja2 import Environment, FileSystemLoader
        markdown = ('# Week September 28 - October 04, 2026\n'
                    'Ranking (avg) | Team | Delta | Overall Record | Record This Week\n'
                    '1 (1.5) | [Carolina Hurricanes](/r/car) | +3 | 2-0-0 | 2-0-0 |\n'
                    '2 (2.5) | [Montréal Canadiens](/r/mtl) | -2 | 1-1-0 | 1-1-0 |')
        display = self.parser.format_for_display(self.parser.parse_markdown(markdown))
        self.assertEqual([team['delta'] for team in display['teams']], [3, -2])
        html = Environment(loader=FileSystemLoader('templates')).get_template('reddit_rankings.html').render(
            rankings=display['teams'], biggest_riser=display['biggest_riser'],
            biggest_faller=display['biggest_faller'], image_export=True, season_label='2026-27')
        self.assertIn('poster-change rank-up', html)
        self.assertIn('poster-change rank-down', html)
        self.assertIn('BIGGEST RISER', html)
        self.assertIn('BIGGEST FALLER', html)
        self.assertEqual(html.count('data-capture-area="true"'), 1)
