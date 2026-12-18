"""Creature calls (calls.py): each call's pitch contour measured by its periodicity, an attack rougher and lower than an idle murmur, a death
that fades, the trim each sets, and the project format."""
import unittest

import numpy as np

import helpers  # noqa: F401  (puts the scripts on the path)
from sfxlib import calls, project, surgefx, voice
from test_voice import f0_at

RATE = 48000
ZIB = {'kind': 'critter', 'size': 0.5, 'pitch': 400}


def measured(call, settings=None):
    """(the F0 well inside each syllable, the call's samples, its events)."""
    v = voice.settings(settings or ZIB)
    items, moved = calls.plan(call, v)
    x = calls.render({'call': call}, v, 1)
    events, _ = voice.lay_out(items, moved)
    spoken = [e for e in events if 'syllable' in e]
    f0 = [f0_at(x, e['onset'] + 0.6 * (e['end'] - e['onset']), lo=moved['pitch'] / 3, hi=moved['pitch'] * 3, span=0.03) for e in spoken]
    return f0, x, spoken


def semitones(a, b):
    return 12 * np.log2(a / b)


class TheirContours(unittest.TestCase):
    def test_each_call_follows_its_contour(self):
        """alert rises and falls; hurt and death fall; attack sits under idle; idle stays within two semitones."""
        alert, _, _ = measured('alert')
        self.assertGreater(semitones(alert[1], alert[0]), 2.0)
        self.assertGreater(semitones(alert[1], alert[2]), 2.0)
        hurt, _, _ = measured('hurt')
        self.assertGreater(semitones(hurt[0], hurt[-1]), 6.0)
        death, _, _ = measured('death')
        self.assertGreater(semitones(death[0], death[-1]), 8.0)
        self.assertTrue(all(a > b for a, b in zip(death, death[1:])), death)
        idle, _, _ = measured('idle')
        attack, _, _ = measured('attack')
        self.assertLess(abs(semitones(idle[0], idle[-1])), 2.0)
        self.assertGreater(semitones(np.mean(idle), np.mean(attack)), 5.0)

    def test_an_attack_growls_and_an_idle_murmur_does_not(self):
        """Roughness above 0.5 puts energy an octave under the pitch: an attack's subharmonic stands well above an idle murmur's."""
        def subharmonic_db(call):
            v = voice.settings(ZIB)
            items, moved = calls.plan(call, v)
            x = calls.render({'call': call}, v, 1)
            events, _ = voice.lay_out(items, moved)
            e = [e for e in events if 'syllable' in e][-1]
            mid = x[int((e['onset'] + 0.2 * (e['end'] - e['onset'])) * RATE):int((e['onset'] + 0.8 * (e['end'] - e['onset'])) * RATE)]
            f0 = f0_at(x, e['onset'] + 0.5 * (e['end'] - e['onset']), lo=moved['pitch'] / 3, hi=moved['pitch'] * 3, span=0.03)
            spectrum = np.abs(np.fft.rfft(mid * np.hanning(len(mid))))
            freqs = np.fft.rfftfreq(len(mid), 1 / RATE)
            near = lambda f: float(np.max(spectrum[(freqs > f * 0.9) & (freqs < f * 1.1)]))
            return 20 * np.log10(near(f0 / 2) / near(f0))
        self.assertGreater(subharmonic_db('attack'), subharmonic_db('idle') + 10)

    def test_a_death_fades(self):
        _, x, spoken = measured('death')
        rms = lambda e: 20 * np.log10(np.sqrt(np.mean(x[int(e['onset'] * RATE):int(e['end'] * RATE)] ** 2)))
        self.assertGreater(rms(spoken[0]) - rms(spoken[-1]), 6.0)


class ASyllablesLevel(unittest.TestCase):
    def test_a_level_scales_the_consonant_with_its_vowel(self):
        """A syllable at level 0.5 (as a call's fade uses) is about 6 dB down in its consonant as in its vowel (a voiced consonant: a voiceless
        one sounds nothing of its own since 0.5.2)."""
        v = voice.settings({'rate': 3, 'breath': 0})

        def against_the_next(level):
            items = [{'syllable': 'ma', 'length': 2.0, 'note': 0.0, 'level': level}, {'syllable': 'a', 'length': 2.0, 'note': 0.0}]
            x = voice.render({'items': items}, v, 1)
            first, second = voice.lay_out(items, v)[0]
            rms = lambda a, b: np.sqrt(np.mean(x[int(a * RATE):int(b * RATE)] ** 2))
            ref = rms(second['onset'] + 0.05, second['end'] - 0.05)
            return (20 * np.log10(rms(first['start'] + 0.02, first['onset'] - 0.02) / ref),
                    20 * np.log10(rms(first['onset'] + 0.05, first['end'] - 0.05) / ref))
        full, half = against_the_next(1.0), against_the_next(0.5)
        for whole, part in zip(full, half):
            self.assertAlmostEqual(whole - part, 6.0, delta=1.5)


