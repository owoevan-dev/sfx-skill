"""Where one sound of a voice meets the next (0.5.1): the measure of a line's joins, the tract's filters drawn finely, each consonant's noise
held to the vowel after it, and the gate: no voice's joins crackle, and a voice's consonants stand over their vowels as the default voice's
do. The gate's bounds: a voice the default's size or larger within 3 dB of the default voice at the same rate at the median of a kind's
pooled onsets and 5 dB at the 90th percentile (a smaller voice's lines without noise may instead stay within 1 dB of its own values before
0.5.1), and a line with noise never more than 3 dB under the lower of the default's and its own without the scales."""
import math
import unittest
from unittest import mock

import numpy as np

import helpers  # noqa: F401  (puts the scripts on the path)
from sfxlib import voice

RATE = 48000
EDGE_MS = 20
# five kinds of line, each in three orders (60 onsets a kind): sonorants, nasals, voiced and voiceless obstruents, h before each vowel
ORDERS = {
    'soft': ('ma ro lu wa no ya mu ra lo wu na yo mo ru la wo nu yu me ri', 'me lu wo wu lo ro yo mu yu ya ru no ma wa ri mo na ra nu la',
             'ro mu ya mo no ru na ri yo me ma ra la wu nu wo lu yu lo wa'),
    'nasal': ('mi mu mi mu mi mu mi mu mi mu mi mu mi mu mi mu ma na ni nu', 'mu mu mu mi nu mi mi mu mi mi ni mu mu mi mi ma mu mi mu na',
              'mi na mi mu mu mi ni mu nu mi mi mi mu ma mu mu mu mu mi mi'),
    'voiced': ('ga ro bu za do vu ma go ba du zo va gu ra bo da zu vo lo ga', 'ga lo do ma go bu vu da zo gu va bo du ra za ro zu vo ba ga',
               'lo da ga bo ba ma ra va ga ro do zu za go zo du bu vo vu gu'),
    'voiceless': ('ka to pu sa fo ku sha po ta ki so fa pi tu ke pa su fi ko ta', 'ta ko su fo sha pa ka ta so pi to ku ki sa fa ke tu fi po pu',
                  'pa tu fi ku fa ke fo po pu sha ko ta su ka sa so ta to ki pi'),
    'aspirate': ('ha he hi ho hu ha he hi ho hu ha he hi ho hu ha he hi ho hu', 'hu hi ho hu ha hu ho hi hu hi hi he he ha he ha he ha ho ho',
                 'he hi ho hu hi hu ha hi ha he hu ha ho he hu ho ho hi he ha'),
}
NOISY = ('voiced', 'voiceless', 'aspirate')
ORC = {'kind': 'human', 'size': 1.6, 'pitch': 80, 'range': 4, 'rate': 7, 'rough': 0.5, 'breath': 0.1}
VOICES = {
    'size 0.3': {'size': 0.3}, 'critter 0.45': {'kind': 'critter', 'size': 0.45, 'pitch': 560}, 'size 0.6': {'size': 0.6},
    'size 1.0': {'size': 1.0}, 'critter 1.2': {'kind': 'critter', 'size': 1.2}, 'size 1.4': {'size': 1.4}, 'size 1.6': {'size': 1.6},
    'orc': ORC, 'orc, not rough': dict(ORC, rough=0.0), 'orc, breathy': dict(ORC, breath=0.5), 'orc at rate 4': dict(ORC, rate=4),
    'orc at rate 12': dict(ORC, rate=12), 'orc, angry': dict(ORC, pitch=110, range=9), 'size 1.0, rough 1': {'size': 1.0, 'rough': 1.0},
    'size 1.4 at 140 Hz': {'size': 1.4, 'pitch': 140}, 'size 2.0': {'size': 2.0}, 'size 2.0 at 40 Hz': {'size': 2.0, 'pitch': 40},
    'size 2.5': {'size': 2.5}, 'size 2.5 at 90 Hz': {'size': 2.5, 'pitch': 90}, 'size 0.6 at 100 Hz': {'size': 0.6, 'pitch': 100},
    'size 0.3 at 150 Hz': {'size': 0.3, 'pitch': 150},
}
# the smaller voices' lines without noise as 0.5.0 rendered them (median, 90th percentile, dB): measured with this module's measure on 0.5.0
OLD = {'size 0.3': {'soft': (-2.09, -0.18), 'nasal': (-0.61, 1.31)}, 'critter 0.45': {'soft': (-0.61, 4.57), 'nasal': (-2.62, 2.07)},
       'size 0.6': {'soft': (0.14, 8.37), 'nasal': (-1.11, 3.79)}}


