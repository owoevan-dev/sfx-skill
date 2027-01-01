"""What a recording holds, as a search tells it (shapes.py): in the words of `fit`, whose cuts have to be the ones that a line names."""
import unittest

import numpy as np

import helpers  # noqa: F401
from sfxlib import clips, shapes
from test_clips import RATE, bucket, hiss, hit, silence, stack


def knocks(*lengths, rest=0.4):
    """Knocks of these lengths, with a rest after each."""
    return [part for length in lengths for part in (hit(length, 700, length / 6), silence(rest))]


RUN = [hit(0.12, fall=0.02), silence(0.2)] * 8
STEP = [hit(0.2, 700, 0.03), hit(0.2, 500, 0.03), silence(0.6)]                      # a heel and its toe
PAIR = [hit(0.12, fall=0.02), silence(0.28), hit(0.12, fall=0.02), silence(1.2)]
HELD = {'one': stack(silence(0.2), hit(0.5), silence(0.3)),
        'knocks': stack(silence(0.1), *knocks(0.3, 0.4, 0.5)),
        'runs': stack(silence(0.2), *RUN, silence(0.5), *RUN, silence(0.5), *RUN),
        'rain': stack(*[hit(0.13, fall=0.02), silence(0.05)] * 9),
        'steps': stack(silence(0.1), *STEP * 3),
        'pairs': stack(silence(0.1), *PAIR * 3),
        'bounce': stack(silence(0.1), hit(0.4), silence(0.3), hit(0.3, level=0.08), silence(0.3), hit(0.2, level=0.05), silence(0.3)),
        'splash': bucket(hiss(1.9, -30, seed=6), *[hit(0.24, fall=0.06, level=0.16)] * 6)}


class Told(unittest.TestCase):
    def test_each_kind_in_words(self):
        for name, words in (('one', r'one sound of 0\.\d\d s'),
                            ('knocks', r'3 sounds, 0\.\d\d to 0\.\d\d s long, at (?:\d\.\d\d-\d\.\d\d ){3}s'),
                            ('runs', r'24 strikes in 3 sounds, the best 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s'),
                            ('rain', r'9 strikes in one sound of 1\.\d\d s, the best 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s'),
                            ('steps', r'3 sounds with 6 strikes in them, 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){3}s'),
                            ('pairs', r'6 sounds \(takes=3 gives them in groups\), 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s'),
                            ('bounce', r'one sound of 0\.\d\d s \(2 more too faint\)'),
                            ('splash', r'6 strikes in one sound of 4\.\d\d s, 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s; the loudest moment is in none of them')):
            with self.subTest(name):
                self.assertRegex(shapes.said(shapes.of(HELD[name])), f'^{words}$')
        self.assertEqual((shapes.of(np.zeros((RATE, 1))), shapes.said(None), shapes.packed(None), shapes.unpacked('')), (None, '', '', None))

    def test_a_tick_is_not_counted_among_what_is_left_out(self):
        """There is nothing in it to go back for, and `fit` does not name it either."""
        for length, words in ((0.25, r'one sound of 0\.\d\d s \(1 more too faint\)'), (0.004, r'one sound of 0\.\d\d s')):
            tick = 0.05 * np.sin(2 * np.pi * 2000 * np.arange(int(length * RATE)) / RATE)
            self.assertRegex(shapes.said(shapes.of(stack(silence(0.1), hit(0.4), silence(0.4), tick, silence(0.4)))), f'^{words}$')

    def test_the_times_are_the_files_own(self):
        """They are written as from= and to= take them, whatever the rate of the file."""
        for rate in (RATE, RATE // 2):
            x = np.zeros((2 * rate, 1))
            x[rate // 2:rate // 2 + rate // 4, 0] = 0.5 * np.sin(np.arange(rate // 4) * 2 * np.pi * 700 / rate + 0.5) * np.exp(-np.arange(rate // 4) / rate / 0.04)
            (a, b), = shapes.read(np.concatenate([x, x]), rate)['at'][:1]
            self.assertIn(round(a % 2, 2), (0.49, 0.5))
            self.assertLess(b - a, 0.3)
        for length, said in ((0.396, 0.4), (0.394, 0.39)):                                          # no more than the file is said to last
            whole = shapes.of(stack(hit(length, fall=1.0)))
            self.assertEqual((whole['at'], whole['seconds']), ([(0.0, said)], said))

    def test_what_a_phone_would_hardly_play(self):
        """Its speaker leaves next to nothing of what lies under 400 Hz."""
        for hz, high, dull in ((120, 0.0, True), (120, 0.4, False), (1200, 0.0, False)):
            x = stack(silence(0.2), hit(0.5, hz, 0.1) + high * hit(0.5, 2000, 0.1), silence(1.5), hit(0.5, 3000, 0.1, 0.01), silence(0.2))      # where it is loudest counts
            shape = shapes.of(x)
            self.assertEqual((shape['dull'], shapes.said(shape).endswith("; a phone's speaker hardly plays it")), (dull, dull), (hz, high))
        self.assertTrue(shapes.of(stack(hit(0.5, 60, 0.1), silence(1.0), hiss(20, -30)))['dull'])              # and not how long something bright goes on after it

    def test_it_comes_back_from_the_list_as_it_was(self):
        for name, x in HELD.items():
            shape = shapes.of(x)
            with self.subTest(name):
                self.assertEqual(shapes.unpacked(shapes.packed(shape)), shape)
        for text in ('1', '1 0 1 0 40 - ', '1 0 1 0 40 x- 0-40', '1 0 1 0 40 - 0-40,1', '1 0 1 0 40 - ' + ' '.join(['0-40'] * 9), '1 0 1 0 40 - 0-40\n'):
            with self.assertRaises(ValueError):
                shapes.unpacked(text)


class Kept(unittest.TestCase):
    """An agent that chooses by a line cuts by it, and looks at nothing else."""

    def check(self, x, name):
        shape = shapes.of(x)
        single, noise = shape['named'] == 'strikes', clips.ground(x)
        for n in range(1 if single or shape['sounds'] > 1 else 2, len(shape['at']) + 1):
            parts, said = clips.takes(x, n, single=single)
            self.assertEqual(len(parts), n, (name, n, said))
            self.assertEqual('longest silences' in said, not single and n in shape['groups'], (name, n, said))
            if single or n not in shape['groups']:
                for (a, b), (first, last) in zip(parts, sorted(shape['at'][:n])):
                    _, start, end = clips.trimmed(x[a:b], inside=a > 0, of=noise)
                    self.assertLess(max(abs((a + start) / RATE - first), abs((a + end) / RATE - last)), 0.011, (name, n))
        if single:
            self.assertEqual(len(clips.takes(x, shape['strikes'] + 3, single=True)[0]), shape['strikes'], name)

    def test_the_first_it_names_are_the_first_that_fit_gives(self):
        for name, x in HELD.items():
            with self.subTest(name):
                self.check(x, name)

    def test_whatever_the_sounds_are(self):
        for seed in range(24):
            rng = np.random.default_rng(seed)
            parts = [silence(0.1)]
            for _ in range(int(rng.integers(2, 9))):
                parts += [hit(rng.uniform(0.08, 0.6), rng.uniform(200, 2000), rng.uniform(0.01, 0.12), rng.uniform(0.05, 0.8)), silence(rng.choice([0.03, 0.1, 0.3, 0.9]))]
            x = stack(*parts)
            self.check(x + hiss(len(x) / RATE, -62, seed)[:len(x), None], seed)
