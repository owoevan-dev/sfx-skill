"""The voice source (voice.py): the tract's resonances against their targets, a voiced vowel's formants, the pitch line, no clicks where vowels
join, the speed, the same bytes from the same seed, the project format, the variants and the key of an effect take."""
import json
import re
import time
import unittest
from unittest import mock

import numpy as np

import helpers
from sfxlib import artifacts, babble, export, project, render, surgefx, synth, variants, voice

RATE = 48000
SIZES = (0.4, 0.7, 1.0, 1.5, 2.0)


def levinson(r, order):
    a = np.zeros(order + 1)
    a[0] = 1.0
    e = r[0]
    for i in range(1, order + 1):
        k = -(r[i] + np.dot(a[1:i], r[i - 1:0:-1])) / e
        a[1:i] = a[1:i] + k * a[i - 1:0:-1]
        a[i] = k
        e *= 1 - k * k
    return a


def lpc_formants(x, top):
    """Formant frequencies of a steady stretch by linear prediction (autocorrelation method), the signal low-passed and decimated to 2 x top."""
    factor = max(1, int(RATE // (2 * top)))
    if factor > 1:
        k = np.hanning(4 * factor + 1)
        x = np.convolve(x, k / k.sum(), mode='same')[::factor]
    fs = RATE / factor
    order = int(2 + fs / 1000)
    x = np.append(x[0], x[1:] - 0.95 * x[:-1]) * np.hamming(len(x))
    r = np.correlate(x, x, 'full')[len(x) - 1:len(x) + order + 1]
    roots = np.roots(levinson(r, order))
    roots = roots[np.imag(roots) > 0]
    freqs = np.angle(roots) * fs / (2 * np.pi)
    widths = -np.log(np.abs(roots)) * fs / np.pi
    return sorted(float(f) for f, w in zip(freqs, widths) if 90 < f < top and w < 800)


def nearest(found, target):
    return min(found, key=lambda f: abs(f - target)) if found else float('nan')


def spectrum_peak(x, lo, hi):
    """The frequency of the strongest point between lo and hi Hz of x's averaged spectrum (Welch, 8192-point Hann segments)."""
    seg = 8192
    w = np.hanning(seg)
    frames = [x[i:i + seg] * w for i in range(0, len(x) - seg, seg // 2)]
    power = np.mean([np.abs(np.fft.rfft(f)) ** 2 for f in frames], axis=0)
    freqs = np.fft.rfftfreq(seg, 1 / RATE)
    band = (freqs >= lo) & (freqs <= hi)
    return float(freqs[band][np.argmax(power[band])])


def f0_at(x, centre, lo=40.0, hi=1500.0, span=0.04):
    """F0 by the waveform's periodicity: the autocorrelation's highest peak in the lag range, over `span` seconds around `centre`."""
    a, b = int((centre - span / 2) * RATE), int((centre + span / 2) * RATE)
    seg = x[a:b] - np.mean(x[a:b])
    r = np.correlate(seg, seg, 'full')[len(seg) - 1:]
    lag_lo, lag_hi = int(RATE / hi), min(int(RATE / lo), len(r) - 1)
    lag = lag_lo + int(np.argmax(r[lag_lo:lag_hi]))
    if 1 <= lag < len(r) - 1:                        # a parabola through the peak for a fraction of a sample
        y0, y1, y2 = r[lag - 1], r[lag], r[lag + 1]
        lag = lag + 0.5 * (y0 - y2) / (y0 - 2 * y1 + y2) if (y0 - 2 * y1 + y2) else lag
    return RATE / lag


def semitones(a, b):
    return 12 * np.log2(a / b)


class TheTract(unittest.TestCase):
    def test_white_noise_through_the_tract_peaks_at_its_resonances(self):
        """For sizes 0.4 to 2, each of the first three formants of every vowel lies within 5 % of its target (the plan's measure)."""
        rng = np.random.default_rng(3)
        x = rng.standard_normal(voice.CONTROL * 4000)
        for size in SIZES:
            for vowel in voice.VOWELS:
                freqs, widths = voice.tract_targets(vowel, size)
                y = voice.through_tract(x, freqs, widths)
                for k in range(3):
                    target = freqs[k]
                    found = spectrum_peak(y, target * 0.88, target * 1.12)
                    self.assertLess(abs(found - target) / target, 0.05, (size, vowel, k + 1, target, found))

    def test_a_longer_tract_has_more_formants_below_the_same_top(self):
        self.assertEqual([voice.cascade_count(s) for s in (0.4, 1.0, 1.35, 2.0)], [5, 5, 6, 9])
        freqs, _ = voice.tract_targets('a', 2.0)
        self.assertLess(max(freqs), voice.TOP_HZ + 1)
        self.assertGreater(max(freqs), voice.TOP_HZ * 0.9)

    def test_a_line_lays_out_what_tract_targets_names(self):
        """A held vowel's resonances and bandwidths, as a line lays them out, are tract_targets' for every size, the formants a longer tract
        has above the fifth among them."""
        for size in (0.5, 1.0, 1.35, 2.0):
            v = voice.settings({'kind': 'human', 'size': size})
            for vowel in voice.VOWELS:
                events, end = voice.schedule([vowel] * 3, v, [0] * 3)
                n = int(end * 1000) + 2
                F, B = voice._tracks(events, v, n)[:2]
                freqs, widths = voice.tract_targets(vowel, size)
                np.testing.assert_allclose(F[:, n // 2], freqs, rtol=1e-9, err_msg=f'{size} {vowel}')
                np.testing.assert_allclose(B[:, n // 2], widths, rtol=1e-9, err_msg=f'{size} {vowel}')

    def test_resonances_and_voicing_glide_and_a_robot_steps(self):
        """Targets join without steps: in a millisecond a resonance moves under a tenth of its jump, the voicing under a quarter of its rise and
        the pitch under a semitone; a robot's resonances move in short steps and its pitch jumps from note to note."""
        line, notes = ['ma', 'i', 'wa', 'u'], [0, 5, -3, 4]
        for kind in ('human', 'robot'):
            v = voice.settings({'kind': kind, 'rate': 4})
            events, end = voice.schedule(line, v, notes)
            n = int(end * 1000) + 2
            F, _, av = voice._tracks(events, v, n)[:3]
            jump = float(np.max(F[1]) - np.min(F[1]))
            step = float(np.max(np.abs(np.diff(F[1]))))
            note_step = float(np.max(np.abs(np.diff(voice._notes(events, end, n, v)))))
            if kind == 'human':
                self.assertLess(step, 0.1 * jump)
                self.assertLess(float(np.max(np.abs(np.diff(av)))), 0.25)
                self.assertLess(note_step, 1.0)
            else:
                self.assertGreater(step, 0.2 * jump)
                self.assertGreater(note_step, 4.0)

    def test_a_nasal_murmur_rings_low(self):
        """A nasal adds a resonance at 270 Hz and an antiresonance near 450 Hz (Klatt's nasal pole and zero): the murmur of an m is strongest
        low, where the m's oral resonances alone would put it near 500 Hz."""
        v = voice.settings({'kind': 'human', 'pitch': 100, 'range': 0, 'breath': 0, 'rate': 2})
        x = voice.render({'syllables': ['ma'], 'notes': [0]}, v, 1)
        e = voice.schedule(['ma'], v, [0])[0][0]
        murmur = x[int(e['start'] * RATE) + 480:int(e['onset'] * RATE) - 240]
        spectrum = np.abs(np.fft.rfft(murmur * np.hanning(len(murmur))))
        freqs = np.fft.rfftfreq(len(murmur), 1 / RATE)
        keep = (freqs > 60) & (freqs < 1000)
        self.assertLess(float(freqs[keep][np.argmax(spectrum[keep])]), 350.0)

    def test_a_whisper_opens_its_first_bandwidth(self):
        """A whisper is breath through a tract with an open glottis, whose first resonance is wide: 300 Hz at least (by size), where a voiced
        i or u has under 100."""
        for size in (0.6, 1.0):
            events, end = voice.schedule(['ma', 'i', 'lu'], voice.settings({'kind': 'whisper', 'size': size}))
            n = int(end * 1000) + 2
            whispered = voice._tracks(events, voice.settings({'kind': 'whisper', 'size': size}), n)[1][0]
            voiced = voice._tracks(events, voice.settings({'kind': 'human', 'size': size}), n)[1][0]
            self.assertGreaterEqual(float(np.min(whispered)), 300.0 / size - 1e-6)
            self.assertLess(float(np.min(voiced)), 100.0 / size)


class AVoicedVowel(unittest.TestCase):
    def test_its_formants_by_linear_prediction(self):
        """At a low pitch (100 Hz), on the steady part of a held vowel: F2 within 10 %, F1 within the larger of 15 % and half the F0 (linear prediction
        is drawn to the harmonics near a low F1)."""
        for size in (0.5, 1.0, 1.5):
            v = voice.settings({'kind': 'human', 'size': size, 'pitch': 100, 'range': 0, 'breath': 0})
            for vowel in voice.VOWELS:
                x = voice.render({'syllables': [vowel] * 4, 'notes': [0] * 4}, v, 1)
                mid = x[len(x) // 2 - 2400:len(x) // 2 + 2400]
                freqs, _ = voice.tract_targets(vowel, size)
                found = lpc_formants(mid, top=min(5500 / size, 0.45 * RATE))
                f1, f2 = nearest(found, freqs[0]), nearest(found, freqs[1])
                self.assertLess(abs(f2 - freqs[1]) / freqs[1], 0.10, (size, vowel, 'F2', freqs[1], found))
                self.assertLess(abs(f1 - freqs[0]), max(0.15 * freqs[0], 50.0), (size, vowel, 'F1', freqs[0], found))


class ThePitchLine(unittest.TestCase):
    LINE = ['ma', 'la', 'na', 'ra', 'wa', 'ya', 'ma', 'la']
    NOTES = [0, 4, 7, 2, -3, 5, 0, -5]

    def check(self, kind, pitch, accept_half=False, **extra):
        v = voice.settings(dict({'kind': kind, 'pitch': pitch, 'rate': 4, 'breath': 0.1}, **extra))
        x = voice.render({'syllables': self.LINE, 'notes': self.NOTES}, v, 2)
        events, _ = voice.schedule(self.LINE, v, self.NOTES)
        for e in events:
            centre = e['onset'] + 0.6 * (e['end'] - e['onset'])           # well inside the vowel, where its glide has ended
            want = pitch * 2 ** (e['note'] / 12)
            got = f0_at(x, centre, lo=want / 2.5, hi=want * 1.6)
            off = abs(semitones(got, want))
            if accept_half and abs(semitones(got, want / 2)) < 0.5:
                continue
            self.assertLess(off, 0.5, (kind, e['syllable'], want, got))

    def test_the_f0_follows_the_notes(self):
        self.check('human', 140)
        self.check('human', 260, size=0.75)
        self.check('critter', 520)
        self.check('robot', 120)

    def test_a_growl_is_at_its_f0_or_half_of_it(self):
        self.check('human', 110, accept_half=True, rough=0.9)

    def test_a_variant_moves_the_pitch_by_its_cents(self):
        v = voice.settings({'kind': 'human', 'pitch': 150, 'range': 0, 'breath': 0})
        base = voice.render({'syllables': ['a'] * 3, 'notes': [0] * 3}, v, 1)
        up = voice.render({'syllables': ['a'] * 3, 'notes': [0] * 3, 'cents': 300}, v, 1)
        self.assertAlmostEqual(semitones(f0_at(up, len(up) / 2 / RATE), f0_at(base, len(base) / 2 / RATE)), 3.0, delta=0.2)


class TheSourceAndTheNoise(unittest.TestCase):
    def test_a_rough_voice_keeps_each_period_whole(self):
        """Each period of a jittered, alternating voice runs at one speed from its start to its end: its pulse peaks the same share of the way in."""
        v = voice.settings({'kind': 'human', 'pitch': 130, 'range': 0, 'rough': 0.9})
        f0 = np.full(RATE, 130.0)
        flow, open_phase = voice._pulses(f0, v, np.random.default_rng(3))
        starts = np.flatnonzero((open_phase[1:] > 0) & (open_phase[:-1] == 0)) + 1
        shares = []
        for a, b in zip(starts[1:-2], starts[2:-1]):
            shares.append((int(np.argmax(flow[a:b])) + 0.5) / (b - a))
        self.assertGreater(len(shares), 100)
        self.assertLess(max(abs(x - voice.OPEN) for x in shares), 0.01, (min(shares), max(shares)))

    def test_a_growl_has_its_subharmonic_and_a_whisper_its_breath(self):
        """Above 0.5, roughness puts energy an octave under the pitch; a whisper is breath that sounds, with no pitch to find."""
        def subharmonic_db(rough):
            v = voice.settings({'kind': 'human', 'pitch': 120, 'range': 0, 'rough': rough, 'breath': 0})
            x = voice.render({'syllables': ['a'] * 4, 'notes': [0] * 4}, v, 1)
            mid = x[len(x) // 4:3 * len(x) // 4]
            spectrum = np.abs(np.fft.rfft(mid * np.hanning(len(mid))))
            freqs = np.fft.rfftfreq(len(mid), 1 / RATE)
            at = lambda f: float(np.max(spectrum[(freqs > f * 0.93) & (freqs < f * 1.07)]))
            return 20 * np.log10(at(60) / at(120))
        self.assertGreater(subharmonic_db(0.95), subharmonic_db(0.0) + 10)
        def periodicity(kind):
            x = voice.render({'syllables': ['sa', 'ka', 'mi', 'no']}, voice.settings({'kind': kind, 'range': 0}), 1)     # a level line
            seg = x[len(x) // 3:len(x) // 3 + 4800]
            r = np.correlate(seg, seg, 'full')[len(seg) - 1:]
            return float(np.sqrt(np.mean(x ** 2))), float(np.max(r[int(RATE / 500):int(RATE / 60)]) / r[0])
        events, end = voice.schedule(['sa', 'ka', 'mi', 'no'], voice.settings({'kind': 'whisper'}))
        tracks = voice._tracks(events, voice.settings({'kind': 'whisper'}), int(end * 1000) + 2)
        middles = [int(round((e['onset'] + e['end']) / 2 * 1000)) for e in events if 'syllable' in e]
        self.assertTrue(np.all(tracks[2] == 0))                             # no voicing: what would be voiced is breath, in every vowel
        self.assertTrue(all(tracks[3][m] > 0.99 for m in middles), [round(float(tracks[3][m]), 3) for m in middles])
        loud, whispered = periodicity('whisper')
        self.assertGreater(loud, 0.02)
        self.assertLess(whispered, 0.7)                                     # no period to find
        self.assertGreater(periodicity('human')[1], 0.8)                    # where the same line spoken has one

    def test_a_layer_cut_short_is_the_line_cut_and_not_a_new_level(self):
        v = voice.settings({'kind': 'human', 'rate': 2})
        whole = voice.render({'syllables': ['ta', 'ka']}, v, 1)
        cut = voice.render({'syllables': ['ta', 'ka']}, v, 1, n=4800)
        self.assertTrue(np.array_equal(cut, whole[:4800]))
        longer = voice.render({'syllables': ['ta']}, v, 1, n=len(voice.render({'syllables': ['ta']}, v, 1)) + 480)
        self.assertTrue(np.all(longer[-480:] == 0))

    @staticmethod
    def periods(rough, pitch=130.0, seed=3):
        """(length in samples, height, flow) of each whole period of a steady voice's pulses."""
        v = voice.settings({'kind': 'human', 'pitch': pitch, 'range': 0, 'rough': rough})
        flow, open_phase = voice._pulses(np.full(2 * RATE, pitch), v, np.random.default_rng(seed))
        starts = np.flatnonzero((open_phase[1:] > 0) & (open_phase[:-1] == 0)) + 1
        return [(b - a, float(np.max(flow[a:b])), flow[a:b]) for a, b in zip(starts[1:-1], starts[2:])]

    def test_a_growl_alternates_its_periods_in_length_and_height(self):
        """Above 0.5, every other period is longer (by about 6 % at 0.95) and much lower; an even voice alternates neither."""
        ratio = lambda a: abs(float(np.log(np.mean(a[0::2]) / np.mean(a[1::2]))))
        growl, even = self.periods(0.95), self.periods(0.0)
        self.assertGreater(ratio(np.array([p[0] for p in growl], dtype=float)), 0.03)
        self.assertGreater(ratio(np.array([p[1] for p in growl])), np.log(1 / 0.7))
        self.assertLess(ratio(np.array([p[0] for p in even], dtype=float)), 0.01)
        self.assertLess(ratio(np.array([p[1] for p in even])), 0.03)

    def test_a_steady_voice_jitters_and_shimmers_a_little(self):
        """Each period's length varies by about 0.6 % and its height by about 4 % (standard deviations), at rough 0."""
        p = self.periods(0.0, seed=5)
        lengths, heights = np.array([x[0] for x in p], dtype=float), np.array([x[1] for x in p])
        jitter, shimmer = np.std(lengths) / np.mean(lengths), np.std(heights) / np.mean(heights)
        self.assertTrue(0.003 < jitter < 0.012, jitter)
        self.assertTrue(0.02 < shimmer < 0.08, shimmer)

    def test_the_pulse_opens_as_half_a_cosine(self):
        """A quarter of the way into its opening, the flow has reached (1 - cos 45 degrees) / 2 of its height, about 0.15 (a straight rise
        would reach 0.25)."""
        for length, height, flow in self.periods(0.0)[:20]:
            self.assertAlmostEqual(flow[int(round(length * voice.OPEN / 4))] / height, 0.5 * (1 - np.cos(np.pi / 4)), delta=0.03)

    def test_the_noise_sources_come_out_flat(self):
        """Noise is integrated before the radiation's first difference takes it back (Klatt I.D), so it leaves the lips flat: within 1 dB
        from 500 Hz to 16 kHz."""
        out = np.diff(voice._integrate(np.random.default_rng(4).standard_normal(4 * RATE)), prepend=0.0)
        seg = 4096
        power = np.mean([np.abs(np.fft.rfft(out[i:i + seg] * np.hanning(seg))) ** 2 for i in range(0, len(out) - seg, seg // 2)], axis=0)
        freqs = np.fft.rfftfreq(seg, 1 / RATE)
        levels = [10 * np.log10(np.mean(power[(freqs >= lo) & (freqs < hi)])) for lo, hi in ((500, 1000), (2000, 4000), (8000, 16000))]
        self.assertLess(max(levels) - min(levels), 1.0, levels)

    def test_a_line_ends_at_silence(self):
        """A line's last few milliseconds fade to exactly zero, so that it ends without a click wherever its release has got to."""
        v = voice.settings({'kind': 'human'})
        for line in (['ma', 'ri'], ['sa'], ['a', 'ta'], ['o', ',']):
            x = voice.render({'syllables': line}, v, 1)
            self.assertEqual(float(x[-1]), 0.0, line)


REAL_RNG = np.random.default_rng


class _Draws:
    """A generator whose standard_normal (the voice's noise) gives `fill` and whose normal (the jitter and shimmer) is a real one's."""

    def __init__(self, seed, fill):
        self.real, self.fill = REAL_RNG(seed), fill

    def normal(self, *args, **kwargs):
        return self.real.normal(*args, **kwargs)

    def standard_normal(self, n):
        if self.fill == 'step':                                            # +1 for half the line, -1 for the rest: no mean to take away
            return np.where(np.arange(n) < n // 2, 1.0, -1.0)
        return np.full(n, self.fill)


def drawn(fill):
    """The voice's noise draws held at `fill` while it is open (numpy.random.default_rng wrapped)."""
    return mock.patch.object(np.random, 'default_rng', lambda seed=None: _Draws(seed, fill))


def db(x):
    return 20 * np.log10(np.sqrt(np.mean(np.asarray(x, dtype=float) ** 2)) + 1e-30)


def inside_and_vowel(x, e, start_in=0.005, end_before=0.005):
    """A syllable's consonant inside (from start_in after its start to end_before before its vowel's onset) and its vowel's middle 40 ms, dB."""
    mid = (e['onset'] + e['end']) / 2
    return (db(x[int((e['start'] + start_in) * RATE):int((e['onset'] - end_before) * RATE)]),
            db(x[int((mid - 0.02) * RATE):int((mid + 0.02) * RATE)]))


def peak_over_neighbours(d, f0, count=5, half=2.0):
    """The strongest of f0 to count times f0 in d: the mean power within `half` Hz against its neighbours' (from 3 halves to f0 / 2 away), dB."""
    spec = np.abs(np.fft.rfft(d * np.hanning(len(d)))) ** 2
    f = np.fft.rfftfreq(len(d), 1 / RATE)
    worst = -np.inf
    for k in range(1, count + 1):
        peak = np.abs(f - k * f0) <= half
        side = (np.abs(f - k * f0) > 3 * half) & (np.abs(f - k * f0) <= f0 / 2)
        worst = max(worst, 10 * np.log10(spec[peak].mean() / spec[side].mean()))
    return worst


class NoNoiseInAConsonant(unittest.TestCase):
    """0.5.2: no consonant makes noise in any voice, and the breath is held steady instead of riding the glottal cycle: both were the
    crackle of large, low voices. Each bound below was set from the numbers of 0.5.1 and of the change before the change was made."""

    def test_a_breathless_voices_consonants_make_no_noise(self):
        """Every consonant before every vowel, in a breathless person, critter and robot: the line is the same with the noise draws zeroed."""
        line = [c + vowel for c in voice.CONSONANTS for vowel in 'aeiou']
        for kind in ('human', 'critter', 'robot'):
            with self.subTest(kind=kind):
                v = voice.settings({'kind': kind, 'breath': 0.0, 'range': 0.0})
                events, end = voice.schedule(line, v, [0.0] * len(line))
                real = voice._synthesize(events, end, v, 1)
                with drawn(0.0):
                    zeroed = voice._synthesize(events, end, v, 1)
                self.assertTrue(np.array_equal(real, zeroed), float(np.max(np.abs(real - zeroed))))

    def test_a_breathy_voices_voiceless_consonants_are_silent_inside(self):
        """No voicing inside a voiceless consonant, so no breath there, and no noise of its own: at least 60 dB under the vowel at breath 0.5."""
        v = voice.settings({'kind': 'human', 'breath': 0.5, 'range': 0.0})
        for c in ('p', 't', 'k', 'f', 's', 'sh', 'h'):
            with self.subTest(consonant=c):
                events, end = voice.schedule([c + 'a'], v, [0.0])
                inside, vowel = inside_and_vowel(voice._synthesize(events, end, v, 1), events[0])
                self.assertLess(inside - vowel, -60.0)

    def test_a_whispers_consonants_make_no_noise(self):
        """A whisper is all breath: its voiceless consonants are silent inside (each alone, line-initial) while its vowels sound; its voiced
        fricatives carry their voicing's breath and no frication (between -40 and -26.5 dB under the vowel; 0.5.1's z -24.1, v -21.9; built
        -28.9 and -30.4); and its voiced stops' release to 6 ms before their vowel stays at least 45 dB under it (built -52 to -56; a burst of
        a millisecond put back at the release -31 to -37)."""
        v = voice.settings({'kind': 'whisper'})
        for c in ('p', 't', 'k', 'f', 's', 'sh', 'h'):
            with self.subTest(consonant=c):
                events, end = voice.schedule([c + 'a'], v, [0.0])
                inside, vowel = inside_and_vowel(voice._synthesize(events, end, v, 3), events[0])
                self.assertLess(inside - vowel, -60.0)
                self.assertGreater(vowel, -200.0)
        for c in ('z', 'v'):
            with self.subTest(consonant=c):
                events, end = voice.schedule([c + 'a'], v, [0.0])
                inside, vowel = inside_and_vowel(voice._synthesize(events, end, v, 3), events[0], start_in=0.008)
                self.assertLessEqual(inside - vowel, -26.5)
                self.assertGreaterEqual(inside - vowel, -40.0)
        for c in ('b', 'd', 'g'):
            with self.subTest(consonant=c):
                events, end = voice.schedule([c + 'a'], v, [0.0])
                e = events[0]
                a, o = int(round(e['start'] * 1000)), int(round(e['onset'] * 1000))
                release = min(a + max(int(round((o - a) * 0.55)), 1), o) / 1000          # where voice._consonant ends the closure, in whole ms
                x = voice._synthesize(events, end, v, 3)
                inside, vowel = inside_and_vowel(x, dict(e, start=release), start_in=0.0, end_before=0.006)
                self.assertLess(inside - vowel, -45.0)
                closure = db(x[int((e['start'] + 0.005) * RATE):int((release - 0.003) * RATE)])
                self.assertGreater(closure - vowel, -50.0)                # the voice bar's breath (built -39)

    def test_the_breath_does_not_ride_the_glottal_cycle_and_keeps_its_level(self):
        """With the noise draws all ones and all zeros, the difference is the breath driven by its envelope alone: no harmonic of the voice
        stands 10 dB over its neighbours (0.5.1's ride: 36.5 to 42.6). And the breath keeps 0.5.1's level against the dry vowel within 1 dB
        (its mean power while it rode), so that a breathy voice stays as breathy and a muted breath fails."""
        cases = (({'kind': 'human', 'size': 1.6, 'pitch': 80}, -2.86), ({'kind': 'human', 'size': 1.0, 'pitch': 130}, -5.40),
                 ({'kind': 'critter', 'pitch': 300}, -10.33), ({'kind': 'robot', 'pitch': 150}, -18.74))
        for settings, level in cases:
            with self.subTest(**settings):
                v, dry = voice.settings(dict(settings, breath=0.5, range=0.0)), voice.settings(dict(settings, breath=0.0, range=0.0))
                events, end = voice.schedule(['a'] * 4, v, [0.0] * 4)
                with drawn(1.0):
                    ones = voice._synthesize(events, end, v, 1)
                with drawn(0.0):
                    zeros = voice._synthesize(events, end, v, 1)
                self.assertLess(peak_over_neighbours(ones - zeros, float(v['pitch'])), 10.0)       # the robot's ride: 41.4
                with drawn('step'):                                        # a probe of no mean: the ride shows (13.5 to 19.0) with its noise
                    step = voice._synthesize(events, end, v, 1)            # centred too (steady -0.1 to 1.3)
                self.assertLess(peak_over_neighbours(step - zeros, float(v['pitch'])), 10.0)
                plain = voice._synthesize(events, end, dry, 1)
                self.assertAlmostEqual(db(voice._synthesize(events, end, v, 1) - plain) - db(plain), level, delta=1.0)

    def test_a_voice_bar_and_a_voiced_fricative_keep_their_voicing(self):
        """A guard that T1 cannot be: a breathless ba's closure and za's inside keep their voiced level against the vowel, 0.5.1's within 1 dB."""
        reference = {'human': (-23.2, -17.8), 'size 1.6': (-17.2, -14.4), 'critter': (-29.1, -19.1)}
        for name, settings in (('human', {}), ('size 1.6', {'size': 1.6, 'pitch': 80}), ('critter', {'kind': 'critter'})):
            v = voice.settings(dict(settings, breath=0.0))
            for syllable, want in zip(('ba', 'za'), reference[name]):
                with self.subTest(voice=name, syllable=syllable):
                    events, end = voice.schedule(['a', syllable], v, [0.0, 0.0])
                    e = events[1]
                    with drawn(0.0):
                        x = voice._synthesize(events, end, v, 1)
                    if syllable == 'ba':
                        a, b = e['start'] + 0.005, e['start'] + (e['onset'] - e['start']) * 0.55 - 0.003
                    else:
                        a, b = e['start'] + 0.008, e['onset'] - 0.005
                    mid = (e['onset'] + e['end']) / 2
                    got = db(x[int(a * RATE):int(b * RATE)]) - db(x[int((mid - 0.02) * RATE):int((mid + 0.02) * RATE)])
                    self.assertAlmostEqual(got, want, delta=1.0)

    def test_nothing_before_a_lines_first_sound(self):
        """A line that opens with a pause is exactly silent until its first sound: no FFT round-off from the breath's integral, which a level
        step would raise to the ceiling were the line's own sound gated away."""
        v = voice.settings({'kind': 'human', 'breath': 0.3})
        events, end = voice.schedule([',', 'ma'], v, [0.0])
        first = int(np.flatnonzero(voice._excitation(events, end, v, 1)[0])[0])      # the first sample that goes into the tract
        quiet = voice._synthesize(events, end, v, 1)[:first]
        self.assertGreater(first, RATE // 10)
        self.assertTrue(np.all(quiet == 0.0), float(np.max(np.abs(quiet))))

    def test_a_layer_gated_before_its_voicing_is_silent_even_driven(self):
        """A voice layer whose envelope closes inside its voiceless first consonant, then driven: what the envelope leaves is the drive's FFT
        round-off or its filter's pre-ringing of the line after it (-298 dB, and a critter's closing at 52 ms -185 dB, of the layer's own peak),
        under -150 dB, and the layer is silent instead of residue that a level step would raise to its ceiling; a quiet layer of real sound
        (an oscillator at -110 dB) is not."""
        critter = {'mira': {'kind': 'critter'}}
        p = proj([{'id': 'gated', 'category': 'ui', 'layers': [{'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['sa']}}]}],
                 voices=critter)
        first = int(np.flatnonzero(synth.layer_signal(variants.spec_for(p['sounds'][0], p['seed'], 0)[0]['layers'][0], p['seed'], 0))[0])
        cases = (({}, [[0.010, 0.0]], None), ({'drive': 0.5}, [[0.010, 0.0]], None),
                 ({'drive': 0.5, 'filter': {'type': 'lowpass', 'cutoff': 3000}}, [[0.010, 0.0]], None),
                 ({'drive': 0.5}, [[0.052, 0.0]], critter),
                 ({'drive': 0.5}, [[(first - 2) / RATE, 1.0], [(first - 1) / RATE, 0.0]], critter))      # closed a sample before: -143 dB left
        for extra, close, voices in cases:
            with self.subTest(close=close[-1][0], **{k: str(val) for k, val in extra.items()}):
                layer = dict({'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['sa']},
                              'env': [[0.0, 0.0], [0.002, 1.0]] + close}, **extra)
                p = proj([{'id': 'gated', 'category': 'ui', 'layers': [layer]}], voices=voices)
                sig = synth.layer_signal(variants.spec_for(p['sounds'][0], p['seed'], 0)[0]['layers'][0], p['seed'], 0)
                self.assertTrue(np.all(sig == 0.0), float(np.max(np.abs(sig))))
        def oscillator(**layer):
            p = proj([{'id': 'quiet', 'category': 'ui', 'layers': [dict({'source': {'type': 'osc', 'wave': 'sine'}, 'pitch': 440,
                                                                         'length': 0.2}, **layer)]}])
            return synth.layer_signal(variants.spec_for(p['sounds'][0], p['seed'], 0)[0]['layers'][0], p['seed'], 0)
        self.assertAlmostEqual(20 * np.log10(float(np.max(np.abs(oscillator(gain_db=-110))))), -110.0, delta=0.5)
        held = lambda level: [[0.0, 0.0], [0.01, level], [0.19, level], [0.2, 0.0]]
        self.assertAlmostEqual(20 * np.log10(float(np.max(np.abs(oscillator(env=held(1e-5)))))), -100.0, delta=0.5)   # -100 dB of itself: kept
        self.assertTrue(np.all(oscillator(env=held(1e-8)) == 0.0))                                                     # -160 dB: silent

    def test_the_breaths_integral_is_nothing_before_its_first_input(self):
        """The breath's leaky integral is exactly zero before its input's first nonzero sample, as a causal filter's output is: the FFT that
        computes it leaves no round-off there."""
        x = np.concatenate([np.zeros(5000), np.random.default_rng(2).standard_normal(20000)])
        y = voice._integrate(x)
        self.assertTrue(np.all(y[:5000] == 0.0), float(np.max(np.abs(y[:5000]))))
        self.assertNotEqual(float(y[5000]), 0.0)


class NoClicksWhereVowelsJoin(unittest.TestCase):
    def test_the_click_detector_finds_nothing_in_lines_of_vowels_and_sonorants(self):
        """The detector itself, its guard around the loudest millisecond off (which would hide a bad join that is itself the loudest point): lines
        whose every join is between voiced sounds, for every kind and a small and a large voice, hold no click."""
        lines = (['a', 'o', 'i', 'e', 'u', 'a', 'i', 'o'], ['ma', 'ri', 'o', 'la', 'na', 'e', 'wa', 'yu', 'ro', 'mi'])
        with mock.patch.object(artifacts, 'PEAK_GUARD_MS', -1):
            for kind, size in (('human', 1.0), ('human', 0.6), ('human', 1.6), ('critter', 0.45), ('robot', 1.0), ('whisper', 1.0)):
                v = voice.settings({'kind': kind, 'size': size})
                for line in lines:
                    for seed in (1, 2):
                        x = voice.render({'syllables': line}, v, seed)
                        self.assertEqual(artifacts.clicks(x), [], (kind, size, line, seed))


class Speed(unittest.TestCase):
    def test_a_minute_of_voice_renders_in_under_fifteen_seconds(self):
        """Five times the three seconds of a desktop computer (0.5.0's limit, ten, was five times its two): a shared cloud machine takes two
        or three times a desktop's, and a step taken at every sample in Python would take ten times or more."""
        v = voice.settings({'kind': 'human', 'rate': 6})              # the line below lasts a minute at this pace
        line = ['ma', 'ri', 'o', 'ta', 'ki', ',', 'su', 'na', 'pe', 'lo', 'shi', 'de', 'ga', 'bu', 'fa', 'ze', 'wo', 'ya', 'he', 'vi', '.'] * 20
        started = time.process_time()                                 # the process's own time (a busy machine still slows it)
        x = voice.render({'syllables': line}, v, 2)
        took = time.process_time() - started
        self.assertGreater(len(x) / RATE, 60.0)
        self.assertLess(took / (len(x) / RATE) * 60, 15.0)


class TheSameSeed(unittest.TestCase):
    def test_the_same_seed_gives_the_same_bytes_and_another_other_detail(self):
        v = voice.settings({'kind': 'human', 'breath': 0.3, 'rough': 0.3})
        src = {'syllables': ['ka', 'su', 'mi', 'ro']}
        a, b, c = voice.render(src, v, 7), voice.render(src, v, 7), voice.render(src, v, 8)
        self.assertEqual(a.tobytes(), b.tobytes())
        self.assertEqual(len(a), len(c))
        self.assertFalse(np.array_equal(a, c))

    def test_a_line_keeps_its_melody_and_timing_whatever_the_seed(self):
        v = voice.settings({'kind': 'human'})
        line = ['ka', 'su', 'mi', ',', 'ro', 'ta']
        self.assertEqual(voice.schedule(line, v), voice.schedule(list(line), v))
        events, end = voice.schedule(line, v)
        self.assertEqual([e.get('syllable', e.get('pause')) for e in events], line)
        length = {e['syllable']: e['end'] - e['start'] for e in events if 'syllable' in e}
        self.assertGreater(min(length['mi'], length['ta']), 1.1 * max(length['ka'], length['su'], length['ro']))      # before a phrase's end, longer

    def test_a_phrase_falls_at_its_end(self):
        """Without notes, the syllable before a phrase's end sits below the one before it (in lines of four syllables, whatever their steps)."""
        v = voice.settings({'kind': 'human', 'range': 6})
        pool = ['ka', 'su', 'mi', 'ro', 'ta', 'ne', 'po', 'li', 'mo', 'sa', 'a', 'e', 'i', 'o', 'u', 'ma', 'fi', 'zu', 'he', 'yo']
        for k in range(30):
            line = [pool[(k * 7 + j * 3) % len(pool)] for j in range(4)]
            notes = voice._melody(line, v)
            self.assertLess(notes[-1], notes[-2], line)

    def test_the_pitch_a_voice_names_none_of(self):
        """130 Hz divided by size squared, within 50 to 1200 Hz; a robot's 120 Hz."""
        self.assertAlmostEqual(voice.default_pitch('human', 0.75), 130.0 / 0.75 ** 2)
        self.assertEqual(voice.settings({'kind': 'critter'})['pitch'], 130.0 / 0.5 ** 2)
        self.assertEqual(voice.default_pitch('human', 0.25), 1200.0)
        self.assertEqual(voice.default_pitch('human', 2.5), 50.0)
        self.assertEqual(voice.default_pitch('robot', 0.4), 120.0)


def proj(sounds, voices=None, **extra):
    return project.validate(dict({'schema': 'sound-effects/1', 'title': 'voices', 'seed': 3, 'variants': 1,
                                  'voices': voices if voices is not None else {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290}},
                                  'sounds': sounds}, **extra))


def line(syllables=('ma', 'ri', 'o'), **source):
    return {'id': 'hello', 'category': 'ui', 'layers': [{'source': dict({'type': 'voice', 'voice': 'mira', 'syllables': list(syllables)}, **source)}]}


def problems(*a, **k):
    try:
        proj(*a, **k)
    except project.ProjectError as error:
        return '\n'.join(error.errors)
    return ''


class TheDefaults(unittest.TestCase):
    def test_each_kind_left_to_its_defaults_is_a_stylized_character(self):
        """A voice given only its kind is a game character, not an adult man reading aloud: quicker than reading aloud, a livelier pitch
        line, a lighter default person, less breath (references/voices.md); the pitch formula is unchanged."""
        want = {'human': (0.8, 9.0, 7.0, 0.05, 0.0), 'critter': (0.5, 10.0, 8.0, 0.1, 0.0), 'robot': (1.0, 8.0, 0.0, 0.0, 0.0),
                'whisper': (1.0, 7.0, 3.0, 1.0, 0.0)}
        for kind, values in want.items():
            s = voice.settings({'kind': kind})
            self.assertEqual((s['size'], s['rate'], s['range'], s['breath'], s['rough']), values, kind)
        self.assertAlmostEqual(voice.settings({})['pitch'], 130 / 0.8 ** 2)
        self.assertEqual(voice.settings({})['kind'], 'human')
        self.assertEqual(voice.settings({'kind': 'robot', 'size': 0.5})['pitch'], 120)
        explicit = {'kind': 'human', 'size': 1.0, 'pitch': 130, 'range': 4, 'rate': 6, 'breath': 0.1, 'rough': 0}
        self.assertEqual({k: voice.settings(explicit)[k] for k in explicit if k != 'kind'},
                         {k: float(v) for k, v in explicit.items() if k != 'kind'})            # fields written keep their values


GUIDE = helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md'
EXAMPLE = helpers.EXAMPLES / 'wayside-inn-voices.json'
BILABIAL = {'m', 'p', 'b', 'w'}                 # the consonants of the lips in the engine's set ([w] among them, as Kumagai 2020 counts it)
VOICED_OBSTRUENTS = {'b', 'd', 'g', 'v', 'z'}   # the voiced stops and fricatives of the engine's set


def guide_roles():
    """The guide's starting points for roles: the one JSON block of references/voices.md whose voices name a sprite and a machine."""
    blocks = [b for b in re.findall(r'```json\n(.*?)```', GUIDE.read_text(encoding='utf-8'), re.S) if '"sprite"' in b and '"machine"' in b]
    assert len(blocks) == 1, f'{len(blocks)} blocks of roles in the guide'
    return json.loads(blocks[0])


class WhatTheGuideSaysOfAWhisper(unittest.TestCase):
    def test_a_change_of_its_pitch_can_draw_its_breath_anew(self):
        """references/voices.md says a change of a whisper's pitch can draw its breath anew, not that it does: a change small enough to leave
        the count of its periods the same leaves the draws as they were, a larger one does not."""
        self.assertIn('can draw the breath of its lines anew', GUIDE.read_text(encoding='utf-8'))
        line = {'syllables': ['ha', 'si', 'lo'], 'notes': [0, 0, 0]}
        base = voice.render(line, voice.settings({'kind': 'whisper', 'pitch': 200}), 5)
        near = voice.render(line, voice.settings({'kind': 'whisper', 'pitch': 200.0001}), 5)
        far = voice.render(line, voice.settings({'kind': 'whisper', 'pitch': 300}), 5)
        np.testing.assert_array_equal(base, near)
        self.assertFalse(np.array_equal(base, far))


class TheRolesOfTheGuide(unittest.TestCase):
    """The guide's six starting points (references/voices.md): a check of its own rows, not of any cast an agent makes."""

    def test_six_roles_each_of_its_kind(self):
        roles = guide_roles()
        self.assertEqual(sorted(roles['voices']), ['brute', 'elder', 'ghost', 'hero', 'machine', 'sprite'])
        kinds = {name: voice.settings(v)['kind'] for name, v in roles['voices'].items()}
        self.assertEqual(kinds, {'sprite': 'critter', 'hero': 'human', 'elder': 'human', 'brute': 'human', 'ghost': 'whisper',
                                 'machine': 'robot'})

    def test_the_hero_is_the_defaults_written_out(self):
        hero, plain = voice.settings(guide_roles()['voices']['hero']), voice.settings({})
        self.assertEqual(hero, plain)
        self.assertNotIn('dialect', guide_roles()['voices']['hero'])                             # it speaks the default dialect

    def test_the_brute_is_bigger_and_lower_than_the_hero_and_the_hero_than_the_sprite(self):
        s = {name: voice.settings(v) for name, v in guide_roles()['voices'].items()}
        self.assertGreater(s['brute']['size'], s['hero']['size'])
        self.assertGreater(s['hero']['size'], s['sprite']['size'])
        self.assertLess(s['brute']['pitch'], s['hero']['pitch'])
        self.assertLess(s['hero']['pitch'], s['sprite']['pitch'])

    def test_the_sprite_speaks_with_its_lips_and_the_brute_with_voiced_obstruents(self):
        roles = guide_roles()
        said = lambda name: babble.dialect_syllables(roles['dialects'][roles['voices'][name]['dialect']], roles['voices'][name]['dialect'])
        self.assertTrue(said('sprite') and all(voice.parse(s)[0] in BILABIAL for s in said('sprite')), said('sprite'))
        self.assertTrue(said('brute') and all(voice.parse(s)[0] in VOICED_OBSTRUENTS for s in said('brute')), said('brute'))

    def test_every_role_validates_and_renders_with_no_flags(self):
        roles = guide_roles()
        sounds = []
        for name in roles['voices']:
            sounds.append({'id': f'{name}_line', 'category': 'voice', 'layers': [{'source': {
                'type': 'babble', 'voice': name, 'text': 'Hello there! Where are you going? \u4f60\u597d\u3002'}}]})
            sounds.append({'id': f'{name}_bank', 'category': 'voice', 'bank': {'voice': name}})
        p = project.validate({'schema': 'sound-effects/1', 'title': 'roles', 'seed': 3, 'variants': 2, **roles, 'sounds': sounds})
        folder = helpers.scratch('guide_roles')
        render.render(p, folder / 'r', page=False)
        flags = json.loads((folder / 'r' / 'check.json').read_text(encoding='utf-8'))['flags']
        self.assertEqual(flags, [], json.dumps(flags, indent=1))


class TheExample(unittest.TestCase):
    """examples/wayside-inn-voices.json: an innkeeper and a guard from the guide's roles, a sprite and a wolf."""

    def test_the_guide_names_it(self):
        self.assertIn(f'examples/{EXAMPLE.name}', GUIDE.read_text(encoding='utf-8'))

    def test_its_innkeeper_and_guard_come_from_the_guides_roles(self):
        """The innkeeper starts from the hero (a person of the hero's size and pace, in the default dialect) and the guard from the brute (the
        brute's size, range, pace and roughness, its consonants and vowels), bigger and lower than the innkeeper."""
        example, roles = json.loads(EXAMPLE.read_text(encoding='utf-8')), guide_roles()
        hero, brute = roles['voices']['hero'], roles['voices']['brute']
        hanna, brann = example['voices']['hanna'], example['voices']['brann']
        self.assertEqual((hanna['kind'], hanna['size'], hanna['rate']), (hero['kind'], hero['size'], hero['rate']))
        self.assertNotIn('dialect', hanna)
        same = ('kind', 'size', 'range', 'rate', 'rough')
        self.assertEqual([brann.get(k) for k in same], [brute.get(k) for k in same])
        gruff, brutish = example['dialects'][brann['dialect']], roles['dialects'][brute['dialect']]
        self.assertEqual((gruff['consonants'], gruff['vowels']), (brutish['consonants'], brutish['vowels']))
        s = {name: voice.settings(v) for name, v in example['voices'].items()}
        self.assertGreater(s['brann']['size'], s['hanna']['size'])
        self.assertLess(s['brann']['pitch'], s['hanna']['pitch'])

    def test_each_characters_sounds_are_in_its_own_voice(self):
        """A sound named for a character speaks in that character's voice (a line copied from one character to another keeps its name)."""
        for sound in json.loads(EXAMPLE.read_text(encoding='utf-8'))['sounds']:
            spoken = [sound['bank']['voice']] if 'bank' in sound else [layer['source']['voice'] for layer in sound['layers']]
            self.assertEqual(spoken, [sound['id'].split('_')[0]] * len(spoken), sound['id'])

    def test_the_sprite_and_the_wolf_write_every_field_their_sound_takes(self):
        """Pip and the wolf are synthesized as they were made whatever the defaults: each writes every field a kind has a default for (but
        `rough`, 0 for every kind). The set's level step still moves them with the rest."""
        voices = json.loads(EXAMPLE.read_text(encoding='utf-8'))['voices']
        for name in ('pip', 'wolf'):
            self.assertLessEqual({'kind', 'size', 'pitch', 'range', 'rate', 'breath'}, set(voices[name]), name)

    def test_it_renders_with_no_flags_and_exports_for_godot(self):
        folder = helpers.scratch('wayside_example')
        render.render(project.load(EXAMPLE), folder / 'r', page=False)
        flags = json.loads((folder / 'r' / 'check.json').read_text(encoding='utf-8'))['flags']
        self.assertEqual(flags, [], json.dumps(flags, indent=1))
        export.export(folder / 'r', folder / 'godot', target='godot')
        self.assertTrue((folder / 'godot' / 'sfx' / 'hanna_bank.tres').is_file())
        for line in ('hanna_welcome', 'brann_halt', 'pip_note'):
            self.assertTrue((folder / 'godot' / 'sfx' / f'{line}_01.wav.timing.json').is_file(), line)


def problems_of(data):
    try:
        project.validate(data)
    except project.ProjectError as error:
        return error.errors
    return []


class TheProjectFormat(unittest.TestCase):
    def test_a_line_that_ends_at_thirty_seconds_exactly_is_allowed(self):
        """A line is held to 30 s in the frames synthesis counts, its start and its length each rounded to a frame in its longest variant:
        blips that render exactly 30 s are allowed, though their seconds summed in floating point, or rounded to the microsecond, come to a
        hair over, and one letter more is refused; blips a frame over are refused, though their seconds summed come to 30 s. A robot's 599
        letters from 0.03 s; a voice given only its name; a variant stretched by a tenth; and the first renders."""
        def line(letters, kind, start, stretch=0):
            sound = {'id': 'beeps', 'category': 'voice', 'layers': [{'source': {'type': 'blips', 'voice': 'unit', 'text': 'a' * letters},
                                                                    'start': start}]}
            if stretch:
                sound.update(variants=2, vary={'time_pct': stretch})
            return {'schema': 'sound-effects/1', 'title': 'thirty', 'seed': 1, 'variants': 1, 'voices': {'unit': kind}, 'sounds': [sound]}
        for kind, letters, start, stretch in (({'kind': 'robot'}, 599, 0.03, 0), ({}, 672, 5440 / 48000, 0), ({}, 670, 0.202237, 0),
                                              ({}, 600, 0.58607, 10)):
            p = project.validate(line(letters, kind, start, stretch))
            layer, most = p['sounds'][0]['layers'][0], 1 + stretch / 100
            self.assertEqual(round(layer['start'] * most * 48000) + round(layer['length'] * most * 48000), 1440000, (letters, start))
            with self.assertRaises(project.ProjectError):
                project.validate(line(letters + 1, kind, start, stretch))
        for letters, start, stretch in ((671, 0.157783, 0), (601, 0.54162, 10)):                    # a frame over: 1,440,001
            with self.assertRaises(project.ProjectError):
                project.validate(line(letters, {}, start, stretch))
        def said(start):                                     # a found length, rounded to the microsecond, counted as it renders
            return {'schema': 'sound-effects/1', 'title': 'thirty', 'seed': 1, 'voices': {'unit': {}},
                    'sounds': [{'id': 'keep', 'category': 'voice', 'layers': [{'source': {
                        'type': 'babble', 'voice': 'unit', 'text': 'Keep going.', 'emotion': 'happy'}, 'start': start}]}]}
        layer = project.validate(said(29.1731))['sounds'][0]['layers'][0]
        self.assertEqual(round(layer['start'] * 48000) + round(layer['length'] * 48000), 1440000)
        with self.assertRaises(project.ProjectError):
            project.validate(said(29.1732))
        folder = helpers.scratch('thirty_seconds')
        render.render(project.validate(line(672, {}, 5440 / 48000)), folder / 'r', page=False)
        resolved = json.loads((folder / 'r' / 'resolved.json').read_text(encoding='utf-8'))
        self.assertTrue(resolved['sounds'][0]['variants'])

    def test_a_given_length_is_held_against_the_line_in_frames(self):
        """A length given is too short only when it renders fewer frames than the length found for the line would: one blip of a voice given
        only its name lasts 3093 frames, so 3093 / 48000 s is enough and 3092 / 48000 s is not, and a found length written back (rounded to
        the microsecond, it may render a frame under the line) is enough. One of the line's frames but a hair short is taken as the found
        length, since a variant stretched by half could otherwise cut a frame or two of what a ringing filter still sounds there. A length
        too large to count in frames is reported, not raised."""
        def blip(length):
            return {'schema': 'sound-effects/1', 'title': 'given', 'seed': 1, 'voices': {'unit': {}},
                    'sounds': [{'id': 'b', 'category': 'voice', 'layers': [{'source': {'type': 'blips', 'voice': 'unit', 'text': 'a'}, 'length': length}]}]}
        self.assertEqual(project.validate(blip(3093 / 48000))['sounds'][0]['layers'][0]['length'], 0.064444)   # taken as the line's own
        for wrong in (3092 / 48000, 1e308):
            with self.assertRaises(project.ProjectError):
                project.validate(blip(wrong))
        found = {'schema': 'sound-effects/1', 'title': 'found', 'seed': 1, 'voices': {'unit': {}}, 'sounds': [{'id': 'keep', 'category': 'voice',
                 'layers': [{'source': {'type': 'babble', 'voice': 'unit', 'text': 'Keep going.', 'emotion': 'happy'}}]}]}
        length = project.validate(found)['sounds'][0]['layers'][0]['length']
        found['sounds'][0]['layers'][0]['length'] = length
        project.validate(found)                                                                   # 0.826906 s: 39,691 frames of 39,692
        over = {'schema': 'sound-effects/1', 'title': 'over', 'seed': 1, 'voices': {'unit': {'rate': 3.355025}}, 'sounds': [{'id': 'x',
                'category': 'voice', 'layers': [{'source': {'type': 'voice', 'voice': 'unit', 'syllables': ['ma'] * 100}}]}]}
        length = project.validate(over)['sounds'][0]['layers'][0]['length']                      # 30.0000017 s: 1,440,000 frames
        self.assertEqual(length, 30.0)                                                            # found within 30 s, so it can be written
        over['sounds'][0]['layers'][0]['length'] = length
        project.validate(over)
        over['sounds'][0]['layers'][0].update(surge_fx={'effects': [{'type': 'ring_modulator'}]})
        del over['sounds'][0]['layers'][0]['length']
        self.assertIn('go through effects', '\n'.join(problems_of(over)))                         # and its effects' tail counted
        held = {'schema': 'sound-effects/1', 'title': 'held', 'seed': 46, 'voices': {'unit': {'rate': 8.5}}, 'sounds': [{'id': 'line',
                'category': 'voice', 'variants': 3, 'vary': {'time_pct': 50}, 'layers': [{'source': {'type': 'blips', 'voice': 'unit', 'text': 'hey'},
                'length': 0.16116, 'filter': {'type': 'lowpass', 'cutoff': 60, 'q': 8}, 'env': [[0, 1, 'hold'], [0.16117, 0]]}]}]}
        self.assertEqual(project.validate(held)['sounds'][0]['layers'][0]['length'], 0.161176)       # so no stretched variant cuts it
        rung = blip(1e308)                                                                        # with effects, whose check counts frames
        rung['sounds'][0]['layers'][0].update(source={'type': 'voice', 'voice': 'unit', 'syllables': ['ma']},
                                              surge_fx={'effects': [{'type': 'ring_modulator'}]})
        with self.assertRaises(project.ProjectError):
            project.validate(rung)

    def test_a_given_length_counts_both_roundings_and_is_raised_only_where_it_fits(self):
        """At a rounding boundary the found length's six places and the unrounded line differ by a frame either way: a length with the frames
        of either is enough, and one under both is not. A length a hair under the found one is raised to it only when that adds no frame to
        the line and does not take its longest variant past 30 s."""
        def blips(length, start=0.0, voice_=None, text='Welcome to the castle', emotion='happy', **sound):
            layer = {'source': {'type': 'blips', 'voice': 'unit', 'text': text, 'emotion': emotion}, 'length': length}
            if start:
                layer['start'] = start
            return {'schema': 'sound-effects/1', 'title': 'given', 'seed': 1, 'voices': {'unit': voice_ if voice_ is not None else {'rate': 9}},
                    'sounds': [dict({'id': 'b', 'category': 'voice', 'layers': [layer]}, **sound)]}
        given = 0.8841976                                                       # the line's 42,441 frames; rounded, its found length has 42,442
        self.assertEqual(project.validate(blips(given))['sounds'][0]['layers'][0]['length'], given)
        with self.assertRaises(project.ProjectError):
            project.validate(blips(42440 / 48000))
        late = blips(given, start=29.1158125)                                   # ends on frame 1,440,000: allowed, and not raised past it
        self.assertEqual(project.validate(late)['sounds'][0]['layers'][0]['length'], given)
        stretched = blips(0.06443, start=28.507, voice_={}, text='a', emotion='neutral', variants=3, vary={'time_pct': 5})
        self.assertEqual(project.validate(stretched)['sounds'][0]['layers'][0]['length'], 0.06443)    # raised, a variant would end a frame late
        layer = {'source': {'type': 'voice', 'voice': 'unit', 'syllables': ['a'] * 14}, 'length': 14.007881,
                 'surge_fx': {'effects': [{'type': 'ring_modulator'}], 'tail': 8.988188}}
        tailed = {'schema': 'sound-effects/1', 'title': 'tailed', 'seed': 1, 'voices': {'unit': {'rate': 1}},
                  'sounds': [{'id': 't', 'category': 'voice', 'variants': 2, 'vary': {'time_pct': 50}, 'layers': [layer]}]}
        self.assertEqual(project.validate(tailed)['sounds'][0]['layers'][0]['length'], 14.007881)   # raised, its recording would pass 30 s

    def test_a_voice_the_check_refuses_is_reported_not_raised(self):
        """A rate that is not a number, or far under the voices' limits, is the check's to report: validation names it and does not crash."""
        for rate in ('NaN', 1e-305):
            with self.subTest(rate=rate):
                found = problems([line()], voices={'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290, 'rate': rate}})
                self.assertIn('rate', found)
        quick = dict(line(['a']), layers=[dict(line(['a'])['layers'][0], length=0.18)])    # enough at rate 15, short at the default 9
        found = problems([quick], voices={'mira': {'raet': 15}})                          # a field misspelled: named, and nothing else
        self.assertIn('raet', found)
        self.assertNotIn('length', found)
        self.assertEqual(problems([quick], voices={'mira': {'rate': 15}}), '')
        found = problems([line(['a'])], voices={'mira': {'dialect': ['orc']}})          # a dialect that is not a name
        self.assertIn('dialect', found)
        for layer in ({'source': {'type': 'voice', 'voice': {'size': 1.6}, 'syllables': ['a']}},
                      {'source': {'type': 'babble', 'voice': ['mira'], 'text': 'a'}}):
            with self.subTest(voice=layer['source']['voice']):                 # settings where a voice's name goes
                self.assertIn('is not a voice of this project', problems([{'id': 'x', 'category': 'voice', 'layers': [layer]}]))
        self.assertIn('is not a voice of this project', problems([{'id': 'b', 'category': 'voice', 'bank': {'voice': {'size': 1.6}}}]))
        talk = {'id': 'talk', 'category': 'voice', 'layers': [{'source': {'type': 'babble', 'voice': 'mira', 'text': 'a'}, 'length': 0.160032}]}
        orc = {'orc': {'consonants': ['g', 'r'], 'vowels': 'aou', 'syllables': 6}}      # its line lasts 0.160032 s; the default's, 0.160468
        found = problems([talk], voices={'mira': {'rate': 15, 'dialect': 'orcc'}}, dialects=orc)   # a dialect's name mistyped
        self.assertIn('orcc', found)
        self.assertNotIn('length', found)
        self.assertEqual(problems([talk], voices={'mira': {'rate': 15, 'dialect': 'orc'}}, dialects=orc), '')

    def test_a_voice_layer_gets_its_settings_and_its_length(self):
        p = proj([line()])
        src = p['sounds'][0]['layers'][0]['source']
        self.assertEqual(src['settings'], voice.settings({'kind': 'human', 'size': 0.75, 'pitch': 290}))
        self.assertAlmostEqual(p['sounds'][0]['layers'][0]['length'], voice.duration(['ma', 'ri', 'o'], src['settings']), places=5)
        self.assertEqual(p['voices'], {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290}})

    def test_what_a_voice_may_be(self):
        for voices, said in (({'Mira': {}}, "a voice's name is lower-case"), ({'mira': {'kind': 'elf'}}, 'elf'),
                             ({'mira': {'size': 9}}, 'size'), ({'mira': {'size': 0}}, 'size'), ({'mira': {'pitch': 5}}, 'pitch'),
                             ({'mira': {'tone': 1}}, 'tone'),
                             ({'mira': {'rate': 40}}, 'rate')):
            self.assertIn(said, problems([line()], voices=voices), voices)

    def test_what_a_voice_layer_may_say(self):
        self.assertIn("'zork' is not a voice of this project (it has: mira)", problems([line(voice='zork')]))
        self.assertIn("'n' is not a syllable the voice can say", problems([line(['ma', 'n'])]))
        self.assertIn('holds no syllable to say', problems([line([',', '.'])]))
        self.assertIn('2 notes for 3 syllables', problems([line(notes=[0, 2])]))
        self.assertIn('expected one number of semitones', problems([line(notes=[0, 2, 99])]))
        self.assertIn('does not move a voice', problems([{'id': 'x', 'category': 'ui', 'layers': [
            {'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma']}, 'pitch': 300}]}]))
        self.assertEqual(problems([line(['ma', ',', 'ri', '.'], notes=[0, 3])]), '')

    def test_a_voice_is_not_looped_and_a_line_lasts_at_most_thirty_seconds(self):
        loop = {'id': 'amb', 'category': 'ambience', 'use': 'loop', 'loop': {'seconds': 4}, 'layers': [
            {'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri']}, 'start': 0, 'length': 4}]}
        self.assertIn('a voice is not looped', problems([loop]))
        long_line = line(['ma', 'ri', 'o'] * 70)                                   # 210 syllables at 6 a second: 35 s
        self.assertIn('at most 30 s', problems([long_line], voices={'mira': {'rate': 6}}))
        stretched = dict(line(['ma', 'ri', 'o'] * 54), vary={'time_pct': 20}, variants=2)       # 162 syllables: 27 s, 32.4 s at the longest
        self.assertIn('with its variants', problems([stretched], voices={'mira': {'rate': 6}}))

    def test_a_given_length_covers_the_line_and_the_limits_count_what_renders(self):
        """A length shorter than the line cut its last syllable; the 30 s limit stretched the length and not the start; and a line whose length
        was found, with an effect's tail, could pass the 30 s a recording takes."""
        short = {'id': 'x', 'category': 'ui', 'layers': [{'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri', 'o']}, 'length': 0.2}]}
        self.assertIn('shorter than its line', problems([short], voices={'mira': {'rate': 6}}))
        said = problems([dict(short, layers=[dict(short['layers'][0], length=2.0, source=dict(short['layers'][0]['source'], syllables=['ma'] * 200))])],
                        voices={'mira': {'rate': 6}})
        self.assertIn('shorter than its line', said)
        self.assertIn('at most 30 s', said)                  # the limit counts the line, not the shorter length given
        late = dict(line(), vary={'time_pct': 20}, variants=2)
        late['layers'] = [dict(late['layers'][0], start=26.0)]
        self.assertIn('with its variants', problems([late], voices={'mira': {'rate': 6}}))
        settings = voice.settings({'rate': 6})
        count = next(k for k in range(70, 100) if 29.1 < voice.duration(['ma', 'ri'] * k, settings) < 29.9)       # under 30 s, over it with a tail of 1 s
        fx = {'id': 'x', 'category': 'ui', 'layers': [{'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri'] * count},
                                                       'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}]}
        said = problems([fx], voices={'mira': {'rate': 6}})
        self.assertIn('go through effects', said)
        self.assertNotIn('with its variants', said)

    def test_the_limits_count_the_variants_a_sound_has(self):
        """The first variant keeps the written times, so a sound of one variant is not stretched; with more, the longest variant and an
        effect's tail must fit the 30 s a recording takes, for a voice layer and for any other."""
        one = dict(line(['ma']), vary={'time_pct': 20}, variants=1)
        one['layers'] = [dict(one['layers'][0], start=26.0)]
        self.assertNotIn('with its variants', problems([one], voices={'mira': {'rate': 6}}))
        self.assertIn('with its variants', problems([dict(one, variants=2)], voices={'mira': {'rate': 6}}))
        settings = voice.settings({'rate': 6})
        count = next(k for k in range(60, 90) if 24.5 < voice.duration(['ma', 'ri'] * k, settings) < 25.0)
        spoken = {'id': 'x', 'category': 'ui', 'vary': {'time_pct': 20}, 'layers': [
            {'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri'] * count}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}]}
        tone = {'id': 'y', 'category': 'ui', 'vary': {'time_pct': 20}, 'layers': [
            {'source': {'type': 'osc', 'wave': 'sine'}, 'pitch': 440, 'length': 25.0, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}]}
        for sound in (spoken, tone):
            self.assertIn('go through effects', problems([dict(sound, variants=2)], voices={'mira': {'rate': 6}}), sound['id'])
            self.assertNotIn('go through effects', problems([dict(sound, variants=1)], voices={'mira': {'rate': 6}}), sound['id'])

    def test_a_length_or_start_that_is_not_a_number_is_reported(self):
        for field, value in (('length', None), ('length', '2s'), ('start', '2s'), ('start', None)):
            layer = {'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri']}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]},
                     field: value}
            self.assertIn(field, problems([{'id': 'x', 'category': 'ui', 'layers': [layer]}]), (field, value))

    def test_exactly_thirty_seconds_through_effects_is_allowed(self):
        """25 s stretched by 10 % and a 2.5 s tail are 30 s to the frame, as the recording counts them (in frames, not in sums of decimals)."""
        def tone(pct, tail):
            return {'id': 'y', 'category': 'ui', 'variants': 2, 'vary': {'time_pct': pct}, 'layers': [
                {'source': {'type': 'osc', 'wave': 'sine'}, 'pitch': 440, 'length': 25.0, 'surge_fx': {'effects': [{'type': 'ring_modulator'}], 'tail': tail}}]}
        self.assertEqual(problems([tone(10, 2.5)]), '')
        self.assertIn('go through effects', problems([tone(10.01, 2.5)]))

    def test_a_variant_moves_its_pitch_and_its_pace(self):
        p = proj([dict(line(), variants=3, vary={'pitch_cents': 100, 'time_pct': 10})])
        sound = p['sounds'][0]
        first = variants.spec_for(sound, p['seed'], 0)[0]['layers'][0]
        for v in (1, 2):
            spec, drawn, _ = variants.spec_for(sound, p['seed'], v)
            layer = spec['layers'][0]
            self.assertAlmostEqual(layer['source']['cents'], drawn['pitch_cents'])
            self.assertAlmostEqual(layer['source']['time'], 1 + drawn['time_pct'] / 100)
            self.assertAlmostEqual(layer['length'], first['length'] * layer['source']['time'])
            x = synth.layer_signal(layer, 1, 0)
            self.assertEqual(len(x), int(round(layer['length'] * RATE)))


class AsAnySound(unittest.TestCase):
    def test_a_project_of_voices_renders(self):
        folder = helpers.scratch('voice_render')
        voices = {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290}, 'zib': {'kind': 'critter'}, 'unit': {'kind': 'robot'}}
        sounds = [line(), {'id': 'chirp', 'category': 'magic', 'layers': [{'source': {'type': 'voice', 'voice': 'zib', 'syllables': ['pi', 'ri']}}]},
                  {'id': 'beep', 'category': 'scifi', 'layers': [{'source': {'type': 'voice', 'voice': 'unit', 'syllables': ['ze', 'ro']}}]}]
        report = render.render(proj(sounds, voices=voices), folder / 'r', page=False)
        self.assertEqual(report['files'], 3)
        resolved = json.loads((folder / 'r' / 'resolved.json').read_text(encoding='utf-8'))
        self.assertEqual(resolved['sounds'][0]['variants'][0]['spec']['layers'][0]['source']['settings']['pitch'], 290)

    def test_each_voice_layer_of_a_sound_is_its_own_draw(self):
        """Two layers of one sound saying the same line in the same voice differ in their jitter, shimmer and breath, as two takes would."""
        layer = proj([line()])['sounds'][0]['layers'][0]
        first, second = synth.layer_signal(layer, 1, 0), synth.layer_signal(layer, 1, 1)
        self.assertEqual(len(first), len(second))
        self.assertFalse(np.array_equal(first, second))


class TheKeyOfAnEffectTake(unittest.TestCase):
    def layer(self, voices):
        p = proj([dict(line(), layers=[dict(line()['layers'][0], surge_fx={'effects': [{'type': 'ring_modulator'}]})])], voices=voices)
        return p['sounds'][0]['layers'][0]

    def test_an_edit_of_the_voice_records_again_and_a_new_name_does_not(self):
        """A take recorded through effects, a voice renamed (the same take plays), its pitch edited (another take is recorded)."""
        from test_surgefx import FakeFx
        from sfxlib import surge
        base = helpers.scratch('voice_fx_take')
        fake = FakeFx(base / 'fake')
        game = base / 'game'
        game.mkdir()

        def rendered(voices, name, sound_voice):
            layer = {'source': {'type': 'voice', 'voice': sound_voice, 'syllables': ['ma', 'ri']}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}], 'tail': 0.1}}
            data = proj([{'id': 'hello', 'category': 'ui', 'layers': [layer]}], voices=voices)
            with fake.fx_env():
                return render.render(data, game / name, config=fake.config, page=False, takes=game / surge.FOLDER, record_takes=True,
                                     music_skill=fake.skill)['surge_fx']['recorded']
        self.assertEqual(rendered({'mira': {'pitch': 290}}, 'one', 'mira'), 1)
        self.assertEqual(rendered({'lena': {'pitch': 290}}, 'two', 'lena'), 0)
        self.assertEqual(rendered({'lena': {'pitch': 300}}, 'three', 'lena'), 1)

    def test_it_is_keyed_by_the_engine_that_renders_a_voice(self):
        """A take of a voice's effects holds the voice the engine rendered: a new engine (0.5.1's finer filters and held consonants) is a new
        take, while a take of blips, which the engine does not render, keeps its key."""
        voiced = self.layer({'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290}})
        blips = dict(voiced, source={'type': 'blips', 'voice': 'mira', 'text': 'a', 'settings': voiced['source']['settings']})
        keys = surgefx.key_of(voiced, 1, 5, 0, {}), surgefx.key_of(blips, 1, 5, 0, {})
        with mock.patch.object(voice, 'ENGINE', voice.ENGINE + 1):
            self.assertNotEqual(surgefx.key_of(voiced, 1, 5, 0, {}), keys[0])
            self.assertEqual(surgefx.key_of(blips, 1, 5, 0, {}), keys[1])
        self.assertGreaterEqual(voice.ENGINE, 4)            # 3 was 0.5.1's (its consonants' noise, its breath riding the glottal cycle)
        seen, real = [], surgefx._sha
        with mock.patch.object(surgefx, '_sha', lambda data: seen.append(json.loads(data.decode('utf-8'))) or real(data)):
            surgefx.key_of(voiced, 1, 5, 0, {})
        self.assertEqual(seen[-1]['engine'], voice.ENGINE)  # the key holds the engine's own number: a 0.5.1 take (3) is never found

    def test_a_take_of_an_older_engine_is_not_played(self):
        """After the engine changes, a voice's stored take is not found: rendering without recording names the missing take instead of
        playing the old voice."""
        from test_surgefx import FakeFx
        from sfxlib import surge
        base = helpers.scratch('voice_fx_engine')
        fake = FakeFx(base / 'fake')
        game = base / 'game'
        game.mkdir()
        layer = {'source': {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri']}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}], 'tail': 0.1}}
        data = proj([{'id': 'hello', 'category': 'ui', 'layers': [layer]}])
        with fake.fx_env():
            with mock.patch.object(surgefx, 'ENGINE_SOURCES', ()):                 # 0.5.0's key, which carried no engine
                render.render(data, game / 'one', config=fake.config, page=False, takes=game / surge.FOLDER, record_takes=True,
                              music_skill=fake.skill)
                render.render(data, game / 'two', config=fake.config, page=False, takes=game / surge.FOLDER, record_takes=False,
                              music_skill=fake.skill)                              # found under that key
            with self.assertRaisesRegex(render.RenderError, 'no recorded take'):
                render.render(data, game / 'three', config=fake.config, page=False, takes=game / surge.FOLDER, record_takes=False,
                              music_skill=fake.skill)

    def test_it_is_keyed_by_the_voice_settings_and_not_its_name(self):
        base = self.layer({'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290}})
        key = surgefx.key_of(base, 1, 5, 0, {})
        renamed = dict(base, source=dict(base['source'], voice='lena'))
        self.assertEqual(surgefx.key_of(renamed, 1, 5, 0, {}), key)
        edited = self.layer({'mira': {'kind': 'human', 'size': 0.75, 'pitch': 300}})
        self.assertNotEqual(surgefx.key_of(edited, 1, 5, 0, {}), key)
        self.assertTrue(surgefx.uses_seed(base))
        self.assertNotEqual(surgefx.key_of(base, 1, 6, 0, {}), key)


if __name__ == '__main__':
    unittest.main()