def band(x):
    """Energy between 2 and 10 kHz, a millisecond at a time."""
    X = np.fft.rfft(x)
    f = np.fft.rfftfreq(len(x), 1 / RATE)
    y = np.fft.irfft(np.where((f > 2000) & (f < 10000), X, 0), len(x))
    n = len(y) // 48
    return (y[:n * 48].reshape(n, 48) ** 2).mean(axis=1) + 1e-14


def vowel_levels(e, events):
    """({vowel: level}, the whole line's level) or None: the median, over a vowel's middles, of the loudest millisecond of each 15 ms (its
    glottal ticks); a vowel with fewer than three windows takes the line's; a line with fewer than three has none."""
    by, every = {}, []
    for ev in events:
        if 'syllable' in ev:
            a, b = int(ev['onset'] * 1000) + 15, int(ev['end'] * 1000) - 10
            m = [float(e[i:i + 15].max()) for i in range(a, b - 14, 15)]       # each 15 ms that fits
            by.setdefault(ev['vowel'], []).extend(m)
            every += m
    if len(every) < 3:
        return None
    whole = float(np.median(every))
    return {v: (float(np.median(m)) if len(m) >= 3 else whole) for v, m in by.items()}, whole


def reference(levels, whole, before, own):
    """An onset's reference: the louder of the vowel before it (whose end its first 8 ms hold) and its own."""
    mine = levels.get(own, whole)
    return max(mine, levels.get(before, whole)) if before else mine


def excesses(x, events):
    """Each syllable's onset (8 ms before its start to 8 ms after its vowel's onset): its loudest millisecond over its reference, in dB; a
    syllable within 20 ms of the line's ends left out. An empty list where the line cannot be measured."""
    e = band(x)
    found = vowel_levels(e, events)
    if found is None:
        return []
    levels, whole = found
    out, before = [], None
    for ev in events:
        if 'syllable' not in ev:
            before = None
            continue
        lo, hi = int(ev['start'] * 1000) - 8, int(ev['onset'] * 1000) + 8
        ref = reference(levels, whole, before, ev['vowel'])
        before = ev['vowel']
        if lo >= EDGE_MS and hi <= len(e) - EDGE_MS:
            out.append(10 * math.log10(float(e[lo:hi].max()) / ref))
    return out


def measure(settings, kind, held=True):
    """(median, 90th percentile) of a kind's three lines pooled, rendered with the voice's settings (held=False: 3.2's scales left out)."""
    v = voice.settings(settings)
    out = []
    with mock.patch.object(voice, 'noise_scales', lambda *a, **k: {}) if not held else _nothing():
        for line in ORDERS[kind]:
            syllables = line.split()
            events, _ = voice.schedule(syllables, v)
            out += excesses(voice.render({'syllables': syllables}, v, 3), events)
    return float(np.median(out)), float(np.percentile(out, 90))


class _nothing:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


def recursion(x, F, BW, step):
    """A resonator run sample by sample, its targets (one a millisecond, at its middle) drawn by straight lines and held for `step` samples."""
    n = len(F)
    parts = voice.CONTROL // step
    t = (np.arange(n * parts) + 0.5) / parts - 0.5
    a, b, c = voice._coefficients(np.interp(t, np.arange(n), F), np.interp(t, np.arange(n), BW))
    out = np.zeros(len(x))
    y1 = y2 = 0.0
    for i in range(len(x)):
        k = i // step
        y = a[k] * x[i] + b[k] * y1 + c[k] * y2
        out[i] = y
        y2, y1 = y1, y
    return out