class WhatTheGuideSays(unittest.TestCase):
    def test_a_quicker_voice_calls_shorter_and_the_slowest_alike(self):
        """references/voices.md: a call goes at the voice's rate times its shape's, held to the voices' 1 to 15 syllables a second, so a quicker
        voice calls shorter and the slowest voices call alike."""
        guide = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md').read_text(encoding='utf-8')
        self.assertIn("the slowest voices call alike", guide)
        lengths = {rate: calls.duration('death', voice.settings(dict(ZIB, rate=rate))) for rate in (1.0, 1.4, 4.0, 8.0)}
        self.assertEqual(lengths[1.0], lengths[1.4])                          # death goes at 0.7 of the voice: both held to 1
        self.assertGreater(lengths[4.0], lengths[8.0])


class TheProjectFormat(unittest.TestCase):
    def proj(self, layers, **sound):
        return project.validate({'schema': 'sound-effects/1', 'title': 'calls', 'seed': 2, 'voices': {'zib': ZIB},
                                 'sounds': [dict({'id': 'zib_call', 'category': 'voice', 'layers': layers}, **sound)]})

    def problems(self, layers, **sound):
        try:
            self.proj(layers, **sound)
        except project.ProjectError as error:
            return '\n'.join(error.errors)
        return ''

    def test_a_call_gets_its_voice_length_and_trim(self):
        for call in calls.NAMES:
            sound = self.proj([{'source': {'type': 'call', 'voice': 'zib', 'call': call}}])['sounds'][0]
            self.assertAlmostEqual(sound['layers'][0]['length'], calls.duration(call, voice.settings(ZIB)), places=5)
            self.assertEqual(sound['trim_db'], calls.CALLS[call]['trim_db'])

    def test_a_variant_moves_its_pitch_and_pace(self):
        from sfxlib import variants
        p = self.proj([{'source': {'type': 'call', 'voice': 'zib', 'call': 'hurt'}}], variants=3, vary={'pitch_cents': 80, 'time_pct': 10})
        sound = p['sounds'][0]
        for v in (1, 2):
            spec, drawn, _ = variants.spec_for(sound, p['seed'], v)
            self.assertAlmostEqual(spec['layers'][0]['source']['cents'], drawn['pitch_cents'])
            self.assertAlmostEqual(spec['layers'][0]['source']['time'], 1 + drawn['time_pct'] / 100)

    def test_an_emotion_written_as_its_default_changes_no_trim(self):
        """A line's `neutral` emotion, written out or left out, leaves the trim to the call beside it."""
        line = lambda **source: [{'source': dict({'type': 'blips', 'voice': 'zib', 'text': 'hi'}, **source)},
                                 {'source': {'type': 'call', 'voice': 'zib', 'call': 'idle'}, 'start': 0.5}]
        left_out = self.proj(line())['sounds'][0]['trim_db']
        written = self.proj(line(emotion='neutral'))['sounds'][0]['trim_db']
        self.assertEqual(left_out, calls.CALLS['idle']['trim_db'])
        self.assertEqual(written, left_out)

    def test_what_a_call_may_be(self):
        self.assertIn('missing: one of idle', self.problems([{'source': {'type': 'call', 'voice': 'zib'}}]))
        self.assertIn('roar', self.problems([{'source': {'type': 'call', 'voice': 'zib', 'call': 'roar'}}]))
        self.assertIn("'mira' is not a voice", self.problems([{'source': {'type': 'call', 'voice': 'mira', 'call': 'idle'}}]))
        self.assertIn('does not move a voice', self.problems([{'source': {'type': 'call', 'voice': 'zib', 'call': 'idle'}, 'pitch': 300}]))
        self.assertIn('a voice is not looped', self.problems([{'source': {'type': 'call', 'voice': 'zib', 'call': 'idle'}, 'start': 0, 'length': 4}],
                                                             category='ambience', use='loop', loop={'seconds': 4}))
        fx = [{'source': {'type': 'call', 'voice': 'zib', 'call': 'attack'}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}]
        self.assertEqual(self.problems(fx), '')                                                  # not a timed line: it may take effects

    def test_its_effect_take_is_keyed_by_the_voice_and_the_seed(self):
        layer = self.proj([{'source': {'type': 'call', 'voice': 'zib', 'call': 'attack'}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}])['sounds'][0]['layers'][0]
        self.assertTrue(surgefx.uses_seed(layer))
        key = surgefx.key_of(layer, 1, 5, 0, {})
        self.assertEqual(surgefx.key_of(dict(layer, source=dict(layer['source'], voice='zub')), 1, 5, 0, {}), key)
        self.assertNotEqual(surgefx.key_of(layer, 1, 6, 0, {}), key)


if __name__ == '__main__':
    unittest.main()
