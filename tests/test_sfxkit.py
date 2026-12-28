"""sfxkit: the builders a project script is written with give plain project JSON that validates and renders."""
import json
import subprocess
import sys
import unittest

import numpy as np

import helpers
import sfxkit
import test_samples as ts
from sfxkit import (bp, clip, crack, decay, effects, equal_power, fm, hp, lands, looped, lp, modal, noise, rec, rumble, save, sound, speed,
                    swell, take, thump, tone, whoosh, wind)
from sfxlib import project, render, samples, wav

RATE = 48000


def validated(layers, **extra):
    return project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 1,
                             'sounds': [sound('x', 'impact', 'a note', layers, **extra)]})['sounds'][0]


class Builders(unittest.TestCase):
    def test_every_synthesis_block_is_a_valid_layer(self):
        validated([tone(0.0, 0.2, 440.0), tone(0.1, 0.2, 880.0, wave='saw', filt=lp(3000), vibrato={'rate_hz': 5.0, 'depth_cents': 8.0},
                                               tremolo={'rate_hz': 40.0, 'depth': 0.5}),
                   noise(0.0, 0.3, 'white', filt=hp(2000), env=decay(0.3)), noise(0.0, 0.3, filt=bp(800, 2.0), env=swell(0.3)),
                   modal(0.0, 0.5, 300.0, 1.2), thump(0.0, 120, 45, 0.3), rumble(0.0, 150, 0.6), crack(0.0), whoosh(0.0, 0.4, 400, 3000)])

    def test_a_struck_object_can_take_its_own_ratios(self):
        layer = modal(0.0, 0.5, 300.0, 1.2, ratios=[1.0, 2.1, 3.7])
        validated([layer])
        self.assertEqual(layer['source']['ratios'], [1.0, 2.1, 3.7])
        self.assertNotIn('modes', layer['source'])

    def test_fm_and_wind_are_valid_layers(self):
        validated([fm(0.0, 0.3, 440.0, ratio=1.4, index=[[0, 2.0], [0.3, 0.2]], filt=lp(4000)),
                   wind(0.0, 1.0, band_hz=300, turbulence=0.3, gust_hz=0.5)])

    def test_the_decay_of_a_struck_object_is_described_as_the_format_gives_it(self):
        self.assertNotIn('60 dB', sfxkit.modal.__doc__)
        self.assertIn('t_d / f', sfxkit.modal.__doc__)

    def test_a_recording_with_takes_is_a_valid_layer(self):
        layer = rec('some-pack', [take('a', 0.5, denoise={'noise': [0.0, 0.3]}), take('b', 1.0, gain=-3.0), 'c'], 0.1, 0.4, cents=-200,
                    gain=-2.0, filt=hp(100), pan=-0.5, reverse=False, stretch={'factor': 1.5, 'keep_attack_ms': 20})
        validated([layer], channels=2)
        self.assertEqual(layer['source']['file'][1], {'file': 'b', 'offset': 1.0, 'gain_db': -3.0})
        self.assertEqual(layer['source']['file'][0]['denoise'], {'noise': [0.0, 0.3]})
        validated([rec('some-pack', 'a', 0.0, 0.4, denoise={'noise': [0.0, 0.3]})])

    def test_a_takes_list_from_the_events_command_can_be_passed_on(self):
        printed = json.loads('[{"file": "54269", "offset": 0.359}, {"file": "54269", "offset": 4.583}]')
        validated([rec('some-pack', printed, 0.0, 0.3)])

    def test_envelopes_begin_and_end_where_they_should(self):
        for env in (clip(1.0), decay(1.0), swell(1.0), equal_power(1.0, 0.2)):
            self.assertEqual(env[-1][1], 0)
            self.assertAlmostEqual(env[-1][0], 1.0)
            self.assertEqual(env[0][0], 0)

    def test_equal_power_keeps_the_power_through_a_crossfade(self):
        env = equal_power(1.0, 0.25)
        rise, fall = env[:len(env) // 2], env[len(env) // 2:]
        self.assertEqual(len(rise), len(fall))
        for up, down in zip(rise, fall):
            self.assertAlmostEqual(up[1] ** 2 + down[1] ** 2, 1.0, places=3)

    def test_a_moment_of_a_recording_lands_where_it_is_asked_to(self):
        self.assertAlmostEqual(speed(1200), 2.0)
        start = lands(1.5, 0.5, -1200, 3.0)                  # an octave down, the moment 1 s in plays 2 s in
        self.assertAlmostEqual(start, 1.0)


class Writing(unittest.TestCase):
    def test_save_writes_a_project_the_command_accepts(self):
        folder = helpers.scratch('sfxkit_save')
        path = save(folder / 'project.json', 'A game', [sound('blip', 'ui', 'a blip', [tone(0.0, 0.1, 880.0)])], variants=2)
        proc = subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), 'validate', str(path)], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', env=helpers.child_env())
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['variants'], 2)

    def test_a_voice_of_the_project_says_its_syllables(self):
        from sfxkit import voice
        folder = helpers.scratch('sfxkit_voice')
        layer = voice('mira', ['ma', 'ri', 'o'], start=0.1, notes=[0, 3, -2], gain=-3.0)
        self.assertEqual(layer, {'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri', 'o'], 'notes': [0, 3, -2]}, 'start': 0.1,
                                 'gain_db': -3.0})
        path = save(folder / 'project.json', 'A game', [sound('hello', 'ui', 'a greeting', [layer])], voices={'mira': {'size': 0.75}})
        p = project.validate(json.loads(path.read_text(encoding='utf-8')))
        self.assertIn('settings', p['sounds'][0]['layers'][0]['source'])
        with self.assertRaises(ValueError) as caught:
            save(folder / 'other.json', 'A game', [sound('hello', 'ui', 'a greeting', [voice('lena', ['ma'])])], voices={'mira': {}})
        self.assertIn("'lena' is not a voice of this project", str(caught.exception))

    def test_a_line_of_text_in_a_dialect(self):
        from sfxkit import babble
        folder = helpers.scratch('sfxkit_babble')
        layer = babble('mira', '你好！', emotion='happy', question='fall')
        self.assertEqual(layer['source'], {'type': 'babble', 'voice': 'mira', 'text': '你好！', 'emotion': 'happy', 'question': 'fall'})
        self.assertEqual(babble('mira', 'hi')['source'], {'type': 'babble', 'voice': 'mira', 'text': 'hi'})
        path = save(folder / 'project.json', 'A game', [sound('hello', 'voice', 'a greeting', [layer])], voices={'mira': {'dialect': 'han'}},
                    dialects={'han': {'consonants': 'soft'}})
        p = project.validate(json.loads(path.read_text(encoding='utf-8')))
        self.assertEqual(p['sounds'][0]['layers'][0]['source']['dialect']['name'], 'han')

    def test_blips_a_call_and_a_bank(self):
        from sfxkit import bank, blips, call
        folder = helpers.scratch('sfxkit_voice_forms')
        self.assertEqual(blips('mira', 'Hi!', wave='triangle')['source'], {'type': 'blips', 'voice': 'mira', 'text': 'Hi!', 'wave': 'triangle'})
        self.assertEqual(blips('mira', 'Hi!', emotion='sad')['source'], {'type': 'blips', 'voice': 'mira', 'text': 'Hi!', 'emotion': 'sad'})
        self.assertEqual(call('zib', 'hurt')['source'], {'type': 'call', 'voice': 'zib', 'call': 'hurt'})
        self.assertEqual(bank('mira_bank', 'mira', count=8, emotion='happy')['bank'], {'voice': 'mira', 'count': 8, 'emotion': 'happy'})
        path = save(folder / 'project.json', 'A game', [sound('line', 'voice', 'blips', [blips('mira', 'Hi!')]),
                                                       sound('ouch', 'voice', 'a cry', [call('zib', 'hurt')]),
                                                       bank('mira_bank', 'mira', 'her syllables', count=8)],
                    voices={'mira': {}, 'zib': {'kind': 'critter'}})
        p = project.validate(json.loads(path.read_text(encoding='utf-8')))
        self.assertEqual([s['variants'] for s in p['sounds']], [1, 1, 8])

    def test_save_refuses_a_project_with_a_mistake_and_says_where(self):
        folder = helpers.scratch('sfxkit_bad')
        with self.assertRaises(ValueError) as caught:
            save(folder / 'project.json', 'A game', [sound('blip', 'nonsense', 'x', [tone(0.0, 0.1, 880.0)])])
        self.assertIn('category', str(caught.exception))
        self.assertFalse((folder / 'project.json').exists())

    def test_save_leaves_a_file_that_is_no_sound_project_as_it_is(self):
        """The script runs in the game's folder, where some engines keep a project.json of their own."""
        folder = helpers.scratch('sfxkit_not_ours')
        sounds = [sound('blip', 'ui', 'a blip', [tone(0.0, 0.1, 880.0)])]
        for name, held in (('engine', b'{"engine": "x", "packages": "packages"}'), ('another_schema', b'{"schema": "a-game/1", "sounds": [{"id": "blip"}]}'),
                           ('list', b'["town", "cave"]'), ('text', b'my notes'), ('utf16', 'my notes'.encode('utf-16')), ('empty', b''),
                           ('no_sounds', b'{"schema": "sound-effects/1"}'), ('odd_sounds', b'{"schema": "sound-effects/1", "sounds": [{}, 3]}')):
            path = folder / name / 'project.json'
            path.parent.mkdir()
            path.write_bytes(held)
            with self.subTest(name):
                with self.assertRaises(FileExistsError) as caught:
                    save(path, 'A game', sounds)
                self.assertIn('another name', str(caught.exception))
                self.assertIn(str(path), str(caught.exception))
                self.assertEqual(path.read_bytes(), held)

    def test_save_leaves_an_earlier_set_as_it_is(self):
        """A second set in the same folder, under the name of the first: its script knows nothing of the sounds that are there."""
        folder = helpers.scratch('sfxkit_earlier_set')
        blip = lambda sid: sound(sid, 'ui', 'a blip', [tone(0.0, 0.1, 880.0)])
        path = save(folder / 'project.json', 'A game', [blip('coin'), blip('ui_click')], notes='The coin is final.')
        held = path.read_bytes()
        for name, sounds in (('others', [blip('step_wood'), blip('door')]), ('one of them', [blip('coin'), blip('door')])):
            with self.subTest(name):
                with self.assertRaises(FileExistsError) as caught:
                    save(path, 'A game', sounds)
                self.assertIn('ui_click', str(caught.exception))
                self.assertIn('another name', str(caught.exception))
                self.assertEqual(path.read_bytes(), held)
        save(path, 'A game', [blip('coin'), blip('ui_click'), blip('door')])                  # added to, it is the same set
        self.assertEqual([s['id'] for s in json.loads(path.read_text(encoding='utf-8'))['sounds']], ['coin', 'ui_click', 'door'])

    def test_a_script_run_again_writes_its_project_anew(self):
        folder = helpers.scratch('sfxkit_again')
        pitch = lambda path: json.loads(path.read_text(encoding='utf-8'))['sounds'][0]['layers'][0]['pitch']
        path = save(folder / 'project.json', 'A game', [sound('blip', 'ui', 'a blip', [tone(0.0, 0.1, 880.0)])])
        self.assertEqual(pitch(path), 880.0)
        save(path, 'A game', [sound('blip', 'ui', 'a blip', [tone(0.0, 0.1, 440.0)])])
        self.assertEqual(pitch(path), 440.0)
        path.write_bytes(b'\xef\xbb\xbf' + path.read_bytes())           # Windows PowerShell begins what it saves with a byte order mark
        save(path, 'A game', [sound('blip', 'ui', 'a blip', [tone(0.0, 0.1, 220.0)])])
        self.assertEqual(pitch(path), 220.0)


