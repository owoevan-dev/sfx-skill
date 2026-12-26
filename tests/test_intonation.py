"""How a spoken line's pitch rises and falls (intonation.py, and what voice.py and babble.py do with it): accents at speech's rhythm on the words that
weigh most, endings by the phrase's mark, moves no faster than a voice's and peaks that are reached, the pitch a project writes itself left as it
is, words it stresses and contours it writes."""
import hashlib
import itertools
import json
import tempfile
import unicodedata
import unittest
from pathlib import Path

import numpy as np

import helpers  # noqa: F401  (puts the scripts on the path)
import sfxkit
from sfxlib import babble, calls, dsp, intonation, project, render, surgefx, synth, voice
from sfxlib.cli import renders
from test_babble import line, problems, proj
from test_voice import f0_at, proj as voiced

# 0.5.2's schedule of TheVoiceLayer's line at 9 syllables a second, in microseconds: each syllable's and pause's start, and the line's length
TIMING = [0, 119469, 226685, 341851, 456288, 571979, 687094, 826699, 993365, 1105505, 1211681, 1324348, 1429033, 1536532, 1686287]
END = 2019620
HALF = lambda what, j: 0.5                                   # every draw in the middle of its bounds
SYLLABLES = babble.dialect_syllables(None, 'default')
LINES = ('Hello there, traveller. What are you looking for today?', 'I told you not to touch that!', 'The bridge is closed until the river goes down.',
         'Have you seen my brother?', '你好！今天要買什麼？', '這把劍是我祖父留下來的，不能賣。',
         'この道をまっすぐ行くと、村があります。', '안녕하세요! 무엇을 도와드릴까요?',
         '¿Dónde está el puente? Lo busco desde ayer.', 'Привет! Ты видел моего брата?',
         'مرحبا، ماذا تريد اليوم؟', 'สวัสดี วันนี้ต้องการอะไร',
         'नमस्ते, आप क्या ढूँढ रहे हैं?')


def drawer(*key):
    """Draws of their own for each phrase, as babble's and voice's are."""
    return lambda what, j: int.from_bytes(hashlib.sha256('\x1f'.join(map(str, (what, j) + key)).encode()).digest()[:8], 'big') / 2 ** 64


def words(n, key):
    """How much each of n syllables asks for an accent: about two in five start a word, of one to four syllables' weight."""
    draw = drawer('words', key)
    return [1 + int(4 * draw('long', j)) if not j or draw('start', j) < 0.4 else 0 for j in range(n)]


def starts(n, rate, key=None):
    """When n syllables start at a pace: evenly, or, with a key, as unevenly as a line's do (a gap, a long mark, a syllable longer or shorter)."""
    if key is None:
        return [j / rate for j in range(n)]
    draw, out = drawer('times', key), [0.0]
    for j in range(n - 1):
        out.append(out[-1] + (0.92 + 0.16 * draw('length', j) + (0.3 if draw('gap', j) < 0.4 else 0.0) + (0.8 if draw('long', j) < 0.1 else 0.0)) / rate)
    return out


def phrase(n, ending, spread=10.0, draw=HALF):
    """[(where a syllable stands, where it moves to)] of a phrase of n syllables of one weight, evenly spaced."""
    return [(s['note'], s['to']) for s in intonation.phrase([1] * n, starts(n, 9.0), ending, spread, draw)]


def track(items, v):
    """(the line's notes a millisecond apart, its syllables laid out)."""
    events, end = voice.lay_out(items, v)
    return voice._notes(events, end, int(end * 1000) + 60, v), [e for e in events if 'note' in e]


def planned(text, spec=None, **options):
    """A line's syllables as babble plans them, and the units they say."""
    items, (_, pieces), _ = babble.plan(text, voice.settings(spec or {'range': 10}), 'default', SYLLABLES, **options)
    said = [i for i in items if 'syllable' in i]
    return said, [pieces[i['_piece']]['unit'] for i in said]


def place(text, word):
    """The indices among a line's syllables of the ones that say a word of it."""
    pieces = babble.pieces(text)
    spoken = [k for k, p in enumerate(pieces[1]) if 'unit' in p]
    return [spoken.index(k) for k in babble.places(pieces, word)[0]]


def peaks(text, dialect='default'):
    """The indices of a line's accented syllables."""
    items = babble.plan(text, voice.settings({'range': 10}), dialect, SYLLABLES)[0]
    return [j for j, i in enumerate(i for i in items if 'syllable' in i) if i['peak']]


def sounding(text, spec, contour=None, dialect=('default', SYLLABLES), **options):
    """A line's notes a millisecond apart while a syllable is said, all of them, and its events."""
    items, _, moved = babble.plan(text, voice.settings(spec), *dialect, **options)
    events, end = voice.lay_out(items, moved)
    x = voice._notes(events, end, int(end * 1000) + 60, moved, *([contour] if contour else []))
    on = np.zeros(len(x), bool)
    for e in events:
        if 'note' in e:
            on[int(e['start'] * 1000):int(e['end'] * 1000)] = True
    return x[on], x, events


def tops(text, spec, **options):
    """The highest pitch each syllable of a line reaches while it sounds."""
    _, x, events = sounding(text, spec, **options)
    return [x[int(round(voice.sounds_from(e) * 1000)):int(round(e['end'] * 1000))].max() for e in events if 'note' in e]


class TheRule(unittest.TestCase):
    def test_accents_come_at_speechs_rhythm_at_any_pace(self):
        """From one accent to the next 0.3 to 0.7 s, however long the syllables are; where they are longer than that, the next but one. The first
        on one of the first two syllables, none on the last, where the ending is."""
        for rate in (1.0, 2.0, 4.0, 6.5, 9.0, 13.0, 15.0):
            for k in range(200):
                n = 2 + k % 40
                times = starts(n, rate, k)
                at = sorted(intonation.accents(words(n, k), times, drawer(k)))
                room = lambda a: [j for j in range(a + 2, n - 1) if times[j] - times[a] >= 0.3 - 1e-9]        # where the next one may stand
                self.assertLessEqual(at[0], 1)
                for a, b in zip(at, at[1:]):
                    self.assertIn(b, room(a), (rate, at))
                    self.assertLessEqual(times[b], max(times[a] + 0.7, times[room(a)[0]]) + 1e-9, (rate, at))
                self.assertEqual(room(at[-1]), [], (rate, at))

    def test_every_distance_in_reach_is_used(self):
        """Where no syllable weighs more than another, the accents fall now here, now there."""
        for rate, distances in ((9.0, {3, 4, 5, 6}), (15.0, {5, 6, 7, 8, 9, 10})):
            seen = set()
            for k in range(200):
                at = sorted(intonation.accents([1] * 30, starts(30, rate), drawer(k)))
                seen.update(b - a for a, b in zip(at, at[1:]))
            self.assertEqual(seen, distances)
        self.assertEqual({min(intonation.accents([1] * 12, starts(12, 9.0), drawer(k))) for k in range(50)}, {0, 1})

    def test_the_syllable_that_weighs_most_takes_the_accent(self):
        weights = [1, 0, 0, 1, 3, 0, 0, 1, 0, 2, 0, 0]
        for k in range(50):
            self.assertEqual(sorted(intonation.accents(weights, starts(12, 9.0), drawer(k))), [0, 4, 9])

    def test_no_accent_stands_beside_a_stressed_syllable(self):
        """Nearer than accents ever stand to each other, one would take its peak away; around it they keep speech's rhythm."""
        for k in range(300):
            n = 8 + k % 20
            times, own = starts(n, 9.0, k), k % n
            apart = lambda i, j: abs(i - j) > 1 and abs(times[i] - times[j]) >= 0.3 - 1e-9
            free = [j for j in range(n - 1) if apart(j, own)]
            at = sorted(intonation.accents(words(n, k), times, drawer(k), (own,)))
            self.assertIn(own, at)
            self.assertLessEqual(set(at) - {own}, set(free), (k, at))
            if set(free) & {0, 1}:
                self.assertLessEqual(at[0], 1, (k, at))
            for a, b in zip(at, at[1:] + [None]):
                room = [j for j in sorted({own, *free}) if j > a and apart(a, j)]
                if b is None:
                    self.assertEqual(room, [], (k, at))
                else:
                    self.assertLessEqual(times[b], max(times[a] + 0.7, times[room[0]]) + 1e-9, (k, at))

    def test_an_accent_rises_from_the_line_and_the_rest_keep_to_it(self):
        for k in range(100):
            n = 4 + k % 12
            weights, times = words(n, k), starts(n, 9.0, k)
            up = intonation.accents(weights, times, drawer(k))
            said = intonation.phrase(weights, times, 'fall', 10.0, drawer(k))
            self.assertEqual({j for j, s in enumerate(said) if s['peak']}, up)
            for j in range(n - 1):
                over = said[j]['note'] - 10 * (-0.15 - 0.25 * j / (n - 1))
                if j in up:
                    self.assertTrue(4.2 - 1e-6 <= over <= 7.0 + 1e-6, (k, j))
                else:
                    self.assertLessEqual(abs(over), 0.5 + 1e-6, (k, j))
                self.assertEqual(said[j]['to'], said[j]['note'])

    def test_each_ending_moves_inside_the_last_syllable(self):
        """A sentence's end goes down from the line, an exclamation's too, a question's up, and where the line goes on it stays up."""
        for n in (2, 3, 7, 15):
            end = {e: phrase(n, e)[-1] for e in intonation.ENDINGS}
            self.assertLess(end['fall'][1], end['fall'][0] - 2)
            self.assertLess(end['exclaim'][1], end['exclaim'][0] - 3)
            self.assertGreater(end['rise'][1], end['rise'][0] + 8)
            self.assertGreater(end['held'][1], end['held'][0] + 2)
            self.assertEqual(*end['level'])
            for e in ('held', 'level'):                       # and it stays up where the word there is stressed
                said = intonation.phrase([1] * n, starts(n, 9.0), e, 10.0, HALF, (n - 1,))[-1]
                self.assertEqual(said['to'], said['note'], e)
                self.assertGreater(said['note'], 8, e)
            self.assertLess(end['fall'][1] + 4, min(end[e][1] for e in ('rise', 'held')))     # what goes on is told from what ends
            self.assertLess(end['fall'][1] + 2, end['level'][1])
            self.assertLess(end['held'][1] + 2, end['rise'][1])
            self.assertGreater(end['rise'][1], max(a for a, _ in phrase(n, 'rise', draw=lambda what, j: 0.0)))      # over any accent
        for n in (6, 12):                                     # an exclamation's accents stand higher and further over its line
            said, cried = (phrase(n, e) for e in ('fall', 'exclaim'))
            self.assertGreater(max(a for a, _ in cried), max(a for a, _ in said) + 2)

    def test_the_accent_before_a_questions_end_is_smaller(self):
        """So that the end stands out: a question's last accent stands half as far over the line as the same one of a phrase that is held."""
        for n in (3, 8, 14):
            asked, held = (intonation.phrase([1] * n, starts(n, 9.0), e, 10.0, HALF) for e in ('rise', 'held'))
            last = max(j for j, s in enumerate(asked) if s['peak'])
            base = 10 * (-0.15 - 0.125 * last / (n - 1))
            self.assertAlmostEqual(asked[last]['note'] - base, (held[last]['note'] - base) / 2, places=6)
            self.assertEqual(asked[:last], held[:last])

    def test_a_level_end_stays_where_the_line_has_come_to(self):
        """The last syllable keeps the pitch of the one before it; an accent there is half as tall, so that the line trails off near the voice's
        own pitch, and a stressed one keeps its peak."""
        for n in (2, 3, 8, 14):
            for k in range(30):
                said = intonation.phrase([1] * n, starts(n, 9.0), 'level', 10.0, drawer(k))
                self.assertEqual(said[-1]['note'], said[-2]['note'], (n, k))
                if said[-2]['peak']:
                    over = said[-2]['note'] - 10 * (-0.15 - 0.125 * (n - 2) / (n - 1))
                    self.assertTrue(2.1 - 1e-6 <= over <= 3.5 + 1e-6, (n, k, over))
        said = intonation.phrase([1] * 4, starts(4, 9.0), 'level', 10.0, HALF, (2,))
        self.assertEqual([said[3]['note'], said[3]['to']], [said[2]['note']] * 2)
        self.assertGreater(said[2]['note'], 8)

    def test_a_phrase_of_one_syllable_moves(self):
        for ending, way in (('fall', -1), ('exclaim', -1), ('rise', 1), ('held', 1)):
            (a, b), = phrase(1, ending)
            self.assertGreater(way * (b - a), 2, ending)
        (fall, _), = phrase(1, 'fall')
        self.assertGreater(fall, 2)                            # its accent and its fall in one

    def test_a_voice_with_no_range_stays_level(self):
        self.assertEqual(set(sum(phrase(9, 'rise', spread=0.0), ())), {0.0})


