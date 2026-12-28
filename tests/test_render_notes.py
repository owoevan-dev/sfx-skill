"""Six notes of a render, which are no flags: recordings of two people or animals that sound at once in a voice, cries of several of them under names that
start alike, a take that plays nothing, one whose envelope hides its loudest part, a call in a voice nobody talks in, and recordings that lie well under
what is synthesized beside them."""
import itertools
import json
import shutil
import subprocess
import sys
import unittest
import warnings
from types import SimpleNamespace

import numpy as np

import helpers
import test_samples as ts
from sfxlib import check, project, render, samples, stretch, synth, wav

RATE = 48000
PERSON, ANIMAL, THING = ['Screaming', 'Human_voice'], ['Growling', 'Animal'], ['Thump_and_thud']


def voice(freq, seconds=0.6, before=0.0, floor=0.0):
    """A tone that swells and dies like a cry, after `before` seconds of next to nothing (noise of the level `floor`)."""
    n = int(seconds * RATE)
    cry = 0.5 * np.sin(2 * np.pi * freq * np.arange(n) / RATE) * np.minimum(1.0, 40 * np.sin(np.pi * (np.arange(n) + 0.5) / n) ** 2)
    x = np.concatenate([np.zeros(int(before * RATE)), cry])
    return (x + floor * np.random.default_rng(3).uniform(-1, 1, len(x)))[:, None]


def layer(name, length=0.5, **fields):
    source = {'type': 'sample', 'library': 'pack', 'file': name}
    source.update({k: fields.pop(k) for k in ('offset', 'cents', 'reverse', 'time_stretch', 'denoise') if k in fields})
    return dict({'source': source, 'length': length}, **fields)


def sound(*layers, **fields):
    return dict({'category': 'voice', 'layers': list(layers)}, **fields)


TONE = {'source': {'type': 'osc', 'wave': 'sine'}, 'pitch': 300.0, 'length': 0.3}


class Case(unittest.TestCase):
    """One render of all the sounds of a class (`SOUNDS`) from a library of recordings made here (`RECORDINGS`: name to frames and labels; `AUTHORS`: whose; `RATES`:
    the rate of one that is not at 48 kHz)."""
    KIND, AUTHORS, RATES, VOICES = None, {}, {}, {}

    @classmethod
    def setUpClass(cls):
        cls.folder = helpers.scratch(cls.__name__)
        cls.library = cls.folder / 'library'
        members = {f'{name}.wav': ts.wav_bytes(x, rate=cls.RATES.get(name, RATE)) for name, (x, _) in cls.RECORDINGS.items()}
        samples.add(ts.as_folder(cls.folder / 'Pack', dict(members, **{'License.txt': ts.CC0_TEXT.encode('utf-8')})), cls.library, licence='CC0-1.0')
        index = samples.load_index(cls.library)
        for f in index['files']:
            if cls.RECORDINGS[f['file']][1] is not None:
                f['labels'] = cls.RECORDINGS[f['file']][1]
            if f['file'] in cls.AUTHORS:
                f['author'] = cls.AUTHORS[f['file']]
        (cls.library / 'index.json').write_text(json.dumps(index), encoding='utf-8')
        cls.out = cls.folder / 'render'
        render.render(cls.project(cls.SOUNDS), cls.out, samples=cls.library, page=False)
        cls.report = json.loads((cls.out / 'check.json').read_text(encoding='utf-8'))

    @classmethod
    def project(cls, sounds):
        return project.validate({'schema': 'sound-effects/1', 'title': 't', 'seed': 3, 'variants': 1, 'voices': cls.VOICES,
                                 'sounds': [dict(fields, id=name) for name, fields in sounds.items()]})

    def said(self, name):
        """The note's words on a sound, or None."""
        found = [n for n in self.report['notes'] if n['kind'] == self.KIND and n['sound'] == name]
        self.assertLessEqual(len(found), 1)
        return found[0]['message'] if found else None

    def none(self, *names):
        for name in names:
            with self.subTest(sound=name):
                self.assertIsNone(self.said(name))

    def test_they_are_no_flags(self):
        self.assertFalse({'voices_together', 'voices_apart', 'synthesized_cries', 'silent_take', 'faded_take', 'recordings_under'} & {f['kind'] for f in self.report['flags']})


class TwoVoices(Case):
    KIND = 'voices_together'
    RECORDINGS = {'man': (voice(150), PERSON), 'beast': (voice(90), ANIMAL), 'woman': (voice(240), PERSON), 'fall': (voice(60), THING), 'own': (voice(130), None), 'yelp': (voice(200, seconds=0.2), PERSON),
                  'burp': (voice(110), ['Burping_and_eructation']), 'breath': (voice(300), ['Breathing', 'Respiratory_sounds']),
                  'late_man': (voice(150, before=0.7, floor=0.001), PERSON), 'late_beast': (voice(90, before=0.7, floor=0.001), ANIMAL),
                  **{name: (np.concatenate([voice(freq), 10 ** (-37 / 20) * voice(freq, before=0.4)]), labels) for name, freq, labels in (('twice', 170, PERSON), ('twice_beast', 90, ANIMAL))}}  # a second cry far under the first
    LOOP = {'use': 'loop', 'loop': {'seconds': 2.0}}
    SOUNDS = {
        'two': sound(layer('man'), layer('fall'), layer('beast')),
        'three': sound(layer('man'), layer('beast'), layer('woman')),
        'burp': sound(layer('man'), layer('burp')),
        'breath': sound(layer('man'), layer('breath')),
        'copy': sound(layer('man'), layer('man', cents=-1200, time_stretch={'factor': 0.5})),
        'after': sound(layer('man', length=0.3), layer('beast', length=0.3, start=0.24)),
        'into': sound(layer('man', length=0.3), layer('beast', length=0.3, start=0.12)),
        'far_under': sound(layer('man'), layer('beast', gain_db=-20.0)),
        'under': sound(layer('man'), layer('beast', gain_db=-10.0)),
        'raised': sound(layer('twice', length=0.6, offset=1.0, gain_db=24.0), layer('beast', gain_db=-13.0)), 'not_raised': sound(layer('twice', length=0.6, offset=1.0), layer('beast')),
        'raised_low': sound(layer('twice', length=0.6, offset=1.0, gain_db=9.0), layer('beast', gain_db=-28.0)), 'both_far': sound(layer('twice', length=0.6, offset=1.0), layer('twice_beast', length=0.6, offset=1.0)),
        'thing': sound(layer('man'), layer('fall')),
        'hushed': sound(TONE, layer('late_man', length=0.4), layer('late_beast', length=0.4)),        # both takes end before the cry: neither is heard
        'shut': sound(TONE, layer('man', env=[[0, 0], [0.5, 0]]), layer('beast', env=[[0, 0], [0.5, 0]])),
        'own': sound(layer('man'), layer('own')),                               # a person's own recordings carry no labels
        'crowd': sound(layer('man'), layer('beast'), category='ambience'),
        'takes': sound(layer(['beast', 'yelp', 'man']), layer('beast'), variants=3),
        'round': sound(layer('man', start=1.7), layer('beast', start=0.0), **LOOP),
        'apart': sound(layer('man', start=1.7), layer('beast', start=0.45), **LOOP)}

    def test_two_recorded_voices_at_once_are_noted_with_their_layers(self):
        for words in ('layers 1 and 3 of two_01', '0.5', 'octave lower'):
            self.assertIn(words, self.said('two'))
        for name in ('burp', 'breath', 'under', 'raised', 'raised_low', 'both_far'):        # by their levels beside each other: the sound is levelled afterwards
            self.assertIn('layers 1 and 2', self.said(name))

    def test_every_layer_that_sounds_with_another_is_named_in_one_note(self):
        self.assertIn('layers 1, 2 and 3', self.said('three'))

    def test_what_is_one_voice_at_a_time_gets_none(self):
        self.none('copy', 'after', 'far_under', 'not_raised')                                 # its own octave, a fade from one to the other, a voice 20 dB under
        self.assertIsNotNone(self.said('into'))                                 # the same two, further into each other

    def test_what_is_no_voice_gets_none(self):
        self.none('thing', 'own', 'crowd', 'hushed', 'shut')

    def test_the_file_that_holds_two_for_the_longest_is_named(self):
        self.assertRegex(self.said('takes'), r'of takes_03, for up to 0\.[45]')      # the first plays one recording twice, the second a short cry

    def test_a_loops_voices_are_read_round_its_join(self):
        self.assertIsNotNone(self.said('round'))
        self.none('apart')

    def test_a_render_made_before_the_note_is_still_checked(self):
        old = self.folder / 'old'
        shutil.copytree(self.out, old)
        resolved = json.loads((old / 'resolved.json').read_text(encoding='utf-8'))
        for s in resolved['sounds']:
            for v in s['variants']:
                for row in v['layers']:
                    row.pop('sounds_with', None)
        (old / 'resolved.json').write_text(json.dumps(resolved), encoding='utf-8')
        self.assertEqual([n for n in check.run(old)['notes'] if n['kind'] == self.KIND], [])


