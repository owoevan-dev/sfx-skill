"""Babble (babble.py): text in any script as units by the kind of each character, graphemes and their offsets as written, the syllables a dialect
draws, the prosody, the timing table in the master and in an export, and what the project format and the check do with a line."""
import json
import unicodedata
import unittest
from unittest import mock

import numpy as np

import helpers
from sfxlib import babble, check, export, ffmpeg, project, render, voice

RATE = 48000
LINES = {'你好！今天要買什麼？': 8, 'きゃりーぱみゅぱみゅ、ありがとう。': 11, '안녕하세요? 반갑습니다.': 10, 'Привет, как дела?': 5, 'Hello, world!': 4,
         'مرحبا بك': 3, 'Γεια σου κόσμε': 5}


SILENT = ('p', 't', 'k', 'f', 's', 'sh', 'h')          # the consonants with no sound of their own (references/voices.md)


def units(text):
    return [p['unit'] for p in babble.pieces(text)[1] if 'unit' in p]


def proj(sounds, voices=None, dialects=None, **extra):
    data = {'schema': 'sound-effects/1', 'title': 'babble', 'seed': 4, 'variants': 1,
            'voices': voices if voices is not None else {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 260, 'rate': 6}}, 'sounds': sounds}
    if dialects is not None:
        data['dialects'] = dialects
    return project.validate(dict(data, **extra))


def line(text, sid='hello', category='voice', **source):
    return {'id': sid, 'category': category, 'layers': [{'source': dict({'type': 'babble', 'voice': 'mira', 'text': text}, **source)}]}


def problems(*a, **k):
    try:
        proj(*a, **k)
    except project.ProjectError as error:
        return '\n'.join(error.errors)
    return ''


def onsets(x, floor_db=-40.0):
    """Times (s) where the level rises out of silence: the first millisecond above floor_db (against the peak) after at least 15 ms under it."""
    x = np.asarray(x, dtype=np.float64).reshape(len(x), -1).mean(axis=1)
    ms = len(x) // 48
    level = 20 * np.log10(np.sqrt(np.mean(x[:ms * 48].reshape(ms, 48) ** 2, axis=1)) + 1e-12)
    level -= level.max()
    found, quiet = [], 99
    for i, v in enumerate(level):
        if v > floor_db:
            if quiet >= 15:
                found.append(i / 1000.0)
            quiet = 0
        else:
            quiet += 1
    return found


