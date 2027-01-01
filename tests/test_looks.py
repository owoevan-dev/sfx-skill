"""Lists of recordings and looks into them: every form in which an agent asked for them in practice does what it says."""
import contextlib
import io
import json
import re
import unittest
from pathlib import Path

import numpy as np

import helpers  # noqa: F401
from sfxlib import wav
from test_whose import Whose


class Looks(Whose):
    """A library with a walk of three steps, a knock and a wind."""

    def setUp(self):
        super().setUp()
        step = np.zeros(int(48000 * 2.4))
        for at in (0.3, 1.1, 1.9):
            n = np.arange(9600)
            step[int(at * 48000):int(at * 48000) + 9600] += 0.5 * np.sin(2 * np.pi * 180 * n / 48000) * np.exp(-n / 1500)
        Path('steps').mkdir()
        wav.write(Path('steps/boots on wood.wav'), step[:, None], bits=16)
        self.tone('steps/wood knock.wav', 400)
        self.tone('steps/wind.wav', 90, 1.5)
        self.keep('steps', 'library', 'own')
        self.walk, self.knock = 'steps/boots_on_wood', 'steps/wood_knock'

    def look(self, *asked, code=0):
        return self.run_it('samples', '--library', 'library', *asked, code=code)

    def heads(self, said):
        """What a text holds, in its order: a list for a search, a map or the strikes of a recording."""
        return re.findall(r"^(?:'[^']*':|steps/\w+: [0-9.]+ s(?: at|,))", said, re.M)

    def test_every_form_that_was_tried(self):
        a, b = self.walk, self.knock
        a_map, b_map, a_strikes, b_strikes = f'{a}: 2.4 s at', f'{b}: 0.36 s at', f'{a}: 2.400 s,', f'{b}: 0.360 s,'
        for asked, holds in ((('--map', a, '--events'), [a_map, a_strikes]), (('--events', '--map', a), [a_map, a_strikes]), (('--map', a, '--events', a), [a_map, a_strikes]),
                             (('--map', a, '--map', b), [a_map, b_map]), (('--map', a, b), [a_map, b_map]), (('--map', a, b, a), [a_map, b_map]),
                             (('--events', a, b), [a_strikes, b_strikes]), (('--events', a, '--events', b, '--even', '--limit', '5'), [a_strikes, b_strikes]),
                             (('--map', a, b, '--events', '--min-gap', '0.3'), [a_map, a_strikes, b_map, b_strikes]), (('--map', a, '--events', b), [a_map, b_strikes]),
                             (('--map', a, '--start', '1', '--end', '1.6', '--hop', '0.05', '--events'), [a_map, a_strikes]),
                             (('--find', 'boots', '--find', 'wind', '--passing', '--map', a, '--map', b), ["'boots':", "'wind':", a_map, b_map])):
            with self.subTest(' '.join(asked)):
                said = self.look(*asked)
                self.assertEqual(self.heads(said), holds)
                self.assertNotIn('recordings in all', said)                                                # which was not asked for

    def test_a_list_and_then_a_look(self):
        said = self.look('--find', 'knock', '--events', self.knock)
        self.assertLess(said.index("1 recording matches"), said.index(f'{self.knock}: 0.360 s,'))
        said = self.look('--find', 'knock', '--events', code=1)                                             # of which one it does not say; the list is there all the same
        self.assertIn('1 recording matches', said)
        self.assertIn('--events: of which recording?', said)
        self.assertIn('--events: of which recording?', self.look('--events', code=1))

    def test_one_that_is_not_there_keeps_none_of_the_others_back(self):
        said = self.look('--map', 'steps/nothing', self.walk, code=1)
        self.assertIn("no recording 'nothing' in steps", said)
        self.assertEqual(self.heads(said), [f'{self.walk}: 2.4 s at'])

    def test_a_limit_is_said_once(self):
        said = self.look('--events', self.walk, '--limit', '2')
        self.assertIn('... the first 2 of 3 (--limit 0 lists all)', said)
        self.assertNotIn('a layer holds at most', said)                                                    # which is not why

    def test_a_picture_and_a_map(self):
        said = self.look('--map', self.knock, '--spectrogram', self.knock, '--output', 'pictures')
        self.assertEqual(self.heads(said), [f'{self.knock}: 0.36 s at'])
        self.assertTrue(Path('pictures/steps_wood_knock.spectrogram.png').is_file())

    def test_a_program_reads_one_answer_or_a_list_of_them(self):
        asked = lambda *more: json.loads(self.look('--json', *more))
        self.assertEqual(asked('--map', self.walk)['recording'], self.walk)
        self.assertEqual([len(one['takes']) for one in asked('--events', self.walk, self.knock)], [3, 1])
        found = asked('--find', 'boots', '--find', 'knock, wind')
        self.assertEqual([(one['find'], [f['file'] for f in one['files']]) for one in found], [('boots', ['boots_on_wood']), ('knock, wind', ['wood_knock', 'wind'])])
        self.assertEqual(asked('--find', 'boots')['matched'], 1)
        said = io.StringIO()
        with contextlib.redirect_stderr(said):
            asked('--find', 'boots', '--find', 'wind')
        self.assertEqual(said.getvalue(), '')
        with contextlib.redirect_stderr(said):                                                            # what went wrong is said beside the answer, not in it
            self.assertEqual(json.loads(self.look('--json', '--map', 'steps/nothing', self.walk, code=1))['recording'], self.walk)
            self.assertEqual(json.loads(self.look('--json', '--find', 'boots, 靴'))['matched'], 1)
        self.assertRegex(said.getvalue(), "(?s)no recording 'nothing' in steps.*'靴' holds no letters")

    def test_words_may_stand_without_quotes(self):
        self.assertEqual(self.look('--find', 'wood', 'knock'), self.look('--find', 'wood knock'))
        self.assertEqual(self.look('--find', 'wood', 'knock,', 'wind', '--limit', '3'), self.look('--find', 'wood knock, wind', '--limit', '3'))
        self.tone('gate.wav', 300)
        self.look('--add', 'gate.wav', '--licence', 'own', '--pack', 'more', '--tags', 'heavy', 'iron,', 'slam', '--star')
        self.assertIn('more/gate', self.look('--find', 'iron', 'slam'))
        self.assertEqual(self.look('--starred', 'heavy', 'iron'), self.look('--starred', 'heavy iron'))

    def test_several_names_make_one_list(self):
        said = self.look('--find', 'boots, knock')
        self.assertEqual(re.findall(r'^  (steps/\S+)', said, re.M), [self.walk, self.knock])
        self.assertIn("2 recordings match 'boots' or 'knock'", said)
        said = self.look('--find', '靴, boots,', '--passing')
        self.assertIn("'靴' holds no letters A-Z or digits to search by, so it is left out", said)
        self.assertIn("1 recording matches 'boots'.", said)
        self.assertIn("'靴' holds no letters A-Z or digits to search by.", self.look('--find', '靴', code=1))

    def test_a_word_that_no_recording_has_is_told(self):
        """25 of 116 second searches asked again for a stapler, a buckle, a barcode: nothing had said that there was none."""
        none = 'No title, tag or class here has the word '
        self.assertIn(f'{none}stapler or staples: a search for them again finds nothing', self.look('--find', 'boots, stapler, wood staples, staples'))
        self.assertIn(f'{none}buckle: a search for it again finds nothing', self.look('--find', 'buckle', 'knock', '--max-seconds', '0.4'))
        self.assertIn(f'{none}buckle: a search for it again finds nothing', self.look('--find', 'the knock of a buckle', '--limit', '1'))
        for asked in ('boots, knock', 'knocks', 'boots knocks'):              # all there, if not in one recording
            self.assertNotIn(none, self.look('--find', asked))
        self.assertNotIn(none, self.look('--find', 'boots, knock', '--max-seconds', '0.5'))   # there, but not as short
        self.assertNotIn(none, self.look('--find', 'stapler'))                # 0 recordings match: that says it


if __name__ == '__main__':
    unittest.main()