def tick(rate):
    """A second of plain silence but for one frame in the middle."""
    return np.where(np.arange(rate) == rate // 2, 0.5, 0.0)[:, None]


def fall(**fields):
    return sound(TONE, layer(fields.pop('name', 'fall'), **fields), category='impact', variants=fields.pop('variants', 1))


def struck(at, rate=RATE):
    """A second of plain silence with one strike in it, `at` seconds from its start."""
    t = np.arange(rate) / rate - at
    return (0.7 * np.where(t >= 0, np.exp(-30 * np.maximum(t, 0.0)) * np.sin(2 * np.pi * 200 * t), 0.0))[:, None]


KEPT = {'factor': 4.0, 'keep_attack_ms': 80}


class ASilentTake(Case):
    KIND = 'silent_take'
    RECORDINGS = {'fall': (voice(80, before=0.5, floor=0.0005), THING), 'hush': (voice(80, before=0.5), THING),
                  'twice': (np.concatenate([voice(80), 0.05 * voice(80, before=0.4)]), THING),
                  'edge': (struck(0.505), THING), 'edge_44': (struck(0.505, 44100), THING), 'bump': (struck(0.05), THING),
                  'kept_long': (struck(0.084), THING), 'kept_long_back': (struck(0.084)[::-1], THING), 'kept_short': (struck(0.03), THING), 'kept_short_back': (struck(0.03)[::-1], THING),
                  'brief': (struck(0.009), THING), 'brief_44': (struck(0.009, 44100), THING), 'tick': (tick(48000), THING), 'tick_44': (tick(44100), THING), 'tick_96': (tick(96000), THING),
                  **{f'under_{db}': (np.concatenate([voice(80), 10 ** (-db / 20) * voice(80, before=0.4)]), THING) for db in (33, 37)}}
    RATES = {'edge_44': 44100, 'brief_44': 44100, 'tick_44': 44100, 'tick_96': 96000}
    SOUNDS = {
        'before': fall(length=0.4, offset=0.05),
        'there': fall(length=0.4, offset=0.48),
        'quiet': fall(length=0.4, offset=0.48, gain_db=-50.0),
        'filtered': fall(length=0.4, offset=0.48, filter={'type': 'highpass', 'cutoff': 8000}),
        'soft': fall(name='twice', length=0.5, offset=1.0),                     # a second strike 26 dB under the first
        'late': fall(length=1.6, env=[[0, 0], [1.2, 0], [1.4, 1], [1.6, 0]]),   # opens after the recording has ended
        'octave': fall(length=0.4, cents=-1200),                                # half as much of the recording
        'stretched': fall(length=0.4, time_stretch={'factor': 2.0}),
        'stretched_after': fall(length=0.4, time_stretch={'factor': 2.0, 'keep_attack_ms': 100}),               # 0.1 s as it was, 0.3 s of 0.15
        'reversed': fall(length=0.4, reverse=True),
        'reversed_late': fall(length=0.3, reverse=True, offset=0.7),            # counted from the reversed recording's start
        'edge': fall(name='edge', length=0.5045),                               # plain silence, to within the 10 ms in which the sound begins
        'kept': sound(layer('bump', length=1.0, time_stretch=KEPT, env={'attack': 0.002, 'decay': 0.3})),       # its attack at its own speed
        'kept_late': fall(name='edge', length=1.4, time_stretch={'factor': 4.0, 'keep_attack_ms': 480}, env=[[0, 0], [0.5, 0], [0.55, 1], [0.7, 1], [0.8, 0], [1.4, 0]]),
        'closed': fall(length=0.8, env=[[0, 1], [0.3, 0], [0.8, 0]]),
        'gated': fall(name='edge', length=1.0, env=[[0, 1], [0.3, 1], [0.31, 0], [0.79, 0], [0.8, 1], [1, 0]]),       # its one strike falls where the envelope is shut
        'open_twice': fall(name='edge', length=1.0, env=[[0, 1], [0.2, 1], [0.21, 0], [0.45, 0], [0.46, 1], [0.9, 1], [1, 0]]),                     # and here where it is open again
        'mono_33': fall(name='under_33', length=0.5, offset=1.0), 'mono_37': fall(name='under_37', length=0.5, offset=1.0),
        'stereo_33': dict(fall(name='under_33', length=0.5, offset=1.0), channels=2), 'stereo_37': dict(fall(name='under_37', length=0.5, offset=1.0), channels=2),
        'level': fall(length=0.8, env=[[0, 0.02], [0.8, 0.02]]),                # an envelope used as a level
        'shut': fall(length=0.4, env=[[0, 0], [0.4, 0]]),
        'every': sound(TONE, layer('fall', length=0.4), category='impact', variants=3),
        'one': sound(TONE, layer([{'file': 'fall', 'offset': at} for at in (0.5, 0.0, 0.5)], length=0.3), category='impact', variants=3)}

    def test_a_take_cut_from_before_the_sound_is_noted_with_where_the_sound_begins(self):
        for words in ('layer 2 (pack/fall) in before_01', '0.05 to 0.45 s', 'begins at 0.5', '--events pack/fall'):
            self.assertIn(words, self.said('before'))

    def test_a_take_with_the_sound_in_it_gets_none_however_quiet_the_layer(self):
        self.none('there', 'quiet', 'filtered', 'soft', 'reversed', 'level', 'shut', 'kept', 'kept_late', 'open_twice')

    def test_it_is_as_far_under_its_recording_in_stereo(self):
        self.none('mono_33', 'stereo_33')
        self.assertTrue(self.said('mono_37') and self.said('stereo_37'))
        resolved = json.loads((self.out / 'resolved.json').read_text(encoding='utf-8'))
        for name in ('mono_37', 'stereo_37'):                                    # noted, and still played
            self.assertGreater(next(s for s in resolved['sounds'] if s['id'] == name)['variants'][0]['layers'][1]['peak_db'], -60, name)

    def test_a_sound_that_falls_where_the_envelope_is_shut_is_none(self):
        for words in ('0.00 to 1.00 s', 'where its envelope is open', 'begins at 0.50 s'):
            self.assertIn(words, self.said('gated'))

    def test_the_times_are_the_recordings_own(self):
        for name, words in (('octave', '0.00 to 0.20 s'), ('stretched', '0.00 to 0.20 s'), ('stretched_after', '0.00 to 0.25 s'), ('reversed_late', '0.70 to 1.00 s'), ('closed', '0.00 to 0.29 s'), ('late', '1.10 to 1.10 s'), ('edge', '0.00 to 0.50 s')):
            with self.subTest(sound=name):
                self.assertIn(words, self.said(name))

    def test_the_same_take_in_every_variant_is_one_note(self):
        self.assertIn('every_01 and 2 more', self.said('every'))
        self.assertIn('in one_02:', self.said('one'))

    def test_a_sound_of_nothing_else_stops_and_says_which_take_and_where_it_begins(self):
        with self.assertRaises(render.RenderError) as caught:
            render.render(self.project({'cry': sound(layer('hush', length=0.4))}), self.folder / 'silent', samples=self.library, page=False)
        for words in ('cry_01 is silent', 'layer 1 (pack/hush)', '0.00 to 0.40 s', 'begins at 0.5'):
            self.assertIn(words, str(caught.exception))

    def test_a_cut_from_plain_silence_is_silent_however_it_is_moved(self):
        """Moved in pitch or stretched, a cut that ends just before the sound holds what the change rings into the silence there: levelled, a loud whistle."""
        shut = [[0, 1], [0.85, 1], [0.9, 0], [1.2, 0]]
        near = [dict(name=name, **f) for name in ('edge', 'edge_44') for f in ({'length': 0.505, 'offset': 0.0}, {'length': 0.75, 'time_stretch': {'factor': 1.5}}, {'length': 0.505, 'offset': 0.495, 'reverse': True, 'cents': -1200},
                                                                               {'length': 0.3, 'cents': -1200}, {'length': 2.0, 'time_stretch': {'factor': 4.0}})]
        near += [dict(name=name, **f) for name in ('brief', 'brief_44') for f in ({'length': 0.008}, {'length': 0.034, 'cents': -2400}, {'length': 0.034, 'cents': -2400, 'reverse': True, 'offset': 0.9912})]
        for k, (fields, channels) in enumerate(itertools.product((*near, {'length': 0.9, 'cents': -1200}, {'length': 0.38, 'cents': 400}, {'length': 0.6, 'time_stretch': {'factor': 1.25}},
                                                                  {'length': 0.9, 'cents': -500, 'time_stretch': {'factor': 1.4}}, {'length': 1.2, 'cents': -1200, 'env': shut}, {'length': 0.985, 'cents': -1200, 'denoise': {'noise': [0.0, 0.3]}}), (1, 2))):
            with self.assertRaises(render.RenderError, msg=(fields, channels)) as caught:
                render.render(self.project({'cut': dict(sound(layer(**{'name': 'edge', **fields}), category='impact'), channels=channels)}), self.folder / f'cut_{k}', samples=self.library, page=False)
            for words in ('cut_01 is silent', f"layer 1 (pack/{fields.get('name', 'edge')})", 'begins at 0.'):
                self.assertIn(words, str(caught.exception), (fields, channels))
        render.render(self.project({'cut': sound(layer('edge', length=1.1, cents=-1200), category='impact')}), self.folder / 'reached', samples=self.library, page=False)     # this one is not

    def test_a_click_as_short_as_one_frame_is_no_silence(self):
        for name in ('tick', 'tick_44', 'tick_96'):
            for k, fields in enumerate(({}, {'cents': -1200}, {'reverse': True})):
                out = self.folder / f'{name}_{k}'
                render.render(self.project({'cut': sound(layer(name, length=0.4, offset=0.4, **fields), category='impact')}), out, samples=self.library, page=False)
                self.assertEqual(json.loads((out / 'check.json').read_text(encoding='utf-8'))['notes'], [], (name, fields))

    def test_silence_needs_no_take_of_its_effects(self):
        """None is recorded of it, so a render that plays the takes kept asks for none."""
        wet = lambda length: sound(TONE, dict(layer('edge', length=length, cents=-1200), surge_fx={'effects': [{'type': 'ring_modulator'}]}), category='impact')
        render.render(self.project({'cut': wet(0.9)}), self.folder / 'dry', samples=self.library, page=False, takes=self.folder / 'takes')
        with self.assertRaisesRegex(render.RenderError, 'no recorded take'):
            render.render(self.project({'cut': wet(1.1)}), self.folder / 'wet', samples=self.library, page=False, takes=self.folder / 'takes')

    def test_silence_is_silent_through_effects_too(self):
        """A take of the effects recorded before, when the silence rang, is not played in its place."""
        kept = SimpleNamespace(fx=True, effects=lambda layer, dry, *_: np.full_like(dry, 0.25))
        for length, plays in ((0.6, False), (1.0, True)):
            wet = synth.layer_signal(dict(layer('edge', length=length, time_stretch={'factor': 1.25}), surge_fx={'effects': []}), 1, 0, instruments=kept, samples=samples.Library(self.library), info={})
            self.assertEqual(bool(np.any(wet)), plays, length)

    def test_a_strike_just_after_a_kept_attack_is_played(self):
        """For 10 ms after it the recording goes on at its own speed under the stretched rest, which has come much less far in it by then."""
        for name, at, stretch in (('kept_long', 0.084, {'factor': 4.0, 'keep_attack_ms': 80}), ('kept_long', 0.084, {'factor': 0.25, 'keep_attack_ms': 80}), ('kept_short', 0.03, {'factor': 16.0, 'keep_attack_ms': 25})):
            for back in (False, True):
                cut = dict({'length': at + 0.006, 'time_stretch': stretch}, **({'reverse': True} if back else {}))
                out = self.folder / f"{name}_{stretch['factor']}_{back}"
                render.render(self.project({'cut': sound(layer(name + '_back' * back, **cut), category='impact')}), out, samples=self.library, page=False)
        with self.assertRaisesRegex(render.RenderError, 'cut_01 is silent'):
            render.render(self.project({'cut': sound(layer('kept_long', length=0.083, time_stretch={'factor': 4.0, 'keep_attack_ms': 80}), category='impact')}), self.folder / 'before_it', samples=self.library, page=False)

    def test_a_mono_sound_plays_the_channel_that_sounds_in_its_cut(self):
        """The louder of the two where the layer plays, not where the recording goes on after it: a hit in the left right after a cut that only the right sounds in."""
        library = helpers.scratch('notes_split') / 'library'
        clips = library.parent / 'clips'
        clips.mkdir()
        t = np.arange(RATE) / RATE
        right = np.where(t < 0.5, 0.01 * np.sin(2 * np.pi * 300 * t), 0.0)
        left = np.where(t >= 0.5, 0.8 * np.exp(-20 * np.maximum(t - 0.5, 0.0)) * np.sin(2 * np.pi * 900 * t), 0.0)
        (clips / 'split.wav').write_bytes(ts.wav_bytes(np.stack([left, right], axis=1), rate=RATE))
        samples.add(clips, library, licence='own', pack='pack')
        lib = samples.Library(library)
        for source, hz in (({'cents': -1200}, 150), ({}, 300), ({'time_stretch': {'factor': 2.0}}, 300), ({'time_stretch': {'factor': 2.0}, 'offset': 0.1}, 300)):
            length = 0.5 if not source else 1.0 - 2 * source.get('offset', 0.0)
            x = synth.layer_signal(layer('split', length=length, env=[[0, 1], [length, 1]], **source), 1, 0, samples=lib, info={})
            part = x[4800:-4800]
            self.assertAlmostEqual(np.argmax(np.abs(np.fft.rfft(part * np.hanning(len(part))))) * RATE / len(part), hz, delta=4, msg=str(source))

    def test_a_strike_in_one_channel_just_after_a_kept_attack_is_in_a_mono_sound(self):
        """For 10 ms the recording goes on there at its own speed: what it plays then says which channel is the louder, too."""
        folder = helpers.scratch('notes_split_kept')
        clips = folder / 'clips'
        clips.mkdir()
        t = np.arange(RATE) / RATE
        left = 0.01 * np.sin(2 * np.pi * 300 * t)
        right = np.where(t >= 0.084, 0.8 * np.exp(-400 * np.maximum(t - 0.084, 0.0)) * np.sin(2 * np.pi * 900 * t), 0.0)
        (clips / 'split.wav').write_bytes(ts.wav_bytes(np.stack([left, right], axis=1), rate=RATE))
        samples.add(clips, folder / 'library', licence='own', pack='pack')
        x = synth.layer_signal(layer('split', length=0.09, env=[[0, 1], [0.09, 1]], time_stretch={'factor': 4.0, 'keep_attack_ms': 80}), 1, 0,
                               samples=samples.Library(folder / 'library'), info={})
        self.assertGreater(np.max(np.abs(x)), 0.2)

    def test_a_mono_sound_plays_the_channel_that_its_envelope_lets_through(self):
        """One clean step out of a recording whose other channel holds a louder knock later on: the envelope closes before the knock, or has all but faded by then."""
        folder = helpers.scratch('notes_split_closed')
        clips = folder / 'clips'
        clips.mkdir()
        t = np.arange(RATE) / RATE

        def strike(at, hz, level, fall=60):
            return np.where(t >= at, level * np.exp(-fall * np.maximum(t - at, 0.0)) * np.sin(2 * np.pi * hz * (t - at)), 0.0)
        hiss = np.random.default_rng(6).standard_normal((2, RATE))
        for name, sides in (('knock', (strike(0.5, 900, 0.8), strike(0.1, 300, 0.1))), ('first', (strike(0.05, 900, 0.8), strike(0.4, 300, 0.1))),
                            ('kept', (strike(0.32, 900, 0.9, 400), strike(0.01, 300, 0.17))),
                            ('faint', (strike(0.5, 900, 0.8), strike(0.1, 300, 0.01))), ('ring', (strike(0.2, 900, 0.8, 4), strike(0.02, 300, 0.06, 400))),
                            ('last', (strike(0.09, 900, 0.8, 400), strike(0.01, 300, 0.1))), ('ends', (strike(0.085, 900, 0.8, 400)[:4320], strike(0.02, 300, 0.1)[:4320])),
                            ('lopsided', (1e-4 * hiss[0], strike(0.5, 300, 0.8) + 0.8e-4 * hiss[1])), ('late', (strike(0.089, 900, 0.8, 1000), strike(0.02, 300, 0.04, 400))),
                            ('sharp', (strike(0.3, 900, 0.8, 800), strike(0.3, 300, 0.145, 40))),
                            ('next', (strike(0.556, 900, 0.8) + strike(0.04, 300, 0.004), strike(0.04, 300, 0.08) + strike(0.556, 900, 0.04))),
                            ('soft', (strike(0.01, 900, 0.06, 200) + strike(0.1, 300, 0.08), strike(0.1, 300, 0.8) + strike(0.01, 900, 0.006, 200))),
                            ('both', (strike(0.001, 300, 0.08, 400) + strike(0.06, 1800, 0.8), strike(0.001, 300, 0.4, 400) + strike(0.06, 1800, 0.04))),
                            ('early', (0.03 * np.sin(2 * np.pi * 300 * t), strike(0.028, 900, 0.8))), ('click', (strike(0.028, 900, 0.8) * (t < 0.03), strike(0.08, 300, 0.3))),
                            ('tick', (0.8 * np.sin(2 * np.pi * 1500 * t) * ((t >= 0.023) & (t < 0.024)), 0.075 * np.sin(2 * np.pi * 300 * t)))):
            (clips / f'{name}.wav').write_bytes(ts.wav_bytes(np.stack(sides, axis=1), rate=RATE))
        samples.add(clips, folder / 'library', licence='own', pack='pack')
        lib = samples.Library(folder / 'library')
        closes = lambda at, length: {'length': length, 'env': [[0, 1], [at, 1], [at + 0.002, 0], [length, 0]]}
        opens = lambda at, length: {'length': length, 'env': [[0, 0], [at, 0], [at + 0.002, 1], [length, 1]]}
        fades = lambda at, length, db: {'length': length, 'env': [[0, 1], [at - 0.12, 1, 'db'], [at, 10 ** (-db / 20), 'db'], [length, 10 ** (-(db + 20) / 20)]]}
        double, smeared = {'factor': 2.0}, {'factor': 2.0, 'method': 'smear'}
        for name, fields in (('knock', closes(0.45, 0.75)), ('knock', dict(closes(0.9, 1.5), cents=-1200)), ('knock', dict(closes(0.9, 1.5), time_stretch={'factor': 2.0})),
                             ('knock', dict(closes(0.225, 0.4), cents=1200)), ('knock', dict(closes(0.45, 0.75), time_stretch={'factor': 1.0, 'keep_attack_ms': 80})),
                             ('knock', {'length': 0.75, 'env': [[0, 0.001, 'db'], [0.1, 1, 'db'], [0.4, 0.001, 'db'], [0.75, 0.0001]]}),       # faded by 60 dB, not shut
                             ('knock', dict(opens(0.12, 0.6), reverse=True, offset=0.4)), ('first', opens(0.35, 0.7)), ('first', dict(opens(0.7, 1.4), cents=-1200)),
                             ('first', dict(opens(1.4, 2.4), time_stretch={'factor': 4.0})),
                             # a stretch smears a knock into what lies beside it: one that lands where the envelope is shut, or has faded, does not count for that
                             ('knock', dict(closes(0.496, 0.75), cents=1200, time_stretch=double)), ('knock', dict(closes(0.994, 1.5), time_stretch=double)),
                             ('knock', dict(closes(1.985, 2.6), cents=-1200, time_stretch=double)), ('knock', dict(closes(0.297, 0.5), cents=1200, time_stretch=dict(double, keep_attack_ms=400))),
                             ('knock', dict(closes(0.458, 0.75), cents=1200, time_stretch=smeared)), ('knock', dict(fades(0.98, 1.5, 30), time_stretch=smeared)),
                             ('knock', dict(fades(0.98, 1.5, 60), time_stretch=smeared)), ('faint', dict(closes(0.994, 1.5), time_stretch=smeared)), ('first', dict(opens(0.2, 1.2), time_stretch=smeared)),
                             ('knock', {'length': 1.0, 'env': [[0, 1], [0.496, 1], [0.498, 0], [0.8, 0], [0.81, 1], [1, 0]], 'cents': 1200, 'time_stretch': double}),
                             # nor does one count for what the stretch smears out of a short opening, beside a strike that is kept as it is
                             ('kept', {'length': 0.4, 'env': [[0, 1], [0.09, 1], [0.092, 0], [0.194, 0], [0.195, 1], [0.205, 1], [0.206, 0], [0.4, 0]],
                                       'time_stretch': {'factor': 0.5, 'method': 'smear', 'keep_attack_ms': 80}}),
                             # nor for how long it is: a soft tap beside a long ring's smear
                             ('ring', dict(closes(1.0, 2.0), time_stretch={'factor': 8.0, 'method': 'smear', 'keep_attack_ms': 80})),
                             # nor for more than is heard of it: a tap that a stretch dulls, a strike that is cut off as it sets in, one that a recording ends too soon to play
                             ('sharp', {'length': 0.25, 'env': [[0, 1], [0.25, 1]], 'time_stretch': {'factor': 0.25}}),
                             ('last', {'length': 0.09, 'time_stretch': {'factor': 0.5, 'keep_attack_ms': 80}}),
                             ('ends', {'length': 0.12, 'env': [[0, 1], [0.072, 1], [0.0725, 0], [0.0825, 0], [0.084, 1], [0.12, 1]], 'time_stretch': {'factor': 0.25, 'keep_attack_ms': 80}}),
                             # nor for less, beside a side that has the same knock softer and more smeared in: two microphones hear both strikes
                             ('both', {'length': 0.1, 'env': [[0, 0], [0.005, 1, 'db'], [0.1, 0.001]], 'time_stretch': {'factor': 4.0, 'method': 'smear'}}),
                             ('both', {'length': 0.35, 'env': [[0, 0], [0.005, 1, 'db'], [0.1, 0.001, 'db'], [0.35, 0.001]], 'time_stretch': {'factor': 4.0, 'method': 'smear'}}),
                             # the next strike lands as the layer ends, or just after it, though it lies in the crossfade after a kept attack
                             ('next', {'length': 0.14, 'time_stretch': {'factor': 0.25}}),
                             ('early', {'length': 0.05, 'env': [[0, 1], [0.05, 1]], 'time_stretch': {'factor': 4.0, 'keep_attack_ms': 20}}),
                             # an attack kept as it is, and what follows it softly: the stretch does not reach back into the attack
                             ('soft', {'length': 0.6, 'env': [[0, 1], [0.07, 1], [0.08, 0.05], [0.6, 0.05]], 'time_stretch': dict(smeared, keep_attack_ms=80)}),
                             # where all that is let through beside a little hiss is what is smeared in, that decides, and not which side hisses more
                             ('lopsided', dict(closes(0.994, 1.5), time_stretch=double)), ('lopsided', dict(closes(0.994, 1.5), time_stretch=smeared)),
                             ('lopsided', dict(closes(7.9, 8.2), time_stretch={'factor': 16.0, 'method': 'smear'}))):
            x = synth.layer_signal(layer(name, **fields), 1, 0, samples=lib, info={})
            self.assertGreater(np.max(np.abs(x)), 0.003 if name in ('faint', 'ring', 'both', 'next', 'early', 'soft') else 0.03, (name, fields))
            self.assertLess(np.argmax(np.abs(np.fft.rfft(x))) * RATE / len(x), 700 * 2 ** (fields.get('cents', 0) / 1200), (name, fields))
        x = synth.layer_signal(layer('late', length=0.28, time_stretch={'factor': 0.25, 'method': 'smear', 'keep_attack_ms': 80}), 1, 0, samples=lib, info={})
        self.assertAlmostEqual(np.argmax(np.abs(np.fft.rfft(x))) * RATE / len(x), 900, delta=200)  # one that lands early in it and is spread past it
        with warnings.catch_warnings():
            warnings.simplefilter('error')
            x = synth.layer_signal(layer('knock', length=0.1, offset=0.99996, time_stretch={'factor': 0.25}), 1, 0, samples=lib, info={})
        self.assertEqual(np.max(np.abs(x)), 0.0)                                                  # two frames of a recording, a quarter as long: nothing, and no error
        for name, length, factor, hz in (('click', 0.15, 0.5, 300), ('tick', 0.026, 2.0, 1500)):       # one so late in it that little of it is left, and one in the middle of it in a cut that ends before it does
            x = synth.layer_signal(layer(name, length=length, env=[[0, 1], [length, 1]], time_stretch={'factor': factor, 'keep_attack_ms': 20}), 1, 0, samples=lib, info={})
            self.assertGreater(np.max(np.abs(x)), 0.03, name)
            self.assertAlmostEqual(np.argmax(np.abs(np.fft.rfft(x, RATE))), hz, delta=300, msg=name)

    def test_a_mono_sound_plays_the_channel_that_is_left_when_it_is_moved_up(self):
        """What a rise takes over 24 kHz is not in the sound: a side of cymbals two octaves up is as good as silent, and the knock in the other side plays, softer as it is in the recording."""
        folder = helpers.scratch('notes_split_up')
        clips = folder / 'clips'
        clips.mkdir()
        t = np.arange(RATE) / RATE
        hiss = np.fft.rfft(np.random.default_rng(5).standard_normal(RATE))
        hz = np.fft.rfftfreq(RATE, 1 / RATE)
        hiss = np.fft.irfft(np.where((hz > 7000) & (hz < 20000), hiss, 0.0), RATE)
        (clips / 'split.wav').write_bytes(ts.wav_bytes(np.stack([0.7 * hiss / np.max(np.abs(hiss)), 0.15 * np.exp(-6 * t) * np.sin(2 * np.pi * 300 * t)], axis=1), rate=RATE))
        (clips / 'swell.wav').write_bytes(ts.wav_bytes(np.stack([0.7 * np.minimum(t / 0.3, 1.0) * np.sin(2 * np.pi * 7000 * t), 0.004 * np.exp(-6 * t) * np.sin(2 * np.pi * 300 * t)], axis=1), rate=RATE))
        samples.add(clips, folder / 'library', licence='own', pack='pack')
        lib = samples.Library(folder / 'library')
        for channels in (1, 2):
            for fields, knock in (({'length': 0.2, 'cents': 2400}, True), ({'length': 0.2, 'cents': 2400, 'offset': 0.05}, True), ({'length': 0.2, 'cents': 2400, 'reverse': True, 'offset': 0.2}, True),
                                  ({'length': 0.4, 'cents': 2400, 'time_stretch': {'factor': 2.0}}, True), ({'length': 0.8, 'cents': 0}, False), ({'length': 0.8, 'cents': -1200}, False)):
                x = synth.layer_signal(layer('split', **fields), 1, 0, channels, samples=lib, info={})
                side = x if channels == 1 else x[:, 1 if knock else 0]                           # a stereo sound keeps each on its own side
                heard = np.argmax(np.abs(np.fft.rfft(side))) * RATE / len(side)
                with self.subTest(channels=channels, **fields):
                    self.assertGreater(np.max(np.abs(side)), 0.03)
                    self.assertAlmostEqual(heard, 1200, delta=15) if knock else self.assertGreater(heard, 3000)
        for cents, factor in ((2400, 4.0), (2200, 2.0)):                                         # a tone that a rise takes away, and that is loudest where the cut ends
            x = synth.layer_signal(layer('swell', length=0.2, cents=cents, time_stretch={'factor': factor}), 1, 0, samples=lib, info={})
            self.assertAlmostEqual(np.argmax(np.abs(np.fft.rfft(x))) * RATE / len(x), 300 * 2 ** (cents / 1200), delta=15)

    def test_a_stereo_sound_keeps_both_sides_as_it_did(self):
        """Whether its sides would cancel is read from the cut on, as before 0.5.3: two that are nearly unrelated in the cut stay two. Where they would cancel, the one that sounds plays."""
        folder = helpers.scratch('notes_split_stereo')
        clips = folder / 'clips'
        clips.mkdir()
        t = np.arange(RATE) / RATE
        tone = lambda hz, on, level: np.where(on, level * np.sin(2 * np.pi * hz * t), 0.0)
        early, late = t < 0.5, t >= 0.5                                                           # the cut, and what lies beside it
        near = (tone(300, early, 0.3) + tone(900, late, 0.3), -0.1 * tone(300, early, 0.3) + tone(500, early, 0.3) + tone(900, late, 0.3))
        far = (tone(300, early, 0.05) + tone(900, late, 0.5), tone(300, early, -0.2) + tone(900, late, -0.1))
        strike = lambda at, hz, level: np.where(t >= at, level * np.exp(-60 * np.maximum(t - at, 0.0)) * np.sin(2 * np.pi * hz * (t - at)), 0.0)
        beside = (strike(0.5, 900, 0.8) - strike(0.1, 300, 0.0004), strike(0.1, 300, 0.04) - strike(0.5, 900, 0.008))
        for name, sides in (('near', near), ('far', far), ('beside', beside)):
            (clips / f'{name}.wav').write_bytes(ts.wav_bytes(np.stack(sides, axis=1), rate=RATE))
        samples.add(clips, folder / 'library', licence='own', pack='pack')
        lib = samples.Library(folder / 'library')
        play = lambda name, cents, **more: synth.layer_signal(layer(name, length=0.5, env=[[0, 1], [0.5, 1]], cents=cents, **more), 1, 0, 2, samples=lib, info={})[4800:-4800]
        x = play('near', 0, time_stretch={'factor': 1.25})
        self.assertGreater(np.max(np.abs(x[:, 0] - x[:, 1])), 0.1)
        for cents in (0, 700, 2400):
            with self.subTest(cents=cents):
                x = play('near', cents)
                self.assertGreater(np.max(np.abs(x[:, 0] - x[:, 1])), 0.1)
                x = play('far', cents)
                self.assertTrue(np.array_equal(x[:, 0], x[:, 1]))
                self.assertAlmostEqual(float(np.max(np.abs(x))), (0.5 if cents else 0.2) * np.sqrt(0.5), delta=0.01)      # the right in the cut; the left where a rise takes in what lies beside it
        x = synth.layer_signal(layer('beside', length=1.5, env=[[0, 1], [0.994, 1], [0.996, 0], [1.5, 0]], time_stretch={'factor': 2.0}), 1, 0, 2, samples=lib, info={})
        self.assertTrue(np.array_equal(x[:, 0], x[:, 1]))
        self.assertGreater(np.max(np.abs(x)), 0.1)                                                 # what a stretch smears in is heard on its own side of a stereo sound: there the louder is the louder as it plays

    def test_a_stereo_sound_whose_sides_cancel_does_not_play_the_strike_after_it(self):
        """One side plays in both then: the one with the strike in the cut, not the one whose strike lies past the layer's end and is only smeared in by the stretch."""
        folder = helpers.scratch('notes_split_past')
        clips = folder / 'clips'
        clips.mkdir()
        t = np.arange(RATE) / RATE
        strike = lambda at, hz, level: level * np.exp(-60 * np.maximum(t - at, 0.0)) * np.sin(2 * np.pi * hz * np.maximum(t - at, 0.0))
        right, left = strike(0.1, 300, 0.1) + strike(0.3, 750, 0.8), strike(0.2, 900, 0.6)
        (clips / 'three.wav').write_bytes(ts.wav_bytes(np.stack([left - right / 8, right - left / 8], axis=1), rate=RATE))
        samples.add(clips, folder / 'library', licence='own', pack='pack')
        lib = samples.Library(folder / 'library')
        # the strike of 900 Hz lands 2 ms past the end of each of these
        cuts = {'stretched': dict(length=0.398), 'from later on': dict(length=0.298, offset=0.05), 'an octave up': dict(length=0.198, cents=1200), 'an octave down': dict(length=0.798, cents=-1200),
                'its attack kept': dict(length=0.348, time_stretch={'factor': 2.0, 'keep_attack_ms': 50})}
        for name, fields in cuts.items():
            with self.subTest(name):
                x = synth.layer_signal(layer('three', **{'time_stretch': {'factor': 2.0}, **fields}), 1, 0, 2, samples=lib, info={})
                np.testing.assert_array_equal(x[:, 0], x[:, 1])
                self.assertAlmostEqual(np.argmax(np.abs(np.fft.rfft(x[:, 0], RATE))), 300 * 2 ** (fields.get('cents', 0) / 1200), delta=15)

    def test_a_strike_right_where_that_speed_ends_is_not(self):
        """The 10 ms end with the frame before it, whatever lies there: a cut of the silence before a strike stays silent up to that very frame."""
        library = helpers.scratch('notes_the_join') / 'library'
        clips = library.parent / 'clips'
        clips.mkdir()
        for name, frame in (('at_the_end', 1440), ('the_last', 1439)):                             # 20 ms kept and the 10 ms after them, at 48 kHz
            x = np.zeros((9600, 1))
            x[frame:] = 0.7 * np.exp(-np.arange(9600 - frame)[:, None] / 900)
            (clips / f'{name}.wav').write_bytes(ts.wav_bytes(x, rate=RATE))
        samples.add(clips, library, licence='own', pack='pack')
        lib = samples.Library(library)
        for method in stretch.METHODS:
            for name, silent in (('at_the_end', True), ('the_last', False)):
                cut = layer(name, length=0.05, time_stretch={'factor': 4.0, 'keep_attack_ms': 20, 'method': method})
                self.assertEqual(not np.any(synth.layer_signal(cut, 1, 0, samples=lib, info={})), silent, (method, name))

    def test_a_strike_under_a_fading_envelope_is_played(self):
        """The envelope is far down where the strike comes, but not shut: with nothing else in the sound, that strike is the sound."""
        fading = [[0, 1], [0.3, 0.01], [0.9, 0.001], [1.0, 0]]
        for name in ('edge', 'edge_44'):
            out = self.folder / f'fading_{name}'
            render.render(self.project({'cut': sound(layer(name, length=1.0, env=fading), category='impact')}), out, samples=self.library, page=False)
            self.assertIn('0.00 to 0.30 s its recording holds next to nothing, and its sound begins at 0.50 s', json.loads((out / 'check.json').read_text(encoding='utf-8'))['notes'][0]['message'])
            x = np.abs(wav.read(out / 'master' / 'cut_01.wav')[0]).reshape(-1)
            self.assertGreater(np.max(x), 0.1)
            self.assertAlmostEqual(np.argmax(x > 0.05 * np.max(x)) / RATE, 0.505, delta=0.01)

    def test_the_command_prints_it_after_the_flags(self):
        done = subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), 'check', str(self.out)], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=helpers.child_env(), timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertRegex(done.stdout, r'flags[^$]*note: before plays nothing with layer 2 \(pack/fall\) in before_01')


