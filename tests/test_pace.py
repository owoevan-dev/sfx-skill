"""A recipe's sound as long as it is asked to be (pace.py)."""
import unittest

import numpy as np

import helpers  # noqa: F401
from sfxlib import pace, project, recipes, variants

RATE = 48000


def sound(recipe, **params):
    found = recipes.get(recipe)
    proj = project.validate({'schema': 'sound-effects/1', 'title': 't', 'sounds': [{'id': 'x', 'category': found.category, 'recipe': recipe, 'params': params, 'variants': 1}]})
    return proj['sounds'][0], proj['seed']


def last(x, down=40):
    """Seconds until a sound has fallen `down` dB under its loudest 5 ms for good."""
    level = np.sqrt(np.mean(np.square(x[:len(x) // 240 * 240]).reshape(-1, 240 * x.shape[1]), axis=1))
    return (int(np.flatnonzero(level >= level.max() * 10 ** (-down / 20))[-1]) + 1) * 240 / RATE


class AsLongAsAsked(unittest.TestCase):
    def test_every_small_recipe_lasts_as_long_as_asked_and_is_heard_nearly_all_of_it(self):
        for recipe in recipes.all_recipes():
            if recipe.use == 'loop' or recipe.stands_for or recipe.name.startswith('magic.') or recipe.name in ('scifi.teleport', 'ui.success', 'scifi.power_down'):
                continue
            for seconds in (0.12, 0.3) if recipe.name != 'retro.powerup' else (0.17, 0.3):                          # six notes at its shortest
                x, _, _ = pace.lasting(*sound(recipe.name), seconds)
                with self.subTest(recipe=recipe.name, seconds=seconds):
                    self.assertAlmostEqual(len(x) / RATE, seconds, delta=0.02 * seconds + 0.002)
                    self.assertGreaterEqual(last(x), 0.8 * seconds)

    def test_a_ringing_one_too_and_what_is_over_is_faded_out(self):
        for recipe, seconds in (('magic.pickup_chime', 0.25), ('magic.heal', 0.9), ('ui.success', 1.5), ('scifi.teleport', 0.4)):
            x, _, _ = pace.lasting(*sound(recipe), seconds)
            with self.subTest(recipe=recipe):
                self.assertAlmostEqual(len(x) / RATE, seconds, delta=0.02 * seconds + 0.002)
                self.assertLess(float(np.max(np.abs(x[-48:]))), 0.01 * float(np.max(np.abs(x))))
                self.assertLess(float(np.max(np.abs(np.diff(x[-960:, 0])))), 0.2 * float(np.max(np.abs(np.diff(x[:, 0])))))

    def test_its_own_times_move_first_and_together(self):
        before, seed = sound('retro.coin')
        x, after, how = pace.lasting(before, seed, 0.5)
        self.assertEqual(how, {'slower': 1.0, 'dry': False})
        self.assertAlmostEqual(after['params']['note'] / after['params']['tail'], before['params']['note'] / before['params']['tail'], places=6)
        self.assertGreater(after['params']['tail'], before['params']['tail'])
        self.assertEqual({k: v for k, v in after['params'].items() if k not in ('note', 'tail')}, {k: v for k, v in before['params'].items() if k not in ('note', 'tail')})
        self.assertEqual(before, sound('retro.coin')[0])

    def test_beyond_their_ranges_the_whole_is_slower(self):
        before, seed = sound('ui.toggle_on')
        x, after, how = pace.lasting(before, seed, 0.3)
        self.assertEqual(after['params']['length'], recipes.get('ui.toggle_on').param('length').hi)
        self.assertGreater(how['slower'], 1.5)
        spec = variants.spec_for(after, seed, 0)[0]
        slow = variants.slower(spec, 2.0)
        for a, b in zip(spec['layers'], slow['layers']):
            self.assertAlmostEqual(b['length'], 2 * a['length'])
            self.assertAlmostEqual(b['start'], 2 * a['start'])
            if isinstance(a['env'], dict):
                self.assertAlmostEqual(b['env']['decay'], 2 * a['env']['decay'])
            else:
                self.assertEqual([[2 * t, v] for t, v, *_ in a['env']], [p[:2] for p in b['env']])
        self.assertEqual(spec, variants.spec_for(after, seed, 0)[0])

    def test_no_sound_is_squeezed_past_what_it_is(self):
        """A clang of two seconds asked for in a tenth of one: cut short, and not played twenty times as fast."""
        for recipe in ('impact.metal_clang', 'retro.explosion'):
            x, _, how = pace.lasting(*sound(recipe), 0.1)
            self.assertEqual(how['slower'], 0.5)
            self.assertAlmostEqual(len(x) / RATE, 0.1, delta=0.004)

    def notes(self, x):
        """How many sounds with nothing between them: two parts of a twentieth of the peak that lie 100 frames or more apart are two."""
        return int(np.sum(np.diff(np.flatnonzero(np.abs(x[:, 0]) > 0.05 * np.max(np.abs(x)))) > 100)) + 1

    def test_no_note_of_a_sound_is_left_out(self):
        """Six beeps asked for in a tenth of a second were five: the sixth would have begun when the file had ended."""
        for beeps, seconds, least in ((6, 0.1, 0.14), (5, 0.061, 0.11), (4, 0.059, 0.09)):
            beep = sound('scifi.console_beep', beeps=beeps)
            with self.subTest(beeps=beeps):
                with self.assertRaisesRegex(pace.TooShort, rf'^{seconds:g} s is too short: the last of its {beeps} notes would not be in it, and {least:.2f} s holds them all$'):
                    pace.lasting(*beep, seconds)
                self.assertEqual(self.notes(pace.lasting(*beep, least)[0]), beeps)
        self.assertEqual(self.notes(pace.lasting(*sound('scifi.console_beep', beeps=6), 0.2)[0]), 6)
        for recipe, seconds, count in (('retro.extra_life', 0.06, 6), ('ui.error', 0.035, 2), ('magic.cast', 0.1, 5)):                     # held one after the other by one voice; two buzzes; a chord that is spread
            with self.subTest(recipe=recipe), self.assertRaisesRegex(pace.TooShort, f'the last of its {count} notes'):
                pace.lasting(*sound(recipe), seconds)

    def test_the_length_that_holds_them_all_does(self):
        for recipe in ('magic.sparkle', 'retro.powerup', 'ui.close', 'ui.success'):
            with self.subTest(recipe=recipe):
                with self.assertRaises(pace.TooShort) as short:
                    pace.lasting(*sound(recipe), 0.02)
                least = float(str(short.exception).split(' s holds')[0].split()[-1])
                self.assertAlmostEqual(len(pace.lasting(*sound(recipe), least)[0]) / RATE, least, delta=0.02 * least + 0.002)
                with self.assertRaises(pace.TooShort):
                    pace.lasting(*sound(recipe), 0.8 * least)

    def test_a_note_is_not_faded_away_for_a_few_hundredths_of_a_second(self):
        """Six beeps in 0.91 s were 0.93 s long, and the sixth lay in the fade that made up for it: 9 dB softer than the first."""
        x, _, how = pace.lasting(*sound('scifi.console_beep', beeps=6, base_hz=659.26), 0.91)
        self.assertAlmostEqual(len(x) / RATE, 0.91, delta=0.02)
        self.assertEqual(self.notes(x), 6)
        level = [float(np.max(np.abs(part))) for part in np.array_split(x[:, 0], 6)]
        self.assertGreater(level[-1], 0.9 * level[0])
        self.assertGreater(how['slower'], 0.95)
        x, _, how = pace.lasting(*sound('scifi.power_down', start_hz=620), 0.55)
        self.assertAlmostEqual(len(x) / RATE, 0.55, delta=0.012)

    def test_a_crackle_is_no_note_and_no_more_are_a_noises_steps(self):
        for recipe, seconds in (('scifi.explosion', 0.08), ('retro.explosion', 0.05), ('retro.hit', 0.02)):
            with self.subTest(recipe=recipe):
                self.assertAlmostEqual(len(pace.lasting(*sound(recipe), seconds)[0]) / RATE, seconds, delta=0.004)

    def test_one_whose_own_times_go_by_steps_is_as_long_as_asked_too(self):
        """A chip's frames are a sixtieth of a second: a blip of a tenth was 0.094 s long."""
        for hz, seconds in ((440, 0.1), (660, 0.1), (880, 0.1), (587.33, 0.154)):
            with self.subTest(hz=hz, seconds=seconds):
                self.assertAlmostEqual(len(pace.lasting(*sound('retro.blip', base_hz=hz), seconds)[0]) / RATE, seconds, delta=0.02 * seconds + 0.001)
        x, _, how = pace.lasting(*sound('retro.powerup', base_hz=293.66, rise=12), 0.431)                      # one note more, or one fewer
        self.assertAlmostEqual(len(x) / RATE, 0.431, delta=0.01)
        self.assertGreater(how['slower'], 0.85)

    def test_a_pace_is_kept_while_it_holds_the_notes(self):
        two, seed = sound('scifi.console_beep', beeps=2)
        x, short, how = pace.lasting(two, seed, 0.05)
        self.assertLess(how['slower'], 0.9)
        y, again, kept = pace.lasting(dict(short, params=dict(short['params'], base_hz=900.0)), seed, 0.05, 0, how)
        self.assertEqual((again['params']['beep_length'], kept), (short['params']['beep_length'], how))
        x, two, how = pace.lasting(two, seed, 0.1)
        y, again, kept = pace.lasting(dict(two, params=dict(two['params'], beeps=4)), seed, 0.1, 0, how)
        self.assertLess(again['params']['beep_length'] * kept['slower'], two['params']['beep_length'] * how['slower'])
        self.assertEqual(self.notes(y), 4)
        with self.assertRaises(pace.TooShort):
            pace.lasting(dict(two, params=dict(two['params'], beeps=6)), seed, 0.1, 0, how)

    def test_each_of_several_keeps_its_notes_too(self):
        """The others were played as the first is, but each has times of its own: of a power-up's five the second to the fourth had lost their last note."""
        def last_note(sound, seed, variant, how, seconds):
            """By how much the last fortieth of a second of its notes is faded."""
            x = pace.played(sound, seed, variant, **how)[0]
            at = int(round(max(p[0] for layer in variants.slower(variants.spec_for(sound, seed, variant)[0], how['slower'])['layers'] for p in layer['pitch'] if p[2:] == ['hold']) * RATE))
            return float(np.max(np.abs(pace.ended(x, seconds)[at:at + 1200]), initial=0.0) / np.max(np.abs(x[at:at + 1200])))
        up, seed = sound('retro.powerup', base_hz=293.66, rise=12)
        first, moved, each = pace.each_lasting(up, seed, 0.48, count=5)
        alone, same, how = pace.lasting(up, seed, 0.48)
        self.assertEqual((first.tobytes(), moved, each[0]), (alone.tobytes(), same, how))
        self.assertLess(min(last_note(moved, seed, v, how, 0.48) for v in range(1, 5)), 0.1)                    # as the first is played
        for v, own in enumerate(each):
            with self.subTest(variant=v):
                self.assertGreater(last_note(moved, seed, v, own, 0.48), 0.6)
        self.assertIn(how, each[1:])                                                                          # where that holds its notes it is as the first
        beep, seed = sound('scifi.console_beep', beeps=5)
        with self.assertRaises(pace.TooShort) as short:
            pace.each_lasting(beep, seed, 0.05, count=5)
        least = float(str(short.exception).split(' s holds')[0].split()[-1])
        self.assertGreaterEqual(short.exception.least, max(self.least_of(beep, seed, 0.05, v) for v in range(5)))
        pace.each_lasting(beep, seed, least, count=5)

    def least_of(self, sound, seed, seconds, variant):
        with self.assertRaises(pace.TooShort) as short:
            pace.lasting(sound, seed, seconds, variant)
        return short.exception.least

    def test_a_short_one_has_no_echo_and_keeps_it_where_there_is_time(self):
        zap, seed = sound('scifi.zap')
        self.assertTrue(pace.lasting(zap, seed, 0.12)[2]['dry'])
        self.assertFalse(pace.lasting(zap, seed, 0.4)[2]['dry'])
        self.assertFalse(pace.lasting(*sound('ui.select'), 0.03)[2]['dry'])

    def test_one_that_cannot_go_so_far_is_as_long_as_it_can_be(self):
        x, _, how = pace.lasting(*sound('ui.tick'), 5.0)
        self.assertEqual(how['slower'], pace.SLOWER[1])
        self.assertLess(len(x) / RATE, 4.0)
        self.assertGreater(last(x), 0.85 * len(x) / RATE)                      # and no silence for the rest

    def test_everything_that_runs_along_a_layer_is_slower_with_it(self):
        layer = {'start': 0.1, 'length': 0.4, 'gain_db': -3.0, 'pitch': [[0, 440], [0.2, 880, 'exp']], 'env': {'attack': 0.01, 'hold': 0.02, 'decay': 0.3, 'curve': 2},
                 'source': {'type': 'fm', 'ratio': 2.0, 'index': [[0, 3], [0.1, 0]]}, 'filter': {'type': 'lowpass', 'cutoff': [[0, 500], [0.3, 4000]], 'q': 0.7}}
        spec = {'layers': [layer], 'chain': {'delay': {'time': 0.1}}}
        after = variants.slower(spec, 2)
        self.assertEqual(after, {'layers': [{'start': 0.2, 'length': 0.8, 'gain_db': -3.0, 'pitch': [[0, 440], [0.4, 880, 'exp']], 'env': {'attack': 0.02, 'hold': 0.04, 'decay': 0.6, 'curve': 2},
                                             'source': {'type': 'fm', 'ratio': 2.0, 'index': [[0, 3], [0.2, 0]]}, 'filter': {'type': 'lowpass', 'cutoff': [[0, 500], [0.6, 4000]], 'q': 0.7}}],
                                 'chain': {'delay': {'time': 0.1}}})
        self.assertEqual(layer['start'], 0.1)


if __name__ == '__main__':
    unittest.main()
