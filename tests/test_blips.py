"""Blips (blips.py): one tone per character a reader sees, at the voice's pitch, timed as the text appears; the timing table in the master
and in the project format."""
import json
import unittest

import numpy as np

import helpers
from sfxlib import babble, blips, project, render, voice
from test_babble import onsets
from test_voice import f0_at

RATE = 48000


def proj(sounds, voices=None, **extra):
    return project.validate(dict({'schema': 'sound-effects/1', 'title': 'blips', 'seed': 4, 'variants': 1,
                                  'voices': voices if voices is not None else {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290, 'rate': 6}},
                                  'sounds': sounds}, **extra))


def line(text, sid='hello', **source):
    return {'id': sid, 'category': 'voice', 'layers': [{'source': dict({'type': 'blips', 'voice': 'mira', 'text': text}, **source)}]}


def problems(*a, **k):
    try:
        proj(*a, **k)
    except project.ProjectError as error:
        return '\n'.join(error.errors)
    return ''


class WhatSounds(unittest.TestCase):
    def tones(self, text):
        return [i['syllable'] for i in blips.plan(text, voice.settings({}))[0] if 'syllable' in i]

    def test_one_tone_a_character_a_reader_sees(self):
        self.assertEqual(self.tones('Hello, world!'), list('hello') + list('world'))
        self.assertEqual(self.tones('きゃりー'), ['きゃ', 'り'])             # a small kana joins, a long mark
        long = [i for i in blips.plan('りー', voice.settings({}))[0] if 'syllable' in i][0]      # lengthens, by 0.8 of a syllable's beat
        self.assertAlmostEqual(long['length'], babble.LETTERS_PER_UNIT * (1 + babble.LONG_FACTOR))
        self.assertEqual(self.tones('你好 66 \U0001f389'), ['你', '好', '6', '6'])        # digits sound, an emoji does not
        items = blips.plan("don't", voice.settings({}))[0]
        self.assertEqual([i.get('syllable', i.get('pause')) for i in items], ['d', 'o', 'n', ' ', 't'])     # an apostrophe: a silent beat
        self.assertFalse(blips.sounding('… !? \U0001f389'))
        for text in ('「你好」', ' (hi)'):                         # a mark or a space before the first character takes no time
            events, _ = blips.lay_out(*blips.plan(text, voice.settings({}))[0::2])
            self.assertEqual(next(e['start'] for e in events if 'syllable' in e), 0.0, text)

    def test_a_beat_and_the_pauses(self):
        """A beat is 1 / (rate x 2.5) s; a space one beat, a comma's pause 1.5 x 2.5 beats and a sentence's end 3 x 2.5, longer or shorter
        by the emotion."""
        v = voice.settings({'rate': 6})
        for emotion in ('neutral', 'sad'):
            items, _, moved = blips.plan('ab, c d.', v, emotion)
            events, _ = blips.lay_out(items, moved)
            beat = 1 / (moved['rate'] * babble.LETTERS_PER_UNIT)
            length = [e['end'] - e['start'] for e in events]
            kinds = [e.get('syllable', e.get('pause')) for e in events]
            self.assertEqual(kinds, ['a', 'b', ',', 'c', ' ', 'd', '.'])
            factor = babble.EMOTIONS[emotion]['pause']
            np.testing.assert_allclose(length, [beat, beat, 1.5 * 2.5 * beat * factor, beat, beat, beat, 3 * 2.5 * beat * factor])

    def test_a_character_always_sounds_the_same(self):
        v = voice.settings({'range': 6})
        notes = lambda text: {i['syllable']: i['note'] for i in blips.plan(text, v)[0] if 'syllable' in i}
        self.assertEqual(notes('cab')['a'], notes('a bad')['a'])
        self.assertTrue(all(abs(n) <= 6 / 4 + 1e-9 for n in notes('the quick brown fox').values()))
        self.assertGreater(len(set(notes('the quick brown fox').values())), 5)