class TheTextRule(unittest.TestCase):
    def test_units_in_seven_scripts(self):
        for text, count in LINES.items():
            self.assertEqual(len(units(text)), count, text)

    def test_small_kana_join_and_a_long_mark_lengthens(self):
        gs, ps = babble.pieces('きゃりー')
        unit = [p for p in ps if 'unit' in p]
        self.assertEqual([p['unit'] for p in unit], ['きゃ', 'り'])
        self.assertEqual(unit[1]['long'], 1)

    def test_a_word_of_letters_speaks_by_its_length(self):
        self.assertEqual(len(units('a')), 1)
        self.assertEqual(len(units('extraordinary')), 5)
        self.assertEqual(units("don't"), ['do', 'nt'])               # an apostrophe inside a word joins it: no pause, its letters counted
        self.assertEqual([p for p in babble.pieces("don't")[1] if 'unit' not in p], [])
        self.assertEqual([p for p in babble.pieces('Ո՞վ')[1] if 'unit' not in p], [])      # Armenian writes its ? over a vowel inside the word
        self.assertEqual(units('Hello hello HELLO'), ['he', 'llo'] * 3)    # a word sounds the same in any case

    def test_digits_spaces_marks_and_the_rest(self):
        gs, ps = babble.pieces('666 哈哈 🎉👍🏽 ok?!')
        kinds = [('unit' if 'unit' in p else 'gap' if 'gap' in p else 'pause') for p in ps]
        self.assertEqual(kinds, ['unit', 'unit', 'unit', 'gap', 'unit', 'unit', 'gap', 'unit', 'pause'])
        self.assertEqual([p['end'] for t in ('ok?!', 'ok,.', 'ok.,', 'ok,-') for p in babble.pieces(t)[1][1:]], [True, True, True, False])      # a run of marks is one pause, a
        self.assertTrue([p for p in ps if 'pause' in p][0]['end'])                                                                     # sentence's end where one of them ends one
        self.assertEqual(units('……'), [])
        self.assertEqual([babble.kind(c) for c in '…‥⋯︙︰'], ['end'] * 5)   # the ellipses, also in vertical text
        self.assertEqual(babble.kind('ⸯ'), 'letter')                                     # a vertical tilde is a modifier letter
        self.assertFalse(babble.sounding('…… !? 🎉'))
        self.assertTrue(babble.sounding('ok'))

    def test_graphemes_and_their_offsets_as_written(self):
        text = 'cafe\u0301!'
        gs = babble.graphemes(text)
        self.assertEqual(gs, ['c', 'a', 'f', 'e\u0301', '!'])
        self.assertEqual(babble.graphemes('🇯🇵👍🏽👨\u200d👩\u200d👧'), ['🇯🇵', '👍🏽', '👨\u200d👩\u200d👧'])
        v = voice.settings({'kind': 'human'})
        syl = babble.dialect_syllables(None, 'default')
        items, pieces, moved = babble.plan(text, v, 'default', syl)
        events, _ = voice.lay_out(items, moved)
        table = babble.table(text, pieces, items, events)
        bang = table['graphemes'][-1]
        self.assertEqual((bang['text'], bang['cp'], bang['u16']), ('!', [5, 6], [5, 6]))   # 4 after NFC; the table says 5
        emoji = babble.table('🎉a', *babble.plan('🎉a', v, 'default', syl)[1:2], *babble.plan('🎉a', v, 'default', syl)[:1],
                             voice.lay_out(babble.plan('🎉a', v, 'default', syl)[0], moved)[0])
        self.assertEqual([g['u16'] for g in emoji['graphemes']], [[0, 2], [2, 3]])

    def test_decomposed_hangul_is_a_block_a_character(self):
        """Hangul written as its letters (NFD, as some files hold it) is one grapheme a block, as the same text composed is."""
        composed = '\uc548\ub155\ud558\uc138\uc694'
        decomposed = unicodedata.normalize('NFD', composed)
        self.assertEqual(len(babble.graphemes(decomposed)), 5)
        self.assertEqual(units(decomposed), units(composed))
        self.assertEqual(babble.graphemes('\u1100\u1161\u11a8\u1100'), ['\u1100\u1161\u11a8', '\u1100'])   # LVT, then an L of its own

    def test_an_indic_conjunct_is_one_grapheme(self):
        """UAX #29's rule for conjuncts (GB9c): a consonant, a virama and a consonant of Devanagari, Bengali, Gujarati, Oriya, Telugu or
        Malayalam stay one character, so a table never reveals half of one and blips sound it once; Tamil's virama is not in the rule."""
        self.assertEqual(babble.graphemes('\u0915\u094d\u092f\u093e'), ['\u0915\u094d\u092f\u093e'])                    # Hindi kya
        self.assertEqual(babble.graphemes('\u0928\u092e\u0938\u094d\u0924\u0947'), ['\u0928', '\u092e', '\u0938\u094d\u0924\u0947'])   # namaste
        self.assertEqual(babble.graphemes('\u0995\u09cd\u09b7'), ['\u0995\u09cd\u09b7'])                                   # Bengali kssa
        self.assertEqual(babble.graphemes('\u0915\u093c\u094d\u0937'), ['\u0915\u093c\u094d\u0937'])                       # a nukta between
        self.assertEqual(babble.graphemes('\u0915\u094d\u200d\u0937'), ['\u0915\u094d\u200d\u0937'])                       # a half form, with ZWJ
        self.assertEqual(babble.graphemes('\u0b95\u0bcd\u0b95'), ['\u0b95\u0bcd', '\u0b95'])                               # Tamil splits there
        self.assertEqual(babble.graphemes('\u0915\u093e\u0915'), ['\u0915\u093e', '\u0915'])                               # a vowel sign ends it
        self.assertEqual(len([p for p in babble.pieces('\u0915\u094d\u092f\u093e', each=True)[1] if 'unit' in p]), 1)  # one blip
        joined = '\u0989\u09a6\u09cd\u200c\u09af\u09be\u09aa\u09a8\u09c7\u09b0'                  # Bengali, a non-joiner after a virama
        self.assertEqual(babble.graphemes(joined), ['\u0989', '\u09a6\u09cd\u200c', '\u09af\u09be', '\u09aa', '\u09a8\u09c7', '\u09b0'])
        self.assertEqual(len(units(joined)), 2)                                                  # one word of six letters

    def test_the_same_text_typed_two_ways_says_the_same(self):
        nfc, nfd = unicodedata.normalize('NFC', 'café déjà vu'), unicodedata.normalize('NFD', 'café déjà vu')
        self.assertNotEqual(nfc, nfd)
        self.assertEqual(units(nfc), units(nfd))

    def test_an_unknown_kind_of_character_is_silent_and_no_error(self):
        for text in ('☃ snow', '\ue000a', '\U0001F9FF!', 'a\u0000b', '\u200b\u200bok'):
            babble.pieces(text)