def cry(length=0.9, name='late', variants=1, **fields):
    return sound(layer(name, length=length, **fields), variants=variants)


FALLING = {'attack': 0.005, 'decay': 0.895}
AT = np.arange(int(0.9 * RATE)) / RATE
LATE = (0.5 * np.sin(2 * np.pi * 150 * AT) * (0.1 + 0.9 * np.exp(-((AT - 0.6) / 0.12) ** 2)))[:, None]             # soft, then loudest at 0.6 s


class AFadedTake(Case):
    KIND = 'faded_take'
    RECORDINGS = {'late': (LATE, ANIMAL),
                  'knock': (voice(80, seconds=0.9) * np.exp(-12 * np.arange(43200) / RATE)[:, None], THING),    # loudest at once, as a strike is
                  'even': (np.random.default_rng(5).uniform(-0.4, 0.4, (43200, 1)), THING),
                  'fall': (voice(80, before=0.5, floor=0.0005), THING), 'bump': (struck(0.05), THING)}
    SOUNDS = {
        'decay': cry(env=FALLING),
        'line': cry(env=[[0, 1], [0.6, 0.03], [0.9, 0]]),
        'bare': cry(),
        'tail': cry(env=[[0, 1], [0.7, 1, 'cos'], [0.9, 0]]),
        'cut': cry(env=[[0, 1], [0.25, 1], [0.3, 0], [0.9, 0]]),                # the writer's cut, before the loud part
        'level': cry(env=[[0, 0.05], [0.9, 0.05]]),                             # an envelope used as a level
        'eased': cry(env=[[0, 1], [0.9, 0]]),                                   # a straight line down: 6 dB
        'strike': cry(name='knock', env=FALLING),
        'steady': cry(name='even', env=FALLING),
        'shut': sound(TONE, layer('late', length=0.9, env=[[0, 0], [0.9, 0]])),
        'octave': cry(length=1.8, cents=-1200, env={'attack': 0.005, 'decay': 1.79}),
        'stretched': cry(length=1.8, time_stretch={'factor': 2.0}, env={'attack': 0.005, 'decay': 1.79}),
        'kept': cry(name='bump', length=1.0, time_stretch=KEPT, env=[[0, 1], [0.1, 1], [0.15, 0.01], [1.0, 0.01]]),      # it falls after the strike
        'kept_late': cry(length=2.0, time_stretch={'factor': 4.0, 'keep_attack_ms': 400}, env={'attack': 0.005, 'decay': 1.99}),
        'nothing': sound(TONE, layer('fall', length=0.6, env=[[0, 1], [0.4, 1], [0.45, 0.0001], [0.6, 0]])),
        'every': cry(env=FALLING, variants=3)}

    def test_an_envelope_that_hides_a_recordings_loudest_part_is_noted_with_where_it_lies(self):
        self.assertRegex(self.said('decay'), r'layer 1 \(pack/late\) in decay_01 before its recording is loudest, 0\.(5[7-9]|6[0-3]) s into the layer: .* [1-4]\d dB lower')
        self.assertIn('Leave its `env` out', self.said('decay'))
        self.assertIsNotNone(self.said('line'))

    def test_what_keeps_the_recordings_own_shape_gets_none(self):
        self.none('bare', 'tail', 'cut', 'level', 'eased', 'strike', 'steady', 'shut', 'kept')

    def test_the_time_is_the_layers_own(self):
        for name in ('octave', 'stretched'):
            with self.subTest(sound=name):
                self.assertRegex(self.said(name), r' 1\.(1[4-9]|2[0-6]) s into the layer')
        self.assertRegex(self.said('kept_late'), r' 1\.(1[4-9]|2[0-6]) s into the layer')                      # 0.4 s at its own speed, 0.2 four times as long

    def test_a_take_that_plays_nothing_is_told_once(self):
        self.assertEqual([n['kind'] for n in self.report['notes'] if n['sound'] == 'nothing'], ['silent_take'])

    def test_the_same_take_in_every_variant_is_one_note(self):
        self.assertIn('every_01 and 2 more', self.said('every'))