class TheBeatOfACharacter(unittest.TestCase):
    def test_a_character_babble_says_as_a_syllable_takes_a_syllables_beat(self):
        """Babble says a Han character, a kana (with a small kana joined to it, or a small kana that has nothing before it), a Hangul block
        and the other wide characters of East Asian writing as one syllable each, so each of their tones takes a syllable's beat, 1 / rate,
        and a long mark adds 0.8 of it; a letter and a digit keep a letter's beat, 1 / (rate x 2.5)."""
        v = voice.settings({'rate': 8})
        letter, syllable = 1 / (8 * babble.LETTERS_PER_UNIT), 1 / 8
        events, _ = blips.lay_out(*blips.plan('ab漢きゃ한Ａ7', v)[0::2])
        tones = [(e['syllable'], e['end'] - e['start']) for e in events if 'syllable' in e]
        self.assertEqual([t for t, _ in tones], ['a', 'b', '漢', 'きゃ', '한', 'ａ', '7'])
        np.testing.assert_allclose([s for _, s in tones], [letter, letter, syllable, syllable, syllable, syllable, letter])
        for text, want in (('りー', syllable * (1 + babble.LONG_FACTOR)), ('ゃ', syllable)):
            tone = [e for e in blips.lay_out(*blips.plan(text, v)[0::2])[0] if 'syllable' in e][0]
            self.assertAlmostEqual(tone['end'] - tone['start'], want, msg=text)

    def test_a_line_lasts_about_as_long_in_blips_as_in_babble_in_any_script(self):
        """So a voice's blips take about as long over a line as its babble, in letters and in the scripts whose characters are syllables
        (babble's lines are a little longer: a phrase's last syllable is drawn out)."""
        for text in ('Welcome, traveller! A room for the night?', '一晚三十個銅幣，早餐另算。', 'やっほー！きらきら、見つけた！', '안녕하세요, 여행자님!',
                     '咖哩拌飯就應該要拌四十九號混泥土，尤其用哈利波特的魔杖來拌會更好'):
            p = proj([line(text, sid='blipped'), {'id': 'spoken', 'category': 'voice', 'layers': [
                {'source': {'type': 'babble', 'voice': 'mira', 'text': text}}]}])
            blipped, spoken = (s['layers'][0]['length'] for s in p['sounds'])
            self.assertTrue(0.8 < blipped / spoken < 1.1, (text, blipped, spoken))


class TheTones(unittest.TestCase):
    def test_each_tone_at_the_voice_pitch_and_a_variant_moves_it(self):
        v = voice.settings({'pitch': 330, 'range': 0, 'rate': 2})
        for cents in (0, 300):
            x = blips.render({'text': 'aaa', 'cents': cents}, v)
            events, _ = blips.lay_out(*blips.plan('aaa', v)[0::2])
            for e in events:
                got = f0_at(x, e['start'] + 0.3 * (e['end'] - e['start']), lo=150, hi=900, span=0.03)
                self.assertAlmostEqual(12 * np.log2(got / (330 * 2 ** (cents / 1200))), 0.0, delta=0.3)

    def test_a_tones_span_is_the_tone_and_at_most_120_ms(self):
        """In the table a tone (and the character it sounds) lasts as long as the tone sounds, not its whole beat; and a tone lasts at most
        120 ms, also in a variant stretched past it."""
        v = voice.settings({'rate': 6})
        items, pieces, moved = blips.plan('ab', v)
        table = blips.timing_table({'text': 'ab'}, v)
        beat = 1 / (moved['rate'] * babble.LETTERS_PER_UNIT)
        for row in table['syllables'] + table['graphemes']:
            self.assertAlmostEqual(row['end'] - row['start'], round(blips.TONE_SHARE * beat * RATE), delta=1, msg=row)
        slow = voice.settings({'rate': 2, 'pitch': 300, 'range': 0})
        for time in (1.0, 1.35):
            x = blips.render({'text': 'a', 'time': time}, slow)
            sounding = np.flatnonzero(np.abs(x) > 1e-6)
            self.assertLessEqual((sounding[-1] - sounding[0] + 1) / RATE, blips.TONE_MAX_S + 0.001, time)
            row = blips.timing_table({'text': 'a', 'time': time}, slow)['syllables'][0]
            self.assertLessEqual((row['end'] - row['start']) / RATE, blips.TONE_MAX_S + 0.001, time)

    def test_tones_are_apart_and_the_line_ends_silent(self):
        """A tone sounds 60 % of its beat, at most 120 ms, then silence until the next; the file ends at exactly 0."""
        v = voice.settings({'rate': 6})
        x = blips.render({'text': 'abc'}, v)
        events, _ = blips.lay_out(*blips.plan('abc', v)[0::2])
        for e in events:
            a, b = int(round(e['start'] * RATE)), int(round(e['end'] * RATE))
            on = int(round(min(blips.TONE_SHARE * (e['end'] - e['start']), blips.TONE_MAX_S) * RATE))
            self.assertGreater(float(np.max(np.abs(x[a:a + on]))), 0.5)
            self.assertTrue(np.all(x[a + on + 2:b] == 0))
        self.assertEqual(float(x[-1]), 0.0)
        self.assertTrue(np.array_equal(blips.render({'text': 'abc'}, v, n=4000), x[:4000]))
        for e in events:                                  # each tone falls to nothing at its end, so it stops without a click
            a = int(round(e['start'] * RATE))
            on = int(round(min(blips.TONE_SHARE * (e['end'] - e['start']), blips.TONE_MAX_S) * RATE))
            tone = x[a:a + on]
            self.assertLess(float(np.max(np.abs(tone[-24:]))), 0.05 * float(np.max(np.abs(tone))))