class ALoopFromARecording(unittest.TestCase):
    def test_it_renders_without_a_seam(self):
        folder = helpers.scratch('sfxkit_loop')
        rng = np.random.default_rng(11)
        x = 0.2 * rng.standard_normal((RATE * 8, 1))
        members = {'rain.wav': ts.wav_bytes(np.clip(x, -0.9, 0.9), rate=RATE), 'License.txt': ts.CC0_TEXT.encode('utf-8')}
        samples.add(ts.as_folder(folder / 'Rain Pack', members), folder / 'library', licence='CC0-1.0')
        layers = looped('rain-pack', 'rain', 4.0, 1.0, (0.5, 3.0))
        self.assertEqual([layer['bed'] for layer in layers], [True, True])
        self.assertNotIn('bed', rec('rain-pack', 'rain', 1.0, 0.2))
        proj = project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 1, 'sounds': [
            sound('rain_loop', 'ambience', 'rain', layers, use='loop', loop={'seconds': 4.0})]})
        render.render(proj, folder / 'r', samples=folder / 'library')
        check = json.loads((folder / 'r' / 'check.json').read_text(encoding='utf-8'))
        self.assertEqual([f['kind'] for f in check['flags']], [])

    def test_its_events_move_and_the_rain_goes_on(self):
        """The guide's long ambience: a recorded bed, short recordings over it and `vary.scatter_s`. In no variant may the bed stop."""
        folder = helpers.scratch('sfxkit_loop_scatter')
        t = np.arange(RATE // 4) / RATE
        members = {'rain.wav': ts.wav_bytes(np.clip(0.1 * np.random.default_rng(11).standard_normal((RATE * 8, 1)), -0.9, 0.9), rate=RATE),
                   'drop.wav': ts.wav_bytes((0.5 * np.exp(-30 * t) * np.sin(2 * np.pi * 900 * t))[:, None], rate=RATE), 'License.txt': ts.CC0_TEXT.encode('utf-8')}
        samples.add(ts.as_folder(folder / 'Rain Pack', members), folder / 'library', licence='CC0-1.0')
        proj = project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 5, 'level': {'limit_db': 0}, 'sounds': [
            sound('rain_loop', 'ambience', 'rain', looped('rain-pack', 'rain', 4.0, 1.0, (0.5, 3.0)) + [rec('rain-pack', 'drop', 1.0, 0.2, gain=6)],
                  use='loop', loop={'seconds': 4.0}, vary={'scatter_s': 1.5})]})
        render.render(proj, folder / 'r', samples=folder / 'library', page=False)
        resolved = json.loads((folder / 'r' / 'resolved.json').read_text(encoding='utf-8'))['sounds'][0]['variants']
        self.assertEqual(len({v['spec']['layers'][2]['start'] for v in resolved}), 5)
        for v in resolved:
            x = wav.read(folder / 'r' / v['file'])[0].reshape(4 * RATE, -1).mean(axis=1)
            level = 10 * np.log10(np.mean(x.reshape(-1, RATE // 20) ** 2, axis=1) + 1e-20)
            self.assertGreater(level.min(), np.median(level) - 3, v['file'])


class Effects(unittest.TestCase):
    def test_a_layer_through_effects(self):
        layer = tone(0, 0.2, 440.0)
        wet = effects(layer, 'tape', ('ring_modulator', {'carrier_frequency': 180}), tail=0.5)
        self.assertEqual(wet['surge_fx'], {'effects': [{'type': 'tape'}, {'type': 'ring_modulator', 'params': {'carrier_frequency': 180}}], 'tail': 0.5})
        self.assertNotIn('surge_fx', layer)                               # the dry layer is another one
        self.assertEqual(effects(layer, 'tape')['surge_fx'], {'effects': [{'type': 'tape'}]})
        project.validate({'schema': 'sound-effects/1', 'title': 't', 'sounds': [sound('zap', 'scifi', 'a zap', [wet])]})


class Documented(unittest.TestCase):
    def test_the_example_in_the_reference_runs(self):
        text = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'building-blocks.md').read_text(encoding='utf-8')
        code = text.split('```python')[1].split('```')[0].replace('PATH/TO/sound-effects/scripts', helpers.SCRIPTS.as_posix())
        folder = helpers.scratch('sfxkit_doc_example')
        (folder / 'build.py').write_text(code, encoding='utf-8')
        proc = subprocess.run([sys.executable, 'build.py'], cwd=folder, capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=helpers.child_env())
        self.assertEqual(proc.returncode, 0, proc.stderr)
        project.load(folder / 'village.sfx.json')

    def test_every_builder_is_in_the_reference(self):
        text = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'building-blocks.md').read_text(encoding='utf-8')
        for name in sfxkit.__all__:
            self.assertIn(f'`{name}(', text, name)

    def test_the_star_import_the_guide_uses_brings_every_builder(self):
        """`from sfxkit import *`, as building-blocks.md writes it, brings every builder the module defines, the voices' too."""
        public = sorted(name for name, value in vars(sfxkit).items()
                        if callable(value) and not name.startswith('_') and getattr(value, '__module__', '') == 'sfxkit')
        self.assertEqual(sorted(sfxkit.__all__), public)
        scope = {}
        exec('from sfxkit import *', scope)
        for name in ('voice', 'babble', 'blips', 'call', 'bank'):
            self.assertIn(name, scope)


if __name__ == '__main__':
    unittest.main()