class ACharactersCries(Case):
    """Sounds whose names start with the same word, and whose cries are by several authors."""
    KIND = 'voices_apart'
    AUTHORS = {'bark': 'Ann', 'whine': 'Bob', 'howl': 'Ann', 'yelp': 'Cid', 'latch': 'Bob', 'slam': 'Cid', 'late': 'Bob', 'far': 'Bob', 'beating_wings': 'Cid', 'wing_call': 'Cid'}
    RECORDINGS = dict({name: (voice(200 + 40 * k), ANIMAL) for k, name in enumerate(('bark', 'whine', 'howl', 'yelp'))},
                      latch=(voice(90), THING), slam=(voice(70), THING), mine=(voice(150), None), other=(voice(170), None),
                      late=(voice(220, before=0.7, floor=0.001), ANIMAL),
                      beating_wings=(voice(80), ['Bird', 'Wild_animals', 'Animal']), wing_call=(voice(400), ['Chirp_and_tweet', 'Bird', 'Animal']),
                      far=(np.concatenate([voice(170), 10 ** (-37 / 20) * voice(170, before=0.4)]), ANIMAL))
    SOUNDS = {
        'wolf_attack': sound(layer('bark')), 'wolf_hurt': sound(layer('whine'), category='foley'), 'wolf_death': sound(layer('howl')),
        'cat_attack': sound(layer('bark')), 'cat_hurt': sound(layer('howl')),
        'ox_low': sound({'source': {'type': 'sample', 'library': 'pack', 'file': [{'file': 'bark'}, {'file': 'yelp'}]}, 'length': 0.5}, variants=2),
        'fox_call': sound(layer('bark')), 'fox_hurt': sound(layer('far', length=0.6, offset=1.0, gain_db=24.0)),           # a far cry of Bob's, brought near
        'elk': sound(layer('whine')), 'crow': sound(layer('yelp')),                                     # each its own name
        'door_open': sound(layer('latch')), 'door_shut': sound(layer('slam')),                          # nobody's throat
        'hen_call': sound(layer('bark')), 'hen_steps': sound(layer('latch')),
        'dove_coo': sound(layer('bark')), 'dove_flap': sound(layer('beating_wings')),                    # Cid's bird is heard by its wings
        'jay_coo': sound(layer('bark')), 'jay_flap': sound(layer('wing_call')),                          # and here by its call, whatever the title says
        'wood_birds': sound(layer('bark'), category='ambience'), 'wood_owl': sound(layer('whine'), category='ambience'),
        'hero_attack': sound(layer('mine')), 'hero_hurt': sound(layer('other')),                        # a person's own recordings carry no labels
        'bat_near': sound(layer('yelp'), layer('latch', start=0.1)), 'bat_far': sound(layer('yelp'), TONE),
        'owl_call': sound(layer('bark'), layer('late', length=0.4)), 'owl_hurt': sound(layer('howl'), layer('whine', env=[[0, 0], [0.5, 0]]))}      # Bob's layer is silent

    def test_cries_of_several_under_names_that_start_alike_are_noted_once_with_whose_each_is(self):
        self.assertRegex(self.said('wolf_attack'), r'^by Ann, wolf_hurt by Bob and wolf_death by Ann: ')
        self.assertEqual([n['sound'] for n in self.report['notes'] if n['kind'] == self.KIND], ['wolf_attack', 'fox_call', 'jay_coo'])

    def test_a_long_cast_is_cut(self):
        out = self.folder / 'long'
        sounds = {f'pig_{k}': sound(layer('whine')) for k in 'abcdefgh'}
        sounds['pig_a']['layers'].append(layer('yelp', start=0.6))
        render.render(self.project(sounds), out, samples=self.library, page=False)
        note, = [n for n in json.loads((out / 'check.json').read_text(encoding='utf-8'))['notes'] if n['kind'] == self.KIND]
        self.assertRegex(note['message'], r'^by Bob and Cid, pig_b by Bob, pig_c by Bob, pig_d by Bob, pig_e by Bob, pig_f by Bob and 2 more: ')
        self.assertEqual(note['sounds'], sorted(sounds))

    def test_one_authors_cries_and_what_no_throat_makes_get_none(self):
        self.none('cat_attack', 'ox_low', 'elk', 'crow', 'door_open', 'hen_call', 'dove_coo', 'wood_birds', 'hero_attack', 'bat_near', 'owl_call')

    def test_a_render_of_one_of_them_says_nothing(self):
        out = self.folder / 'alone'
        render.render(self.project({'wolf_attack': self.SOUNDS['wolf_attack']}), out, samples=self.library, page=False)
        self.assertEqual(json.loads((out / 'check.json').read_text(encoding='utf-8'))['notes'], [])


