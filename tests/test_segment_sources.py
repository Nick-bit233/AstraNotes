"""Contract checks for text-only public transcript adapters."""

import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from ndua import storage
from tools.segment_ma2 import convert, shape, verify
from tools.segment_prepare import archive_index
from tools.segment_parse import parse


class SourceTests(unittest.TestCase):
    def test_sheet_binding_and_conflicting_versions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            row = dict(
                id='dsht_a',
                type='dx',
                difficulty='basic',
                noteCounts={'total': 1},
                internalId=12345,
            )
            song = dict(title='Song', artist='Artist', sheets=[row])
            storage.write(root / 'dx.json', dict(data=dict(songs=[song])))
            storage.write(
                root / 'catalog.json',
                dict(
                    sheets={
                        'dsht_a': dict(
                            id=row['id'],
                            title='Song',
                            artist='Artist',
                            type='dx',
                            difficulty='basic',
                            counts=row['noteCounts'],
                        )
                    }
                ),
            )
            archive = root / 'sources.zip'
            text = '&shortid=12345\n&title=Song[DX]\n&artist=Artist\n&cabinet=DX\n&inote_2=(120){4}1,E\n'
            with ZipFile(archive, 'w') as z:
                z.writestr('repo/good/maidata.txt', text)
                z.writestr('repo/unrelated/maidata.txt', text.replace('Song', 'Other'))
                z.writestr('repo/other/maidata.txt', text.replace('12345', '12346'))
            sheet = archive_index(archive, root)['dsht_a']
            self.assertEqual(sheet['slot'], 2)
            self.assertIsNone(sheet['player'])
            with ZipFile(archive, 'a') as z:
                z.writestr('repo/conflict/maidata.txt', text.replace('1,E', '2,E'))
            self.assertFalse(archive_index(archive, root))

    def test_ma2_grid_direction_and_chain(self):
        self.assertEqual([shape('SCR', x) for x in (1, 4, 7)], ['>', '<', '>'])
        self.assertEqual([shape(x, 1) for x in ('SLL', 'SLR')], ['V7', 'V3'])
        src = """VERSION 0.00.00 1.05.00
RESOLUTION 384
BPM 0 0 120
NMSTR 0 0 0
NMSI_ 0 0 0 96 48 4
CNSI_ 0 144 4 0 48 0
NMTAP 0 48 7
NMHLD 0 96 3 96"""
        text, inv = convert(src)
        self.assertIn('1-5-1[4:1]', text)
        events = [
            dict(beat=0, t=0, bpm=120, move=0.5, end=1, p='1', tail='1'),
            dict(beat=0.5, t=0.25, bpm=120, p='8'),
            dict(beat=1, t=0.5, end=1, bpm=120, p='4'),
        ]
        verify(events, inv)
        events[0]['tail'] = '2'
        with self.assertRaises(ValueError):
            verify(events, inv)
        with self.assertRaises(ValueError):
            convert(src.replace('CNSI_ 0 144 4', 'CNSI_ 0 144 3'))

    def test_mismatched_counts_fail_even_at_equal_total(self):
        with self.assertRaisesRegex(ValueError, 'count mismatch'):
            parse(
                {'body': '(120){4}1,E', 'counts': {'total': 1, 'hold': 1}},
                {
                    'ok': True,
                    'markers': [{}],
                    'parse': {'errors': []},
                    'summary': dict(
                        note_count=1,
                        tap_count=1,
                        hold_count=0,
                        slide_count=0,
                        touch_count=0,
                        break_count=0,
                    ),
                },
            )