class TheMeasure(unittest.TestCase):
    def test_no_value_where_it_cannot_measure(self):
        """A bank's lone vowel has no onset inside the line; a quick call's vowel too few windows: neither gets a number."""
        v = voice.settings({})
        events, _ = voice.schedule(['a'], v)
        self.assertEqual(excesses(voice.render({'syllables': ['a']}, v, 1), events), [])
        quick = voice.settings({'kind': 'critter', 'rate': 15})
        events, _ = voice.schedule(['ka', 'ki'], quick)
        self.assertEqual(excesses(voice.render({'syllables': ['ka', 'ki']}, quick, 1), events), [])

    def test_a_burst_inside_an_onset_counts(self):
        """Noise 20 dB over the loudest millisecond of a stop's onset, put between its start and its vowel's onset and 10 ms from both (where
        its closure and burst are), raises that syllable's excess by about 20 dB and leaves the next syllable's be: the window holds the
        whole onset, the stop's interior with it."""
        v = voice.settings({'rate': 4})
        line = ['ma', 'pa', 'mi', 'lu', 'ma']
        events, _ = voice.schedule(line, v)
        x = voice.render({'syllables': line}, v, 1)
        before = excesses(x, events)
        ev = events[1]
        self.assertEqual(ev['consonant'], 'p')
        a, o = int(ev['start'] * RATE) + 480, int(ev['onset'] * RATE) - 480
        self.assertGreater(o - a, 480)
        e = band(x)
        loudest = float(e[int(ev['start'] * 1000) - 8:int(ev['onset'] * 1000) + 8].max())
        noise = np.random.default_rng(0).standard_normal(o - a)
        X = np.fft.rfft(noise)
        f = np.fft.rfftfreq(len(noise), 1 / RATE)
        noise = np.fft.irfft(np.where((f > 2000) & (f < 10000), X, 0), len(noise))
        y = x.copy()
        y[a:o] += noise / np.sqrt(np.mean(noise ** 2)) * math.sqrt(loudest * 100)
        after = excesses(y, events)
        self.assertGreater(after[0] - before[0], 15.0)
        self.assertLess(abs(after[1] - before[1]), 0.5)                      # the band's filter spreads a little

    def test_an_onset_is_set_against_the_louder_of_its_two_vowels(self):
        levels = {'i': 4.0, 'u': 1.0}
        self.assertEqual(reference(levels, 2.0, 'i', 'u'), 4.0)
        self.assertEqual(reference(levels, 2.0, 'u', 'i'), 4.0)
        self.assertEqual(reference(levels, 2.0, None, 'u'), 1.0)
        self.assertEqual(reference(levels, 2.0, 'a', 'u'), 2.0)