class AtTheFastestPace(unittest.TestCase):
    def test_each_tone_and_its_silence_in_its_own_beat(self):
        """At each kind's default pace under its quickest emotion, and in a variant squeezed to half its time, each tone starts with its beat,
        sounds through its share and the rest of the beat is silent: the tones stay apart (measured in the signal, not by an onset count).
        The beat is worked out here, not taken from the scheduler: the voice's rate moved by the emotion, 2.5 letters a syllable, the
        variant's time; a tone 60 % of it, at most 120 ms."""
        quickest = max(babble.EMOTIONS, key=lambda e: babble.EMOTIONS[e]['rate'])
        for kind in voice.KINDS:
            v = voice.settings({'kind': kind})
            for time in (1.0, 0.5):
                beat = time / (v['rate'] * babble.EMOTIONS[quickest]['rate'] * 2.5)
                on_s = min(0.6 * beat, 0.12)
                source = {'text': 'abcdef', 'emotion': quickest, 'time': time}
                x = blips.render(source, v)
                items, _, moved = blips.plan('abcdef', v, quickest)
                events, _ = blips.lay_out(items, moved, time)
                tones = [e for e in events if 'syllable' in e]
                self.assertEqual(len(tones), 6, (kind, time))
                for k, e in enumerate(tones):
                    self.assertAlmostEqual(e['start'], k * beat, places=9, msg=(kind, time, k))
                    self.assertAlmostEqual(e['end'] - e['start'], beat, places=9, msg=(kind, time, k))
                    self.assertAlmostEqual(blips.tone_seconds(e), on_s, places=9, msg=(kind, time, k))
                    a, b, on = int(round(e['start'] * RATE)), int(round(e['end'] * RATE)), int(round(on_s * RATE))
                    loud = np.flatnonzero(np.abs(x[a:b]) > 0.05)
                    self.assertTrue(loud.size and loud[0] <= int(0.001 * RATE), (kind, time, k))          # it starts with its beat
                    faded = np.flatnonzero(np.abs(x[a:b]) > 0.01)
                    self.assertTrue(int(0.85 * on) <= faded[-1] <= on, (kind, time, k, faded[-1], on))   # and fades where the table ends it
                    self.assertLess(float(np.max(np.abs(x[a + int(0.92 * on):a + on]))), 0.5, (kind, time, k))  # falling, not cut off
                    for part in np.array_split(x[a + int(0.002 * RATE):a + int(0.6 * on)], 3):       # risen, and before its fall
                        self.assertGreater(float(np.max(np.abs(part))), 0.3, (kind, time, k))
                    self.assertTrue(b - (a + on) > 0 and np.all(x[a + on:b] == 0), (kind, time, k))          # from the frame after it