class ACallNobodyTalksIn(Case):
    """A creature's cries made by synthesis though nobody in the project talks in that voice: an animal's, a person's or a monster's start from a recording."""
    KIND = 'synthesized_cries'
    RECORDINGS = {'bark': (voice(200), ANIMAL), 'latch': (voice(90), THING)}
    VOICES = {name: {'kind': 'critter'} for name in ('fang', 'zib', 'pip', 'mira', 'tock')}
    call = staticmethod(lambda name, kind='hurt', **fields: dict({'source': {'type': 'call', 'voice': name, 'call': kind}}, **fields))
    SOUNDS = {
        'wolf_attack': sound(call('fang', 'attack')), 'wolf_hurt': sound(call('fang'), layer('latch')), 'wolf_death': sound(call('fang', 'death')),
        'bear_hurt': sound(layer('bark'), call('fang', gain_db=-20.0)),                                  # under a recorded cry
        'zib_line': sound({'source': {'type': 'babble', 'voice': 'zib', 'text': 'Who is there?'}}), 'zib_hurt': sound(call('zib')),
        'pip_line': sound({'source': {'type': 'blips', 'voice': 'pip', 'text': 'Hi'}}), 'pip_hurt': sound(call('pip')),
        'mira_bank': {'category': 'voice', 'bank': {'voice': 'mira', 'count': 4}}, 'mira_hurt': sound(call('mira')),
        'tock_word': sound({'source': {'type': 'voice', 'voice': 'tock', 'syllables': ['ka', 'to']}}), 'tock_hurt': sound(call('tock'))}

    def test_they_are_named_in_one_note_that_sends_to_recordings(self):
        self.assertRegex(self.said('wolf_attack'), r'^with wolf_hurt and wolf_death: .*nobody in this project talks.*recording.*"Cries"')
        self.assertEqual([(n['sound'], n['sounds']) for n in self.report['notes'] if n['kind'] == self.KIND], [('wolf_attack', ['wolf_attack', 'wolf_hurt', 'wolf_death'])])

    def test_one_alone_reads_as_one(self):
        out = self.folder / 'one'
        render.render(self.project({'wolf_hurt': self.SOUNDS['wolf_death']}), out, page=False)
        note, = json.loads((out / 'check.json').read_text(encoding='utf-8'))['notes']
        self.assertRegex(note['message'], r'^plays a `call`')

    def test_a_render_of_some_sounds_does_not_know_who_talks(self):
        out = self.folder / 'some'
        whole = self.project(self.SOUNDS)
        render.render(dict(whole, sounds=[s for s in whole['sounds'] if s['id'] in ('wolf_hurt', 'zib_hurt')]), out, samples=self.library, page=False, partial=True)
        self.assertEqual(json.loads((out / 'check.json').read_text(encoding='utf-8'))['notes'], [])