class TheFilters(unittest.TestCase):
    def test_the_resonator_in_steps_is_the_recursion(self):
        """The block form gives the recursion's numbers with each target drawn by straight lines from millisecond to millisecond (at its
        middle) and held for FILTER_STEP samples."""
        rng = np.random.default_rng(1)
        n = 300
        x = rng.standard_normal(n * voice.CONTROL)
        F = np.clip(500 + np.cumsum(rng.normal(0, 150, n)), 80, 8000)              # targets that jump hundreds of Hz a millisecond, as a
        B = np.clip(60 + np.cumsum(rng.normal(0, 20, n)), 20, 900)                 # small voice's glides do (size 0.3 'wi ya': 308 Hz/ms)
        F[100:110] = [300, 2500] * 5
        steps = voice.CONTROL // voice.FILTER_STEP
        t = (np.arange(n * steps) + 0.5) / steps - 0.5
        a, b, c = voice._coefficients(np.interp(t, np.arange(n), F), np.interp(t, np.arange(n), B))
        ref = np.zeros(len(x))
        y1 = y2 = 0.0
        for i in range(len(x)):
            k = i // voice.FILTER_STEP
            y = a[k] * x[i] + b[k] * y1 + c[k] * y2
            ref[i] = y
            y2, y1 = y1, y
        self.assertEqual(voice.FILTER_STEP, 6)
        self.assertLess(float(np.max(np.abs(voice._resonate(x, F, B) - ref))), 1e-9)

    def test_the_nasal_zero_moves_at_every_sample(self):
        """The antiresonator's coefficients are its targets drawn at every sample: through a nasal they change from sample to sample, rising
        and falling, as the drawn track says, not once a millisecond."""
        seen = []
        real = voice._antiresonate

        def spy(x, a, b, c):
            seen.append((np.asarray(a).copy(), np.asarray(b).copy(), np.asarray(c).copy()))
            return real(x, a, b, c)
        v = voice.settings({'size': 2.5, 'rate': 4})
        source = {'syllables': ['ma', 'mi', 'nu', 'a']}
        with mock.patch.object(voice, '_antiresonate', spy):
            voice.render(source, v, 1)
        events, end = voice.schedule(source['syllables'], v)
        total = int(round((end + voice.RELEASE_S) * RATE))
        blocks = -(-total // voice.CONTROL)
        fnz = voice._tracks(events, v, blocks + 2)[-1][:blocks]
        expected = voice._coefficients(voice._drawn(fnz, voice.CONTROL), np.full(blocks * voice.CONTROL, voice.BNZ / float(v['size'])))
        for got, want in zip(seen[0], expected):
            np.testing.assert_allclose(got, want, rtol=1e-12, atol=1e-15)
        moving = np.diff(seen[0][1])
        self.assertGreater(int(np.sum(moving > 1e-12)), 400)
        self.assertGreater(int(np.sum(moving < -1e-12)), 400)

    def test_the_frication_filters_with_the_tracts_resonator(self):
        """The parallel branch's resonators are the tract's own, drawn finely: every filter the frication runs goes through _resonate, with
        targets a millisecond apart, and gives the recursion's numbers with its coefficients drawn and held for 6 samples."""
        inside, calls = [False], []
        real_resonate, real_frication = voice._resonate, voice._frication

        def resonate(x, F, BW):
            y = real_resonate(x, F, BW)
            if inside[0]:
                calls.append((len(x), len(F)))
                np.testing.assert_allclose(y, recursion(x, F, BW, 6), rtol=0, atol=1e-9 * max(1.0, float(np.max(np.abs(y)))))
            return y

        def frication(*a):
            inside[0] = True
            try:
                return real_frication(*a)
            finally:
                inside[0] = False
        v = voice.settings({'size': 2.5})
        events, end = voice.schedule(['sha', 'ki', 'shu', 'ga'], v)
        with mock.patch.object(voice, '_resonate', resonate), mock.patch.object(voice, '_frication', frication):
            voice._synthesize(events, end, v, 1)
        self.assertGreater(len(calls), 4)
        self.assertTrue(all(n == f * voice.CONTROL for n, f in calls))

    def test_a_held_vowel_renders_as_before(self):
        """Where the resonances do not move (one vowel held), drawing them finely changes nothing but rounding."""
        v = voice.settings({'size': 2.0})
        line = {'syllables': ['a', 'a', 'a'], 'notes': [0.0, 0.0, 0.0]}
        fine = voice.render(line, v, 2)
        with mock.patch.object(voice, 'FILTER_STEP', voice.CONTROL):
            held = voice.render(line, v, 2)
        self.assertLess(float(np.max(np.abs(fine - held))), 1e-9)

    def test_drawn_finer_measures_the_same(self):
        """Drawn every 2 samples the orc's sonorant lines measure as at 6 (the steps are gone; what is left is the transitions)."""
        six = measure(ORC, 'soft')
        with mock.patch.object(voice, 'FILTER_STEP', 2):
            two = measure(ORC, 'soft')
        self.assertLess(abs(six[0] - two[0]), 1.0)


class TheGate(unittest.TestCase):
    """The gate (this module's docstring): each voice against the default voice at the same rate."""

    @classmethod
    def setUpClass(cls):
        cls.base = {}

    def default(self, kind, rate):
        if (kind, rate) not in self.base:
            self.base[(kind, rate)] = measure({'rate': rate}, kind)
        return self.base[(kind, rate)]

    def test_the_default_voice_itself_does_not_crackle(self):
        """The gate's reference holds too: the default voice's joins without noise stand at most 3 dB (median) and 5 dB (90th percentile) over
        its own vowels (0.5.0's sonorants: +9.1 dB at the 90th)."""
        for kind in ('soft', 'nasal'):
            with self.subTest(kind=kind):
                median, p90 = self.default(kind, voice.settings({})['rate'])
                self.assertLessEqual(median, 3.0)
                self.assertLessEqual(p90, 5.0)

    def test_no_voice_crackles_where_there_is_no_noise(self):
        for name, settings in VOICES.items():
            rate = voice.settings(settings)['rate']
            for kind in ('soft', 'nasal'):
                with self.subTest(voice=name, kind=kind):
                    mine, theirs = measure(settings, kind), self.default(kind, rate)
                    if mine[0] - theirs[0] <= 3.0 and mine[1] - theirs[1] <= 5.0:
                        continue
                    old = OLD.get(name, {}).get(kind)
                    self.assertIsNotNone(old, (mine, theirs))
                    self.assertLessEqual(mine[0], old[0] + 1.0)
                    self.assertLessEqual(mine[1], old[1] + 1.0)

    def test_a_voices_consonants_are_held_not_taken_away(self):
        for name, settings in VOICES.items():
            rate = voice.settings(settings)['rate']
            for kind in NOISY:
                with self.subTest(voice=name, kind=kind):
                    mine, theirs, plain = measure(settings, kind), self.default(kind, rate), measure(settings, kind, held=False)
                    self.assertLessEqual(mine[0] - theirs[0], 3.0)
                    self.assertLessEqual(mine[1] - theirs[1], 5.0)
                    self.assertGreaterEqual(mine[0], min(theirs[0], plain[0]) - 3.0)

    def test_slow_voiceless_lines_are_held(self):
        line = ORDERS['voiceless'][0].split()
        for rate in (2, 1):
            d = voice.settings({'rate': rate})
            ev, _ = voice.schedule(line, d)
            theirs = np.array(excesses(voice.render({'syllables': line}, d, 3), ev))
            for settings in (dict(ORC, rate=rate), {'size': 2.5, 'rate': rate}):
                with self.subTest(rate=rate, voice=settings):
                    v = voice.settings(settings)
                    ev, _ = voice.schedule(line, v)
                    mine = np.array(excesses(voice.render({'syllables': line}, v, 3), ev))
                    self.assertLessEqual(abs(np.median(mine) - np.median(theirs)), 3.0)
                    self.assertLessEqual(np.percentile(mine, 90) - np.percentile(theirs, 90), 5.0)


    def test_slow_stops_alone_are_held(self):
        """A stop before each vowel at rate 1 (its aspiration long, through the stop's own loci): the orc's and size 2.5's against the default
        voice's at that rate, by the gate's bounds."""
        for c in ('p', 't', 'k'):
            line = [c + v for v in 'aeiou'] * 2
            d = voice.settings({'rate': 1})
            ev, _ = voice.schedule(line, d)
            theirs = np.array(excesses(voice.render({'syllables': line}, d, 3), ev))
            for settings in (dict(ORC, rate=1), {'size': 2.5, 'rate': 1}):
                with self.subTest(stop=c, voice=settings):
                    v = voice.settings(settings)
                    ev, _ = voice.schedule(line, v)
                    mine = np.array(excesses(voice.render({'syllables': line}, v, 3), ev))
                    self.assertLessEqual(abs(np.median(mine) - np.median(theirs)), 3.0)
                    self.assertLessEqual(np.percentile(mine, 90) - np.percentile(theirs, 90), 5.0)


class TheConsonants(unittest.TestCase):
    def test_the_default_voice_at_its_pitch_keeps_its_noise(self):
        """At its own pitch the default voice's scales are exactly 1, and a line of its own melody whose median note rounds to its pitch
        renders as with no scales at all."""
        d = voice.settings({})
        self.assertEqual(set(voice.noise_scales(d, 0).values()), {1.0})
        line = {'syllables': ORDERS['voiced'][0].split(), 'notes': [0.0] * 20}
        with mock.patch.object(voice, 'noise_scales', lambda *a, **k: {}):
            plain = voice.render(line, d, 3)
        x = voice.render(line, d, 3)
        np.testing.assert_array_equal(x, plain)
        # and as the finer filters alone render it (before the consonants are held), within the bound the project holds renders made on
        # different systems to (tools/ci_compare.py: -90 dBFS a sample): every sample by eight projections on fixed random vectors (a
        # difference of that size moves them by about 0.01, rounding on another system by under 0.001; a flipped sign moves them by 116,
        # 10 ms reversed by 5), and some samples and its level to show where it parts
        projections = np.random.default_rng(20261217).standard_normal((8, len(x))) @ x
        np.testing.assert_allclose(projections, [13.593619506, 27.838081386, -7.772775623, 57.381207405, -58.169996021, 9.202582655,
                                                 -25.604713424, 46.287425375], rtol=0, atol=0.05)
        np.testing.assert_allclose([x[i] for i in (7806, 21187, 36799, 45721, 64678, 73599, 92557, 101478)],
                                   [0.153858945, 0.0689871, 0.010562615, -0.017154936, -0.020203173, -0.097748499, -0.234133464, 0.008531166],
                                   atol=10 ** (-90 / 20))
        self.assertAlmostEqual(float(np.sqrt(np.mean(x ** 2))), 0.134152201, delta=10 ** (-90 / 20))
        for k in (-1, -2, 1, 2, -3):                                  # off its pitch: a little, and less a semitone over than under
            lowest = 20 * math.log10(min(voice.noise_scales(d, k).values()))
            self.assertGreater(lowest, -1.0 if k > 0 else -0.9 * abs(k) - 0.2)

    def test_each_consonant_takes_its_own_vowels_scale(self):
        """Every noisy consonant before every vowel gets the scales noise_scales gives that pair, and its tracks carry them: its frication's
        amplitudes and its aspiration at their tables' levels times its scales (a large voice, a slow line at its pitch, so that each
        consonant reaches its levels)."""
        v = voice.settings({'size': 2.5, 'rate': 3})
        pairs = [c + vowel for c in (*voice.STOPS, *voice.FRICATIVES, 'h') for vowel in voice.VOWELS]
        expected = voice.noise_scales(v, 0)                                   # its calibration done, so only the line is seen below
        seen = []
        real = voice._consonant

        def spy(c, vowel, a, o, F, B, av, ah, af, par, fnz, burst, s_fric=1.0, s_asp=1.0):
            seen.append((c, vowel, s_fric, s_asp))
            return real(c, vowel, a, o, F, B, av, ah, af, par, fnz, burst, s_fric, s_asp)
        events, end = voice.schedule(pairs, v, [0.0] * len(pairs))
        with mock.patch.object(voice, '_consonant', spy):
            F, B, av, ah, af, par, fnz = voice._tracks(events, v, int(end * 1000) + 2)
        self.assertEqual(len(seen), len(pairs))
        for (c, vowel, s_fric, s_asp), ev in zip(seen, events):
            f, s_a = expected.get(('f', c, vowel), 1.0), expected.get(('a', c, vowel), 1.0)
            with self.subTest(pair=c + vowel):
                self.assertEqual((s_fric, s_asp), (f, s_a))
                a, o = int(round(ev['start'] * 1000)), int(round(ev['onset'] * 1000))
                if c in voice.NOISY:
                    table = (voice.STOPS.get(c) or voice.FRICATIVES[c])[2]
                    lin = np.array([10 ** ((x - 60) / 20) if x else 0.0 for x in table])
                    np.testing.assert_allclose(par[:, a:o].max(axis=1), lin * f, rtol=1e-9, atol=1e-12)
                if c in ('p', 't', 'k', 'h'):
                    level = voice.AH_H if c == 'h' else voice.AH_STOP
                    self.assertAlmostEqual(float(ah[a:o].max()), level * s_a, places=9)
        self.assertLess(max(s for c, vowel, s, _ in seen if c != 'h'), 1.0)

    def test_every_stops_aspiration_is_held_at_any_rate(self):
        """At the slowest and quickest rates, as at the default, each voiceless stop before each vowel has its aspiration's scale (at 15
        syllables a second its burst's gate covers all of its short aspiration)."""
        quick = voice.settings({'size': 2.5, 'rate': 15, 'breath': 0.0})
        self.assertIn('a', voice._noise_of('k', 'e', quick, 2.5, 1.0))        # its few frames under the burst's gate count
        for rate in (1, 9, 15):
            scales = voice.noise_scales(voice.settings({'size': 2.5, 'rate': rate}), 0)
            for c in ('p', 't', 'k'):
                for vowel in voice.VOWELS:
                    with self.subTest(rate=rate, pair=c + vowel):
                        self.assertLess(scales[('a', c, vowel)], 1.0)

    def test_a_quick_variants_stops_are_held(self):
        """At rate 15, and a variant quicker still, a stop whose line leaves it any aspiration has its aspiration's scale."""
        v = voice.settings({'size': 2.5, 'rate': 15})
        for time in (1.0, 0.696, 0.5):
            scales = voice.noise_scales(v, 0, time)
            for c in ('p', 't', 'k'):
                for vowel in voice.VOWELS:
                    line = ['a', c + vowel]                                    # a phrase's end: the longest it gets
                    events, end = voice.schedule(line, v, [0.0, 0.0], time)
                    ah = voice._tracks(events, dict(v, breath=0.0), int(end * 1000) + 2, held=False)[3]      # the stop's own, not the breath
                    a, o = int(round(events[1]['start'] * 1000)), int(round(events[1]['onset'] * 1000))
                    if float(ah[a:o].max()) > 1e-6:
                        with self.subTest(time=time, pair=c + vowel):
                            self.assertLess(scales[('a', c, vowel)], 1.0)

    def test_a_long_syllable_of_a_quick_variant_is_held(self):
        """Babble's long vowel makes a syllable twice as long; a variant half the time at rate 15 leaves its stop a little aspiration, and
        so does a plain line's last syllable: each has its aspiration's scale."""
        v = voice.settings({'size': 2.5, 'rate': 15})
        long_ke = voice.lay_out([{'syllable': 'ke', 'length': 2.0, 'note': 0.0}], v, 0.502)
        a_pu = voice.schedule(['a', 'pu'], v, [0.0, 0.0], 0.511)
        for (events, end), time in ((long_ke, 0.502), (a_pu, 0.511)):
            ah = voice._tracks(events, dict(v, breath=0.0), int(end * 1000) + 2, held=False)[3]
            ev = events[-1]
            a, o = int(round(ev['start'] * 1000)), int(round(ev['onset'] * 1000))
            with self.subTest(syllable=ev['syllable'], time=time):
                self.assertGreater(float(ah[a:o].max()), 1e-6)
                self.assertLess(voice.noise_scales(v, 0, time)[('a', ev['consonant'], ev['vowel'])], 1.0)

    def test_notes_and_cents_count_together(self):
        """A line's pitch is its notes' median and a variant's cents rounded together: -0.49 semitones and -49 cents make -1, where rounding
        each would make 0."""
        asked = []
        real = voice.noise_scales

        def spy(v, k=0, time=1.0):
            asked.append((k, time))
            return real(v, k, time)
        line = ['ka', 'ti', 'pu']
        with mock.patch.object(voice, 'noise_scales', spy):
            voice.render({'syllables': line, 'notes': [-0.49] * 3, 'cents': -49.0}, voice.settings({}), 1)
        self.assertEqual(asked, [(-1, 1.0)])

    def test_a_variants_pace_is_its_lines_rate(self):
        """A variant that stretches a line's time lays its syllables out slower, and its noise is held at that pace: the orc at rate 12
        stretched 1.5 times takes the scales of the orc at rate 8."""
        asked = []
        real = voice.noise_scales

        def spy(v, k=0, time=1.0):
            asked.append(time)
            return real(v, k, time)
        quick = voice.settings(dict(ORC, rate=12))
        with mock.patch.object(voice, 'noise_scales', spy):
            voice.render({'syllables': ['ku', 'ta', 'pi'], 'notes': [0.0] * 3, 'time': 1.5}, quick, 1)
        self.assertEqual(asked, [1.5])
        self.assertEqual(voice.noise_scales(quick, 0, 1.5), voice.noise_scales(voice.settings(dict(ORC, rate=8)), 0))

    def test_drawn_paces_share_their_calibrations(self):
        """A variant's pace is taken to the nearest twelfth of an octave: sixteen variants within 20 % of a pace calibrate a few times, not
        sixteen."""
        v = voice.settings(dict(ORC, rate=6.7))
        voice._noise_energies.cache_clear()
        times = np.random.default_rng(4).uniform(0.8, 1.2, 16)
        for i, time in enumerate(times):
            voice.render({'syllables': ['ga', 'ku', 'tu'], 'time': float(time)}, v, i)
        paces = {round(12 * math.log2(v['rate'] / t)) for t in times}
        self.assertLessEqual(voice._noise_energies.cache_info().misses, 2 * len(paces))
        self.assertLessEqual(len(paces), 8)
        self.assertIs(voice.noise_scales(v, 0, 1.0), voice.noise_scales(v, 0, 1.01))

    def test_a_voices_range_leaves_its_written_notes_alone(self):
        """A voice's range moves only the melody it draws: on written notes a line renders the same at any range, its consonants too (their
        vowels are measured held level). A large voice's 'fu' on note 0 at ranges 0 and 7; the guide's ogre's 'su' at 0 and 4."""
        ogre = {'kind': 'human', 'size': 1.5, 'pitch': 80, 'rate': 6.5, 'rough': 0.6}
        for settings, syllable, ranges in (({'size': 1.8}, 'fu', (0, 7)), (ogre, 'su', (0, 4))):
            a, b = (voice.render({'syllables': [syllable], 'notes': [0.0]}, voice.settings(dict(settings, range=r)), 1) for r in ranges)
            np.testing.assert_array_equal(a, b)

    def test_voices_apart_only_in_range_share_a_calibration(self):
        """The range plays no part in measuring a voice's vowels, so voices that differ only in it measure them once."""
        voice._vowel_ticks.cache_clear()
        voice._scales_for.cache_clear()
        scales = [voice.noise_scales(voice.settings(dict(ORC, range=r)), 0) for r in (0, 4, 9, 24)]
        self.assertEqual(voice._vowel_ticks.cache_info().misses, 2)                # the orc's and the default voice's
        self.assertTrue(all(s is scales[0] for s in scales))

    def test_a_robot_and_a_whisper_are_not_held(self):
        for kind in ('robot', 'whisper'):
            self.assertEqual(voice.noise_scales(voice.settings({'kind': kind, 'size': 2.0}), 0), {})

    def test_a_scale_is_never_above_one_and_never_zero(self):
        for settings in (ORC, {'size': 2.5}, {'kind': 'critter', 'size': 0.45, 'pitch': 560}, {'size': 0.6, 'pitch': 100}):
            for k in (-12, 0, 7):
                values = voice.noise_scales(voice.settings(settings), k).values()
                self.assertTrue(all(0.0 < s <= 1.0 for s in values), settings)

    def test_an_octave_down_is_a_voice_at_half_the_pitch(self):
        """A line's consonants follow its notes: the default voice an octave down renders as a voice at half its pitch."""
        line = ORDERS['voiced'][0].split()
        d = voice.settings({})
        half = voice.settings({'pitch': d['pitch'] / 2})
        np.testing.assert_array_equal(voice.render({'syllables': line, 'notes': [-12.0] * len(line)}, d, 3),
                                      voice.render({'syllables': line, 'notes': [0.0] * len(line)}, half, 3))

    def test_a_variant_an_octave_down_is_a_voice_at_half_the_pitch(self):
        """A variant's cents count toward the line's pitch: a line moved down 1200 cents renders as the same line of a voice at half the
        pitch."""
        line = ORDERS['voiced'][0].split()
        d = voice.settings({})
        half = voice.settings({'pitch': d['pitch'] / 2})
        np.testing.assert_array_equal(voice.render({'syllables': line, 'notes': [0.0] * len(line), 'cents': -1200.0}, d, 3),
                                      voice.render({'syllables': line, 'notes': [0.0] * len(line)}, half, 3))

    def test_the_vowels_are_measured_an_octave_down_at_exactly_half_the_pitch(self):
        """The pitches the vowels are measured at move by whole octaves exactly, so the two lines above agree on any system (2 ** ((s - 12)
        / 12) can part from half of 2 ** (s / 12) in the last place)."""
        for pitch in np.random.default_rng(12).uniform(40, 1500, 50):
            for semitones in np.arange(-24, 24.5, 0.5):
                self.assertEqual(voice._transposed(pitch, semitones - 12), voice._transposed(pitch / 2, semitones))

    def rendered_noise(self, settings, c, vowel, gain):
        """A consonant's noise alone between 2 and 10 kHz (the line less the line with that source's gain at 0, 3.2's scales left out, both
        voices meeting the same noise): its energy a millisecond at a time averaged over 24 syllables of it, and the loudest millisecond
        of that average over the consonant."""
        v = voice.settings(settings)
        line = [c + vowel] * 25
        events, end = voice.schedule(line, v, [0.0] * len(line))
        real = voice._pulses
        paired = mock.patch.object(voice, '_pulses', lambda f0, v_, rng: real(f0, v_, np.random.default_rng(7)))
        with mock.patch.object(voice, 'noise_scales', lambda *a, **k: {}), paired:        # the pulses draw apart, so both voices
            full = voice._synthesize(events, end, v, 5)                                    # meet the same noise
            with mock.patch.object(voice, gain, 0.0):
                dry = voice._synthesize(events, end, v, 5)
        e = band(full - dry)
        a = [int(ev['start'] * 1000) for ev in events]
        span = int(events[0]['onset'] * 1000) - a[0] + 2
        mean = np.mean([e[x:x + span] for x in a[1:]], axis=0)                             # the first has no syllable before it
        return float(mean.max())

    def test_the_noise_follows_the_frequency_responses(self):
        """For each stop and fricative before each vowel, its frication's energy between 2 and 10 kHz, and for p, t, k and h their
        aspiration's, the orc's against the default's at the same rate (both without breath), as rendered and as noise_scales computes it:
        within 2 dB. The responses are taken steady, a millisecond at a time; a long tract's narrow resonances lag a quick glide by a few
        milliseconds, which they leave out (up to 1.9 dB, an aspirated p before e and t before i)."""
        orc = dict(ORC, breath=0.0)
        d = {'rate': ORC['rate'], 'breath': 0.0}
        mine = voice._noise_energies(float(ORC['size']), float(ORC['rate']))
        theirs = voice._noise_energies(float(voice.settings(d)['size']), float(ORC['rate']))
        for kind, consonants, gain in (('f', (*voice.STOPS, *voice.FRICATIVES), 'FRICATION_GAIN'), ('a', ('p', 't', 'k', 'h'), 'ASPIRATION_GAIN')):
            for c in consonants:
                for vowel in voice.VOWELS:
                    measured = 10 * math.log10(self.rendered_noise(orc, c, vowel, gain) / self.rendered_noise(d, c, vowel, gain))
                    predicted = 10 * math.log10(mine[(kind, c, vowel)] / theirs[(kind, c, vowel)])
                    with self.subTest(noise=kind, consonant=c, vowel=vowel):
                        self.assertLess(abs(measured - predicted), 2.0, (measured, predicted))


if __name__ == '__main__':
    unittest.main()