class TheDialect(unittest.TestCase):
    def test_the_default_dialect_is_soft_and_small(self):
        """The default made-up language: the soft consonants (sonorants), five vowels, 12 syllables (references/voices.md says why).
        A dialect's `syllables` stays an upper bound: one asking for more than its consonants and vowels make holds what they make."""
        self.assertEqual(babble.DEFAULT_DIALECT, {'consonants': 'soft', 'vowels': 'aeiou', 'syllables': 12})
        said = babble.dialect_syllables(None, 'default')
        self.assertEqual(len(said), 12)
        self.assertTrue(all(voice.parse(s)[0] in voice.SOFT for s in said), said)
        two = {'consonants': ['m'], 'vowels': 'ae', 'syllables': 24}
        self.assertEqual(sorted(babble.dialect_syllables(two, 'two')), ['ma', 'me'])
        self.assertEqual(problems([line('Hi there.')], dialects={'two': two}, voices={'mira': {'dialect': 'two'}}), '')
        self.assertEqual(len(babble.dialect_syllables({'syllables': 64}, 'many')), 30)            # the soft five-vowel pairs, all of them
        own = {'consonants': ['z'], 'vowels': 'u'}                                               # a project's own dialect named default
        p = project.validate({'schema': 'sound-effects/1', 'title': 'own default', 'seed': 1, 'dialects': {'default': own}, 'voices': {'mira': {}},
                              'sounds': [line('Hi there.'), {'id': 'bank', 'category': 'voice', 'bank': {'voice': 'mira'}}]})
        self.assertEqual(p['sounds'][0]['layers'][0]['source']['dialect'], {'name': 'default', 'syllables': ['zu']})
        self.assertEqual(p['sounds'][1]['bank']['syllables'], ['zu'])                            # what a voice that names none speaks
        old = {'consonants': 'all', 'vowels': 'aeiou', 'syllables': 24}                          # every consonant, written out: what it drew
        self.assertEqual(babble.dialect_syllables(old, 'default'), ['pi', 'va', 'hi', 'sho', 'se', 'te', 'ye', 've', 'fe', 'vi', 'ta', 'fo',
                                                                     'sha', 'wa', 'mo', 'yo', 'sa', 'bu', 'ru', 'ka', 'me', 'vu', 'ba', 'yi'])

    def test_a_dialect_draws_its_syllables_and_a_unit_always_says_the_same(self):
        soft = babble.dialect_syllables({'consonants': 'soft', 'vowels': 'ae', 'syllables': 5}, 'elvish')
        self.assertEqual(len(soft), 5)
        self.assertTrue(all(voice.parse(s)[0] in voice.SOFT and voice.parse(s)[1] in 'ae' for s in soft))
        self.assertEqual(soft, babble.dialect_syllables({'consonants': 'soft', 'vowels': 'ae', 'syllables': 5}, 'elvish'))
        self.assertNotEqual(soft, babble.dialect_syllables({'consonants': 'soft', 'vowels': 'ae', 'syllables': 5}, 'dwarvish'))
        syl = babble.dialect_syllables(None, 'default')
        self.assertEqual(babble.syllable_of('哈', 'default', syl), babble.syllable_of('哈', 'default', syl))

    def test_a_changed_character_changes_its_own_syllable_only(self):
        v = voice.settings({'kind': 'human'})
        syl = babble.dialect_syllables(None, 'default')
        a = [i.get('syllable') for i in babble.plan('今天要買什麼', v, 'default', syl)[0]]
        b = [i.get('syllable') for i in babble.plan('今天要賣什麼', v, 'default', syl)[0]]
        self.assertEqual(sum(x != y for x, y in zip(a, b)), 1 if babble.syllable_of('買', 'default', syl) != babble.syllable_of('賣', 'default', syl) else 0)
        self.assertEqual(len(a), len(b))