def stand(note, **more):
    """A syllable that stands at a note (or says otherwise)."""
    return dict({'syllable': 'a', 'length': 1.0, 'note': note, 'to': note}, **more)


class HowFastItMoves(unittest.TestCase):
    def took(self, a, b, rate):
        """The time the voice takes from two syllables at a semitones to one at b, from 1 % to 99 % of the move, in seconds."""
        x, _ = track([stand(a), stand(a), stand(b)], voice.settings({'rate': rate}))
        part = (x - a) / (b - a)
        return (np.argmax(part > 0.99) - np.argmax(part > 0.01)) / 1000.0

    def test_a_move_takes_the_time_a_voice_needs(self):
        """At a quick pace the least time Xu and Sun measured for its size, up and down; at a slow one the way from one syllable's middle to the
        next's. (A half cosine is from 1 % to 99 % for 87 % of its time.)"""
        for d, least in ((2, 0.107), (6, 0.1418), (12, 0.194), (-2, 0.112), (-6, 0.1352), (-12, 0.17)):
            self.assertAlmostEqual(intonation.least_time(d), least, places=6)
            self.assertAlmostEqual(self.took(0.0, float(d), 14.0), 0.873 * least, delta=0.004, msg=str(d))
            self.assertAlmostEqual(self.took(0.0, float(d), 3.0), 0.873 / 3, delta=0.004, msg=str(d))

    def test_a_move_through_a_pause_is_not_heard(self):
        """The next phrase starts where it starts, after a pause shorter than such a move too: the pitch gets there while the voice is silent."""
        for pause in (3.0, 0.4):
            x, said = track([stand(5.0), stand(-5.0), {'pause': ',', 'length': pause}, stand(5.0), stand(-5.0)], voice.settings({'rate': 4.0}))
            self.assertAlmostEqual(x[int(said[1]['end'] * 1000)], -5.0, places=2)
            self.assertAlmostEqual(x[int(np.ceil(said[2]['start'] * 1000))], 5.0, places=2)

    def test_a_space_between_words_is_no_pause(self):
        x, said = track([stand(0.0), {'pause': ' ', 'length': 0.3}, stand(6.0)], voice.settings({'rate': 9.0}))
        self.assertAlmostEqual(x[int(said[1]['onset'] * 1000)], 3.0, delta=0.2)             # half-way where the vowel starts, as inside a word

    def test_a_peak_is_reached_before_it_is_left(self):
        """At any pace: an accented syllable reaches its note while its vowel sounds, however short it is; another gives way."""
        for rate in (3.0, 6.5, 9.0, 12.0, 15.0):
            for high in (4.0, 9.0, 16.0):
                items = [stand(0.0)] * 4 + [stand(high, syllable='ma', peak=True)] + [stand(-1.0)] * 4
                x, said = track(items, voice.settings({'rate': rate}))
                vowel = x[int(said[4]['onset'] * 1000):int(said[4]['end'] * 1000)]
                self.assertAlmostEqual(vowel.max(), high, delta=0.05 * high, msg=(rate, high))
                self.assertLessEqual(x.max(), high * 1.001)
        items[4] = stand(16.0, syllable='ma')
        x, _ = track(items, voice.settings({'rate': 15.0}))
        self.assertLess(x.max(), 12.0)

    def test_moves_that_add_up_pass_no_target(self):
        """A word said high right before a question's end: the voice goes no higher than the one or the other, and never under its phrase's lowest,
        however far the next phrase goes."""
        for rate in (6.5, 9.0, 12.0, 15.0):
            for k in range(40):
                draw = drawer(rate, k)
                items = [stand(20 * draw('note', j) - 10, peak=draw('peak', j) < 0.4) for j in range(6)] + [stand(-8 * draw('last', 0), to=9.0)]
                targets = [i[key] for i in items for key in ('note', 'to')]
                x, said = track([*items, {'pause': '.', 'length': 3.0}, stand(20.0), stand(-20.0)], voice.settings({'rate': rate}))
                x = x[int(said[0]['start'] * 1000):int(np.ceil(said[len(items) - 1]['end'] * 1000))]
                self.assertTrue(min(targets) - 1e-9 <= x.min() and x.max() <= max(targets) + 1e-9, (rate, k))

    def test_a_last_syllable_reaches_its_peak_and_then_goes_to_its_end(self):
        """"I told you to go!": the word is said high and falls, all in one syllable."""
        for rate in (5.0, 9.0, 13.0):
            items = [stand(0.0)] * 4 + [stand(8.0, syllable='go', length=1.3, to=-6.0, peak=True), {'pause': '.', 'length': 3.0}]
            x, said = track(items, voice.settings({'rate': rate}))
            sound = x[int(said[4]['start'] * 1000):int(said[4]['end'] * 1000)]
            self.assertGreater(sound.max(), 7.8, rate)
            self.assertLess(sound[-1], 8.0 - 14.0 * 0.2, rate)                     # well on its way where the voice stops
            self.assertLess(np.argmax(sound), 0.7 * len(sound), rate)

    def test_the_last_syllable_ends_where_it_is_going(self):
        x, said = track([stand(0.0), stand(0.0, length=1.3, to=-3.0)], voice.settings({'rate': 9.0}))
        self.assertAlmostEqual(x[int(said[1]['end'] * 1000)], -3.0, delta=0.05)
        self.assertAlmostEqual(x[int(said[1]['start'] * 1000)], 0.0, delta=0.05)

    def test_a_robot_steps(self):
        robot = voice.settings({'kind': 'robot', 'range': 8, 'rate': 5})
        x, _ = track([stand(0.0), stand(4.0), stand(1.0, to=-2.0)], robot)
        self.assertEqual(sorted(set(x)), [-2.0, 0.0, 4.0])
        x, _ = track([stand(0.0), stand(1.0, to=-2.0, peak=1)], robot)            # a phrase of one syllable: its ending is told
        self.assertEqual(sorted(set(x)), [-2.0, 0.0])
        x, _ = track([stand(0.0), stand(6.0, to=-2.0, peak=2)], robot)            # a stressed word is said high, a last one too
        self.assertEqual(sorted(set(x)), [0.0, 6.0])