class TheTimingTable(unittest.TestCase):
    def test_each_tone_starts_where_synthesis_places_it(self):
        """Synthesis places the layer at its start rounded to a frame and each tone at its own time rounded to a frame within it, for as many
        frames as its own length rounds to: the table says the same frames for each tone's start and end, also from a start between frames
        (0.01234 s, where the two times summed and then rounded fall a frame later) and for a whisper's tones."""
        for kind in ({}, {'kind': 'whisper'}):
            v = voice.settings(kind)
            for start in (0.0, 0.01234, 0.5):
                source = {'text': 'abcdef'}
                table = blips.timing_table(source, v, start_s=start)
                items, _, moved = blips.plan('abcdef', v)
                events, _ = blips.lay_out(items, moved)
                tones = [e for e in events if 'syllable' in e]
                placed = [int(round(start * RATE)) + int(round(e['start'] * RATE)) for e in tones]
                ends = [p + max(int(round(blips.tone_seconds(e) * RATE)), 8) for p, e in zip(placed, tones)]
                self.assertEqual([(s['start'], s['end']) for s in table['syllables']], list(zip(placed, ends)), (kind, start))
                self.assertEqual([(g['start'], g['end']) for g in table['graphemes']], list(zip(placed, ends)), (kind, start))

    @classmethod
    def setUpClass(cls):
        cls.folder = helpers.scratch('blips_timing')
        sounds = [dict(line('Hi, you there.', sid='plain')),
                  {'id': 'late', 'category': 'voice', 'variants': 2, 'vary': {'time_pct': 20},
                   'layers': [{'source': {'type': 'blips', 'voice': 'mira', 'text': 'One two'}, 'start': 0.4}]}]
        cls.p = proj(sounds)
        render.render(cls.p, cls.folder / 'r', page=False)
        cls.resolved = json.loads((cls.folder / 'r' / 'resolved.json').read_text(encoding='utf-8'))

    def test_the_table_is_the_schedule_in_master_frames(self):
        from sfxlib import variants
        for s, sound in zip(self.resolved['sounds'], self.p['sounds']):
            for v in s['variants']:
                spec = variants.spec_for(sound, self.p['seed'], v['n'] - 1)[0]
                layer = spec['layers'][0]
                want = blips.timing_table(layer['source'], layer['source']['settings'], float(layer.get('start', 0.0)), frames=v['frames'])
                self.assertEqual(v['timing'], json.loads(json.dumps(want, ensure_ascii=False)))
                self.assertEqual(len(v['timing']['graphemes']), len(babble.graphemes(layer['source']['text'])))

    def test_onsets_in_the_master_lie_within_ten_ms_of_the_table(self):
        from sfxlib import wav
        for s in self.resolved['sounds']:
            for v in s['variants']:
                x, _ = wav.read(self.folder / 'r' / v['file'])
                found = onsets(x, floor_db=-40.0)
                starts = [t['start'] / RATE for t in v['timing']['syllables']]
                self.assertEqual(len(found), len(starts), (s['id'], found, starts))
                for a, b in zip(found, starts):
                    self.assertLess(abs(a - b), 0.010, (s['id'], a, b))


class TheProjectFormat(unittest.TestCase):
    def test_a_blips_layer_gets_its_voice_and_length(self):
        p = proj([line('Hello!', emotion='happy')])
        layer = p['sounds'][0]['layers'][0]
        settings = voice.settings({'kind': 'human', 'size': 0.75, 'pitch': 290, 'rate': 6})
        self.assertEqual(layer['source']['settings'], settings)
        self.assertAlmostEqual(layer['length'], blips.duration('Hello!', settings, 'happy'), places=5)
        self.assertEqual(p['sounds'][0]['trim_db'], babble.EMOTIONS['happy']['trim_db'])

    def test_a_variant_moves_its_pitch_and_pace(self):
        from sfxlib import synth, variants
        p = proj([dict(line('Hello'), variants=3, vary={'pitch_cents': 80, 'time_pct': 10})])
        sound = p['sounds'][0]
        first = variants.spec_for(sound, p['seed'], 0)[0]['layers'][0]
        for v in (1, 2):
            spec, drawn, _ = variants.spec_for(sound, p['seed'], v)
            layer = spec['layers'][0]
            self.assertAlmostEqual(layer['source']['cents'], drawn['pitch_cents'])
            self.assertAlmostEqual(layer['source']['time'], 1 + drawn['time_pct'] / 100)
            self.assertAlmostEqual(layer['length'], first['length'] * layer['source']['time'])
            self.assertEqual(len(synth.layer_signal(layer, 1, 0)), int(round(layer['length'] * RATE)))

    def test_what_a_blips_line_may_be(self):
        self.assertIn('nothing to sound', problems([line('… \U0001f389')]))
        self.assertIn("'zork' is not a voice", problems([line('hi', voice='zork')]))
        self.assertIn('wave', problems([line('hi', wave='buzz')]))
        self.assertIn('emotion', problems([line('hi', emotion='bored')]))
        self.assertIn('question', problems([line('hi', question='rise')]))                      # blips have no question
        self.assertIn('takes no Surge XT effects', problems([{'id': 'x', 'category': 'voice', 'layers': [
            {'source': {'type': 'blips', 'voice': 'mira', 'text': 'hi'}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}]}]))
        self.assertIn('speaks one line', problems([{'id': 'x', 'category': 'voice', 'layers': [
            {'source': {'type': 'blips', 'voice': 'mira', 'text': 'hi'}}, {'source': {'type': 'babble', 'voice': 'mira', 'text': 'yo'}}]}]))
        self.assertIn('a voice is not looped', problems([{'id': 'x', 'category': 'ambience', 'use': 'loop', 'loop': {'seconds': 4}, 'layers': [
            {'source': {'type': 'blips', 'voice': 'mira', 'text': 'hi'}, 'start': 0, 'length': 4}]}]))
        self.assertIn('at most 30 s', problems([line('a' * 600)]))
        self.assertEqual(problems([line('Hello, world!', wave='triangle', emotion='sad')]), '')


if __name__ == '__main__':
    unittest.main()