class TheProsody(unittest.TestCase):
    def test_a_question_rises_and_a_statement_falls(self):
        v = voice.settings({'kind': 'human', 'pitch': 150, 'range': 6})
        syl = babble.dialect_syllables(None, 'default')
        said, asked = (babble.plan(t, v, 'default', syl)[0] for t in ('Are you ready.', 'Are you ready?'))
        self.assertEqual([i.get('syllable') for i in said], [i.get('syllable') for i in asked])
        ends = lambda items: [i['to'] for i in items if 'syllable' in i]
        self.assertGreater(ends(asked)[-1], max(ends(asked)[:-1]))
        self.assertLess(ends(said)[-1], min(ends(said)[:-1]))
        flat = babble.plan('Are you ready?', v, 'default', syl, question='fall')[0]
        self.assertEqual(ends(flat), ends(said))
        level = [i for i in babble.plan('Are you ready?', v, 'default', syl, question='level')[0] if 'syllable' in i][-1]
        self.assertEqual(level['note'], level['to'])

    def test_a_short_question_rises_and_a_short_statement_falls(self):
        """In a phrase of one or two syllables too, whose accent stands right before its ending: the last syllable itself moves, by at least a
        quarter of the range, and a question ends above all of it, a statement under it."""
        v = voice.settings({'kind': 'human', 'pitch': 150, 'range': 6})
        syl = babble.dialect_syllables(None, 'default')
        for word in ('Really', 'Okay', 'Hello', 'Sure', '\u4f60\u597d', 'Yes yes', 'No', '\u8ab0'):
            moves = lambda text: [(i['note'], i['to']) for i in babble.plan(text, v, 'default', syl)[0] if 'syllable' in i]
            for ending in ('?', '\u2049\ufe0f', '!\u2049\ufe0f'):             # an exclamation question mark in its emoji spelling, alone and
                asked = moves(word + ending)                                # after a plain one: the strongest of the run, by its base
                self.assertGreaterEqual(asked[-1][1] - asked[-1][0], 0.25 * 6 - 1e-9, (word, ending))
                self.assertEqual(max(max(m) for m in asked), asked[-1][1], (word, ending))
            said = moves(word + '.')
            self.assertGreaterEqual(said[-1][0] - said[-1][1], 0.25 * 6 - 1e-9, word)
            self.assertEqual(min(min(m) for m in said), said[-1][1], word)

    def test_a_mark_that_opens_a_line_is_no_pause(self):
        """A quotation mark or a bracket before the first word adds no silence before the voice."""
        v = voice.settings({'kind': 'human', 'rate': 5})
        syl = babble.dialect_syllables(None, 'default')
        for text in ('\u201cGo!\u201d', '\u300c\u4f60\u597d\u300d', '(well) yes', '... right', ' hello', '  (hi)'):
            items, _, moved = babble.plan(text, v, 'default', syl)
            events, _ = voice.lay_out(items, moved)
            self.assertEqual(next(e['start'] for e in events if 'syllable' in e), 0.0, text)

    def test_the_measured_pitch_of_the_last_syllable(self):
        """On the rendered line, the last syllable of a question sits higher than the one before, of a statement lower."""
        from test_voice import f0_at
        v = voice.settings({'kind': 'human', 'pitch': 150, 'range': 8, 'rate': 4})
        syl = ['a', 'e', 'o']
        for text, rises in (('a b c d.', False), ('a b c d?', True)):
            items, pieces, moved = babble.plan(text, v, 'default', syl)
            events, _ = voice.lay_out(items, moved)
            x = voice.render({'items': items}, moved, 1)
            spoken = [e for e in events if 'syllable' in e]
            last, before = (f0_at(x, e['start'] + 0.6 * (e['end'] - e['start']), lo=60, hi=500) for e in (spoken[-1], spoken[-2]))
            self.assertEqual(last > before, rises, (text, last, before))

    def test_pauses_are_as_set_and_an_emotion_moves_the_voice(self):
        v = voice.settings({'kind': 'human', 'rate': 5})
        syl = babble.dialect_syllables(None, 'default')
        items, _, moved = babble.plan('ab, cd. ef', v, 'default', syl)
        events, _ = voice.lay_out(items, moved)
        pauses = [e['end'] - e['start'] for e in events if 'pause' in e]
        self.assertAlmostEqual(pauses[0], babble.PAUSE / 5)
        self.assertAlmostEqual(pauses[1], babble.END / 5)
        sad = babble.with_emotion(v, 'sad')
        self.assertLess(sad['rate'], v['rate'])
        self.assertLess(sad['pitch'], v['pitch'])
        self.assertGreater(babble.with_emotion(v, 'afraid')['pitch'], v['pitch'])
        planned = babble.plan('ab, cd', v, 'default', syl, emotion='sad')
        self.assertEqual(planned[2], sad)                                    # the line is spoken in the voice the emotion moved
        slow = [e['end'] - e['start'] for e in voice.lay_out(*planned[0::2])[0] if 'pause' in e]
        self.assertGreater(babble.EMOTIONS['sad']['pause'], 1.0)
        self.assertAlmostEqual(slow[0] * sad['rate'], babble.PAUSE * babble.EMOTIONS['sad']['pause'])     # longer in syllables too

    def test_the_syllable_before_a_phrase_end_is_longer(self):
        """A syllable lasts 0.92 to 1.08 of the voice's beat by its draw; the last of each phrase, before a comma or a full stop, 1.3 times that."""
        v = voice.settings({'kind': 'human', 'rate': 5})
        items = babble.plan('la la la la, la la la la la.', v, 'default', babble.dialect_syllables(None, 'default'))[0]
        spoken = [i for i in items if 'syllable' in i]
        last = [k for k, i in enumerate(items) if 'syllable' in i and (k + 1 == len(items) or 'pause' in items[k + 1] and items[k + 1]['pause'] != ' ')]
        self.assertEqual(len(last), 2)
        for k, item in enumerate(items):
            if 'syllable' in item:
                if k in last:
                    self.assertGreater(item['length'], 0.92 * voice.FINAL_LENGTHENING - 1e-9, k)
                else:
                    self.assertLess(item['length'], 1.08 + 1e-9, k)
        self.assertEqual(len(spoken), 9)