class TheVoiceLayer(unittest.TestCase):
    LINE = ['ma', 'ri', 'o', 'la', 'ne', 'mu', 'ya', ',', 'no', 'wa', 'le', 'ri', 'mo', 'na', '.']

    def test_a_line_without_notes_has_intonation(self):
        """Its accents stand out, its comma stays up and its end goes down."""
        v = voice.settings({'range': 10})
        x, said = track(voice.spoken(self.LINE, v), v)
        at = lambda e: x[int((e['onset'] + e['end']) * 500)]
        middle = [at(e) for e in said]
        self.assertGreater(max(middle[:6]) - min(middle[:6]), 4)
        self.assertGreater(max(middle[7:12]) - min(middle[7:12]), 4)
        ends = [x[int(e['end'] * 1000) - 1] for e in said]
        self.assertGreater(ends[6], ends[12] + 4)
        self.assertAlmostEqual(ends[12], -6.5, delta=0.3)
        self.assertEqual(voice.schedule(self.LINE, v), voice.schedule(list(self.LINE), v))

    def test_its_timing_is_as_it_was(self):
        """0.5.2's schedule of this line, in microseconds: how the pitch moves takes no time."""
        events, end = voice.schedule(self.LINE, voice.settings({'range': 10}))
        self.assertEqual([round(e['start'] * 1e6) for e in events], TIMING)
        self.assertEqual(round(end * 1e6), END)

    def test_written_notes_calls_and_a_banks_syllable_keep_their_glide(self):
        """Each note held over its syllable and joined to the next by a 40 ms Hann window, as in 0.5.2."""
        def held(events, end, n):
            x, last = np.zeros(n), next(e['note'] for e in events if 'note' in e)
            for e in events:
                last = e.get('note', last)
                x[int(round(e['start'] * 1000)):int(round(e['end'] * 1000))] = last
            x[int(round(end * 1000)):] = last
            w = np.hanning(42)[1:-1]
            padded = np.concatenate([np.full(21, x[0]), x, np.full(21, x[-1])])
            return np.convolve(padded, w / w.sum(), mode='same')[21:-21]
        v = voice.settings({'range': 12})
        notes = [0, 5, -3, 7, 7, -8, 2, 0, 1, 2, 3, -4, 5]
        lines = [voice.schedule(self.LINE, v, notes), voice.lay_out([{'syllable': 'mi', 'length': 1.0, 'note': 2.5}], v)]
        for call in calls.NAMES:
            items, moved = calls.plan(call, v)
            lines.append(voice.lay_out(items, moved))
        for events, end in lines:
            n = int(end * 1000) + 80
            np.testing.assert_allclose(voice._notes(events, end, n, v), held(events, end, n), atol=1e-12)