def steady(seconds):
    return (0.5 * np.sin(2 * np.pi * 1000 * np.arange(int(seconds * RATE)) / RATE))[:, None]


def beside(name='tone', gain=0.0, others=1, length=0.5, tone=0.5, category='impact', kind=None, **fields):
    """A recording at `gain` dB, `length` seconds of it, and `others` synthesized layers which make up one tone of its pitch and level, `tone` seconds long."""
    source = kind or {'type': 'osc', 'wave': 'sine'}
    made = [dict({'source': source, 'length': tone, 'gain_db': 20 * float(np.log10(0.5 / others))}, **({} if kind else {'pitch': 1000.0})) for _ in range(others)]
    looped = {'use': 'loop', 'loop': {'seconds': tone}, **fields} if length > tone >= 1 else fields                     # the recording fades into its own start
    return sound(layer(name, length=length, gain_db=gain, **({'env': [[0, 0], [length - tone, 1], [tone, 1], [length, 0]]} if looped is not fields else {})), *made,
                 category=category, **looped)


class RecordingsUnderTheRest(Case):
    """What the world makes stands on its recordings; an agent cannot hear that they are drowned."""
    KIND = 'recordings_under'
    VOICES = {'mira': {'kind': 'human'}}
    RECORDINGS = {'tone': (steady(2.5), THING), 'cry': (steady(2.0), PERSON), 'late': (voice(1000, before=1.0, floor=0.0005), THING)}
    SOUNDS = {
        'under': beside(gain=-9), 'foley': beside(gain=-9, category='foley'), 'cry': beside('cry', gain=-9, category='voice'),
        'loop': beside(gain=-9, length=2.5, tone=2.0, category='ambience'),
        'many': beside(gain=-9, others=5),                                      # each of the five layers lies under the recording
        'level': beside(), 'near': beside(gain=-2.5), 'over': beside(gain=6),
        'level_loop': beside(gain=-2.5, length=2.5, tone=2.0, category='ambience'),
        'spell': beside(gain=-9, category='magic'), 'click': beside(gain=-9, category='ui'), 'arcade': beside(gain=-9, category='retro'),
        'laser': beside(gain=-9, category='scifi'),
        'creak': beside(gain=-9, length=2.0, tone=0.1), 'knock': beside(gain=6, length=0.05, tone=2.0), 'tick': beside(gain=-6, length=0.05, tone=2.0),
        'alone': sound(layer('tone', gain_db=-9), category='impact'),
        'talk': beside(gain=-30, category='ambience', kind={'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'na']}),
        'cloth': beside(gain=-30, category='voice', kind={'type': 'call', 'voice': 'mira', 'call': 'hurt'}),
        'nothing': beside('late', gain=-9),                                     # its take lies before the recording's sound: that is said of it, and no more
        'several': beside(gain=-9, variants=2),
        **{name: sound(layer('tone', length=0.2, start=start), dict(TONE, length=2.0, pitch=1000.0, gain_db=20 * float(np.log10(0.5))), category='ambience', use='loop',
                       loop={'seconds': 2.0}) for name, start in (('inside', 0.5), ('across', 1.9))}}

    def over(self, name):
        resolved = json.loads((self.out / 'resolved.json').read_text(encoding='utf-8'))
        return [v.get('recordings_over_lu') for s in resolved['sounds'] if s['id'] == name for v in s['variants']]

    def test_recordings_well_under_the_synthesis_are_noted_with_how_far(self):
        for name in ('under', 'foley', 'cry', 'loop', 'many'):
            with self.subTest(sound=name):
                self.assertRegex(self.said(name), r'^has its recordings 9 LU under .* in ' + name + '_01')
        self.assertIn('until the recordings are the loudest part', self.said('under'))
        self.assertIn('several_01 and 1 more', self.said('several'))

    def test_recordings_that_lead_or_lie_near_get_none(self):
        self.none('level', 'near', 'over', 'level_loop', 'alone')
        for name, over in (('level', 0.0), ('near', -2.5), ('over', 6.0), ('level_loop', -2.5)):
            with self.subTest(sound=name):
                self.assertAlmostEqual(*self.over(name), over, delta=0.2)

    def test_a_recording_leads_by_its_loudest_moment_or_by_how_much_of_it_there_is(self):
        self.none('creak', 'knock')                                             # long and soft beside a loud latch, and a strike with a long soft ring under it
        for name, over in (('creak', 4.0), ('knock', 0.0), ('tick', -12.0)):
            with self.subTest(sound=name):
                self.assertAlmostEqual(*self.over(name), over, delta=0.5)
        self.assertIsNotNone(self.said('tick'))

    def test_a_loop_is_read_as_it_plays_on(self):
        """The same strike in the middle of a loop and across its end: as loud."""
        for name in ('inside', 'across'):
            with self.subTest(sound=name):
                self.assertAlmostEqual(*self.over(name), 0.0, delta=0.3)
        self.none('inside', 'across')

    def test_what_is_made_up_talks_or_plays_nothing_gets_none(self):
        self.none('spell', 'click', 'arcade', 'laser', 'talk', 'cloth', 'nothing')
        self.assertEqual([n['kind'] for n in self.report['notes'] if n['sound'] == 'nothing'], ['silent_take'])
        made = [{'source': {'type': kind}} for kind in ('sample', 'osc', 'instrument')]
        self.assertEqual((synth._mixed(made[:2]), synth._mixed(made), synth._mixed(made[:1])), (True, False, False))    # a drum played on an instrument leads


del Case                                                                        # a base, not a test


if __name__ == '__main__':
    unittest.main()