class TheTimingTable(unittest.TestCase):
    def render_line(self, name, text, start=0.0, variants=1, vary=None, dialects=None):
        folder = helpers.scratch(f'babble_{name}')
        layer = {'source': {'type': 'babble', 'voice': 'mira', 'text': text}, 'start': start}
        sound = {'id': 'hello', 'category': 'voice', 'variants': variants, 'layers': [layer]}
        if vary:
            sound['vary'] = vary
        p = proj([sound], dialects=dialects, voices={'mira': {'kind': 'human', 'size': 0.75, 'pitch': 260, 'rate': 5, 'dialect': 'plain',
                                                                 'breath': 0}})
        render.render(p, folder / 'r', page=False)
        return folder, json.loads((folder / 'r' / 'resolved.json').read_text(encoding='utf-8'))

    PLAIN = {'plain': {'consonants': [''], 'vowels': 'aeiou', 'syllables': 5}}       # vowels alone: each syllable sounds from its start

    def test_the_table_is_the_schedule_in_master_frames(self):
        folder, resolved = self.render_line('table', 'ka la, ma!', start=0.4, dialects=self.PLAIN)
        v = resolved['sounds'][0]['variants'][0]
        src = v['spec']['layers'][0]['source']
        items, _, moved = babble.plan(src['text'], src['settings'], 'plain', src['dialect']['syllables'])
        events, _ = voice.lay_out(items, moved)
        want = [int(round((0.4 + e['start']) * RATE)) for e in events if 'syllable' in e]
        self.assertEqual([s['start'] for s in v['timing']['syllables']], want)
        self.assertEqual([g['text'] for g in v['timing']['graphemes']], list('ka la, ma!'))
        self.assertTrue(all(g['end'] <= v['frames'] for g in v['timing']['graphemes']))

    def test_the_table_runs_in_text_order_and_every_start_is_in_the_file(self):
        """A game shows each character once the playback reaches its start, in the text's order: no character may start before the one before
        it, and every start lies on a frame the file has (a trailing pause the tidy ending cut still shows its marks by the last frame)."""
        for name, text in (('quote', 'He said, \u201cGo!\u201d'), ('brackets', '\u300c\u4f60\u597d\u300d\u4ed6\u8aaa\u3002'), ('dots', 'Wait...'),
                           ('mixed', 'Wait... (really?) yes.'), ('trimmed', 'Wait\u2026 ?'), ('wave', 'Bye \U0001f44b')):
            folder, resolved = self.render_line(name, text, dialects=self.PLAIN)
            v = resolved['sounds'][0]['variants'][0]
            starts = [g['start'] for g in v['timing']['graphemes']]
            self.assertEqual(starts, sorted(starts), (text, starts))
            graphemes = v['timing']['graphemes']
            words = babble.pieces(text)[1]
            silent = {i for p in words for i in p.get('silent', [])}
            for i, g in enumerate(graphemes):
                if i in silent and g['start'] >= v['frames'] - 1:
                    self.assertEqual(g['end'], g['start'], (text, 'a silent character at the end keeps a span of no length', g))
            for g, after in zip(graphemes, graphemes[1:]):
                if g['text'].isspace() and g['end'] > after['start'] and g['start'] == after['start']:
                    self.fail((text, 'a silent space keeps the span of what follows it', g, after))
            self.assertTrue(all(0 <= g['start'] < v['frames'] and g['start'] <= g['end'] <= v['frames'] for g in v['timing']['graphemes']), (text, v['timing']))

    def test_onsets_in_the_master_lie_within_ten_ms_of_the_table(self):
        """Syllables apart by silence (letters spaced, a dialect of bare vowels), from 0 and from 0.4 s, and in a stretched variant."""
        for name, start, variants, vary in (('apart', 0.0, 1, None), ('late', 0.4, 1, None), ('stretched', 0.0, 3, {'time_pct': 15})):
            folder, resolved = self.render_line(name, 'a b c d e f', start=start, variants=variants, vary=vary, dialects=self.PLAIN)
            from sfxlib import wav
            for v in resolved['sounds'][0]['variants']:
                x, _ = wav.read(folder / 'r' / v['file'])
                found = onsets(x)
                table = [s['start'] / RATE for s in v['timing']['syllables']]
                self.assertEqual(len(found), len(table), (name, v['n'], found, table))
                for got, want in zip(found, table):
                    self.assertLess(abs(got - want), 0.010, (name, v['n'], got, want))

    def test_a_voiceless_consonants_characters_show_with_its_vowel(self):
        """`p t k f s sh h` have no sound of their own, so the characters of their syllables start with the vowel: within ten ms of the sound in
        the master, from 0.4 s and in stretched variants, so that the text does not run ahead of the voice."""
        from sfxlib import wav
        for c in SILENT:
            folder, resolved = self.render_line(f'voiceless_{c}', 'a b c d', start=0.4, variants=2, vary={'time_pct': 15},
                                                dialects={'plain': {'consonants': [c], 'vowels': 'aeiou', 'syllables': 5}})
            for v in resolved['sounds'][0]['variants']:
                x, _ = wav.read(folder / 'r' / v['file'])
                found = onsets(x)
                table = [s['start'] / RATE for s in v['timing']['syllables']]
                self.assertEqual([g['start'] / RATE for g in v['timing']['graphemes'] if g['text'] != ' '], table, (c, v['n']))
                self.assertEqual(len(found), len(table), (c, v['n'], found, table))
                for got, want in zip(found, table):
                    self.assertLess(abs(got - want), 0.010, (c, v['n'], got, want))

    def test_only_a_silent_consonant_moves_its_characters(self):
        """A syllable's characters share the time from where it sounds to its end: from its vowel after a voiceless consonant, from its own
        start after any other consonant or none. Its end stays the schedule's."""
        text = 'one two three four five six seven eight nine ten eleven twelve thirteen, fourteen'
        syllables = babble.dialect_syllables({'consonants': 'all', 'vowels': 'ae', 'syllables': 36}, 'every')
        heard = set()
        for name in 'abcdefgh':                                               # a dialect's name draws its words' syllables
            items, pieces, moved = babble.plan(text, voice.settings({'kind': 'human', 'rate': 5}), name, syllables)
            events, _ = voice.lay_out(items, moved)
            table = babble.table(text, pieces, items, events)
            said = [(item, e) for item, e in zip(items, events) if 'syllable' in item]
            heard |= {e['consonant'] for _, e in said}
            for (item, e), row in zip(said, table['syllables'], strict=True):
                start, end = e['onset'] if e['consonant'] in SILENT else e['start'], e['end']
                self.assertEqual((row['start'], row['end']), (round(start * RATE), round(end * RATE)), (item, e))
                letters = [table['graphemes'][i] for i in pieces[1][item['_piece']]['graphemes']]
                for k, g in enumerate(letters):
                    self.assertAlmostEqual(g['start'], (start + (end - start) * k / len(letters)) * RATE, delta=1, msg=(item, e, letters))
                self.assertEqual(letters[-1]['end'], round(end * RATE), (item, e, letters))
        self.assertEqual(heard, set(voice.CONSONANTS))

    def test_a_mark_still_shows_with_the_character_it_showed_with(self):
        """What the schedule shows at a syllable's start (its first character, and the silent ones that show with it: an opening quotation mark,
        an emoji before the first word, the marks at the end of a pause) shows at its vowel after a voiceless consonant."""
        syllables = babble.dialect_syllables({'consonants': ['p'], 'vowels': 'a', 'syllables': 1}, 'p')
        for text, together in (('\u201cA', [0, 1]), ('\U0001f44b A', [0, 1, 2]), ('\u300c\u3042\u300d\u3044', [0, 1]), ('\u6211\U0001f642\u5011', [1, 2]),
                               ('So, \u201cGo!\u201d (Yes) ok', None)):
            items, pieces, moved = babble.plan(text, voice.settings({'kind': 'human', 'rate': 5}), 'p', syllables)
            events, _ = voice.lay_out(items, moved)
            with mock.patch.object(voice, 'VOICELESS', frozenset()):
                laid = [g['start'] for g in babble.table(text, pieces, items, events)['graphemes']]
            now = babble.table(text, pieces, items, events)['graphemes']
            vowel = {round(e['start'] * RATE): round(e['onset'] * RATE) for e in events if 'syllable' in e}
            for was, g in zip(laid, now, strict=True):
                if was in vowel:
                    self.assertEqual(g['start'], vowel[was], (text, g))
            if together:
                self.assertEqual(len({now[i]['start'] for i in together}), 1, (text, now))
            self.assertGreater(len([was for was in laid if was in vowel]), len(vowel), (text, 'a mark shows with a syllable'))

    def test_a_decoded_ogg_export_keeps_its_table_within_ten_ms(self):
        ff = helpers.ffmpeg_or_none()
        if ff is None:
            self.skipTest('no FFmpeg')
        folder, resolved = self.render_line('ogg', 'a b c d', dialects=self.PLAIN)
        try:
            manifest = export.export(folder / 'r', folder / 'x', 'godot', formats=('ogg',), ffmpeg=ff)
        except export.ExportError as error:
            self.skipTest(f'this FFmpeg does not make Ogg Vorbis: {error}')
        entry = manifest['sounds'][0]['files'][0]
        timing = json.loads((folder / 'x' / entry['timing']).read_text(encoding='utf-8'))
        y = export.decode(ff, folder / 'x' / entry['path'], 1)
        found = onsets(y)
        table = [s['start'] / RATE for s in timing['syllables']]
        self.assertEqual(len(found), len(table))
        for got, want in zip(found, table):
            self.assertLess(abs(got - want), 0.010, (got, want))
        for name, text in (('ogg_short', 'Hi!'), ('ogg_dots', 'a b...'), ('ogg_wave', 'Bye \U0001f44b')):
            folder, resolved = self.render_line(name, text, dialects=self.PLAIN)
            manifest = export.export(folder / 'r', folder / 'x', 'godot', formats=('ogg',), ffmpeg=ff)
            entry = manifest['sounds'][0]['files'][0]
            timing = json.loads((folder / 'x' / entry['timing']).read_text(encoding='utf-8'))
            frames = len(export.decode(ff, folder / 'x' / entry['path'], 1))
            master = {g['cp'][0]: g for g in resolved['sounds'][0]['variants'][0]['timing']['graphemes']}
            for g in timing['graphemes'] + timing['syllables']:              # inside the file the game decodes, not the master
                self.assertTrue(0 <= g['start'] < frames and g['end'] <= frames, (text, frames, g))
            for g in timing['graphemes']:
                if master[g['cp'][0]]['end'] == master[g['cp'][0]]['start']:
                    self.assertEqual(g['end'], g['start'], (text, 'an empty span stays empty', g))

    def test_a_table_moved_earlier_by_its_codec_starts_on_the_files_frames(self):
        """A measured shift that brings the sound a frame earlier leaves no start or end before frame 0, and no end before its start."""
        folder = helpers.scratch('babble_shift')
        path = folder / 'x.ogg'
        path.write_bytes(b'')
        table = {'graphemes': [{'text': '\u201c', 'cp': [0, 1], 'u16': [0, 1], 'start': 0, 'end': 0},
                               {'text': 'G', 'cp': [1, 2], 'u16': [1, 2], 'start': 0, 'end': 4800}],
                 'syllables': [{'syllable': 'ga', 'start': 0, 'end': 4800}]}
        rel = export._timing_file(path, table, -1000 / 48000, folder, 9600)
        moved = json.loads((folder / rel).read_text(encoding='utf-8'))
        for row in moved['graphemes'] + moved['syllables']:
            self.assertTrue(0 <= row['start'] <= row['end'] <= 9600, row)
        late = {'graphemes': [{'text': 'x', 'cp': [0, 1], 'u16': [0, 1], 'start': 12094, 'end': 12094}], 'syllables': []}
        rel = export._timing_file(path, late, 0.0, folder, 12007)          # an empty span past a shorter decode stays empty, on its last frame
        row = json.loads((folder / rel).read_text(encoding='utf-8'))['graphemes'][0]
        self.assertEqual([row['start'], row['end']], [12006, 12006])

    def test_a_godot_export_of_a_timed_line_makes_no_randomizer(self):
        folder, resolved = self.render_line('godot', 'ka la ma', variants=2, dialects=self.PLAIN)
        manifest = export.export(folder / 'r', folder / 'x', 'godot')
        self.assertFalse(list((folder / 'x' / 'sfx').glob('*.tres')))
        for entry in manifest['sounds'][0]['files']:
            self.assertTrue((folder / 'x' / entry['timing']).is_file())

    def test_unity_and_unreal_are_told_to_play_a_timed_lines_take_with_its_own_table(self):
        """A random container would play a take whose timing file the game does not know: the export says to play one with its own."""
        folder, resolved = self.render_line('engines', 'ka la ma', variants=2, dialects=self.PLAIN)
        for target in ('unity', 'unreal'):
            engine = export.export(folder / 'r', folder / f'x_{target}', target)['sounds'][0]['engine']
            self.assertNotIn('Random', engine.get('variants', ''), target)
            self.assertIn('timing file', engine.get('variants', ''), target)