WRITTEN = {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri'], 'notes': [0, 3]}
CALLED = {'type': 'call', 'voice': 'mira', 'call': 'alert'}


def with_effects(source, spec):
    """A layer with effects, as the project resolves it, whose voice is `spec`."""
    layer = {'source': source, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}
    return voiced([{'id': 'hello', 'category': 'ui', 'layers': [layer]}], voices={'mira': spec})['sounds'][0]['layers'][0]


def take_key(source, spec):
    """The key of the take of a layer's effects, whose voice is `spec`."""
    return surgefx.key_of(with_effects(source, spec), 1, 5, 0, {})


class ATakeOfItsEffects(unittest.TestCase):
    LINE = '606ff019568918254e1c50ed496c5e359e4142d56c2d532ecb3c4acaceab4570'         # the key 0.5.2 gave it

    def test_one_whose_pitch_is_written_keeps_its_key(self):
        """A computer without music-production plays the takes a project brought: written notes and calls sound as in 0.5.2, by the same keys."""
        spec = {'pitch': 290, 'range': 9}
        self.assertEqual(take_key(WRITTEN, spec), 'c5c18733098ed05d2fb8bfacd1876f8f8babbc3cb8e34f338d49c70762580e63')
        self.assertEqual(take_key(CALLED, spec), '4a33a05a59014d181f6bcd167180e89517944ad481204a6e7a3cbe8b13a6ba4e')
        self.assertNotEqual(take_key(WRITTEN, dict(spec, pitch=300)), take_key(WRITTEN, spec))

    def test_one_of_a_line_the_rule_writes_is_recorded_again(self):
        said = {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri']}
        for spec in ({}, {'range': 7}):                       # with 0.5.2's range too: its pitch moves otherwise
            self.assertNotEqual(take_key(said, dict(spec, pitch=290)), self.LINE)


class ATakeOfAnOlderDefault(unittest.TestCase):
    # the keys 0.5.2 gave the takes of written notes and of a call, by what the project says of the voice: no range, or today's default itself
    KEYS = (({'pitch': 290}, 'b0c27002aa5428361d531e625b01bf76695dc7ec14fb9087bb41e2c0ad6e9176', 'fcbb15fe15b67fd21f5cdaffd40aa2d7ee7d6427dd2a9fe6e5422916dfa309ee'),
            ({'pitch': 290, 'range': 12}, 'ea3cc2aebad63630667a8d7f04fc3e7effbd3116552466ccb77c4575c90d7bd6', '7a09a514524b3fd082acd9d9e4c58e1a6f4d1369cb705bed7dd128428c550596'),
            ({'kind': 'critter', 'pitch': 290}, 'b9ac26597d3bead736a6f1a29f7c978561ed931146ba48ec104d62776e07eaec', '671615acf1c0075665333b2571c9dfc812bfaccdc32dbdfdf506c257c9ecb454'),
            ({'kind': 'critter', 'pitch': 290, 'range': 14}, 'cb9ef59c7b07c82f14f625556f5c4577d3a2f86d41a1350a657fccf4edad3392', '3e0f032519fbfd3dba9b752a91c287af339901516d90bab1bb18f26e76532e18'))

    def test_it_plays_on_where_the_pitch_is_written(self):
        """No range is heard in written notes or in a call: a take is found whatever the default was when it was recorded, and a new one gets the
        key of its voice as it is."""
        with tempfile.TemporaryDirectory() as folder:
            for spec, *keys in self.KEYS:
                for source, key in zip((WRITTEN, CALLED), keys):
                    layer = with_effects(source, spec)
                    effects = surgefx.Effects(Path(folder), record=True)
                    self.assertEqual(effects.key(layer, 1, 5, 0, {}), surgefx.key_of(layer, 1, 5, 0, {}))
                    receipt = Path(folder) / f'{key}.json'
                    receipt.write_text(json.dumps({'schema': surgefx.SCHEMA, 'key': key, 'wav': 'a' * 64 + '.wav', 'wav_sha256': 'a' * 64, 'effects': [],
                                                   'scale': 1.0, 'made_with': {}}), encoding='utf-8')
                    self.assertEqual(effects.key(layer, 1, 5, 0, {}), key, (spec, source['type']))
                    receipt.unlink()

    def test_validate_finds_it_too(self):
        data = {spread: voiced([{'id': 'hello', 'category': 'ui', 'layers': [{'source': CALLED, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}]}],
                               voices={'mira': dict({'pitch': 290}, **({'range': spread} if spread else {}))}) for spread in (0, 7)}
        sound = data[7]['sounds'][0]
        key = surgefx.key_of(sound['layers'][0], sound['channels'], dsp.seed_for(data[7]['seed'], 'hello', 0), 0, {})
        with tempfile.TemporaryDirectory() as folder:
            self.assertFalse(renders._own_takes(data[0], data[0]['sounds'][0], 0, Path(folder)))
            (Path(folder) / f'{key}.json').write_text(json.dumps({'schema': surgefx.SCHEMA, 'key': key}), encoding='utf-8')
            self.assertTrue(renders._own_takes(data[0], data[0]['sounds'][0], 0, Path(folder)))

    def test_a_line_of_the_old_default_is_another_line(self):
        """Where the rule writes the pitch, the range is heard."""
        said = {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri']}
        self.assertEqual(len(surgefx.keys_of(with_effects(said, {'pitch': 290}), 1, 5, 0, {})), 1)
        self.assertNotEqual(take_key(said, {'pitch': 290, 'range': 7}), take_key(said, {'pitch': 290}))


class TheBabbleLine(unittest.TestCase):
    def test_its_timing_is_as_it_was(self):
        """0.5.2's schedules of two lines, in microseconds: the times a game's text follows do not change with the pitch."""
        for text, emotion, times, end in (
                ('Really? I told you, not that one!', 'neutral', [0, 112267, 246724, 580058, 694797, 728130, 841924, 948868, 982201, 1123568, 1290235,
                                                                 1394677, 1428011, 1545197, 1661683, 1695017, 1831997], 2165330),
                ('你好……誰？快走！', 'happy', [0, 110830, 241778, 519556, 657240, 935018, 1029836, 1163035], 1440813)):
            items, _, moved = babble.plan(text, voice.settings({'range': 10}), 'default', SYLLABLES, emotion)
            events, last = voice.lay_out(items, moved)
            self.assertEqual([round(e['start'] * 1e6) for e in events], times, text)
            self.assertEqual(round(last * 1e6), end, text)

    def move(self, text, k=-1, **options):
        """How far a line's syllable moves by its end."""
        said, _ = planned(text, **options)
        return said[k]['to'] - said[k]['note']

    def test_the_mark_says_how_a_phrase_ends(self):
        """Down at a sentence's end, up at a question, level where it trails off."""
        for mark in ('', '.', '\u3002', '!', '\uff01', '!!!', '...!', '.\u201d', '\u3002\u300d', '.".'):
            self.assertLess(self.move('Stay here' + mark), -2, mark)
        for mark in ('?', '\uff1f', '\u061f', '?!', '?...', '?\u201d', '\u0709'):
            self.assertGreater(self.move('Stay here' + mark), 8, mark)
        for mark in ('\u2026', '\u2026\u2026', '...', '. . .', '\u3002\u3002\u3002', '\u30fb\u30fb\u30fb', '\u00b7\u00b7\u00b7', '\u201d...'):
            self.assertEqual(self.move('Stay here' + mark), 0, mark)

    def test_what_opens_the_next_phrase_says_nothing_of_this_one(self):
        """A mark after a space, or behind an opening quotation mark or bracket, that follows the mark a phrase ends on is the next one's: "I see.
        ...Thank you." A space before the mark parts nothing."""
        for marks in ('. ...', '. \u2026', '.\n\u2026', '. \u201c\u2026', '.\u201d \u201c\u2026', '.\u201c\u2026', '\u3002\u2026\u2026', '\u3002\u300d\u300c\u2026\u2026', '. ?', '\u3002\u300c\uff1f', '\u00bb. \u2026'):
            self.assertLess(self.move('Stay' + marks + 'here', 1), -2, marks)
        for marks in ('? \u2026', '?\u201d \u201c\u2026', ' ? ', '\u202f? \u00bb ', '*? ', '? . ', '\uff1f\u300d\u300c\u2026\u2026', '\u2026? '):
            self.assertGreater(self.move('Stay' + marks + 'here', 1), 8, marks)
        for marks in ('\u2026 ', ' \u2026 ', '\u201d \u2026 ', '\u2026\u3002', ' ... ', '. . . ', '... \u201c', '\u2026 . ', '*\u2026 '):
            self.assertEqual(self.move('Stay' + marks + 'here', 1), 0, marks)
        for marks in (', \u2026', ': \u201c\u2026', '\uff1a\u300c\u2026\u2026', ' \u2014 \u2026', ', "?'):
            self.assertAlmostEqual(self.move('Stay' + marks + 'here', 1), 3, places=6, msg=marks)

    def test_a_space_may_stand_before_the_mark_that_asks_or_exclaims(self):
        """As French sets it, after an ellipsis too; a mark set right before the next word, as Spanish's are, is that one's."""
        for marks in ('\u2026 ?', '\u2026\u202f?', '...\u00a0?', '... ?', '. ?', '! ?', '\u2026 ?!', '\u2026 ? ?', '\u2026\u202f?\u00a0\u00bb', '\u201d ?', '\u2026 \u00bb ?', '\u2026\u00a0\u00bb\u202f?', '. \u00bb ?', '\u2026 ) ?'):
            self.assertGreater(self.move('Stay here' + marks), 8, marks)
            self.assertGreater(self.move('Stay' + marks + ' here', 1), 8, marks)
        said = planned('Stay here.')[0][-1]['note']
        for marks in ('\u2026 !', '...\u202f!', '. !'):
            self.assertAlmostEqual(planned('Stay here' + marks)[0][-1]['note'], said + 1, places=6, msg=marks)
        for marks in ('\u2026 \u00bf', '... \u00a1', '\u2026 ?', '... !', '\u2026 \u00bb', '\u2026 \u201d'):              # German opens a quotation with the first of these
            self.assertEqual(self.move('Stay' + marks + 'here', 1), 0, marks)

    def test_a_mark_that_opens_a_quotation_elsewhere_may_close_one_here(self):
        """German, Czech and Danish close one with a mark that opens one in English or French: what stands after it is still that phrase's."""
        said = planned('Du sagst Nein.')[0][-1]['note']
        for a, b in ('\u201e\u201c', '\u201a\u2018', '\u00bb\u00ab', '\u203a\u2039', '\u201d\u201c'):
            for mark in '!.\u2026':
                text = f'Du sagst {a}Nein{mark}{b}'
                self.assertGreater(self.move(text + '?'), 8, text)
                self.assertGreater(self.move(text + '? Du', -2), 8, text)
                self.assertAlmostEqual(planned(text + '!')[0][-1]['note'], said + 1, places=6, msg=text)
            self.assertEqual(self.move(f'Du sagst {a}Nein\u2026{b}'), 0, a)
            self.assertLess(self.move(f'Du sagst {a}Nein.{b} {a}?Du', -2), -2, a)                       # and the next opens with its own
        for marks in ('.\u00bb\u00ab?', '.\u201d\u201c?', '.\u2019\u2018?'):
            self.assertLess(self.move('Du sagst ' + {'\u00ab': '\u00ab', '\u201c': '\u201c', '\u2018': '\u2018'}[marks[2]] + 'Nein' + marks + 'Du', -2), -2, marks)

    def test_an_apostrophe_opens_no_quotation(self):
        for text in ('\u201eMeinst du \u201aLos geht\u2019s!\u2018?\u201c', '\u201eHei\u00dft es \u201aRock \u2019n\u2019 Roll!\u2018?\u201c'):
            self.assertGreater(self.move(text), 8, text)
        self.assertLess(self.move('Rock \u2019n\u2019 roll. \u2018?Du', -2), -2)

    def test_a_quoted_word_of_any_script_is_read(self):
        """A character of several code points beside a quotation mark, too."""
        for word in ('\u0939\u093e\u0901', '\u0e19\u0e49\u0e33', 'e\u0301', '\u0646\u064e\u0639\u064e\u0645', '\U0001f468\u200d\U0001f469\u200d\U0001f467', '\u1112\u1161\u11ab', '\u0ba8\u0bbf', '5\ufe0f\u20e3'):
            for a, b in ('\u201c\u201d', '\u201e\u201c', '\u201a\u2018', '\u00ab\u00bb', '\u00bb\u00ab', '\u203a\u2039', '\u300c\u300d', '""'):
                for text in (f'Ja {a}{word}{b}, {a}{word}{b}', f'Ja{word}{a}{word}{b}{word}?', f'Ja {word}{b}.'):
                    planned(text)

    def test_a_number_may_start_with_its_point(self):
        for text in ('Pay .5 now', 'Pay $.50 now', 'Pay -.5 now', 'Pay (.5) now', 'Pay ,5 now', 'Pay ".5" now', 'Pay:.5 now', '3,.5,.7', '\u6309\u300c\u597d\u300d\uff0c3\u6b21'):
            self.assertAlmostEqual(self.move(text, 1 if text[0] == '\u6309' else 0), 3, places=6, msg=text)
        for text in ('Pay. .5 is enough', 'Pay.5 men came', '"Pay".5 men came', '(Pay).5 men came', '\u201ePay\u201c.5 men came'):
            self.assertLess(self.move(text, 0), -2, text)
        self.assertEqual(self.move('Pay ...5 men came', 0), 0)

    def test_a_decimal_point_is_no_full_stop(self):
        """The line goes on through a number, as it does where a comma stands in it."""
        for text, k in (('Pay $3.14 today.', 1), ('Pay $3,14 today.', 1), ('Pay 1.000.000 now', 1), ('Pay 1.000.000 now', 4), ('\u0663.\u0661\u0664', 0)):
            self.assertAlmostEqual(self.move(text, k), 3, places=6, msg=text)
        for text in ('Pay 3. 14 came.', 'Pay 3.Then go.', 'Pay 3.'):
            self.assertLess(self.move(text, 1), -2, text)

    def test_a_quick_short_question_still_goes_up(self):
        """What is heard: at 12 to 15 syllables a second two syllables leave no time to go down and up again, and the voice goes straight up from the first."""
        for text in ('Really?', '\u4f60\u597d\uff1f', 'Is it?', 'Hi. Really?'):
            for rate, emotion, spread in itertools.product((9, 12, 13, 14, 15), ('neutral', 'happy', 'angry'), (8, 14, 20)):
                for shape in (None, {'consonants': ['p', 't', 'k']}):
                    table = babble.dialect_syllables(shape, 'd')
                    items, _, v = babble.plan(text, voice.settings({'kind': 'critter', 'rate': rate, 'range': spread}), 'd', table, emotion)
                    events, end = voice.lay_out(items, v)
                    line = voice._notes(events, end, int(end * 1000) + 60, v)
                    first, last = ([line[int(e['onset'] * 1000):int(e['end'] * 1000)] for e in events if 'syllable' in e])[-2:]
                    self.assertGreater(np.median(last) - np.median(first), 1.5, (text, rate, emotion, spread, shape))

    def test_a_quick_questions_rise_is_heard_in_its_last_vowel(self):
        """What is heard: over its last vowel of T seconds a question goes up by more than the 0.16/T semitones from which an ear takes a level tone for a moving one ('t Hart, Collier
        and Cohen 1990), however little time an accent right before it leaves: its rise is not over before that vowel. Over 10 syllables a second the vowel is too short for that, and
        the most of the rise is still in it that a voice can move there."""
        for text in ('Okay?', 'Is it?', 'Really?', 'Are you sure?', '\u4f60\u597d\uff1f', '\u771f\u7684\u55ce\uff1f'):
            for rate, emotion, spread in itertools.product((6.5, 9, 10, 12, 14), ('neutral', 'happy', 'angry', 'afraid'), (9, 14, 20)):
                for shape in (None, {'consonants': ['p', 't', 'k']}):
                    items, _, v = babble.plan(text, voice.settings({'kind': 'critter', 'rate': rate, 'range': spread}), 'd', babble.dialect_syllables(shape, 'd'), emotion)
                    events, end = voice.lay_out(items, v)
                    line = voice._notes(events, end, int(end * 1000) + 60, v)
                    e = [e for e in events if 'syllable' in e][-1]
                    least = 0.16 / (e['end'] - e['onset']) if rate <= 10 else 1.0
                    self.assertGreater(line[int(e['end'] * 1000)] - line[int(e['onset'] * 1000)], least, (text, rate, emotion, spread, shape))

    def test_a_level_end_sounds_level(self):
        """What is heard, not what is planned: over its last vowel of T seconds, a line that trails off, or a question asked level, moves by less
        than the 0.16/T semitones from which an ear takes a level tone for a moving one ('t Hart, Collier and Cohen 1990), also in a short line,
        whose accent or stressed word stands right before its end, and where the stressed word is that last syllable."""
        level = {'question': 'level'}
        for text, options in (('Wait...', {}), ('Really?', level), ('Hm...', {}), ('\u4f60\u597d\u2026\u2026', {}), ('\u6211\u4e0d\u77e5\u9053\u2026\u2026', {}), ('And then nothing...', {}),
                              ('Maybe tomorrow...', {}), ('And you never saw them again?', level), ('Wait...', {'stress': ['Wait']}), ('You did what?', dict(level, stress=['what'])),
                              ('Is it me?', dict(level, stress=['me'])), ('Give it to me...', {'stress': ['me']}), ('\u4f60\u662f\u8ab0\u554a\uff1f', dict(level, stress=['\u662f'])), ('Give it to me...', {'stress': ['it']}), ('Not to me, no.', {'stress': ['me', 'no']}), ('Me?', dict(level, stress=['Me']))):
            for rate in (4, 6.5, 9, 13, 14):
                for spread in (7, 12, 14, 24):
                    _, x, events = sounding(text, {'range': spread, 'rate': rate}, **options)
                    end = [e for e in events if 'note' in e and e.get('peak') == 2][0] if ',' in text else [e for e in events if 'note' in e][-1]
                    vowel = x[int(np.ceil(end['onset'] * 1000)):int(end['end'] * 1000)]
                    self.assertLess(vowel.max() - vowel.min(), 0.16 / (len(vowel) / 1000), (text, rate, spread))

    def test_a_level_end_sounds_level_in_any_dialect(self):
        """Where its last syllable is a vowel alone, or a stop's silence takes its first half, the vowel has less time to be reached."""
        for text, options in (('You saw this?', {'question': 'level', 'stress': ['saw']}), ('Not again\u2026', {'stress': ['Not']}), ('\u305d\u3046\u306a\u306e\u2026', {}), ('Who is it?', {'question': 'level', 'stress': ['is']})):
            for consonants, rate, spread in itertools.product((['', 's', 't'], ['p', 't', 'k', ''], [''], 'all'), (6.5, 9, 13), (12, 24)):
                bird = 'bird', babble.dialect_syllables({'consonants': consonants}, 'bird')
                _, x, events = sounding(text, {'range': spread, 'rate': rate}, dialect=bird, emotion='happy', **options)
                end = [e for e in events if 'note' in e][-1]
                vowel = x[int(np.ceil(end['onset'] * 1000)):int(end['end'] * 1000)]
                self.assertLess(vowel.max() - vowel.min(), 0.16 / (len(vowel) / 1000), (text, consonants, rate, spread))
                for e in events:
                    if e.get('peak'):                                                   # and its accents are as high as planned
                        self.assertGreater(x[int(np.ceil(e['onset'] * 1000)):int(e['end'] * 1000)].max(), e['to'] - 1, (text, consonants, rate, spread))

    def test_a_line_that_goes_on_is_held_up(self):
        """After any mark inside a line, and at its end after a comma, a colon, a semicolon or a dash of any script; a line that ends on a closing
        quotation mark, a bracket or an asterisk has ended."""
        for mark in (',', '\uff0c', ':', ' \u2014', ')', '\u201d', '\u300d', ';', '\u00b7'):
            self.assertAlmostEqual(self.move('Stay' + mark + ' here', 1), 3, places=6, msg=mark)
        for mark in (',', '\uff0c', '\u3001', '\u060c', ':', '\uff1a', ';', '\u061b', '-', '\u2014', '\u2014\u2014', ',\u201d'):
            self.assertAlmostEqual(self.move('Stay here' + mark), 3, places=6, msg=mark)
        for mark in ('\u201d', '"', "'", '\u300d', ')', '\u300f', '\u00bb', '*'):
            self.assertLess(self.move('Stay here' + mark), -2, mark)

    def test_every_scripts_marks_ask_and_exclaim(self):
        """Any mark whose Unicode name says that it asks, or exclaims, does, an emoji's too, but one that opens a sentence (Spanish's inverted,
        Adlam's initial)."""
        said = planned('Stay here.')[0][-1]
        names = {c: unicodedata.name(c, '') for c in map(chr, range(0x20000)) if unicodedata.category(c) == 'So' or unicodedata.category(c)[0] == 'P'}
        opens = lambda name: 'INVERTED' in name or 'INITIAL' in name
        asking = [c for c, name in names.items() if 'QUESTION' in name and not opens(name)]                       # `\u2048` too
        crying = [c for c, name in names.items() if 'EXCLAMATION' in name and not opens(name) and c not in asking]
        self.assertGreater(min(len(asking), len(crying)), 7)                                                      # an older Python knows fewer
        for mark in asking:
            if mark != '\u037e':                                 # Greek's, which another language's line does not ask with
                self.assertGreater(self.move('Stay here' + mark), 8, names[mark])
        for mark in crying:
            self.assertAlmostEqual(planned('Stay here' + mark)[0][-1]['note'], said['note'] + 1, places=6, msg=names[mark])
        for mark in ('\u00bf', '\u00a1', '\u2e18', '\U0001e95e', '\U0001e95f'):
            self.assertLess(self.move('Stay here' + mark), -2, names[mark])
            self.assertAlmostEqual(planned('Stay here' + mark)[0][-1]['note'], said['note'], places=6, msg=names[mark])

    def test_a_question_marked_in_greek_or_armenian(self):
        """Greek asks with a semicolon, after a number or a foreign name too; Armenian writes its mark inside the word that asks."""
        for text in ('\u03a0\u03bf\u03cd \u03c0\u03b7\u03b3\u03b1\u03af\u03bd\u03b5\u03b9\u03c2;', '\u03a0\u03bf\u03cd \u03c0\u03b1\u03c2 \u037e',
                     '\u00ab\u03a0\u03bf\u03cd \u03c0\u03b1\u03c2;\u00bb', '\u03a0\u03ac\u03bc\u03b5 \u03c3\u03c4\u03b9\u03c2 8;', '\u0388\u03c7\u03b5\u03b9\u03c2 \u03c4\u03bf DLC;', '8\u037e',
                     '\u0395\u03af\u03c0\u03b5\u03c2 \u00ab\u03bd\u03b1\u03b9\u00bb;', '\u0395\u03af\u03c0\u03b5\u03c2 (\u03bd\u03b1\u03b9);',              # after a closing mark too
                     '\u0548\u055e\u0582\u0580 \u0565\u057d \u0563\u0576\u0578\u0582\u0574\u0589', '\u0548\u055e\u0582\u0580 \u0565\u057d \u0563\u0576\u0578\u0582\u0574',
                     '\u0549\u0567\u055e\u0589', '\u0549\u0567\u055e', '\u0534\u0561\u055e, \u0565\u0569\u0565 \u0578\u0582\u0566\u0565\u057d \u0579\u0567\u055e\u0589',       # and at a word's end, before the full stop
                     '\u0546\u0561\u055e \u0567 \u0563\u0561\u056c\u056b\u057d\u0589', '\u053c\u0561\u055e \u0567\u0589'):                                      # or before the rest of its sentence
            self.assertGreater(self.move(text), 7.9, text)
            self.assertLess(self.move(text, question='fall'), -2, text)
            self.assertEqual(self.move(text, question='level'), 0, text)
        for text in ('Turn it by \u03b1; then wait', 'Turn it by \u03b1;'):                       # one letter is a symbol in another language's line
            self.assertAlmostEqual(self.move(text, planned(text)[1].index('\u03b1')), 3, places=6, msg=text)
        cried, said = (planned(text)[0][-1] for text in ('\u053b\u055c\u0576\u0579 \u056c\u0561\u057e \u0567\u0589', '\u053b\u0576\u0579 \u056c\u0561\u057e \u0567\u0589'))
        self.assertAlmostEqual(cried['note'], said['note'] + 1, places=6)                      # its exclamation mark, as `!` elsewhere
        cried, said = (planned(text)[0][-1] for text in ('\u053b\u0576\u0579 \u056c\u0561\u057e \u0567\u055c\u0589', '\u053b\u0576\u0579 \u056c\u0561\u057e \u0567\u0589'))
        self.assertAlmostEqual(cried['note'], said['note'] + 1, places=6)
        self.assertGreater(self.move('\u03a0\u03bf\u03cd \u03c0\u03b1\u03c2; \u03a0\u03ac\u03bc\u03b5.', 1), 8)
        self.assertLess(self.move('\u0546\u0561\u055e\u0589 \u0537 \u0563\u0561\u056c\u056b\u057d\u0589'), -2)                             # the next sentence tells
        self.assertLess(self.move('\u0546\u0561\u055e, \u0567 \u0563\u0561\u056c\u056b\u057d\u0589'), -2)                              # and what a comma parts from it

    def test_the_longest_word_in_reach_takes_the_accent(self):
        """The accents of a line stand on the first syllables of words, and pass over a short one beside a longer one."""
        text = 'We remember the wonderful village by the enormous mountain'
        self.assertEqual(peaks(text), [1, 5, 9, 14, 17])                                  # re-, won-, vil-, en-, moun-
        self.assertEqual(peaks('in 1492 we')[0], 1)                                       # a number is a word as long as its digits
        korean = '\uc5b4\uba38\ub2c8\uac00 \uadf8 \uc0ac\ub78c\uc5d0\uac8c'                                       # its words are what stands between spaces
        self.assertEqual({tuple(peaks(korean, str(name))) for name in range(20)}, {(0, 5)})

    def test_any_character_may_have_it_where_a_character_is_a_word(self):
        han = '\u9019\u628a\u528d\u662f\u6211\u7956\u7236\u7559\u4e0b\u4f86\u7684'
        spots = {j for name in range(60) for j in peaks(han, str(name))}
        self.assertEqual(spots, set(range(len(han) - 1)) - {2})                       # the first or the second, then three to six on
        kana = '\u3053\u306e\u6751\u306e\u9053\u306b'                                     # in Japanese a particle only where nothing else is in reach
        self.assertEqual({j for name in range(60) for j in peaks(kana, str(name))}, {0, 1, 4})

    def test_a_mark_that_opens_a_line_changes_no_melody(self):
        notes = lambda text: [(i['note'], i['to']) for i in planned(text)[0]]
        self.assertEqual(notes('\u201cWe leave at dawn.\u201d'), notes('We leave at dawn.'))
        self.assertEqual(notes('\u300c\u4f60\u597d\u300d'), notes('\u4f60\u597d\u3002'))

    def test_every_script_rises_and_falls_around_its_voices_pitch(self):
        means = []
        for text in LINES:
            on, _, _ = sounding(text, {'range': 10})
            self.assertGreater(on.std(), 1.7, text)
            means.append(on.mean())
        self.assertLess(max(map(abs, means)), 2.5)
        self.assertLess(abs(np.mean(means)), 0.5)

    def test_a_question_ends_higher_than_it_has_been(self):
        """What is heard, not what is planned: the last syllable of a rising question reaches the highest pitch of its phrase, however short it is,
        at least a quarter of the range over the middle of the one before it."""
        for text in ('Yes yes?', 'Really?', 'Is it you?', 'Have you seen my brother?', '\u662f\u55ce\uff1f', '\u4f60\u8981\u53bb\u54ea\u88e1\uff1f'):
            for rate in (6.5, 9.0, 10.0):
                for spread in (7, 12, 14):
                    _, x, events = sounding(text, {'range': spread, 'rate': rate})
                    said = [e for e in events if 'note' in e]
                    end, before = int(said[-1]['end'] * 1000), int(said[-1]['onset'] * 1000)
                    self.assertGreater(x[end - 1], x[:before].max(), (text, rate, spread))
                    middle = x[int(said[-2]['onset'] * 1000):int(said[-2]['end'] * 1000)].mean()
                    self.assertGreater(x[end - 1], middle + 0.25 * spread, (text, rate, spread))


class HowLively(unittest.TestCase):
    def test_a_default_voice_is_between_moderate_and_very_high(self):
        """Traunmuller and Eriksson (1994, Table 1) give the spread of F0 by how lively speech is: 2.1 semitones low, 2.8 moderate, 4.0 high, 4.8
        very high; Hincks (2005) found talks rated monotone where the spread over the mean, in Hz, is under .15 or so."""
        for kind in ('human', 'critter'):
            lines = [sounding(text, {'kind': kind})[0] for text in LINES]
            hz = [2 ** (x / 12) for x in lines]
            self.assertTrue(2.8 < np.mean([x.std() for x in lines]) < 4.8, kind)
            self.assertGreater(np.mean([f.std() / f.mean() for f in hz]), 0.15, kind)


class AStressedWord(unittest.TestCase):
    TEXT = 'I told you not to touch that!'

    def test_it_is_the_highest_of_its_phrase_and_longer(self):
        """The highest that is reached, at a slow, a usual and a quick pace, wherever the word stands, and the last of its phrase too; over all but the
        end of a question, which rises."""
        for text, among, before in ((self.TEXT, 'I told you not touch that', 0), ('I told you to go', 'I told you to go', 0),
                                    ('Did you see me?', 'Did you see me', 0), ('Bread, cheese and salt.', 'cheese and salt', 2)):
            for word in among.split():
                own = place(text, word)
                for k, (a, b) in enumerate(zip(planned(text)[0], planned(text, stress=[word])[0])):
                    self.assertAlmostEqual(b['length'], a['length'] * (1.25 if k in own else 1.0), places=9, msg=(word, k))
                for rate in (5.0, 9.0, 12.0):
                    plain, said = (tops(text, {'range': 10, 'rate': rate}, **o)[before:] for o in ({}, {'stress': [word]}))
                    rest, over = (said[:-1], 1) if text.endswith('?') and word != 'me' else (said, 2)
                    self.assertGreater(max(said[j - before] for j in own), max(rest) - 1e-6, (text, word, rate))
                    self.assertGreater(max(rest), plain[own[0] - before] + over, (text, word, rate))

    LINES = (('\u662f\u4f60\u55ce\uff1f', '\u4f60'), ('Did he go?', 'he'), ('Did he go? Of course he did!', 'he'), ('Did you see him? I saw him.', 'see'), ('Is it you?', 'it'),
             ('\u771f\u7684\uff1f', '\u771f'), ('Is it a trap?', 'a'), ('Have you seen my brother?', 'my'))

    BESIDE = (('Is it you?', 'it you'), ('Go go go?', 'go'), ('For me?', 'For me'), ('\u662f\u4f60\u55ce\uff1f', '\u4f60\u55ce'), ('Who are you?', 'Who are you'))    # the last syllable too

    AT_THE_END = (('It was me\u2026', 'was'), ('I told you to go...', 'to'), ('\u4e0d\u8981\u8d70\u2026\u2026', '\u8981'), ('Is it you?', 'it'), ('\u6211\u80fd\u53bb\u55ce\uff1f', '\u80fd'), ('We leave at dawn?', 'at'))

    def asked(self, rates, spreads=(7, 12), emotions=('neutral',), lines=LINES, **options):
        """Each of `lines` asked in each voice: (the case, its first phrase's syllables, the pitch over each one's vowel, a millisecond apart)."""
        for name in ('default', 'hard', 'goblin', 'orc'):
            table = babble.dialect_syllables({'consonants': 'soft' if name == 'default' else 'hard'}, name)
            for (text, word), rate, spread, emotion in itertools.product(lines, rates, spreads, emotions):
                items, _, moved = babble.plan(text, voice.settings({'range': spread, 'rate': rate}), name, table, emotion, stress=[word], **options)
                events, end = voice.lay_out(items, moved)
                x = voice._notes(events, end, int(end * 1000) + 60, moved)
                first = [e for e in itertools.takewhile(lambda e: e.get('pause', ' ') == ' ', events) if 'note' in e]
                yield (text, name, rate, spread, emotion), first, [x[int(np.ceil(e['onset'] * 1000)):int(e['end'] * 1000)] for e in first]

    def test_a_question_rises_after_it(self):
        """Right before a question's last syllable too, in any dialect and whatever is said next: the word stands a semitone and more over the rest of
        its phrase, and the question's last vowel then climbs by more than an ear needs to hear it move (0.16/T semitones in T seconds), or, where a
        narrow voice goes straight up from the word, ends a semitone and a half over it."""
        for case, said, vowels in self.asked((5, 6.5, 9)):
            high = max(v.max() for e, v in zip(said, vowels) if e['peak'] == 2)
            self.assertGreater(high, max(v.max() for e, v in zip(said[:-1], vowels) if e['peak'] != 2) + 1 if len(said) > 2 else -9, case)
            climb = vowels[-1][-1] - vowels[-1].min()
            self.assertTrue(climb > 0.16 / ((len(vowels[-1]) - vowels[-1].argmin()) / 1000) or case[3] == 7 and vowels[-1][-1] > high + 1.5, (case, climb))

    def test_a_question_ends_above_it_at_any_pace_and_in_any_mood(self):
        """However little time there is: the last vowel ends as the highest of its phrase, over a semitone above the word, and never lower than it was."""
        for case, said, vowels in self.asked((4, 6.5, 9, 10, 12, 15), (7, 14), babble.EMOTIONS, self.LINES + self.BESIDE):
            last = vowels[-1]
            self.assertGreaterEqual(last[-1], last.max() - 1e-9, case)
            self.assertGreater(last[-1], max(v.max() for v in vowels[:-1]) + 0.1 * (case[3] * babble.EMOTIONS[case[4]]['range']), case)

    def test_it_is_reached_in_its_own_vowel(self):
        """However quick and lively the voice: no other word's vowel goes over it, where what follows stays up too, but for the end of a question that rises,
        which a quick voice starts to climb to in the vowel before."""
        for options in ({}, {'question': 'level'}):
            for case, said, vowels in self.asked((4, 9, 12, 15), (7, 14), babble.EMOTIONS, self.AT_THE_END + self.LINES, **options):
                own = [k for k, e in enumerate(said) if e['peak'] == 2]
                rises = said[-1]['to'] > said[-1]['note']
                rest = [v.max() for k, v in enumerate(vowels) if k not in own and not (rises and k == len(vowels) - 1)]
                self.assertGreater(max(vowels[k].max() for k in own), max(rest, default=-99) - (2.0 if rises and case[2] > 9 else 0.5), (case, options))

    def test_the_voice_comes_down_between_them_where_it_has_the_time(self):
        """A dip tells the word from the end: by a third of the range and more in an unhurried voice, by less in a quick one, by none in the quickest."""
        dips = {}
        for case, said, vowels in self.asked((4, 5, 9, 15), (12,)):
            k = max(j for j, e in enumerate(said) if e['peak'] == 2)
            dips.setdefault(case[2], []).append(vowels[k].max() - min(v.min() for v in vowels[k + 1:]))
        self.assertGreater(min(dips[4] + dips[5]), 4)
        self.assertGreater(np.median(dips[9]), 1)
        self.assertLess(max(d for d, case in zip(dips[15], self.LINES * 4) if len(case[0]) < 12), 1)

    def test_what_comes_before_it_stays_and_the_accents_after_it_shrink(self):
        text = 'Yesterday everybody remembered another wonderful adventure together'
        plain, said = (planned(text, **o)[0] for o in ({}, {'stress': ['another']}))
        j = place(text, 'another')[0]
        self.assertEqual([(i['note'], i['to']) for i in said[:j - 3]], [(i['note'], i['to']) for i in plain[:j - 3]])
        self.assertLess(max(i['note'] for i in said[j + 3:]), max(i['note'] for i in plain[j + 3:]) - 2)

    def test_between_two_places_of_it_the_accents_are_small_too(self):
        text = 'Take the red key and follow the old road to the red gate.'
        said, _ = planned(text, stress=['red'])
        first, second = (place(text, 'red')[0], [k for k, i in enumerate(said) if i['note'] > 8][-1])
        between = [i for i in said[first + 1:second] if i['peak']]
        self.assertGreater(len(between), 0)
        self.assertLess(max(i['note'] for i in between), 1.3)                          # 0.4 of an accent's height over the line, at the most
        self.assertGreater(max(i['note'] for i in planned(text)[0][first + 1:second]), 2)

    def found(self, text, word):
        gs, pieces = babble.pieces(text)
        return [''.join(gs[i] for k in units for i in pieces[k]['graphemes']) for units in babble.places((gs, pieces), word)]

    def test_a_word_is_found_whole(self):
        for text, word, places in (('nothing is not a knot, not now', 'not', ['not', 'not']), ("I can't but you can", 'can', ['can']),
                                   ("He said 'yes you can' and left", 'can', ['can']), ('room 12, not 2', '2', ['2']),
                                   ('Use the A-1 key, then press 1.', '1', ['1']), ('take it right now', 'right now', ['rightnow']), ('the caf\u00e9 is shut', ' cafe\u0301 ', ['caf\u00e9']),
                                   ('It costs $3.14, not $14.', '14', ['14']), ('It costs $3.14, not $14.', '3.14', ['314']), ('1,000 of them, room 000', '000', ['000']),
                                   ('Wait .5 seconds, not 5.', '5', ['5']), ('Wait .5 seconds, not 5.', '.5', ['5']), ('It costs $.50, not $50.', '50', ['50']), ('Pay ...5 men, then 5.', '5', ['5', '5']),
                                   ('I have 3, 4 or 5.', '4', ['4']), ('It was 3.', '3', ['3']), ('5,4,3,2,1!', '1', ['1']), ('\u5012\u6578\uff1a5\uff0c4\uff0c3\uff0c2\uff0c1\uff01', '3', ['3']), ('10,9,8', '9', ['9']),
                                   ('5\uff0c4\uff01', '4', ['4']), ('\u67091,000\uff0c2,000\uff0c\u9084\u67092\u679a', '2', ['2']), ('\u67091,000\uff0c2,000\uff0c\u9084\u67092\u679a', '2,000', ['2000']),
                                   ('5,4,3\uff0c10', '4', ['4']), ('5,4,3\uff0c10', '10', ['10']), ('1,200\uff0c300', '300', ['300']), ('1\uff0c000, not 000', '000', ['000']), ('1,00,000 or 00', '00', ['00']), ('1,234,567 or 234', '234', ['234']), ('10,20,30!', '20', ['20']), ('5,10,15,20', '15', ['15']), ('2024\uff0c2025\u5e74', '2025', ['2025']), ('3,5 or 5', '5', ['5']),              # a countdown, and numbers that hold commas
                                   ('Choose 0.5,1.0,1.5.', '1.0', ['10']), ('Choose 0.5,1.0,1.5.', '1.5', ['15']), ('3,000,2,000,1,000. Only 2 left!', '2', ['2']), ('3,000,2,000,1,000. Only 2 left!', '2,000', ['2000']),
                                   ('1,500.5,2,000.5', '2,000.5', ['20005']), ('1.000,50 or 50', '50', ['50']), ('1.000,2.000,3.000', '2.000', ['2000']), ('1000,500,250', '500', ['500']), ('at 1:30,2:30', '2:30', ['230']), ('500,1,000', '500', ['500']),
                                   ('3,5\u20134,5 Sekunden, dann 5!', '5', ['5']), ('3\u20134,5 Sekunden, nicht 5.', '5', ['5']), ('3,5-4 Liter, keine 5.', '5', ['5']), ('1,5\u20132,5\u20133,5 m, dann 5.', '5', ['5']),   # from one number to another
                                   ('1.000,50\u20132.000,50 Euro, nicht 50.', '50', ['50']), ('1:23,45, not 45', '45', ['45']), ('pages 1-2,3-4, not 3', '3-4', ['34']), ('at 12:30,13:45', '13:45', ['1345']), ('1/2,3/4 or 3', '3', ['3', '3']),
                                   ('Die Kiste ist 2\u00d73,5\u00d74 Meter gro\u00df, nicht 5.', '5', ['5']), ('2*3,5*4 m, nicht 5', '5', ['5']), ('2\u00b73,5\u00b74 m, nicht 5', '5', ['5']), ('1+2,5+3 ist nicht 5', '5', ['5']), ('1 bis 1\u00b10,5\u00b11, nicht 5', '5', ['5']),   # what is multiplied or added
                                   ('2\u00d73,5\u00d74 m', '3,5', ['35']), ('1~2,3~4, not 3', '3~4', ['34']), ('1\u20442,3\u20444 or 3', '3', ['3', '3']), ('3\u22361,5\u22362', '5', ['5']), ('1\uff5e2,3\uff5e4', '3', ['3']),
                                   ('Du brauchst 3,5-4,5 Liter.', '4,5', ['45']), ('3,5-4,5 Liter, keine 5', '5', ['5']), ('Take 3-4, not 4', '4', ['4', '4']), ('call 555-0199', '0199', ['0199']), ('3,5\u20114,5 m', '4,5', ['45']), ('10-20-30!', '20', ['20']),   # the keyboard's hyphen between two numbers
                                   ('\u6309\u300c\u958b\u59cb\u300d\uff0c3\u79d2\u5f8c\u518d\u63093\u6b21\uff01', '3', ['3', '3']), ('Press "Start",3 times, not 3!', '3', ['3', '3']), ('\u201eLos\u201c,3 Mal', '3', ['3']), ('\u201cGo\u201d,3 times', '3', ['3']),
                                   ('\u8840\u91cf\u4f4e\u65bc50%\uff0c3\u79d2\u5f8c\u64a4\u9000\uff01', '3', ['3']), ('At 50%,3 of them; not 3.', '3', ['3', '3']), ('20\u00b0,3 days', '3', ['3']), ('Wait ,3 of you', '3', ['3']), ('50%.3 men left', '3', ['3']), ('20\u00b0.3 days', '3', ['3']),   # no number starts with a comma, nor after a sign that stands behind one
                                   ('2\U0001f468\u200d\U0001f469\u200d\U0001f4671,000!', '1,000', ['1000']), ('2\U0001f468\u200d\U0001f469\u200d\U0001f4675,4,3!', '4', ['4']),   # a mark of several characters
                                   ('\u00bf.5 segundos? No 5.', '5', ['5']), ('\u00b1.5, not 5', '5', ['5']), ('-.5, not 5', '5', ['5']), ('(.5), not 5', '5', ['5']), ('\u00a3.50, not 50', '50', ['50']), ('1/.5 or 5', '5', ['5']),
                                   ('Il en faut 1\u202f200, pas 200.', '200', ['200']), ('1\u00a0200, not 200', '200', ['200']), ('1\u2009200, not 200', '200', ['200']),       # a number's thousands
                                   ('1\u2007200, not 200', '200', ['200']), ('\u0e51\u0e52\u0e53 \u0e1a\u0e32\u0e17 \u0e44\u0e21\u0e48\u0e43\u0e0a\u0e48 \u0e52 \u0e1a\u0e32\u0e17', '\u0e52', ['\u0e52']),              # 123 baht, not 2 baht
                                   ('\uff76\uff9e\u3001\uff76\u3001\u3069\u3063\u3061\uff1f', '\uff76', ['\uff76']), ('\u05d2\u05d1\u05f3 \u05db\u05d4\u05df, \u05d2\u05d1.', '\u05d2\u05d1', ['\u05d2\u05d1']),              # ga and ka; Ms. and back
                                   ('\u00c9s il\u00b7legal, no legal.', 'legal', ['legal']), ('\u05e6\u05d4\u05f4\u05dc \u05e6\u05d4', '\u05e6\u05d4', ['\u05e6\u05d4']),              # Catalan, and Hebrew's short forms
                                   ('\u05e6\u05d4"\u05dc \u05e6\u05d4', '\u05e6\u05d4', ['\u05e6\u05d4']), ('player_one or one', 'one', ['one']), ('say _not_ now', 'not', ['not']),
                                   ('no.Not now', 'Not', ['Not']), ('It was 3.Then it left', '3', ['3']), ('he said"not"twice', 'not', ['not']),
                                   ('\u05d6\u05d4 \u05d1\u05d9\u05ea\u05be\u05e1\u05e4\u05e8, \u05dc\u05d0 \u05d1\u05d9\u05ea.', '\u05d1\u05d9\u05ea', ['\u05d1\u05d9\u05ea'])):       # a school, not a house: one word with its hyphen
            self.assertEqual(self.found(text, word), places, text)

    def test_a_part_of_a_word_is_refused_with_the_word(self):
        for text, part, whole in (('say nothing', 'not', 'nothing'), ("I can't", 'can', "can't"), ('room 120', '12', '120'), ('\u67091,000\uff0c2,000', '2', '2,000'), ('door A-1', '1', 'A-1'), ('door 1-A', '1', '1-A'), ('3,5-4,5 m', '5', '3,5'), ('2\u00d73,5\u00d74 m', '5', '3,5'), ('a well-known inn', 'known', 'well-known'),
                                  ('only $3.14', '14', '3.14'), ('only .5', '5', '.5'), ('he said ".5"', '5', '.5'), ('\u201c.5\u201d', '5', '.5'), ('1,000 coins', '1', '1,000'), ('3,000,2,000', '2', '2,000'), ('0.5,1.0,1.5', '1', '1.0'), ('1.000,50', '50', '1.000,50'), ('3,5\u20134,5 m', '5', '3,5'), ('12,34,567', '34', '12,34,567'), ('\u0574\u056b\u058a\u0574\u056b', '\u0574\u056b', '\u0574\u056b\u058a\u0574\u056b'),              # an Armenian hyphen
                                  ('\u05d1\u05d9\u05ea\u05be\u05e1\u05e4\u05e8', '\u05e1\u05e4\u05e8', '\u05d1\u05d9\u05ea\u05be\u05e1\u05e4\u05e8'), ('\u05d2\u05d1\u05f3 \u05db\u05d4\u05df', '\u05d2\u05d1', '\u05d2\u05d1\u05f3'),
                                  ('\u0e51\u0e52\u0e53', '\u0e52', '\u0e51\u0e52\u0e53'), ('\uff76\uff9e', '\uff76', '\uff76\uff9e'),
                                  ('\u043f\u0440\u0438\u0432\u0435\u0442', '\u0432\u0435\u0442', '\u043f\u0440\u0438\u0432\u0435\u0442')):
            self.assertIn(f'{part!r} stands in the text only as a part of {whole!r}: give the whole word', problems([line(text, stress=[part])]))

    def test_a_run_of_characters_where_no_space_parts_the_words(self):
        self.assertEqual(self.found('\u6211\u8aaa\u4e0d\u8981\u78b0\uff0c\u4e0d\u8981\uff01', '\u4e0d\u8981'), ['\u4e0d\u8981'] * 2)
        self.assertEqual(self.found('\ud559\uad50\uc5d0 \uac00\uc694', '\ud559\uad50'), ['\ud559\uad50'])                 # a Korean noun before its particle
        self.assertEqual(self.found('\uff7a\uff7a\uff86\uff77\uff83', '\uff7a\uff7a'), ['\uff7a\uff7a'])                 # half-width katakana, as the full-width
        six = '6\u0e42\u0e21\u0e07\u0e41\u0e25\u0e49\u0e27'                                                     # "six o'clock already": a digit or a Latin word beside it
        for text, word in ((six, '\u0e42\u0e21\u0e07'), (six, '6'), ('\u0e44\u0e1bseven', 'seven'), ('\u0e44\u0e1bseven', '\u0e44\u0e1b')):
            self.assertEqual(len(self.found(text, word)), 1, (text, word))
        greeting, today = '\u0e2a\u0e27\u0e31\u0e2a\u0e14\u0e35', '\u0e27\u0e31\u0e19\u0e19\u0e35\u0e49'                       # Thai
        spot, = self.found(greeting + today + '\u0e15\u0e49\u0e2d\u0e07\u0e01\u0e32\u0e23\u0e2d\u0e30\u0e44\u0e23', today)
        self.assertTrue(today.endswith(spot), spot)                                     # a unit that is mostly the word before is not the word's
        self.assertEqual(len(self.found('\u1019\u1004\u103a\u1039\u1002\u101c\u102c\u1015\u102b\u1000\u1031\u102c\u1004\u103a\u1038', '\u1015\u102b')), 1)         # Myanmar

    def test_a_run_across_a_pause_is_stressed_on_both_sides(self):
        said, _ = planned('Go now, never again!', stress=['now, never'])
        for word in ('now', 'never'):
            self.assertGreater(said[place('Go now, never again!', word)[0]]['note'], 7, word)

    def test_a_stress_on_the_last_syllable_shares_it_with_the_ending(self):
        asked, told = (planned('Give it to me' + mark, stress=['me'])[0][-1] for mark in '?.')
        self.assertGreater(asked['to'], planned('Give it to me?')[0][-1]['to'] + 2)
        self.assertGreater(told['note'], 5)
        self.assertEqual(told['to'], planned('Give it to me.')[0][-1]['to'])
        for text, options in (('Give it to me...', {}), ('Give it to me,', {}), ('Give it to me?', {'question': 'level'})):       # up, and it stays there
            last = planned(text, stress=['me'], **options)[0][-1]
            self.assertGreater(last['note'], 8, text)
            self.assertEqual(last['to'], last['note'], text)

    def test_a_robot_that_moves_says_it_high_too(self):
        """A robot takes one step a syllable: where the word is the last, the step is the word's, not the ending's."""
        for text, word in (('Do it!', 'it'), ('Do it now.', 'it'), ('Do it?', 'it')):
            said = tops(text, {'kind': 'robot', 'range': 12}, stress=[word])
            self.assertEqual(max(said), said[place(text, word)[0]], text)
            self.assertGreater(max(said), sorted(said)[-2] + 3, text)

    def test_what_is_not_there_is_refused_by_name(self):
        self.assertIn("'Not' is not in the text", problems([line(self.TEXT, stress=['Not'])]))
        self.assertIn('stress[1]', problems([line(self.TEXT, stress=['not', 'never'])]))
        self.assertIn("'!' says nothing", problems([line(self.TEXT, stress=['!'])]))
        for wrong in ([], 'not', [''], [' '], [3], ['not'] * 17, None):
            self.assertIn('expected a list of 1 to 16 words', problems([line(self.TEXT, stress=wrong)]), wrong)
        self.assertEqual(problems([line(self.TEXT, stress=['not', 'touch'])]), '')

    def test_its_length_its_sound_and_its_table_plan_it_alike(self):
        plain, stressed = (proj([line('Do not go', **o)])['sounds'][0] for o in ({}, {'stress': ['not']}))
        layers = [s['layers'][0] for s in (plain, stressed)]
        longer = layers[1]['length'] - layers[0]['length']
        self.assertAlmostEqual(longer, 0.25 / 6, delta=0.005)                         # a quarter of a syllable at the voice's pace
        ends = [render.timing(s, 10 ** 6)['graphemes'][-1]['end'] / 48000 for s in (plain, stressed)]
        self.assertAlmostEqual(ends[1] - ends[0], longer, places=3)
        for layer, end in zip(layers, ends):                                          # the voice stops where the table says, and rings out
            x = np.abs(synth.layer_signal(layer, 7, 0))
            self.assertGreater(x[int(end * 48000) - 960:int(end * 48000)].max(), 0.05)
            self.assertLess(x[int(end * 48000) + 960:].max(), 0.05)


class AContour(unittest.TestCase):
    TEXT = 'We leave, all of us, at dawn.'

    def test_the_pitch_passes_its_numbers(self):
        """Spread evenly from the first syllable's start to the last one's end, pauses and all, with straight lines between them."""
        contour = [0, 6, -4, 8]
        _, x, events = sounding(self.TEXT, {'range': 5}, contour)
        said = [e for e in events if 'note' in e]
        at = np.linspace(said[0]['start'], said[-1]['end'], 4)
        for t, note in zip(at, contour):
            self.assertAlmostEqual(x[int(t * 1000)], note, delta=0.3)                 # a corner is rounded a little
        for a, b, t in zip(contour, contour[1:], (at[1:] + at[:-1]) / 2):
            self.assertAlmostEqual(x[int(t * 1000)], (a + b) / 2, delta=0.05)

    def test_a_line_of_one_syllable_has_the_whole_of_it(self):
        _, x, events = sounding('Go!', {'rate': 5}, [0, 6, 0])
        a, b = (int(events[0][k] * 1000) for k in ('start', 'end'))
        self.assertAlmostEqual(x[(a + b) // 2], 6, delta=0.6)
        self.assertLess(max(x[a], x[b]), 1)

    def test_one_number_is_a_level_line(self):
        self.assertEqual(set(np.round(sounding(self.TEXT, {}, [3.5])[1], 9)), {3.5})

    def test_a_robot_steps_along_it(self):
        _, x, events = sounding('ab cd ef', {'kind': 'robot', 'rate': 4}, [0, 12])
        said = [e for e in events if 'note' in e]
        steps = [x[int((e['start'] + e['end']) * 500)] for e in said]
        self.assertEqual(sorted(set(x)), steps)
        for e, step in zip(said, steps):
            self.assertAlmostEqual(step, 12 * (e['start'] + e['end']) / 2 / said[-1]['end'], places=6)

    def test_it_reaches_the_sound_and_the_emotion_still_moves_the_voice(self):
        """An octave between two contours is an octave in the rendered line; a happy voice says the same contour two semitones higher."""
        def pitch(**source):
            layer = proj([line('la la la la', **source)])['sounds'][0]['layers'][0]
            x = synth.layer_signal(layer, 3, 0)
            return f0_at(x, 0.55 * len(x) / 48000, lo=80, hi=900)
        low, high, happy = pitch(contour=[-6]), pitch(contour=[6]), pitch(contour=[-6], emotion='happy')
        self.assertAlmostEqual(12 * np.log2(high / low), 12, delta=0.3)
        self.assertAlmostEqual(12 * np.log2(happy / low), 2, delta=0.3)

    def test_what_a_contour_may_be(self):
        for wrong in ([], 5, [25], [-24.5], ['up'], [True], [0] * 33, None):
            self.assertIn('expected 1 to 32 numbers', problems([line(self.TEXT, contour=wrong)]), wrong)
        self.assertEqual(problems([line(self.TEXT, contour=[-24, 0, 24.0], emotion='sad')]), '')
        deep = {'mira': {'pitch': 60}}
        self.assertEqual(problems([line(self.TEXT, contour=[0, -11.9])], voices=deep), '')
        self.assertIn('takes this voice down to 15 Hz', problems([line(self.TEXT, contour=[0, -24])], voices=deep))        # pulses, not a voice
        self.assertIn('down to 28 Hz', problems([line(self.TEXT, contour=[0, -11], emotion='sad')], voices=deep))          # as the emotion moves it
        moved = lambda cents, **more: [dict(line(self.TEXT, contour=[0, -11.9]), vary={'pitch_cents': cents}, **more)]
        self.assertIn("takes this voice down to 15 Hz with its variants' pitch_cents", problems(moved(1200, variants=4), voices=deep))
        self.assertEqual((problems(moved(1200), voices=deep), problems(moved(8, variants=4), voices=deep)), ('', ''))      # the first keeps its pitch
        self.assertIn('cannot go with a contour', problems([line(self.TEXT, contour=[0], question='rise')]))
        self.assertIn('cannot go with a contour', problems([line(self.TEXT, contour=[0], stress=['all'])]))

    def test_the_helper_writes_what_it_is_given(self):
        """A question asked for beside a contour is refused, the usual one too, and not dropped on the way."""
        source = lambda **o: sfxkit.babble('mira', 'Go?', **o)['source']
        self.assertEqual(source(), {'type': 'babble', 'voice': 'mira', 'text': 'Go?'})
        self.assertEqual(source(contour=(0, 3), stress=('Go',), question='rise'),
                         {'type': 'babble', 'voice': 'mira', 'text': 'Go?', 'contour': [0, 3], 'stress': ['Go'], 'question': 'rise'})
        self.assertIn('cannot go with a contour', problems([dict(line('Go?'), layers=[sfxkit.babble('mira', 'Go?', contour=[0], question='rise')])]))
        self.assertEqual((source(stress='\u4e0d\u8981')['stress'], source(contour=6)['contour']), (['\u4e0d\u8981'], [6]))        # one alone is a list of one

    def test_it_takes_no_time(self):
        lengths = {proj([line(self.TEXT, **o)])['sounds'][0]['layers'][0]['length'] for o in ({}, {'contour': [9, -9]})}
        self.assertEqual(len(lengths), 1)


if __name__ == '__main__':
    unittest.main()
