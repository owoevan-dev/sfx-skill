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
            for seconds in (0.12, 0.3):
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
        """A chord of a second asked for in a tenth of one: cut short, and not played ten times as fast."""
        x, _, how = pace.lasting(*sound('magic.cast'), 0.1)
        self.assertGreaterEqual(how['slower'], 0.5)
        self.assertAlmostEqual(len(x) / RATE, 0.1, delta=0.004)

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