class TheProjectFormat(unittest.TestCase):
    def test_a_babble_layer_gets_its_voice_dialect_and_length(self):
        p = proj([line('你好！今天要買什麼？', emotion='happy')], dialects={'han': {'consonants': 'soft', 'syllables': 8}},
                 voices={'mira': {'dialect': 'han'}})
        sound = p['sounds'][0]
        src = sound['layers'][0]['source']
        self.assertEqual(src['dialect']['name'], 'han')
        self.assertEqual(len(src['dialect']['syllables']), 8)
        self.assertGreater(sound['layers'][0]['length'], 1.0)
        self.assertEqual(sound['variants'], 1)                       # a voice line renders once unless it asks for more
        four = proj([line('hi'), {'id': 'tick', 'category': 'ui', 'layers': [{'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.1, 'pitch': 880}]}],
                    variants=4)
        self.assertEqual([s['variants'] for s in four['sounds']], [1, 4])  # where the project's other sounds render four
        self.assertEqual(sound['trim_db'], babble.EMOTIONS['happy']['trim_db'])

    def test_a_variant_moves_a_line_in_pitch_and_pace(self):
        from sfxlib import variants
        p = proj([dict(line('ka la ma'), variants=3, vary={'pitch_cents': 80, 'time_pct': 10})])
        sound = p['sounds'][0]
        for v in (1, 2):
            spec, drawn, _ = variants.spec_for(sound, p['seed'], v)
            src = spec['layers'][0]['source']
            self.assertAlmostEqual(src['cents'], drawn['pitch_cents'])
            self.assertAlmostEqual(src['time'], 1 + drawn['time_pct'] / 100)

    def test_what_a_line_may_be(self):
        self.assertIn('says nothing', problems([line('…… 🎉')]))
        self.assertIn("'zork' is not a voice", problems([line('hi', voice='zork')]))
        self.assertIn('emotion', problems([line('hi', emotion='bored')]))
        self.assertIn('question', problems([line('hi', question='up')]))
        self.assertIn("'elvish' is not a dialect", problems([line('hi')], voices={'mira': {'dialect': 'elvish'}}))
        self.assertIn('takes no Surge XT effects', problems([{'id': 'x', 'category': 'voice', 'layers': [
            {'source': {'type': 'babble', 'voice': 'mira', 'text': 'hi'}, 'surge_fx': {'effects': [{'type': 'ring_modulator'}]}}]}]))
        self.assertIn('speaks one line', problems([{'id': 'x', 'category': 'voice', 'layers': [
            {'source': {'type': 'babble', 'voice': 'mira', 'text': 'hi'}}, {'source': {'type': 'babble', 'voice': 'mira', 'text': 'yo'}}]}]))
        self.assertIn('a voice is not looped', problems([{'id': 'x', 'category': 'ambience', 'use': 'loop', 'loop': {'seconds': 4}, 'layers': [
            {'source': {'type': 'babble', 'voice': 'mira', 'text': 'hi'}, 'start': 0, 'length': 4}]}]))
        self.assertIn('at most 30 s', problems([line('今' * 240)]))
        slow = 'When the bell rings, take the old road through the forest and wait for me at the bridge.'
        one = dict(line(slow), vary={'time_pct': 20}, variants=1)
        rate = {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 260, 'rate': 1.5}}
        self.assertNotIn('30 s', problems([one], voices=rate))                           # the first variant keeps the written pace
        self.assertIn('with its variants', problems([dict(one, variants=2)], voices=rate))
        self.assertEqual(problems([line('Hello, world!', emotion='sad', question='level')]), '')


class TheCheck(unittest.TestCase):
    def test_a_voice_line_is_spared_the_flags_its_syllables_raise(self):
        folder = helpers.scratch('babble_check')
        text = 'kat pit tak kip ket pot tuk'                         # a dialect of stops: a burst in every syllable
        p = proj([line(text, sid='spoken'), line(text, sid='as_ui', category='ui')], dialects={'stops': {'consonants': ['p', 't', 'k'], 'syllables': 9}},
                 voices={'mira': {'dialect': 'stops'}})
        render.render(p, folder / 'r', page=False)
        flags = json.loads((folder / 'r' / 'check.json').read_text(encoding='utf-8'))['flags']
        self.assertEqual([f for f in flags if f['sound'] == 'spoken' and f['kind'] in check.SPARED['voice']], [])
        with mock.patch.object(check.artifacts, 'clicks', return_value=[0.2]):          # a click found in every file
            found = check.run(folder / 'r')['flags']
            with mock.patch.dict(check.SPARED, {'voice': ()}):
                unspared = check.run(folder / 'r')['flags']
        clicked = lambda flags: sorted({f['sound'] for f in flags if f['kind'] == 'click'})
        self.assertEqual(clicked(found), ['as_ui'])
        self.assertEqual(clicked(unspared), ['as_ui', 'spoken'])
        self.assertEqual(set(check.SPARED['voice']), {'click', 'buried_event', 'peak_at', 'variant_timing'})

    def test_a_voice_with_another_layer_has_its_clicks_found(self):
        """A stop's burst is a click by nature; a tone's or a recording's under the voice is not, so a voice sound that holds any layer but a
        voice's is spared no click."""
        folder = helpers.scratch('babble_check_mixed')
        tone = {'source': {'type': 'osc', 'wave': 'sine'}, 'pitch': 300.0, 'start': 0.0, 'length': 0.3, 'gain_db': -12.0}
        mixed = line('kat pit', sid='with_tone')
        mixed['layers'].append(tone)
        render.render(proj([line('kat pit', sid='spoken'), mixed]), folder / 'r', page=False)
        with mock.patch.object(check.artifacts, 'clicks', return_value=[0.2]):
            found = check.run(folder / 'r')['flags']
        self.assertEqual(sorted({f['sound'] for f in found if f['kind'] == 'click'}), ['with_tone'])


if __name__ == '__main__':
    unittest.main()
