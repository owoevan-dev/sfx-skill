"""Where one sound of a voice meets the next (0.5.1): the measure of a line's joins, the tract's filters drawn finely, and the gate: no
voice's joins step where its resonances move. The gate's bounds: a voice the default's size or larger within 3 dB of the default voice at the
same rate at the median of a kind's pooled onsets and 5 dB at the 90th percentile (a smaller voice's lines may instead stay within 1 dB of its
own values before 0.5.1). Since 0.5.2 no consonant has noise of its own and the breath is steady (test_voice.NoNoiseInAConsonant): the
crackle of large, low voices, which this measure did not catch."""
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


def measure(settings, kind):
    """(median, 90th percentile) of a kind's three lines pooled, rendered with the voice's settings."""
    v = voice.settings(settings)
    out = []
    for line in ORDERS[kind]:
        syllables = line.split()
        events, _ = voice.schedule(syllables, v)
        out += excesses(voice.render({'syllables': syllables}, v, 3), events)
    return float(np.median(out)), float(np.percentile(out, 90))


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
        its closure is), raises that syllable's excess by about 20 dB and leaves the next syllable's be: the window holds the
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


class TheDefaultVoice(unittest.TestCase):
    def test_it_renders_alike_on_every_system(self):
        """A line of the default voice at its pitch, held within the bound the project holds renders made on different systems to
        (tools/ci_compare.py: -90 dBFS a sample): every sample by eight projections on fixed random vectors (a difference of that size moves
        them by about 0.01, rounding on another system by under 0.001; a flipped sign moves them by about a hundred), some samples and its
        level to show where it parts. Taken on 0.5.2's engine (no consonant noise, the breath steady)."""
        d = voice.settings({})
        x = voice.render({'syllables': ORDERS['voiced'][0].split(), 'notes': [0.0] * 20}, d, 3)
        projections = np.random.default_rng(20261217).standard_normal((8, len(x))) @ x
        np.testing.assert_allclose(projections, [24.475943032, 61.974250748, 4.5611047, 87.061408501, -81.167021987, 61.827627778,
                                                 -28.32644115, 96.562172531], rtol=0, atol=0.05)
        np.testing.assert_allclose([x[i] for i in (7806, 21187, 36799, 45721, 64678, 73599, 92557, 101478)],
                                   [0.303625263, 0.136404581, 0.020787836, -0.033613056, -0.039798237, -0.190722416, -0.460169186, 0.01678323],
                                   atol=10 ** (-90 / 20))
        self.assertAlmostEqual(float(np.sqrt(np.mean(x ** 2))), 0.254876111, delta=10 ** (-90 / 20))

    def test_an_octave_down_is_a_voice_at_half_the_pitch(self):
        """A line's notes move its pitch alone: the default voice an octave down renders as a voice at half its pitch."""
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

    def test_a_voices_range_leaves_its_written_notes_alone(self):
        """A voice's range moves only the melody it draws: on written notes a line renders the same at any range. A large voice's 'fu' and
        'gu' on note 0 at ranges 0 and 7; the guide's ogre's 'su' and 'zo' at 0 and 4."""
        ogre = {'kind': 'human', 'size': 1.5, 'pitch': 80, 'rate': 6.5, 'rough': 0.6}
        for settings, syllables, ranges in (({'size': 1.8}, ['fu', 'gu'], (0, 7)), (ogre, ['su', 'zo'], (0, 4))):
            a, b = (voice.render({'syllables': syllables, 'notes': [0.0, 0.0]}, voice.settings(dict(settings, range=r)), 1) for r in ranges)
            np.testing.assert_array_equal(a, b)
