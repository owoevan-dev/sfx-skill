"""Recorded sample layers: importing sounds a person has (a folder or a zip; the licence read from its files or named
by the person, refused when unknown, contradicted or forbidding adaptations; safe extraction; duplicates; the index),
finding files, and playing them as layers (rate, channels, offset, reverse, pitch, takes per variant), with the
licence checked again at render and the recordings, and what their licences ask, named in the render's records."""
import contextlib
import hashlib
import io
import json
import os
import re
import struct
import subprocess
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np

import helpers
import sfx
from sfxlib import folder as places
from sfxlib import licences, listen, project, render, samples, shelf, synth, variants, wav
from sfxlib.cli import library as library_cli

RATE = 48000
FFMPEG = helpers.ffmpeg_or_none()
CC0_TEXT = ('Sound pack (1.0)\n\nLicense: Creative Commons Zero (CC0)\n'
            'http://creativecommons.org/publicdomain/zero/1.0/\nFree to use in any project.\n')
BY_TEXT = 'These sounds are licensed under CC BY 4.0: https://creativecommons.org/licenses/by/4.0/\n'
ND_TEXT = 'Licence: https://creativecommons.org/licenses/by-nd/4.0/\n'


def tone(freq, seconds, rate=44100, channels=2, amp=0.5, right=1.0):
    t = np.arange(int(seconds * rate)) / rate
    x = amp * np.sin(2 * np.pi * freq * t) * np.exp(-3 * t)
    if channels == 1:
        return x[:, None]
    return np.stack([x, right * x], axis=1)


def wav_bytes(x, rate=44100):
    return wav.encode(x, rate=rate, bits=24, dither=False)


def pack_members(licence_text=CC0_TEXT, extra=None):
    members = {'Audio/woodKnock_light_000.wav': wav_bytes(tone(600, 0.3)),
               'Audio/woodKnock_light_001.wav': wav_bytes(tone(500, 0.3)),
               'Audio/footstep wood (1).wav': wav_bytes(tone(300, 0.2, channels=1)),
               'Shop.url': b'[InternetShortcut]\r\nURL=https://example.invalid/\r\n',
               'Audio/desktop.ini': b'[.ShellClassInfo]\r\n',
               '__MACOSX/Audio/._woodKnock_light_000.wav': b'\x00\x05\x16\x07'}
    if licence_text is not None:
        members['License.txt'] = licence_text.encode('utf-8')
    members.update(extra or {})
    return members


def as_folder(folder, members):
    folder.mkdir(parents=True, exist_ok=True)
    for name, data in members.items():
        p = folder / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    return folder


def as_zip(path, members):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as z:
        for name, data in members.items():
            z.writestr(name, data)
    path.write_bytes(buf.getvalue())
    return path


def dominant_hz(x):
    x = np.asarray(x, dtype=np.float64)
    x = x[:, 0] if x.ndim == 2 else x
    spectrum = np.abs(np.fft.rfft(x * np.hanning(len(x))))
    return float(np.fft.rfftfreq(len(x), 1 / RATE)[int(np.argmax(spectrum))])


class Texts(unittest.TestCase):
    def test_a_text_in_utf_16_without_a_mark_is_read_the_right_way_round(self):
        """By its first character alone: a list or a licence that begins with one of Chinese was read backwards."""
        for text in ('door=ui.open, by A. Recordist', '\u9580=ui.open\ncoin=retro.coin', '\u7b2c\u4e00\u9580 by A. Recordist, CC BY 4.0'):
            for coded in ('utf-16-be', 'utf-16-le', 'utf-16', 'utf-8', 'utf-8-sig'):
                self.assertEqual(samples.text_of(text.encode(coded)), text, coded)


class Licences(unittest.TestCase):
    def test_names_urls_and_conditions(self):
        self.assertEqual(licences.detect(CC0_TEXT)[0][0], 'CC0-1.0')
        self.assertEqual(licences.detect(BY_TEXT)[0][0], 'CC-BY-4.0')
        self.assertEqual(licences.detect('Attribution-NonCommercial 4.0 International')[0][0], 'CC-BY-NC-4.0')
        self.assertEqual(licences.detect('see creativecommons.org/licenses/by-nc-sa/3.0/')[0][0], 'CC-BY-NC-SA-3.0')
        self.assertEqual(licences.detect('Thanks for downloading!'), [])
        for copied in ('CC\u2011BY\u2011NC\u20114.0', 'CC\u00a0BY\u2010NC\u00a04.0', 'CC BY\u2013NC 4.0', 'CC-BY\u200b-NC-4.0', '\uff23\uff23\uff0d\uff22\uff39\uff0d\uff2e\uff23\uff0d\uff14\uff0e\uff10'):          # from a web page or a PDF, with its hyphens and spaces
            self.assertEqual((licences.detect(copied)[:1] or [('', '')])[0][0], 'CC-BY-NC-4.0', ascii(copied))
            self.assertEqual(licences.normalize(copied), 'CC-BY-NC-4.0', ascii(copied))
        for said in (licences.detect('\u6388\u6b0a\uff1aCC\u2011BY\u20114.0'), licences.doubts('\u6388\u6b0a\uff1anon\u2011commercial')):          # and the line is shown as it was written
            self.assertEqual([(kind, line.startswith('\u6388\u6b0a\uff1a')) for kind, line in said], [('CC-BY-4.0' if 'BY' in said[0][1] else 'non-commercial', True)])
        for named, expected in (('cc0', 'CC0-1.0'), ('CC BY 4.0', 'CC-BY-4.0'), ('cc-by-sa-4', 'CC-BY-SA-4.0'),
                                ('own', 'own'), ('Public Domain', 'public domain'), ('nonsense', None)):
            self.assertEqual(licences.normalize(named), expected, named)
        self.assertEqual(licences.conditions('CC0-1.0'), [])
        self.assertEqual(licences.conditions('CC-BY-SA-4.0'), ['attribution', 'share-alike'])
        self.assertFalse(licences.usable('CC-BY-ND-4.0')[0])
        self.assertTrue(licences.usable('CC-BY-NC-4.0')[0])

    def test_the_note_says_no_credit_or_gives_the_credits(self):
        free = [{'file': 'a', 'licence': 'CC0-1.0', 'conditions': []}]
        self.assertIn('no credit', licences.note(free))
        bound = free + [{'file': 'b', 'recording': 'Door slam', 'author': 'someone', 'licence': 'CC-BY-4.0',
                         'conditions': ['attribution'], 'page': 'https://example.invalid/b'}]
        text = licences.note(bound)
        self.assertIn('attribution', text)
        self.assertIn('"Door slam" by someone (https://example.invalid/b), CC-BY-4.0', text)


class Import(unittest.TestCase):
    def setUp(self):
        self.folder = helpers.scratch(f'samples_{self._testMethodName}')
        self.library = self.folder / 'library'

    def finished_game(self, rows, at='game', hz=200):
        """A game's folder of sounds with the record that `make` and `fit` keep beside it."""
        game = self.folder / at
        as_folder(game / 'sounds', {name: wav_bytes(tone(hz + 90 * i, 0.3)) for i, name in enumerate(rows)})
        every = {'asked': 'as it was', 'values': {}, 'seconds': 0.3, 'level': -18.0, 'gain_db': 0.0, 'rate': 44100, 'channels': 2, 'bits': 24, 'loop': False}
        rows = {name: {**row, **every, 'sha256': hashlib.sha256((game / 'sounds' / name).read_bytes()).hexdigest()} for name, row in rows.items()}
        (game / 'sounds.origin.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'sounds': rows}), encoding='utf-8')
        return game

    @staticmethod
    def held(name):
        """`Path.read_bytes`, but for files of one name, which it may not read; `asked`: whether it was."""
        real = Path.read_bytes

        def read(path):
            if path.name == name:
                read.asked = True
                raise PermissionError(13, 'Permission denied', str(path))
            return real(path)
        read.asked = False
        return read

    def credits(self, name, library=None):
        """{a sound of a pack: (its licence, whom it credits, by what it is called)} as whoever uses it next gets it."""
        held = samples.Library(library or self.library)
        rows = {file: held.provenance(pack, file) for pack, file in held.files if pack == name}
        return {file: (rec['licence'], rec['author'], rec.get('recording')) for file, rec in rows.items()}

    def by(self, who, **more):
        return {'made': 'clip', 'clip': f'oak/{who}', 'licence': 'CC-BY-4.0', 'author': who, 'recording': f'{who} knocks', **more}

    def test_a_finished_games_sounds_keep_whom_to_credit(self):
        """Taken into the library for the next game, they had one licence and one maker between them: a coin that a recipe made was credited to whoever had recorded the chest."""
        game = self.finished_game({'chest.wav': {**self.by('A. Maker'), 'recording': 'oak chest', 'page': 'https://example.invalid/chest'}, 'gate.wav': {'made': 'recipe', 'recipe': 'impact.wood_knock'}})
        zipped = as_zip(self.folder / 'game.zip', {p.relative_to(game).as_posix(): p.read_bytes() for p in game.rglob('*') if p.is_file()})
        chest = {'chest': ('CC-BY-4.0', 'A. Maker', 'oak chest')}
        for source in (game / 'sounds', game, zipped):
            library = self.folder / f'library_{source.name}'
            with self.subTest(source.name):
                known = self.folder / f'known_{source.name}'                                              # whose each is stands there: nobody is to be asked
                r = samples.add(source, known, pack='mine')
                self.assertEqual((r['licence'], r['licence_status'], self.credits('mine', known)), ('own', 'made with this skill', {**chest, 'gate': ('own', '', 'gate')}))
                with self.assertRaisesRegex(samples.SampleError, r'asks for credit, here for (?:sounds/)?gate\.wav: '):
                    samples.add(source, library, licence='CC-BY-4.0')
                self.assertFalse((library / 'index.json').exists())
                r = samples.add(source, library, licence='own', pack='mine')
                self.assertEqual((r['added'], r['licence'], r['licence_status']), (2, 'own', 'named by the person'))
                self.assertEqual([line.rpartition('/')[2] for line in r['kept']], ['chest.wav, by A. Maker, "oak chest": CC-BY-4.0'])
                self.assertEqual(self.credits('mine', library), {**chest, 'gate': ('own', '', 'gate')})
                self.assertEqual(samples.Library(library).provenance('mine', 'chest')['page'], 'https://example.invalid/chest')
                self.assertEqual({f['file']: f['conditions'] for f in samples.load_index(library)['files']}, {'chest': ['attribution'], 'gate': []})
        for named, who in (('CC-BY-4.0', 'Somebody Else'), ('own', '')):                                     # however the others came to their licence, and whatever is held to
            samples.add(game / 'sounds', self.folder / f'held_to_{named}', licence=named, author=who, confirm_licence=True, pack='sounds')
            self.assertEqual(self.credits('sounds', self.folder / f'held_to_{named}'), {**chest, 'gate': (named, who, 'gate')})

    def test_what_a_recipe_made_is_not_by_somebody_the_record_credits(self):
        """--author "Ann, Ben" was what the import had asked for: every sound of the game was then by both."""
        game = self.finished_game({'a.wav': self.by('Ann'), 'b.wav': self.by('Ben'), 'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}, 'mix.wav': {
            'made': 'clip', 'clip': 'coin.wav + x/1', 'parts': [{'clip': 'coin.wav', 'origin': {'made': 'recipe', 'by': 'synthesized by sound-effects 0.6.0'}}, {'clip': 'x/1', 'licence': 'CC0-1.0', 'author': 'Cas'}]}})
        for who in ('Ann', 'ann and Ben', 'Dee, Ben'):
            with self.subTest(who), self.assertRaisesRegex(samples.SampleError, r'leave them out of --author.* coin\.wav.*(?:Ann|Ben)'):
                samples.add(game / 'sounds', self.library, licence='CC-BY-4.0', author=who)
        for who in ('Dee', 'Anna'):                                                                           # who is somebody else
            samples.add(game / 'sounds', self.folder / f'library_{who}', licence='CC-BY-4.0', author=who, pack='sounds')
            self.assertEqual({name: one[:2] for name, one in self.credits('sounds', self.folder / f'library_{who}').items()}, {
                'a': ('CC-BY-4.0', 'Ann'), 'b': ('CC-BY-4.0', 'Ben'), 'coin': ('CC-BY-4.0', who), 'mix': ('CC-BY-4.0', who)})

    def test_one_that_nobody_has_named_may_be_theirs_too(self):
        game = self.finished_game({'a.wav': self.by('Ann'), 'found.wav': {'made': 'clip', 'clip': 'found.wav'}})
        with self.assertRaisesRegex(samples.SampleError, r'(?s)--licence is for the other 1\n  .*a\.wav, by Ann, "Ann knocks": CC-BY-4\.0'):
            samples.add(game / 'sounds', self.library, pack='sounds')
        samples.add(game / 'sounds', self.library, licence='CC-BY-4.0', author='Ann', pack='sounds')
        self.assertEqual(self.credits('sounds'), {'a': ('CC-BY-4.0', 'Ann', 'Ann knocks'), 'found': ('CC-BY-4.0', 'Ann', 'found')})

    def test_each_of_two_makers_keeps_their_own(self):
        game = self.finished_game({f'{who}.wav': self.by(who) for who in ('Ann', 'Ben')})
        for i, (licence, author) in enumerate((('CC-BY-4.0', 'Ann, Ben'), ('CC-BY-4.0', 'Ann'), ('CC-BY-4.0', None), ('own', None), ('other', None))):
            with self.subTest(f'{licence} {author}'):
                samples.add(game / 'sounds', self.folder / f'library{i}', licence=licence, author=author, pack='p')
                self.assertEqual(self.credits('p', self.folder / f'library{i}'), {who: ('CC-BY-4.0', who, f'{who} knocks') for who in ('Ann', 'Ben')})
                again = samples.add(game / 'sounds', self.folder / f'library{i}', licence='own', pack='again')
                self.assertEqual((again['added'], again['duplicates'], again['skipped']), (0, 2, []))             # the same sounds on the same terms
                self.assertIn('"Ann knocks" by Ann, CC-BY-4.0', licences.credit(samples.Library(self.folder / f'library{i}').provenance('p', 'Ann')))

    def test_a_pack_that_is_there_lends_nobodys_name(self):
        """Into a pack of Ann's under other terms went a sound of Ben's, and was Ann's from then on."""
        for licence in ('other', 'CC0-1.0', 'own'):
            library = self.folder / f'library_{licence}'
            samples.add(as_folder(self.folder / f'first_{licence}', {'x.wav': wav_bytes(tone(150, 0.2))}), library, licence=licence, author='Ann', page='https://example.invalid/ann', pack='sounds')
            game = self.finished_game({'latch.wav': self.by('Ben', licence='other'), 'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}, 'found.wav': {'made': 'clip', 'clip': 'found.wav'}})
            samples.add(game / 'sounds', library, licence=licence, pack='sounds')
            with self.subTest(licence):
                self.assertEqual(self.credits('sounds', library), {'x': (licence, 'Ann', 'x'), 'latch': ('other', 'Ben', 'Ben knocks'), 'coin': (licence, '', 'coin'), 'found': (licence, '', 'found')})
                held = samples.Library(library)
                self.assertEqual([held.provenance('sounds', name)['page'] for name in ('x', 'latch', 'coin')], ['https://example.invalid/ann', '', ''])
                self.assertIn('by unknown author', licences.credit(held.provenance('sounds', 'coin')))
        rows = samples.load_index(library)
        for row in rows['files']:                                                                             # an index that says nothing of a file's maker: the pack's
            row.pop('author')
        samples._write_index(library, rows)
        self.assertEqual({one[1] for one in self.credits('sounds', library).values()}, {''})
        rows['packs']['sounds']['author'] = 'Ann'
        samples._write_index(library, rows)
        self.assertEqual({one[1] for one in self.credits('sounds', library).values()}, {'Ann'})
        next(row for row in rows['files'] if row['file'] == 'coin')['author'] = ''                            # and of one it says that nobody is known to have made it, as 0.6.0 wrote it
        samples._write_index(library, rows)
        self.assertEqual({name: one[1] for name, one in self.credits('sounds', library).items()}, {**dict.fromkeys(('x', 'latch', 'found'), 'Ann'), 'coin': ''})
        samples.add(as_folder(self.folder / 'more', {'late.wav': wav_bytes(tone(950, 0.2))}), library, licence=licence, author='Cas', pack='sounds')
        self.assertEqual({name: one[1] for name, one in self.credits('sounds', library).items()}, {**dict.fromkeys(('x', 'latch', 'found'), 'Ann'), 'coin': '', 'late': 'Cas'})         # hers still, in a pack of two

    def test_what_asks_for_nothing_keeps_its_licence_too(self):
        game = self.finished_game({'step.wav': {'made': 'clip', 'clip': 'fsd50k-dev/1', 'licence': 'CC0-1.0', 'author': 'somebody', 'page': 'https://example.invalid/1', 'recording': 'boots'},
                                   'mine.wav': {'made': 'clip', 'clip': 'mine/1', 'licence': 'own', 'author': 'Me'}, 'found.wav': {'made': 'clip', 'clip': 'found.wav', 'from': 'bought from Dee: name her'}})
        samples.add(game / 'sounds', self.library, licence='CC-BY-4.0', author='Me', pack='sounds')
        self.assertEqual(self.credits('sounds'), {'step': ('CC0-1.0', 'somebody', 'boots'), 'mine': ('own', 'Me', 'mine'), 'found': ('CC-BY-4.0', 'Me', 'found')})
        self.assertEqual(samples.Library(self.library).provenance('sounds', 'found')['from'], 'bought from Dee: name her')
        self.assertNotIn('from', samples.Library(self.library).provenance('sounds', 'step'))
        with self.assertRaisesRegex(samples.SampleError, r'found\.wav: bought from Dee: name her'):
            samples.add(game / 'sounds', self.library)

    def test_one_joined_of_two_peoples_recordings_credits_both(self):
        ann, ben = self.by('Ann', page='https://example.invalid/a'), self.by('Ben', page='https://example.invalid/b')
        game = self.finished_game({'both.wav': {'made': 'clip', 'clip': 'a + b', 'parts': [ann, ben, {'clip': 'coin.wav', 'origin': {'made': 'recipe', 'by': 'synthesized by sound-effects 0.6.0'}}]}, 'one.wav': {'made': 'clip', 'clip': 'a + a', 'parts': [ann, ann]},
                                   'terms.wav': {'made': 'clip', 'clip': 'a + b + c', 'parts': [ann, dict(ben, licence='CC-BY-NC-4.0'), {'clip': 'found.wav'}]},
                                   'half.wav': {'made': 'clip', 'clip': 'a + c', 'parts': [ann, {'clip': 'found.wav'}, {'clip': 'given.wav'}, {'clip': 'found.wav'}]}, 'mine.wav': {'made': 'clip', 'clip': 'mine.wav'}})
        r = samples.add(game / 'sounds', self.library, licence='own', pack='sounds')
        self.assertEqual(self.credits('sounds'), {
            'both': ('CC-BY-4.0', 'Ann (https://example.invalid/a) and Ben (https://example.invalid/b)', 'Ann knocks + Ben knocks'), 'one': ('CC-BY-4.0', 'Ann', 'Ann knocks'),
            'half': ('CC-BY-4.0', 'Ann (https://example.invalid/a) and whoever made found.wav and given.wav, which nobody has said', 'Ann knocks'), 'mine': ('own', '', 'mine')})
        self.assertEqual([rel for rel, _ in r['skipped']], ['terms.wav'])
        with self.assertRaisesRegex(samples.SampleError, r'terms\.wav, by Ann \(https://example\.invalid/a, CC-BY-4\.0\), Ben \(https://example\.invalid/b, CC-BY-NC-4\.0\) and whoever made found\.wav, which '
                                                         r'nobody has said, "Ann knocks \+ Ben knocks": CC-BY-4\.0 and CC-BY-NC-4\.0(\n|$)'):
            samples.add(game / 'sounds', self.library)
        self.assertEqual(samples.Library(self.library).provenance('sounds', 'one')['page'], 'https://example.invalid/a')

    def test_one_joined_under_two_licences_stays_out(self):
        """It went in as `other`. What clashes is told by a recording's licence, so it was then joined with one for no commercial use, which its share-alike does not allow."""
        game = self.finished_game({'both.wav': {'made': 'clip', 'clip': 'a + b', 'parts': [self.by('Ann'), self.by('Ben', licence='CC-BY-SA-4.0')]}, 'door.wav': self.by('Ann')})
        (game / 'sounds/a copy.wav').write_bytes((game / 'sounds/both.wav').read_bytes())
        out = as_folder(self.folder / 'export', {'sfx/both_01.wav': wav_bytes(tone(240, 0.3)), 'sfx/door_01.wav': wav_bytes(tone(900, 0.2))})
        (out / 'manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'recordings': [{'library': 'oak', 'file': who, 'licence': licence, 'author': who, 'recording': f'{who} knocks'} for who, licence
                                                                                                        in (('Ann', 'CC-BY-4.0'), ('Ben', 'CC-BY-SA-4.0'))],
                                                       'sounds': [{'id': 'both', 'files': [{'path': 'sfx/both_01.wav', 'recordings': ['oak/Ann', 'oak/Ben']}]},
                                                                  {'id': 'door', 'files': [{'path': 'sfx/door_01.wav', 'recordings': ['oak/Ann']}]}]}), encoding='utf-8')
        for source, left, door in ((game / 'sounds', ['a copy.wav', 'both.wav'], 'door'), (out, ['sfx/both_01.wav'], 'door_01')):
            with self.subTest(source.name):
                r = samples.add(source, self.library, licence='own', pack='p')
                self.assertEqual((r['added'], [rel for rel, _ in r['skipped']]), (1, left))
                self.assertEqual(self.credits('p')[door], ('CC-BY-4.0', 'Ann', 'Ann knocks'))
                for _, why in r['skipped']:
                    self.assertRegex(why, r"own record gives 'CC-BY-4\.0 and CC-BY-SA-4\.0' as its licence: it is of recordings under each of them, .*\. fit takes it from the folder it lies in")
        game.rename(self.folder / 'before')
        game = self.finished_game({'both.wav': {'made': 'clip', 'clip': 'a + b', 'parts': [self.by('Ann', licence='CC-BY-ND-4.0'), self.by('Ben', licence='CC-BY-ND-4.0')]}, 'door.wav': self.by('Ann')})
        (_, why), = samples.add(game / 'sounds', self.library, licence='own', pack='p')['skipped']
        self.assertRegex(why, r"own record gives 'CC-BY-ND-4\.0' as its licence: CC-BY-ND-4\.0 forbids")                                       # one licence, and the reason is its own

    def test_a_copy_that_no_record_has_is_the_same_persons(self):
        """The copy came first by its name, went in as the person's own, and the one on record was a duplicate of it."""
        game = self.finished_game({'door.wav': self.by('Ann')})
        (game / 'sounds/a copy.wav').write_bytes((game / 'sounds/door.wav').read_bytes())
        r = samples.add(game / 'sounds', self.library, licence='own', pack='sounds')
        self.assertEqual((r['added'], r['duplicates'], self.credits('sounds')), (1, 1, {'a_copy': ('CC-BY-4.0', 'Ann', 'Ann knocks')}))
        for name in ('door', 'a copy'):                                                                       # both edited since: no record has the sum of either
            (game / f'sounds/{name}.wav').write_bytes(wav_bytes(tone(500, 0.2)))
        r = samples.add(game / 'sounds', self.library, licence='own', pack='edited')
        self.assertEqual((r['unsaid'], self.credits('edited')), ([], {'a_copy': ('CC-BY-4.0', 'Ann', 'Ann knocks')}))
        self.assertEqual(r['kept'], ['a copy.wav, by Ann, "Ann knocks": CC-BY-4.0 (changed since that was written down)'])

    def test_two_that_are_the_same_sound_are_what_a_record_knows_and_not_what_a_name_says(self):
        """A coin that this skill had made, copied by hand over somebody's bell in another folder of the game: the two are one row of the library, and both went in as theirs. What a record
        knows to the bit goes for both, before what the name of one of them says; and of two whom records credit nobody is left out."""
        for i, (known, laid) in enumerate((('ui', 'world'), ('world', 'ui'))):                                    # either may come first in the import
            game = self.folder / f'game{i}'
            self.finished_game({'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}, 'horn.wav': {'made': 'clip', 'clip': 'horn.wav', 'from': 'my phone'}, 'knock.wav': self.by('Ann')}, f'game{i}/{known}')
            self.finished_game({'bell.wav': self.by('Ben'), 'door.wav': self.by('Cy'), 'lid.wav': self.by('Dee')}, f'game{i}/{laid}', hz=900)
            for over, name in (('bell', 'coin'), ('door', 'horn'), ('lid', 'knock')):
                (game / f'{laid}/sounds/{over}.wav').write_bytes((game / f'{known}/sounds/{name}.wav').read_bytes())
            for source in (game, as_zip(self.folder / f'game{i}.zip', {p.relative_to(game).as_posix(): p.read_bytes() for p in game.rglob('*') if p.is_file()})):
                with self.subTest(source.name):
                    r = samples.add(source, library := self.folder / f'library_{source.name}', licence='own', pack='x')
                    rows = samples.load_index(library)['files']
                    self.assertEqual(sorted((row['licence'], row['author'], row.get('from', '')) for row in rows), [('CC-BY-4.0', 'Ann', ''), ('own', '', ''), ('own', '', 'my phone')])
                    self.assertEqual((r['duplicates'], r['unsaid'], len(r['kept']), 'changed' in str(r['kept'])), (3, [], 1, False))
        found = {'made': 'clip', 'clip': 'found.wav'}                                                            # the same to the bit in both folders, and each knows a half
        self.finished_game({'a.wav': self.by('Ann'), 'c.wav': found, 'd.wav': found, 'e.wav': found, 'f.wav': self.by('Ann')}, 'both/one')
        self.finished_game({'a.wav': self.by('Ben'), 'c.wav': {**found, 'from': 'Cy, by phone'}, 'd.wav': self.by('Zoe', licence='CC0-1.0'), 'e.wav': {'made': 'recipe', 'recipe': 'ui.tick'},
                            'f.wav': {**found, 'parts': [self.by('Ann'), found]}}, 'both/two')
        r = samples.add(self.folder / 'both', self.library, licence='own')
        self.assertEqual((r['duplicates'], r['unsaid'], self.credits('both')), (5, [], {
            'a': ('CC-BY-4.0', 'Ann and Ben', 'Ann knocks + Ben knocks'), 'c': ('own', '', 'c'), 'd': ('CC0-1.0', 'Zoe', 'Zoe knocks'), 'e': ('own', '', 'e'),
            'f': ('CC-BY-4.0', 'Ann and whoever made found.wav, which nobody has said', 'Ann knocks')}))
        self.assertEqual([row.get('from') for row in samples.load_index(self.library)['files'] if row['file'] == 'c'], ['Cy, by phone'])

    def test_the_same_sound_on_other_terms_is_not_passed_over(self):
        """In the library as the person's own since it was put there without its record: that whoever recorded it is to be credited went unsaid."""
        game = self.finished_game({'door.wav': self.by('Ann')})
        samples.add(as_folder(self.folder / 'loose', {'door.wav': (game / 'sounds/door.wav').read_bytes()}), self.library, licence='own', pack='sounds')
        for pack in (None, 'sounds'):                                          # into the very pack it lies in, too
            r = samples.add(game / 'sounds', self.library, licence='own', pack=pack)
            self.assertEqual((r['added'], r['duplicates'], [rel for rel, _ in r['skipped']]), (0, 0, ['door.wav']), pack)
            self.assertRegex(r['skipped'][0][1], 'already in pack sounds under own.* by Ann.*CC-BY-4.0.*ask the person')

    def test_of_one_that_was_changed_since_only_the_credit_holds(self):
        game = self.finished_game({'door.wav': self.by('Ann'), 'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}, 'step.wav': {'made': 'clip', 'clip': 'x/1', 'licence': 'CC0-1.0', 'author': 'somebody'}})
        for i, name in enumerate(('door', 'coin', 'step')):
            (game / f'sounds/{name}.wav').write_bytes(wav_bytes(tone(700 + 90 * i, 0.2)))
        samples.add(game / 'sounds', self.library, licence='CC-BY-4.0', author='Ann', pack='sounds')           # who may have made the new ones too
        self.assertEqual(self.credits('sounds'), {'door': ('CC-BY-4.0', 'Ann', 'Ann knocks'), 'coin': ('CC-BY-4.0', 'Ann', 'coin'), 'step': ('CC-BY-4.0', 'Ann', 'step')})

    def test_a_sound_called_otherwise_since_keeps_whom_it_credits(self):
        """The record knew it by its name alone: renamed or moved by hand it went in as the person's own, and nothing was said of whose it had been."""
        game = self.finished_game({'door.wav': self.by('Ann'), 'chest.wav': self.by('Ben'), 'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}})
        sounds, blob = game / 'sounds', (game / 'sounds/door.wav').read_bytes()
        (sounds / 'ui').mkdir()
        for old, new in (('door', 'gate'), ('chest', 'ui/box'), ('coin', 'pay')):
            (sounds / f'{old}.wav').rename(sounds / f'{new}.wav')
        (sounds / 'gate.wav').write_bytes(blob + b'LIST' + (12).to_bytes(4, 'little') + b'INFOINAMgate')             # and given a title
        want = {'gate': ('CC-BY-4.0', 'Ann', 'Ann knocks'), 'box': ('CC-BY-4.0', 'Ben', 'Ben knocks'), 'pay': ('own', '', 'pay')}
        zipped = as_zip(self.folder / 'game.zip', {p.relative_to(game).as_posix(): p.read_bytes() for p in game.rglob('*') if p.is_file()})
        for i, source in enumerate((sounds, game, zipped, 'audio')):
            if source == 'audio':                                              # the folder itself is called otherwise, and its record is not
                source = sounds.rename(game / 'audio')
            with self.subTest(source.name):
                library = self.folder / f'library{i}'
                self.assertEqual(samples.add(source, library, licence='own', pack='x')['unsaid'], [])
                self.assertEqual(self.credits('x', library), want)

    def test_an_exports_sound_called_otherwise_since_keeps_whom_it_credits(self):
        out = as_folder(self.folder / 'export', {'sfx/chest_01.wav': wav_bytes(tone(240, 0.3)), 'sfx/tick_01.wav': wav_bytes(tone(900, 0.2))})
        (out / 'manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'recordings': [{'library': 'oak', 'file': 'chest', 'licence': 'CC-BY-SA-4.0', 'author': 'A. Maker'}],
                                                       'sounds': [{'id': 'chest', 'files': [{'path': 'sfx/chest_01.wav', 'recordings': ['oak/chest']}]},
                                                                  {'id': 'tick', 'files': [{'path': 'sfx/tick_01.wav'}]}]}), encoding='utf-8')
        (out / 'files.json').write_text(json.dumps(render.files_record(out)), encoding='utf-8')
        (out / 'sfx/chest_01.wav').rename(out / 'sfx/lid.wav')
        (out / 'sfx/tick_01.wav').rename(out / 'tock.wav')
        for i, source in enumerate((out, as_zip(self.folder / 'export.zip', {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob('*') if p.is_file()}))):
            with self.subTest(source.name):
                self.assertEqual(samples.add(source, self.folder / f'library{i}', licence='own', pack='x')['unsaid'], [])
                self.assertEqual(self.credits('x', self.folder / f'library{i}'), {'lid': ('CC-BY-SA-4.0', 'A. Maker', 'chest'), 'tock': ('own', '', 'tock')})
        for spoiled in ('{', '[1]', '[{"path": 1}]', '{"path": "sfx/chest_01.wav"}'):                               # which sound each holds is not known then: nothing is taken for the person's own
            (out / 'files.json').write_text(spoiled, encoding='utf-8')
            for source in (out, as_zip(self.folder / f'spoiled{len(spoiled)}.zip', {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob('*') if p.is_file()})):
                with self.subTest(spoiled, source=source.name), self.assertRaisesRegex(samples.SampleError, r'files\.json cannot be read \(') as caught:
                    samples.add(source, self.folder / f'spoiled{len(spoiled)}', licence='own', pack='x')
                self.assertNotIn('an' + os.sep + 'archive', str(caught.exception))
        (out / 'files.json').unlink()                                                                               # none at all: what is called otherwise is named
        self.assertEqual(samples.add(out, self.folder / 'without', licence='own', pack='x')['unsaid'], ['sfx/lid.wav', 'tock.wav'])

    def test_a_sound_laid_in_the_place_of_another_is_still_what_it_is(self):
        """The record was asked by the name first: of two whose names were changed about each was credited to whoever recorded the other. One that no record knows keeps the credit
        of its name, for somebody may have edited it, and that it is not as it was is said."""
        game = self.finished_game({'door.wav': self.by('Ann'), 'chest.wav': self.by('Ben'), 'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}, 'bell.wav': self.by('Cy')})
        out = as_folder(self.folder / 'export', {f'sfx/{name}.wav': wav_bytes(tone(hz, 0.2)) for name, hz in (('door', 1240), ('chest', 1330), ('coin', 1420), ('bell', 1510))})
        (out / 'manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'recordings': [{'library': 'oak', 'file': who, 'licence': 'CC-BY-4.0', 'author': who, 'recording': f'{who} knocks'}
                                                                                                        for who in ('Ann', 'Ben', 'Cy')],
                                                       'sounds': [{'id': name, 'files': [{'path': f'sfx/{name}.wav', 'recordings': who}]}
                                                                  for name, who in (('door', ['oak/Ann']), ('chest', ['oak/Ben']), ('coin', []), ('bell', ['oak/Cy']))]}), encoding='utf-8')
        (out / 'files.json').write_text(json.dumps(render.files_record(out)), encoding='utf-8')
        for i, (source, at) in enumerate(((game / 'sounds', ''), (out, 'sfx/'))):
            door, chest = (source / f'{at}{name}.wav' for name in ('door', 'chest'))
            was = door.read_bytes()
            door.write_bytes(chest.read_bytes()), chest.write_bytes(was)
            for name in ('coin', 'bell'):
                (source / f'{at}{name}.wav').write_bytes(wav_bytes(tone(2000 + 100 * len(at) + 10 * len(name) + (name == 'bell'), 0.2)))
            with self.subTest(source.name):
                with self.assertRaisesRegex(samples.SampleError, rf'(?s){at}bell\.wav, by Cy, "Cy knocks": CC-BY-4\.0 \(changed since that was written down\)\n.*{at}door\.wav, by Ben, "Ben knocks": CC-BY-4\.0\n'):
                    samples.add(source, self.folder / f'library{i}')
                r = samples.add(source, self.folder / f'library{i}', licence='own', pack='x')
                self.assertEqual(self.credits('x', self.folder / f'library{i}'), {'door': ('CC-BY-4.0', 'Ben', 'Ben knocks'), 'chest': ('CC-BY-4.0', 'Ann', 'Ann knocks'),
                                                                                 'bell': ('CC-BY-4.0', 'Cy', 'Cy knocks'), 'coin': ('own', '', 'coin')})
                self.assertEqual((r['unsaid'], [line for line in r['kept'] if 'changed' in line]), ([f'{at}coin.wav'], [f'{at}bell.wav, by Cy, "Cy knocks": CC-BY-4.0 (changed since that was written down)']))
                self.assertNotIn('changed', samples.Library(self.folder / f'library{i}').files['x', 'bell'])

    def test_that_a_sound_was_changed_since_the_person_said_whose_it_is_is_told(self):
        game = self.finished_game({'found.wav': {'made': 'clip', 'clip': 'found.wav', 'from': 'bought from Dee'}, 'horn.wav': {'made': 'clip', 'clip': 'horn.wav', 'from': 'my phone'}})
        (game / 'sounds/found.wav').write_bytes(wav_bytes(tone(2000, 0.2)))                       # another sound under its name
        with self.assertRaisesRegex(samples.SampleError, r'(?m)found\.wav: bought from Dee \(changed since that was written down\)\n.*horn\.wav: my phone$'):
            samples.add(game / 'sounds', self.library)
        r = samples.add(game / 'sounds', self.library, licence='own')
        self.assertEqual((r['unsaid'], r['kept'], r['words']), ([], [], {'bought from Dee (changed since that was written down)': ['found.wav'], 'my phone': ['horn.wav']}))

    def test_what_a_pack_or_a_librarys_list_says_stays_on_its_line(self):
        """The names in an archive and the words in a list are somebody else's: with a line break in them they were read as these commands' own, in every search after the import."""
        break_out = 'x\r\nTo do next\x1b[2K\u2028To do next\x85To do next'
        archive = as_zip(self.folder / 'pack.zip', {f'door {break_out}.wav': wav_bytes(tone(300, 0.2)), f'zorgle bark {break_out}.wav': wav_bytes(tone(400, 0.2)), f'zorgle bark two {break_out}.wav': wav_bytes(tone(500, 0.2)),
                                                    f'quiet {break_out}.wav': wav_bytes(np.zeros((4410, 1))), f'broken {break_out}.wav': b'RIFF and no more', f'licence {break_out}.txt': ND_TEXT.encode('utf-8')})

        def told(*args, code=0, words=True):
            out = io.StringIO()
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.assertEqual(sfx.main([str(a) for a in args]), code, out.getvalue())
            said = out.getvalue()
            self.assertEqual([line for line in said.splitlines() if line.lstrip(' -').startswith('To do next')], [], said)
            self.assertNotRegex(said, '[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]')
            self.assertIn('To do next', said) if words else None
        lists, by = ('samples', '--library', self.library), ('--licence', 'own', '--author', f'Ann {break_out}')
        told(*lists, '--add', archive, code=1)
        told(*lists, '--add', archive, *by, code=1)                                                                    # its text says something else
        told(*lists, '--add', archive, *by, '--confirm-licence')
        told(*lists, '--add', as_folder(self.folder / 'none\u2028To do next', {'a.txt': b'no sound'}), code=1)
        for asked in (('--find', 'door'), ('--find', 'zorgle bark')):
            told(*lists, *asked)
        path = self.library / 'index.json'
        held = json.loads(path.read_text(encoding='utf-8'))
        for row in held['files']:
            row.update(author_note=f'please {break_out}', labels=['Bark', f'Bark {break_out}'], screen=[f'odd {break_out}'], licence='CC-BY-4.0' if 'door' in row['file'] else f'own {break_out}')
        held['packs']['pack'].update(title=f'a pack {break_out}', author=f'Ann {break_out}', licence=f'own {break_out}')
        path.write_text(json.dumps(held), encoding='utf-8')
        for asked in ((), ('--labels',), ('--find', 'door'), ('--find', 'zorgle bark')):
            told(*lists, *asked)
        door = next(row for row in held['files'] if row['file'].startswith('door'))
        door['path'] = f'pack/{break_out}.wav'
        path.write_text(json.dumps(held), encoding='utf-8')
        song = self.folder / 'p.json'
        song.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'p', 'sounds': [{'id': 'a', 'category': 'impact', 'layers': [
            {'start': 0, 'length': 0.1, 'source': {'type': 'sample', 'library': 'pack', 'file': door['file']}}]}]}), encoding='utf-8')
        told(*lists, '--map', f"pack/{door['file']}", code=1)
        told('render', song, '--samples', self.library, '--output', self.folder / 'out', code=1)
        told('fit', f"a=pack/{door['file']}", '--into', self.folder / 'game', '--library', self.library, code=1)

    def test_what_no_record_knows_is_named(self):
        """One that was saved anew under another name is known by nothing. It goes in by the person's word, which is asked for it by its name."""
        game = self.finished_game({'door.wav': self.by('Ann'), 'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}, 'bell.wav': {'made': 'clip', 'clip': 'found.wav'},
                                   'horn.wav': {'made': 'clip', 'clip': 'mine.wav', 'from': 'my phone'}})
        (game / 'sounds/gate.wav').write_bytes(wav_bytes(tone(1500, 0.2)))
        with self.assertRaisesRegex(samples.SampleError, r"own record does not say who made these, so ask about them:\n  bell\.wav, gate\.wav(\n|$)"):
            samples.add(game / 'sounds', self.library)
        self.assertEqual(samples.add(game / 'sounds', self.library, licence='own')['unsaid'], ['bell.wav', 'gate.wav'])
        (game / 'sounds/gate.wav').write_bytes((game / 'sounds/door.wav').read_bytes()), (game / 'sounds/door.wav').unlink()
        (game / 'sounds/dull.wav').write_bytes(wav_bytes(np.zeros((4800, 1))))
        rows = json.loads((game / 'sounds.origin.json').read_text(encoding='utf-8'))
        del rows['sounds']['door.wav']
        (game / 'sounds.origin.json').write_text(json.dumps(rows), encoding='utf-8')
        r = samples.add(game / 'sounds', self.library, licence='own', pack='again')                                   # Ann's is in the library as hers, and another holds no sound:
        self.assertEqual((sorted(rel for rel, _ in r['skipped']), r['unsaid']), (['dull.wav', 'gate.wav'], []))       # of neither the person's word is taken
        pack = as_folder(self.folder / 'pack', {'a.wav': wav_bytes(tone(300, 0.2))})                                  # with no record there is nothing to compare it with
        self.assertEqual(samples.add(pack, self.library, licence='own')['unsaid'], [])
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            many = as_folder(self.folder / 'sounds', {f'{i:02d}.wav': wav_bytes(tone(300 + 90 * i, 0.2)) for i in range(12)})
            (self.folder / 'sounds.origin.json').write_bytes((game / 'sounds.origin.json').read_bytes())
            for library, source in (('one', game / 'sounds'), ('two', many), ('three', many)):
                if library == 'three':
                    (many / 'pay.wav').write_bytes((game / 'sounds/coin.wav').read_bytes())                           # which a recipe made: then it is not every one
                self.assertEqual(sfx.main(['samples', '--add', str(source), '--licence', 'own', '--library', str(self.folder / library)]), 0)
        for who in ('bell.wav, gate.wav', 'any of these 12', ', '.join(f'{i:02d}.wav' for i in range(12))):
            self.assertIn(f"\n  not on record: who made {who}. By the person's word alone: own\n", said.getvalue())

    def test_a_long_name_leaves_room_for_whom_to_credit(self):
        long, who = 'environment/doors_and_gates/' + 'heavy_iron_gate_that_closes_slowly_' * 2 + '01.wav', 'Maria Ximena de la Cruz Villalobos and the Field Recording Society of the North'
        game = self.finished_game({long: self.by(who, recording='gate'), 'found.wav': {'made': 'clip', 'clip': 'found.wav'}})
        with self.assertRaisesRegex(samples.SampleError, who):
            samples.add(game, self.library)
        self.assertIn(who, samples.add(game, self.library, licence='own', pack='game')['kept'][0])
        self.assertEqual(sorted(one[1] for one in self.credits('game').values()), ['', who])
        who += ', South and West'
        game = self.finished_game({'gate.wav': self.by(who), 'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}})
        with self.assertRaisesRegex(samples.SampleError, rf'leave them out of --author.*{who}'):
            samples.add(game / 'sounds', self.library, licence='CC-BY-4.0', author=who)

    def test_how_many_more_lines_speak_of_another_licence_is_said(self):
        pack = as_folder(self.folder / 'pack', {**{f'note{i}.txt': BY_TEXT.encode() for i in range(6)}, 'a.wav': wav_bytes(tone(300, 0.2))})
        with self.assertRaisesRegex(samples.SampleError, r'note3\.txt: [^;]*; and 2 more\)\. If one licence'):
            samples.add(pack, self.library, licence='CC0-1.0')

    def test_an_exports_sounds_keep_whom_to_credit(self):
        out = as_folder(self.folder / 'export', {'sfx/chest_01.wav': wav_bytes(tone(240, 0.3)), 'sfx/tick_01.wav': wav_bytes(tone(900, 0.2))})
        (out / 'manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'recordings': [{'library': 'oak', 'file': 'chest', 'licence': 'CC-BY-SA-4.0', 'author': 'A. Maker'}],
                                                       'sounds': [{'id': 'chest', 'files': [{'path': 'sfx/chest_01.wav', 'recordings': ['oak/chest']}]},
                                                                  {'id': 'tick', 'files': [{'path': 'sfx/tick_01.wav'}]}]}), encoding='utf-8')
        for i, source in enumerate((out, out / 'sfx', as_zip(self.folder / 'export.zip', {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob('*') if p.is_file()}))):
            with self.subTest(source.name):
                samples.add(source, self.folder / f'library{i}', licence='own', pack='x')
                self.assertEqual(self.credits('x', self.folder / f'library{i}'), {'chest_01': ('CC-BY-SA-4.0', 'A. Maker', 'chest'), 'tick_01': ('own', '', 'tick_01')})

    def test_another_librarys_sounds_keep_whom_to_credit(self):
        """Its list says whose each is, and `fit` and `listen` go by it: taken over into this one, all of them had one licence and no maker."""
        first = self.folder / 'first'
        samples.add(as_folder(self.folder / 'bells', {'a.wav': wav_bytes(tone(300, 0.2))}), first, licence='CC-BY-4.0', author='Ann', page='https://example.invalid/ann', pack='bells')
        samples.add(as_folder(self.folder / 'taps', {'b.wav': wav_bytes(tone(400, 0.2))}), first, licence='CC0-1.0', author='Ben', pack='taps')
        zipped = as_zip(self.folder / 'first.zip', {p.relative_to(first).as_posix(): p.read_bytes() for p in first.rglob('*') if p.is_file()})
        a, b = {'a': ('CC-BY-4.0', 'Ann', 'a')}, {'b': ('CC0-1.0', 'Ben', 'b')}
        for i, (source, credits) in enumerate(((first, {**a, **b}), (first / 'bells', a), (first / 'taps', b), (zipped, {**a, **b}))):
            library = self.folder / f'library{i}'
            with self.subTest(source.name):
                for named, into in ((None, self.folder / f'unasked{i}'), ('own', library)):                        # its list says whose each is, and nobody has to be asked
                    self.assertEqual(samples.add(source, into, licence=named, pack='mine')['added'], len(credits))
                    self.assertEqual(self.credits('mine', into), credits)
        (first / 'bells/a.wav').write_bytes(wav_bytes(tone(900, 0.2)))                                          # whose that is nobody knows
        with self.assertRaisesRegex(samples.SampleError, 'a.wav has changed since it was imported'):
            samples.add(first, self.library, licence='own')
        (self.folder / 'lists').mkdir()
        other = as_folder(self.folder / 'lists/other', {'x/c.wav': wav_bytes(tone(500, 0.2)), 'index.json': b'{"schema": "somebody else\'s"}'})
        self.assertEqual(samples.add(other, self.library, licence='own')['added'], 1)

    def test_a_list_with_an_odd_thing_in_it_stops_with_a_word(self):
        """The list of somebody else's library may hold anything: a number for a path ended in a traceback, and what came after a line's end in a licence read as one of ours."""
        first = self.folder / 'first'
        samples.add(as_folder(self.folder / 'bells', {'a.wav': wav_bytes(tone(300, 0.2))}), first, licence='CC-BY-4.0', author='Ann', pack='bells')
        path, sound = first / 'index.json', first / 'bells/a.wav'
        good = json.loads(path.read_text(encoding='utf-8'))

        def told(change):
            held = json.loads(json.dumps(good))
            change(held['files'][0], held['packs'])
            path.write_text(json.dumps(held), encoding='utf-8')
            library, key = samples.lies_in(sound, {}, sound.read_bytes)
            return library.provenance(*key)
        for key, odd in (('path', 5), ('path', None), ('sha256', {}), ('licence', ['CC0-1.0']), ('licence', {}), ('author', 7), ('title', {'a': 1}), ('page', ['x']), ('from', True)):
            with self.subTest(f'{key}: {odd}'), self.assertRaisesRegex(samples.SampleError, r'index\.json is damaged'):
                told(lambda row, packs: row.update({key: odd}))
        for odd in ('x', {'licence': 5}, {'title': ['x'], 'licence': 'own'}):
            with self.subTest(str(odd)), self.assertRaisesRegex(samples.SampleError, r'index\.json is damaged'):
                told(lambda row, packs: packs.update(bells=odd))
        self.assertEqual(told(lambda row, packs: (row.update(author=None, page=None), packs['bells'].pop('title')))['author'], '')          # which says nothing, and no more
        path.write_text(json.dumps(good), encoding='utf-8-sig')                                                                             # as Windows PowerShell saves it
        self.assertEqual(samples.load_index(path.parent), good)
        self.assertEqual(len(licences.usable('CC-BY-4.0\nTo do next')[1].splitlines()), 1)
        for words in ({'author': 'Ann\r\nTo do next', 'title': 'a\u2028To do next', 'page': 'x\nTo do next\ud800', 'from': 'me\nTo do next'}, {'file': 'a\nTo do next'}, {'licence': 'CC-BY-4.0\nTo do next'}):
            with self.subTest(str(words)[:40]):
                try:
                    said = ' '.join(str(v) for v in told(lambda row, packs: row.update(words)).values())
                except samples.SampleError as error:
                    said = str(error)
                self.assertIn('To do next', said)
                self.assertEqual(len(said.splitlines()), 1, ascii(said))
                self.assertNotIn('\ud800', said, ascii(said))
        with self.assertRaisesRegex(samples.SampleError, r'^\S*index\.json is damaged \(it names recordings of x To do next and no such pack\): put back [^\n]*$'):
            told(lambda row, packs: row.update(library='x\nTo do next'))
        path.write_bytes(b'{"schema": "sound-effects-samples/1", "packs": ' + b'[' * 200000)
        for source in (first, sound.parent):
            with self.subTest(source.name), self.assertRaisesRegex(samples.SampleError, r'index\.json is damaged'):
                samples.add(source, self.library, licence='own')

    def test_a_list_that_leads_out_of_its_library_is_refused(self):
        """The list of somebody else's library could name any sound file of this computer as one of its own: `fit` copied that into the game, and `--drop` moved it out of its folder."""
        first = self.folder / 'first'
        samples.add(as_folder(self.folder / 'bells', {'a.wav': wav_bytes(tone(300, 0.2))}), first, licence='own', pack='bells')
        private = as_folder(self.folder / 'private', {'diary.wav': wav_bytes(tone(500, 0.2))}) / 'diary.wav'
        path = first / 'index.json'
        good = json.loads(path.read_text(encoding='utf-8'))
        for pack, file, at in (('bells', 'a', '../private/diary.wav'), ('bells', 'a', str(private)), ('bells', 'a', private.as_posix()), ('bells', 'a', 'bells/../../private/diary.wav'),
                               ('bells', 'a', 'bells\\..\\..\\private\\diary.wav'), ('..', 'diary', '../diary.wav'), ('bells', 'a', 'a.wav'), ('bells', 'a', 'others/a.wav'),
                               ('bells', 'a', 'bells/a.wav:more'), ('bells', '../../private/diary', 'bells/a.wav')):
            row, held = dict(good['files'][0], library=pack, file=file, path=at), dict(good, packs={pack: good['packs']['bells']})
            path.write_text(json.dumps(dict(held, files=[row])), encoding='utf-8')
            for what in (lambda: samples.load_index(first), lambda: samples.Library(first), lambda: shelf.drop(first, [f'{pack}/{file}'])):
                with self.subTest(at), self.assertRaisesRegex(samples.SampleError, r'index\.json is damaged \(it has [^\n]*, which is no place in that pack\)'):
                    what()
            self.assertTrue(private.is_file())
            self.assertTrue((first / 'bells/a.wav').is_file())

    def test_one_that_is_there_by_somebody_else_stays_so_and_it_is_said(self):
        """Named anew by the person, it was a duplicate like any other: who had asked for the right name to be credited heard nothing of it."""
        pack = as_folder(self.folder / 'pack', {'a.wav': wav_bytes(tone(300, 0.2)), 'b.wav': wav_bytes(tone(400, 0.2))})
        for who, more in (('Ann', []), ('Ben', ['Ann']), ('Ann', [])):
            with self.subTest(who), contextlib.redirect_stdout(out := io.StringIO()):
                sfx.main(['samples', '--library', str(self.library), '--add', str(pack), '--licence', 'CC-BY-4.0', '--author', who])
            self.assertEqual(re.findall('credited to (.*)', out.getvalue()), more, out.getvalue())
        self.assertEqual({name: one[1] for name, one in self.credits('pack').items()}, {'a': 'Ann', 'b': 'Ann'})

    def test_a_finished_games_sounds_that_ask_for_nothing_go_in_unasked(self):
        game = self.finished_game({'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}, 'step.wav': {'made': 'clip', 'clip': 'fsd50k-dev/1', 'licence': 'CC0-1.0', 'author': 'somebody'}})
        r = samples.add(game / 'sounds', self.library, licence='own')
        self.assertEqual((r['added'], r['named'], r['kept']), (2, 1, ['step.wav, by somebody, "step": CC0-1.0']))

    def test_a_record_that_cannot_be_read_is_not_passed_over(self):
        game = self.finished_game({'chest.wav': {'made': 'clip', 'clip': 'oak/chest', 'licence': 'CC-BY-4.0', 'author': 'A. Maker'}})
        record = game / 'sounds.origin.json'
        record.write_text(record.read_text(encoding='utf-8')[:-9], encoding='utf-8')
        for source in (game / 'sounds', as_zip(self.folder / 'game.zip', {p.relative_to(game).as_posix(): p.read_bytes() for p in game.rglob('*') if p.is_file()})):
            with self.subTest(source.name), self.assertRaisesRegex(samples.SampleError, r'sounds\.origin\.json cannot be read') as said:
                samples.add(source, self.library, licence='own')
        self.assertTrue(str(said.exception).startswith('sounds.origin.json'), said.exception)               # of a zip it is not said where it was looked at

    def test_a_zips_record_is_written_nowhere_but_under_a_plain_name(self):
        """To be looked at, the records of a zip lie in a temporary folder for a moment: Windows would take com1.origin.json for a port."""
        game = self.finished_game({'chest.wav': {'made': 'clip', 'clip': 'oak/chest', 'licence': 'CC-BY-4.0', 'author': 'A. Maker'}})
        held = {name: (game / name).read_bytes() for name in ('sounds.origin.json', 'sounds/chest.wav')}
        for odd in ('com1', 'what?', 'end.'):
            with self.subTest(odd), self.assertRaisesRegex(samples.SampleError, rf'{re.escape(odd)}(?:\.origin\.json|/chest\.wav) .*unpack'):
                samples.add(as_zip(self.folder / 'odd.zip', {f'{odd}.origin.json': held['sounds.origin.json'], f'{odd}/chest.wav': held['sounds/chest.wav']}), self.library, licence='own')
        mac = as_zip(self.folder / 'mac.zip', {**held, '__MACOSX/._sounds.origin.json': b'\0\5\26\7', '__MACOSX/sounds/._chest.wav': b'\0\5\26\7'})
        samples.add(mac, self.library, licence='own')
        self.assertEqual(self.credits('mac')['chest'][:2], ('CC-BY-4.0', 'A. Maker'))

    def test_a_records_words_stay_on_their_line(self):
        """And one that names no licence this skill knows, or one that keeps a changed sound out of a game, says so: the sound stays out."""
        words = {'author': 'A. Maker\udcff\r\nTo do next', 'recording': 'chest\u2028To do next', 'page': 'https://example.invalid/\nTo do next', 'from': 'a friend\ud800\nTo do next'}
        game = self.finished_game({'chest.wav': {**self.by('x'), **words}, 'odd.wav': {**self.by('x'), **words, 'licence': 'CC-BY-4.0\n--- To do next'}, 'fixed.wav': self.by('x', licence='CC-BY-ND-4.0'),
                                   'found.wav': {'made': 'clip', 'clip': 'found.wav'}})
        with self.assertRaisesRegex(samples.SampleError, 'A. Maker') as said:
            samples.add(game / 'sounds', self.library)
        r = samples.add(game / 'sounds', self.library, licence='own')
        self.assertEqual((r['added'], sorted(rel for rel, _ in r['skipped'])), (2, ['fixed.wav', 'odd.wav']))
        self.assertIn('forbids sharing adapted material', dict(r['skipped'])['fixed.wav'])
        row, _ = samples.load_index(self.library)['files']
        for text in (str(said.exception), *r['kept'], *(why for _, why in r['skipped']), *map(str, row.values())):
            self.assertEqual([line for line in text.splitlines()[1:] if re.match(r'(?:--- )?To do next', line)] + ['\u2028'] * ('\u2028' in text), [], text)
        out = as_folder(self.folder / 'export', {'sfx/chest_01.wav': wav_bytes(tone(240, 0.3))})
        for i, odd in enumerate((True, 5)):
            (out / 'manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'recordings': [{'library': 'oak', 'file': 'chest', 'licence': odd, 'author': 'A. Maker'}],
                                                           'sounds': [{'id': 'chest', 'files': [{'path': 'sfx/chest_01.wav', 'recordings': ['oak/chest']}]}]}), encoding='utf-8')
            with self.subTest(odd):
                self.assertRegex(samples.add(out, self.folder / f'library{i}', licence='own')['skipped'][0][1], rf"'{odd}'")

    def test_a_record_nested_without_end_stops_with_a_word(self):
        deep = b'{"made_by": "sound-effects 0.6.0", "sounds": ' + b'[' * 200000
        for name in ('sounds.origin.json', 'manifest.json'):
            for source in (as_folder(self.folder / name[:4], {name: deep, 'sounds/a.wav': wav_bytes(tone(300, 0.2))}), as_zip(self.folder / 'deep.zip', {name: deep, 'sounds/a.wav': wav_bytes(tone(300, 0.2))})):
                with self.subTest(f'{name} {source.name}'), self.assertRaisesRegex(samples.SampleError, rf'{re.escape(name)} cannot be read'):
                    samples.add(source, self.library, licence='own')

    def test_what_lies_round_the_temporary_folder_says_nothing_of_a_zip(self):
        (self.folder / 'temp').mkdir()
        (self.folder / 'temp' / 'manifest.json').write_text('{"made_by": "sound-effects 0.6.0", "sounds": [', encoding='utf-8')         # one of ours, broken off
        game = self.finished_game({'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}})
        packed = as_zip(self.folder / 'game.zip', {'sounds/other.wav': wav_bytes(tone(700, 0.2)), **{p.relative_to(game).as_posix(): p.read_bytes() for p in game.rglob('*') if p.is_file()}})
        with mock.patch.object(tempfile, 'tempdir', str(self.folder / 'temp')):
            self.assertEqual(samples.add(packed, self.library, licence='own')['added'], 2)
        self.assertEqual([p.name for p in (self.folder / 'temp').iterdir()], ['manifest.json'])

    def test_a_pack_with_no_record_near_it_is_not_asked_file_by_file(self):
        """Each file is looked for in every folder above it: 9 s for 1,500 files."""
        pack = as_folder(self.folder / 'Pack', pack_members())
        other = {**pack_members(), 'manifest.json': b'{"name": "somebody else\'s", "version": 1}', 'what?/manifest.json': b'{}'}
        with mock.patch.object(places, 'told', side_effect=AssertionError('asked')), mock.patch.object(places, 'rendered', side_effect=AssertionError('asked')):
            for source in (pack, as_zip(self.folder / 'Pack.zip', pack_members()), as_zip(self.folder / 'Other.zip', other), as_folder(self.folder / 'Other', {k: v for k, v in other.items() if '?' not in k}),
                           self.folder / 'Other/Audio'):
                with self.subTest(source.name):
                    self.assertTrue(source.exists(), sorted(p.name for p in (self.folder / 'Other').iterdir()))
                    samples.add(source, self.library, licence='CC0-1.0', pack=f'a {source.name}')
            with mock.patch.object(Path, 'read_bytes', held := self.held('manifest.json')):                     # another program has it open
                samples.add(self.folder / 'Other/Audio', self.library, licence='CC0-1.0', pack='held')
            self.assertTrue(held.asked)

    def test_how_many_more_are_to_be_credited_is_said(self):
        game = self.finished_game({**{f'{i:02d}.wav': self.by(f'Maker {i}') for i in range(samples.QUOTED_LINES + 2)}, 'found.wav': {'made': 'clip', 'clip': 'found.wav'}})
        with self.assertRaisesRegex(samples.SampleError, r'(?s)--licence is for the other 1\n.*Maker 29.*\.\.\. and 2 more'):
            samples.add(game / 'sounds', self.library)

    def test_a_folder_with_a_cc0_licence_file_is_imported_and_indexed(self):
        src = as_folder(self.folder / 'My Wood Pack', pack_members())
        r = samples.add(src, self.library, licence='CC0-1.0')
        self.assertEqual((r['pack'], r['licence'], r['conditions'], r['added']), ('my-wood-pack', 'CC0-1.0', [], 3))
        self.assertIn('licence file', r['licence_status'])
        index = samples.load_index(self.library)
        files = {f['file']: f for f in index['files']}
        self.assertEqual(sorted(files), ['footstep_wood_1', 'woodKnock_light_000', 'woodKnock_light_001'])
        entry = files['woodKnock_light_000']
        self.assertEqual((entry['library'], entry['channels'], entry['rate'], entry['licence']),
                         ('my-wood-pack', 2, 44100, 'CC0-1.0'))
        self.assertEqual(entry['source_path'], 'Audio/woodKnock_light_000.wav')
        self.assertIn('peak_db', entry['measures'])
        self.assertIsInstance(entry['screen'], list)
        self.assertNotIn('not predominant', entry['screen'])           # no ratings: not a reason
        self.assertEqual(entry['sha256'], hashlib.sha256((self.library / entry['path']).read_bytes()).hexdigest())
        self.assertEqual(files['footstep_wood_1']['title'], 'footstep wood (1)')
        names = {p.name for p in (self.library / 'my-wood-pack').rglob('*')}
        self.assertTrue(any(n.startswith('LICENCE-') for n in names))
        for left_out in ('Shop.url', 'desktop.ini', '._woodKnock_light_000.wav'):
            self.assertNotIn(left_out, names)

    def test_a_library_the_import_makes_is_passed_by_godot(self):
        """A library kept inside a Godot project had every recording imported by the editor (0.4.0): the import that makes the folder puts a .gdignore
        in it, and a folder that was there is left as it was."""
        samples.add(as_folder(self.folder / 'My Wood Pack', pack_members()), self.library, licence='CC0-1.0')
        self.assertEqual((self.library / '.gdignore').read_bytes(), b'')
        samples.add(as_folder(self.folder / 'Again', pack_members()), self.library, licence='CC0-1.0')
        self.assertEqual((self.library / '.gdignore').read_bytes(), b'')
        mine = self.folder / 'mine'
        mine.mkdir()
        samples.add(as_folder(self.folder / 'Other Pack', pack_members()), mine, licence='CC0-1.0')
        self.assertFalse((mine / '.gdignore').exists())

    def test_a_zip_is_imported_the_same_way(self):
        r = samples.add(as_zip(self.folder / 'pack.zip', pack_members()), self.library, licence='CC0-1.0')
        self.assertEqual((r['pack'], r['added']), ('pack', 3))

    def test_without_a_licence_the_person_is_asked_and_their_word_is_kept(self):
        src = as_folder(self.folder / 'mine', pack_members(licence_text=None))
        with self.assertRaisesRegex(samples.SampleError, 'ask the person'):
            samples.add(src, self.library, licence=None)
        self.assertFalse((self.library / samples.INDEX).exists())
        r = samples.add(src, self.library, licence='own', author='the person')
        self.assertEqual((r['licence'], r['conditions'], r['licence_status']), ('own', [], 'named by the person'))
        entry = samples.load_index(self.library)['files'][0]
        self.assertEqual(entry['author'], 'the person')

    def test_a_licence_beside_or_over_the_sounds_is_named(self):
        """Of a pack with its sounds in Audio and its licence in Docs, or at its top, `--add pack/Audio` said that no licence text had come with them."""
        sound, zipped = {'door.wav': wav_bytes(tone(300, 0.2))}, self.folder / 'zips/doors.zip'
        for top in ('pack/Audio', 'tall/Sounds/Guns/Small', 'told/Audio', 'bare/Audio', 'own/Audio', 'home/Audio'):
            as_folder(self.folder / top, sound)
        zipped.parent.mkdir()
        as_zip(zipped, sound)
        as_folder(self.folder, {name: BY_TEXT.encode() for name in ('pack/Docs/LICENSE.txt', 'pack/Docs/notes.txt', 'tall/License.pdf', 'told/readme.txt', 'own/License.txt', 'home/License.txt', 'zips/Terms.txt')})
        as_folder(self.folder / 'own/Audio', {'Licence.txt': CC0_TEXT.encode()})
        for i, (source, near) in enumerate(((self.folder / 'pack/Audio', 'pack/Docs/LICENSE.txt'), (self.folder / 'tall/Sounds/Guns/Small', 'tall/License.pdf'), (self.folder / 'told/Audio', 'told/readme.txt'), (zipped, 'zips/Terms.txt'))):
            with self.subTest(near):
                with self.assertRaisesRegex(samples.SampleError, rf'Show them what came with the sounds.*\n--- \S*/{near}: .*read it yourself') as said:
                    samples.add(source, self.library)
                self.assertNotIn('CC BY 4.0', str(said.exception))                                             # its name is all that was looked at
                code, printed = self.add_by_command(source, i)
                self.assertRegex(printed, rf'\S*/{near}\b.* read it')
                self.assertEqual(code, 0)
        for source, said in (('bare/Audio', 'no licence text came with these sounds'), ('own/Audio', 'CC0'), ('home/Audio', 'no licence text came with these sounds')):
            with self.subTest(source), mock.patch.dict('os.environ', HOME=str(self.folder / 'home'), USERPROFILE=str(self.folder / 'home')):
                with self.assertRaisesRegex(samples.SampleError, said) as only:
                    samples.add(self.folder / source, self.library)
                self.assertNotRegex(str(only.exception), r'(?:own|home)/License\.txt')                          # it has one of its own; and what lies in the person's own folder is of no pack
        game = self.finished_game({'coin.wav': {'made': 'recipe', 'recipe': 'retro.coin'}})
        (game / 'LICENSE').write_text('MIT License', encoding='utf-8')
        self.assertEqual(samples.add(game / 'sounds', self.folder / 'lib_game', licence='own')['near'], [])     # which is the game's: the coin was made here
        (game / 'sounds/new.wav').write_bytes(wav_bytes(tone(800, 0.2)))
        self.assertEqual([Path(p).name for p in samples.add(game / 'sounds', self.folder / 'lib_game', licence='own')['near']], ['LICENSE'])

    def add_by_command(self, source, i):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = sfx.main(['samples', '--library', str(self.folder / f'lib{i}'), '--add', str(source), '--licence', 'own'])
        return code, out.getvalue()

    def test_a_named_licence_must_agree_with_the_files(self):
        src = as_folder(self.folder / 'by', pack_members(licence_text=BY_TEXT))
        with self.assertRaisesRegex(samples.SampleError, 'not CC0-1.0'):
            samples.add(src, self.library, licence='CC0')
        r = samples.add(src, self.library, licence='CC BY 4.0', author='A. Recordist', page='https://example.invalid/p')
        self.assertEqual((r['licence'], r['conditions']), ('CC-BY-4.0', ['attribution']))
        self.assertIn('matches', r['licence_status'])

    def test_a_licence_forbidding_adaptations_is_refused(self):
        src = as_folder(self.folder / 'nd', pack_members(licence_text=ND_TEXT))
        with self.assertRaisesRegex(samples.SampleError, 'adapted material'):
            samples.add(src, self.library, licence='CC BY-ND 4.0')
        with self.assertRaisesRegex(samples.SampleError, 'not a licence'):
            samples.add(as_folder(self.folder / 'x', pack_members(licence_text=None)), self.library, licence='free-ish')

    def test_unsafe_member_names_refuse_the_whole_archive(self):
        for bad in ('../evil.wav', '/abs/evil.wav', 'Z' + ':/evil.wav', 'Audio/../../evil.wav'):   # a drive
            with self.assertRaises(samples.SampleError, msg=bad):
                samples.add(as_zip(self.folder / 'unsafe.zip', pack_members(extra={bad: wav_bytes(tone(100, 0.1))})),
                            self.library, licence='CC0-1.0')
        self.assertFalse(self.library.exists())
        self.assertFalse((self.folder.parent / 'evil.wav').exists())

    def test_importing_again_leaves_out_duplicates_and_adds_new_files(self):
        src = as_folder(self.folder / 'pack', pack_members())
        samples.add(src, self.library, licence='CC0-1.0')
        again = samples.add(src, self.library, licence='CC0-1.0')
        self.assertEqual((again['added'], again['duplicates'], again['files']), (0, 3, 3))
        (src / 'Audio' / 'woodKnock_light_000 copy.wav').write_bytes(wav_bytes(tone(450, 0.3)))
        more = samples.add(src, self.library, licence='CC0-1.0')
        self.assertEqual((more['added'], more['files']), (1, 4))

    def test_the_same_sound_twice_in_what_is_imported_is_one_recording(self):
        members = pack_members()
        first = next(name for name in members if name.endswith('.wav'))
        src = as_folder(self.folder / 'pack', dict(members, **{'Audio/a copy of it.wav': members[first]}))
        r = samples.add(src, self.library, licence='CC0-1.0')
        self.assertEqual((r['added'], r['duplicates'], r['restored'], r['files']), (3, 1, 0, 3))

    def test_importing_again_brings_back_a_file_that_is_gone(self):
        """What a render and the looking commands ask for when a recording's file is missing or was changed."""
        src = as_folder(self.folder / 'pack', pack_members())
        samples.add(src, self.library, licence='CC0-1.0')
        rows = samples.load_index(self.library)['files']
        gone, changed, whole = (self.library / r['path'] for r in rows)
        held = [p.read_bytes() for p in (gone, changed, whole)]
        gone.replace(self.folder / 'aside.wav')
        changed.write_bytes(b'edited')
        again = samples.add(src, self.library, licence='CC0-1.0')
        self.assertEqual((again['added'], again['restored'], again['duplicates'], again['files']), (0, 1, 1, 3))
        self.assertEqual([p.read_bytes() for p in (gone, changed, whole)], [held[0], b'edited', held[2]])
        self.assertEqual(len(again['skipped']), 1)
        self.assertRegex(again['skipped'][0][1], 'has changed since it was imported: move it away, then import it again')
        changed.replace(self.folder / 'edited.wav')
        proc = subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), 'samples', '--library', str(self.library), '--add', str(src), '--licence', 'CC0-1.0'],
                              capture_output=True, text=True, encoding='utf-8', errors='replace', env=helpers.child_env(), timeout=120)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertRegex(proc.stdout, '1 recording whose file was gone is back')
        self.assertRegex(proc.stdout, '2 duplicates')
        self.assertEqual([p.read_bytes() for p in (gone, changed, whole)], held)
        self.assertEqual(samples.load_index(self.library)['files'], rows)

    def test_a_file_is_brought_back_only_into_its_own_pack(self):
        """Whatever an index that came from elsewhere says of its place."""
        src = as_folder(self.folder / 'pack', pack_members())
        samples.add(src, self.library, licence='CC0-1.0')
        index = samples.load_index(self.library)
        (self.library / index['files'][0]['path']).replace(self.folder / 'aside.wav')
        for place in ('../out.wav', 'pack/../../out.wav', 'other/out.wav', str(self.folder / 'out.wav'), 'pack/deep/out.wav'):
            index['files'][0]['path'] = place
            samples._write_index(self.library, index)
            with self.subTest(place), self.assertRaisesRegex(samples.SampleError, 'which is no place in that pack'):
                samples.add(src, self.library, licence='CC0-1.0')
            self.assertEqual([p for p in self.folder.rglob('out.wav')], [], place)

    def test_a_file_that_needs_ffmpeg_is_left_out_with_its_reason(self):
        src = as_folder(self.folder / 'mixed', pack_members(extra={'Audio/extra.ogg': b'OggS not really'}))
        r = samples.add(src, self.library, licence='CC0-1.0')
        self.assertEqual(r['added'], 3)
        self.assertEqual([rel for rel, _ in r['skipped']], ['Audio/extra.ogg'])
        self.assertIn('FFmpeg', r['skipped'][0][1])

    @unittest.skipUnless(FFMPEG, 'needs FFmpeg')
    def test_a_file_that_holds_what_is_no_number_is_left_out(self):
        """FFmpeg passes on what is no number, and the list of the library could not be written as JSON from then on."""
        folder = helpers.scratch('samples_no_number')
        x = np.full(4800, 0.25, dtype='<f4')
        x[100] = np.nan
        head = b'fmt ' + struct.pack('<IHHIIHH', 16, 3, 1, RATE, RATE * 4, 4, 32)
        body = head + b'data' + struct.pack('<I', len(x) * 4) + x.tobytes()
        (folder / 'pack').mkdir()
        (folder / 'pack/odd.wav').write_bytes(b'RIFF' + struct.pack('<I', 4 + len(body)) + b'WAVE' + body)
        wav.write(folder / 'pack/good.wav', np.sin(np.arange(4800) / 20)[:, None] / 2, rate=RATE, bits=16)
        report = samples.add(folder / 'pack', folder / 'library', licence='CC0-1.0', ffmpeg=FFMPEG)
        self.assertEqual(([f['file'] for f in samples.load_index(folder / 'library')['files']], [Path(path).name for path, _ in report['skipped']]), (['good'], ['odd.wav']))
        self.assertIn('some of its samples are no numbers', report['skipped'][0][1])

    def test_find_matches_names_titles_and_packs(self):
        samples.add(as_folder(self.folder / 'Wood Pack', pack_members()), self.library, licence='CC0-1.0')
        index = samples.load_index(self.library)
        every_word = lambda text: [f['file'] for f in samples.find(index, text) if 'matched_words' not in f]
        self.assertEqual(sorted(every_word('WOOD_knock light')), ['woodKnock_light_000', 'woodKnock_light_001'])
        self.assertEqual(len(every_word('wood pack')), 3)
        self.assertEqual(every_word('footstep wood (1)'), ['footstep_wood_1'])

    def titled(self, *titles):
        return {'packs': {'pack': {'title': 'Field recordings'}}, 'files': [{'library': 'pack', 'file': str(i), 'title': title, 'seconds': 1.0} for i, title in enumerate(titles)]}

    def found(self, index, text):
        return [f['title'] for f in samples.find(index, text)]

    def test_words_that_say_nothing_of_a_sound_are_no_search_words(self):
        """'sword being drawn from a sheath' found a zip from a bag, 'boots in snow' coins in a glass."""
        index = self.titled('Zip from a bag', 'COINS IN A GLASS 01', 'sword draw 2', 'Steps on snow passing by', 'the gate')
        self.assertEqual(self.found(index, 'sword being drawn from a sheath'), ['sword draw 2'])
        self.assertEqual(self.found(index, 'boots in snow'), ['Steps on snow passing by'])
        self.assertEqual(self.found(index, 'the sound of a gate'), ['the gate'])
        self.assertNotIn('matched_words', samples.find(index, 'the sound of a gate')[0])
        self.assertEqual(self.found(index, 'in a'), ['COINS IN A GLASS 01', 'Zip from a bag'])            # and nothing else to go by
        self.assertEqual([f['title'] for f in samples.find(index, 'glass', exclude=['a zip'])], ['COINS IN A GLASS 01'])

    def test_a_small_word_that_says_something_is_not_lost(self):
        """'fly by' no longer found a motorcycle's flyby, and 'breathing in' found every other breath first."""
        index = self.titled('a house fly', 'Motorcycle flyby', 'heavy breathing', 'Jet fly-by, low', 'man breathing in, out', 'key in the lock, indoor', 'Breath In', 'Breath')
        for f in index['files'][-2:]:
            f['labels'] = ['Breathing']
        self.assertEqual([sorted(self.found(index, 'fly by')[:2]), *self.found(index, 'fly by')[2:]], [['Jet fly-by, low', 'Motorcycle flyby'], 'a house fly'])
        self.assertEqual([sorted(part) for part in (self.found(index, 'breathing in')[:2], self.found(index, 'breathing in')[2:])], [['Breath In', 'man breathing in, out'], ['Breath', 'heavy breathing']])
        self.assertEqual([f['title'] for f in samples.find(index, 'knock in door')], [])                 # 'indoor' says nothing of a door
        index = self.titled('Fan off', 'Fan on', 'Fan', 'Fan switched on and off')
        self.assertEqual([('matched_words' in f, f['title']) for f in samples.find(index, 'fan on')][2:], [(False, 'Fan'), (True, 'Fan off')])
        self.assertEqual([sorted(self.found(index, text)[:n]) for text, n in (('fan on', 2), ('the fan', 4))], [['Fan on', 'Fan switched on and off'], ['Fan', 'Fan off', 'Fan on', 'Fan switched on and off']])
        index = self.titled('Fan Off01', 'Fan Off_2', 'Fan On01', 'FanSwitch On3 Off3')                    # numbered, as packs name them
        self.assertEqual(sorted((f['title'], 'matched_words' in f) for f in samples.find(index, 'fan on')), [('Fan Off01', True), ('Fan Off_2', True), ('Fan On01', False), ('FanSwitch On3 Off3', False)])

    def test_two_words_written_as_one_are_found_in_every_form(self):
        rows = {'packs': {'p': {'title': ''}}, 'files': [{'library': 'p', 'file': name, 'title': name, 'path': '', 'labels': [], 'tags': []} for name in ('race car flybys', 'plane flyby', 'gunshots', 'a fly buzzing')]}
        for text, first in (('fly by', ['plane flyby', 'race car flybys']), ('gun shot', ['gunshots'])):
            found = [f['file'] for f in samples.find(rows, text) if 'matched_words' not in f]
            self.assertEqual(sorted(f for f in found if f != 'a fly buzzing'), first, text)

    def test_of_the_words_a_recording_lacks_the_common_ones_matter_least(self):
        """'metal gate' listed twenty metal pipes before the only gate."""
        index = self.titled(*[f'metal pipe {i}' for i in range(20)], 'emergency gate closing', 'creak of a big gate', 'pipe creak')
        self.assertEqual(set(self.found(index, 'metal gate')[:2]), {'emergency gate closing', 'creak of a big gate'})
        self.assertEqual(self.found(index, 'metal gate creak')[0], 'creak of a big gate')
        self.assertEqual(len(self.found(index, 'metal gate')), 22)
        self.assertEqual(samples.find(self.titled(), 'metal gate'), [])
        # of two words that hardly any recording holds, neither is more telling: then the title decides
        few = self.titled(*[f'horse {i}' for i in range(5)], 'mower', *[f'pipe {i}' for i in range(10)])
        few['files'][5]['tags'] = ['grass']
        self.assertEqual(self.found(few, 'horse grass')[0], 'mower')
        with mock.patch.object(samples, 'RARE', 3):
            self.assertEqual(set(self.found(few, 'horse grass')[:5]), {f'horse {i}' for i in range(5)})

    def test_a_text_with_no_latin_word_finds_nothing(self):
        samples.add(as_folder(self.folder / 'Wood Pack', pack_members()), self.library, licence='CC0-1.0')
        index = samples.load_index(self.library)
        for text in ('揮劍', '剣', '검', '!!!', ''):
            self.assertEqual(samples.find(index, text), [], text)
            self.assertFalse(samples.searchable(text), text)
        self.assertEqual(len([f for f in samples.find(index, '木 wood knock') if 'matched_words' not in f]), 2)    # the words it can read still count
        self.assertTrue(samples.searchable('木 wood'))
        self.assertTrue(samples.searchable('12345'))


class Layer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        folder = helpers.scratch('samples_layer')
        cls.library_path = folder / 'library'
        samples.add(as_folder(folder / 'test-sounds', pack_members(
            extra={'Audio/high_7k.wav': wav_bytes(tone(7000, 0.3))})), cls.library_path, licence='CC0-1.0')
        cls.library = samples.Library(cls.library_path)

    def render(self, src, length=0.3, channels=1):
        layer = {'source': dict({'type': 'sample', 'library': 'test-sounds'}, **src), 'length': length}
        return synth.render_sound({'layers': [layer]}, seed=1, channels=channels, samples=self.library)

    def test_a_recording_plays_at_its_pitch_at_48_khz_and_at_the_recordings_level(self):
        x = self.render({'file': 'woodKnock_light_000'}, length=0.25)
        self.assertAlmostEqual(dominant_hz(x[:9600]), 600, delta=8)
        self.assertAlmostEqual(float(np.max(np.abs(x))), samples.PEAK, delta=0.02)

    def test_offset_reverse_and_cents(self):
        plain = self.render({'file': 'woodKnock_light_000'})
        later = self.render({'file': 'woodKnock_light_000', 'offset': 0.1})
        self.assertLess(float(np.max(np.abs(later[:2400]))), float(np.max(np.abs(plain[:2400]))) * 0.8)
        backwards = self.render({'file': 'woodKnock_light_000', 'reverse': True}, length=0.3)
        self.assertGreater(float(np.max(np.abs(backwards[-4800:]))), float(np.max(np.abs(backwards[:4800]))))
        up = self.render({'file': 'woodKnock_light_000', 'cents': 1200}, length=0.12)
        self.assertAlmostEqual(dominant_hz(up[:4800]), 1200, delta=20)

    def test_four_octaves_each_way_stay_band_limited_and_only_the_needed_part_is_resampled(self):
        down = self.render({'file': 'woodKnock_light_000', 'cents': -3600}, length=2.4)
        self.assertAlmostEqual(dominant_hz(down), 75, delta=3)             # 600 Hz three octaves lower
        env = np.abs(down[:, 0])
        self.assertGreater(float(np.max(env[int(1.6 * RATE):int(2.0 * RATE)])), 0.01)   # 0.3 s now lasts 2.4 s
        # 7 kHz two octaves up is 28 kHz, above 24 kHz: band-limited, it vanishes instead of folding back
        up = self.render({'file': 'high_7k', 'cents': 2400}, length=0.05)
        self.assertLess(float(np.max(np.abs(up))), 1e-3)
        quick = self.render({'file': 'woodKnock_light_000', 'cents': -4800, 'offset': 0.0}, length=0.5)
        self.assertLess(len(quick), int(0.6 * RATE))           # the layer's length, not the 4.8 s the slowing makes
        from unittest import mock
        seen = []
        real = synth.recorded.detune
        with mock.patch.object(synth.recorded, 'detune', side_effect=lambda x, c: (seen.append(len(x)), real(x, c))[1]):
            self.render({'file': 'woodKnock_light_000', 'cents': 2400}, length=0.01)
        self.assertLessEqual(seen[0], int(0.01 * RATE * 4) + 4096 + 1)   # only what the layer reaches, not all 14,400
        for cents, ok in ((4800, True), (-4800, True), (4900, False), (-4900, False)):
            src = {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000', 'cents': cents}
            try:
                project.validate({'schema': 'sound-effects/1', 'title': 't', 'sounds': [
                    {'id': 'x', 'category': 'impact', 'layers': [{'source': src, 'length': 0.3}]}]})
                accepted = True
            except project.ProjectError:
                accepted = False
            self.assertEqual(accepted, ok, cents)

    def test_a_mono_sound_takes_the_louder_channel(self):
        folder = helpers.scratch('samples_channels')
        samples.add(as_folder(folder / 'test-sounds', pack_members(
            extra={'Audio/woodKnock_light_000.wav': wav_bytes(tone(600, 0.3, right=-0.3))})), folder / 'library', licence='CC0-1.0')
        library = samples.Library(folder / 'library')
        layer = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.3}
        mono = synth.render_sound({'layers': [layer]}, seed=1, channels=1, samples=library)
        stereo = synth.render_sound({'layers': [layer]}, seed=1, channels=2, samples=library)
        self.assertAlmostEqual(float(np.max(np.abs(mono))), samples.PEAK, delta=0.02)
        self.assertGreater(float(np.corrcoef(stereo[:, 0], stereo[:, 1])[0, 1]), 0.99)    # no cancelling pair

    def test_each_variant_takes_its_take_in_turn(self):
        p = project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 3, 'sounds': [
            {'id': 'knock', 'category': 'impact', 'layers': [
                {'source': {'type': 'sample', 'library': 'test-sounds',
                            'file': ['woodKnock_light_000', 'woodKnock_light_001']}, 'length': 0.3}]}]})
        sound = p['sounds'][0]
        chosen = [variants.spec_for(sound, p['seed'], v)[0]['layers'][0]['source']['file'] for v in range(3)]
        self.assertEqual(chosen, ['woodKnock_light_000', 'woodKnock_light_001', 'woodKnock_light_000'])

    def test_a_take_can_start_at_its_own_offset(self):
        # a field recording of someone walking holds many steps: each take names its step's time
        p = project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 3, 'sounds': [
            {'id': 'step', 'category': 'impact', 'layers': [
                {'source': {'type': 'sample', 'library': 'fsd50k-eval', 'offset': 0.1,
                            'file': [{'file': '427684', 'offset': 1.25}, {'file': '427684', 'offset': 2.5},
                                     '423710']}, 'length': 0.3}]}]})
        sound = p['sounds'][0]
        chosen = [variants.spec_for(sound, p['seed'], v)[0]['layers'][0]['source'] for v in range(3)]
        self.assertEqual([(s['file'], s['offset']) for s in chosen],
                         [('427684', 1.25), ('427684', 2.5), ('423710', 0.1)])

    def test_without_a_library_or_with_a_refused_licence_the_layer_stops(self):
        layer = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.3}
        with self.assertRaises(ValueError) as caught:
            synth.render_sound({'layers': [layer]}, seed=1)
        self.assertIn('--samples', str(caught.exception))
        index = samples.load_index(self.library_path)
        for f in index['files']:
            f['licence'] = 'CC-BY-ND-4.0'
        folder = helpers.scratch('samples_refused')
        (folder / 'index.json').write_text(json.dumps(index), encoding='utf-8')
        with self.assertRaises(samples.SampleError) as caught:
            samples.Library(folder).recording('test-sounds', 'woodKnock_light_000')
        self.assertIn('adapted material', str(caught.exception))
        with self.assertRaises(samples.SampleError) as caught:
            self.library.recording('test-sounds', 'woodKnock_heavy_000')
        self.assertIn('no recording', str(caught.exception))


class Records(unittest.TestCase):
    def render_with(self, licence_text, licence='CC0-1.0', author='', name=''):
        from sfxlib import export, render
        folder = helpers.scratch(f'samples_records_{name or licence or "file"}')
        samples.add(as_folder(folder / 'test-sounds', pack_members(licence_text=licence_text)), folder / 'library',
                    licence=licence, author=author, page='https://example.invalid/pack')
        proj = project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 2, 'sounds': [
            {'id': 'knock', 'category': 'impact', 'layers': [
                {'source': {'type': 'sample', 'library': 'test-sounds',
                            'file': ['woodKnock_light_000', 'woodKnock_light_001']}, 'length': 0.3},
                {'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 110, 'gain_db': -6}]},
            {'id': 'beep', 'category': 'ui', 'layers': [
                {'source': {'type': 'osc', 'wave': 'triangle'}, 'length': 0.1, 'pitch': 880}]}]})
        out = folder / 'render'
        render.render(proj, out, samples=folder / 'library')
        resolved = json.loads((out / 'resolved.json').read_text(encoding='utf-8'))
        manifest = export.export(out, folder / 'export', 'generic')
        page = (out / 'audition.html').read_text(encoding='utf-8')
        return folder, resolved, manifest, page

    def test_the_render_and_its_exports_name_every_recording_and_say_no_credit_is_needed(self):
        folder, resolved, manifest, page = self.render_with(CC0_TEXT)
        index = {f['file']: f for f in samples.load_index(folder / 'library')['files']}
        self.assertEqual([(r['file'], r['licence'], r['sha256'], r['conditions']) for r in resolved['recordings']],
                         [(name, 'CC0-1.0', index[name]['sha256'], [])
                          for name in ('woodKnock_light_000', 'woodKnock_light_001')])
        self.assertEqual(manifest['recordings'], resolved['recordings'])
        self.assertIn('no credit', manifest['recordings_note'])
        self.assertIn('no credit', page)

    def test_a_licence_with_conditions_is_carried_into_every_record(self):
        folder, resolved, manifest, page = self.render_with(BY_TEXT, licence='CC-BY-4.0', author='A. Recordist')
        self.assertTrue(all(r['conditions'] == ['attribution'] for r in resolved['recordings']))
        self.assertIn('Credits:', manifest['recordings_note'])
        self.assertIn('A. Recordist', manifest['recordings_note'])
        self.assertNotIn('no credit', manifest['recordings_note'])
        self.assertIn('A. Recordist', page)
        pack = resolved['recordings'][0]['library']
        for text in (manifest['recordings_note'], page):                            # and where the pack's own words are
            self.assertIn(f'{pack}/LICENCE-*', text)
        self.assertEqual([p.read_text(encoding='utf-8') for p in (folder / 'library').glob(f'{pack}/LICENCE-*')], [BY_TEXT])
        shouted = ['RENDER/Master'] if (folder / 'RENDER').is_dir() else []                                     # where a file system does not mind
        for made in ('render', 'render/master', 'export', 'export/sfx/16bit', *shouted):                       # nor does a page made of its files later forget who it was
            text = listen.build([folder / made], folder / 'heard.html')[0].read_text(encoding='utf-8')
            data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S)[1])
            credits = data['credits']
            self.assertFalse([s['name'] for s in data['sounds'] if s['unsaid']], made)                          # one without a recording in it is known too: it was designed here
            self.assertEqual([re.sub(r'.*"(.*?)" by (.*?) .*, CC-BY.* \((.*)\)$', r'\1 \2 \3', c).replace('master/', '').replace('sfx/', '').replace('16bit/', '').replace('24bit/', '')
                              for c in credits], [f"woodKnock_light_000 A. {'knock_01.wav, knock_01.wav' if made == 'export' else 'knock_01.wav'}",
                                                  f"woodKnock_light_001 A. {'knock_02.wav, knock_02.wav' if made == 'export' else 'knock_02.wav'}"], made)
        (folder / 'render/master').rename(folder / 'render/Master')                                             # as somebody who tidies up may write it
        text = listen.build([folder / 'render/Master'], folder / 'heard.html')[0].read_text(encoding='utf-8')
        self.assertEqual(len(json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S)[1])['credits']), 2)

    def test_a_file_of_a_render_or_an_export_keeps_whom_it_credits_wherever_it_goes(self):
        """On a page made through a link to its folder, and in a game that `fit` puts it into, nobody was named; and nothing was said where the record had been cut off."""
        from test_import_safety import link_dir
        folder, _, _, _ = self.render_with(BY_TEXT, licence='CC-BY-4.0', author='A. Recordist', name='carried')

        def run(*asked, code=0):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(sfx.main([str(a) for a in asked]), code, out.getvalue())
            return out.getvalue()

        def credits(path):
            run('listen', path, '--output', folder / 'heard.html')
            return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', (folder / 'heard.html').read_text(encoding='utf-8'), re.S)[1])['credits']
        for name, made in (('to_render', 'render/master'), ('to_export', 'export/sfx')):
            link_dir(folder / name, folder / made)
            self.assertEqual(len(credits(folder / name)), 2, name)
        for n, clip in enumerate(('render/master/knock_01.wav', 'export/sfx/16bit/knock_01.wav', 'to_export/16bit/knock_01.wav')):
            into = folder / f'game_{n}/sounds'
            said = run('fit', f'door={folder / clip}', f'both={folder / clip}+{folder / "render/master/beep_01.wav"}', folder / 'render/master/beep_01.wav', '--into', into)
            self.assertRegex(said, r'To be credited: "woodKnock_light_00[01]" by A\. Recordist .*, CC-BY-4\.0')
            self.assertNotIn('Not on record', said)                                                                # a sound that was designed here is known, one without a recording in it too
            rows = json.loads((folder / f'game_{n}/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
            self.assertRegex(rows['beep_01.wav']['by'], r'^designed with sound-effects \d')
            self.assertEqual({name: 'A. Recordist' in json.dumps(row) for name, row in rows.items()}, {'door.wav': True, 'both.wav': True, 'beep_01.wav': False})
            (line,) = credits(into)
            self.assertRegex(line, r'A\. Recordist.*\(both\.wav, door\.wav\)$')
        for made, record, clip in (('render', 'resolved.json', 'master/knock_01.wav'), ('export', 'manifest.json', 'sfx/16bit/knock_01.wav')):
            whole = (folder / made / record).read_text(encoding='utf-8')
            (folder / made / record).write_text(json.dumps(json.loads(whole), separators=(',', ':')), encoding='utf-8')                  # as a tool that makes files smaller leaves it
            self.assertEqual(len(credits(folder / made / clip)), 1)
            (folder / made / record).write_text(json.dumps({**json.loads(whole), 'a_note': 'x' * 2000}, sort_keys=True, indent=4), encoding='utf-8')               # or an editor that puts it in order
            self.assertEqual(len(credits(folder / made / clip)), 1)
            (folder / made / record).write_text(whole, encoding='utf-8-sig')                                                             # or Windows PowerShell, with a byte order mark
            self.assertEqual(len(credits(folder / made / clip)), 1)
            unlisted = 'a sound in it names a recording that it does not list'
            for spoiled, why in ((lambda held: held.pop('recordings'), unlisted), (lambda held: held.update(recordings=[]), unlisted), (lambda held: [r.pop('licence') for r in held['recordings']], "'licence'")):
                held = json.loads(whole)                                                                                                 # somebody tidied it up
                spoiled(held)
                (folder / made / record).write_text(json.dumps(held), encoding='utf-8')
                self.assertRegex(run('fit', f'door={folder / made / clip}', '--into', folder / 'other', code=1), rf'{record} cannot be read \({why}\): mend it, or move it away, and run this again\n1 fault')
            (folder / made / record).write_text(whole[:len(whole) // 2], encoding='utf-8')
            self.assertRegex(run('listen', folder / made / clip, '--output', folder / 'heard.html'), rf'Left out, 1: {record}: .*cannot be read.*whom it credits is not on the page')
            self.assertRegex(run('fit', f'door={folder / made / clip}', '--into', folder / 'other', code=1), rf'{record} cannot be read \(.*\): mend it, or move it away, and run this again\n1 fault')
            (folder / made / record).write_text('{"name": "a web page", "icons": [', encoding='utf-8')                                   # somebody else's, whatever is wrong with it
            run('fit', f'door={folder / made / clip}', '--into', folder / f'other_{made}')
            for theirs in ('{"sfx": %s}', '[%s]'):                                                                                       # and a list of theirs that ours was put into
                (folder / made / record).write_text(theirs % whole, encoding='utf-8')
                run('fit', f'door={folder / made / clip}', '--into', folder / f'other_{made}')

    def test_a_finished_file_that_was_changed_by_hand_is_said_to_be_by_its_export_and_its_page(self):
        """Somebody had laid a recording over a file that has none in it: the export and the page took it for the one that was made here, and so did all that were given the exported one."""
        folder, _, before, _ = self.render_with(BY_TEXT, licence='CC-BY-4.0', author='A. Recordist', name='laid_over')
        masters, since = folder / 'render/master', 'Changed since they were rendered, so what is written down of them (how they were made, whom to credit) may not hold: '

        def run(*asked):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(sfx.main([str(a) for a in asked]), 0, out.getvalue())
            return out.getvalue()

        def exported(name):
            said = run('export', folder / 'render', '--target', 'generic', '--output', folder / name)
            return said, json.loads((folder / name / 'manifest.json').read_text(encoding='utf-8'))
        blob = (masters / 'knock_01.wav').read_bytes()
        (masters / 'knock_01.wav').write_bytes(blob + b'LIST' + (12).to_bytes(4, 'little') + b'INFOINAMgate')                          # given a title: the same sound
        self.assertEqual((exported('titled')[1]['flags'], exported('titled_2')[1]['recordings_note']), ([], before['recordings_note']))
        (masters / 'beep_01.wav').write_bytes((masters / 'knock_02.wav').read_bytes())
        wav.write(masters / 'knock_02.wav', 0.5 * wav.read(masters / 'knock_02.wav')[0], bits=24)
        said, manifest = exported('changed')
        self.assertIn('2 flag(s):\n', said)
        self.assertIn('  [changed] knock_02.wav: changed by hand since it was rendered, so what is written down of it here (how it was made, whom to credit) may not hold: ask the user what it is now\n', said)
        self.assertIn('  [changed] beep_01.wav: holds the sound rendered as knock_02.wav, laid here by hand since, and is credited as that one: ask the user whether it is meant to\n', said)
        self.assertEqual([f['path'] for s in manifest['sounds'] for f in s['files'] if f.get('changed')], [f'sfx/{bits}bit/knock_02.wav' for bits in (16, 24)])
        self.assertTrue(manifest['recordings_note'].endswith(f'{since}knock_02.wav. Changed about since they were rendered, and credited as what they are now: beep_01.wav holds what was rendered as knock_02.wav.'))
        self.assertIn('Only these sounds use them: knock.', before['recordings_note'])
        self.assertNotIn('Only these sounds use them', manifest['recordings_note'])                                                                      # the beep does too, by now
        run('audition', folder / 'render')
        page = (folder / 'render/audition.html').read_text(encoding='utf-8')
        self.assertEqual(json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1])['recordings_note'], manifest['recordings_note'])
        for n, (name, word) in enumerate((('knock_01', None), ('knock_02', 'Changed since'), ('beep_01', None), ('beep_02', None))):          # and none that is given the exported file takes it for that
            said = run('fit', folder / f'changed/sfx/16bit/{name}.wav', '--into', folder / f'game_{n}')
            self.assertEqual([w for w in ('Changed since', 'Not on record') if w in said], [word] * bool(word), said)
            self.assertEqual('by A. Recordist' in said, name != 'beep_02', said)
        listed = folder / 'render/files.json'
        listed.write_text(json.dumps([row for row in json.loads(listed.read_text(encoding='utf-8')) if row['path'] != 'master/beep_01.wav']), encoding='utf-8')
        self.assertEqual([flag['file'] for flag in exported('listed')[1]['flags']], ['master/knock_02.wav'])                                            # of one that its list does not have nothing is known
        listed.rename(folder / 'render/files.old')
        self.assertEqual(exported('unlisted')[1]['flags'], [])                                                                                          # nor of any where there is no list

    def test_a_loop_of_an_export_for_godot_is_no_frame_longer_in_a_game(self):
        """It holds its first frame once more after its end; what was made of it had that in the loop, and one more after it."""
        folder = helpers.scratch('samples_records_godot')
        (folder / 'out/sfx').mkdir(parents=True)
        t = np.arange(RATE) / RATE
        hum = 0.2 * np.sin(2 * np.pi * 110 * t) * (1 + 0.3 * np.sin(2 * np.pi * 3 * t))
        wav.write(folder / 'out/sfx/hum_01.wav', np.append(hum, hum[0])[:, None], rate=RATE, bits=16)
        (folder / 'out/manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.5.3', 'recordings': [], 'sounds': [
            {'id': 'hum', 'use': 'loop', 'files': [{'path': 'sfx/hum_01.wav', 'loop': {'start': 0, 'end': RATE}, 'frames': RATE + 1}]}]}), encoding='utf-8')
        for n, (more, frames) in enumerate((((), RATE), (('--target', 'godot'), RATE + 1))):
            for keep in ('', ',keep'):
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(sfx.main(['fit', f'hum={folder / "out/sfx/hum_01.wav"}{keep}', '--into', str(folder / f'game{n}{keep[1:]}'), *more]), 0, out.getvalue())
                self.assertEqual(wav.info(folder / f'game{n}{keep[1:]}/hum.wav')['frames'], frames)

    def test_a_loop_of_an_export_goes_round_on_the_page_and_in_a_game(self):
        """In a format that does not say so itself, a gust of wind was played once, and faded out."""
        folder = helpers.scratch('samples_records_loop')
        t = np.arange(3 * RATE) / RATE
        gust = 0.15 * np.random.default_rng(3).standard_normal(3 * RATE) * np.exp(-8 * (t / 3 - 0.5) ** 2) * np.where(np.abs(t - 1.5) > 1.4, 0.02, 1)
        (folder / 'out/sfx').mkdir(parents=True)
        wav.write(folder / 'out/sfx/wind_01.wav', gust[:, None], rate=RATE, bits=16)
        wav.write(folder / 'out/sfx/puff_01.wav', gust[:, None], rate=RATE, bits=16)
        clock = 0.0002 * np.random.default_rng(4).standard_normal(int(1.5 * RATE))                                      # designed to limp: it is not put into step
        for a in (0.2, 1.2):
            clock[int(a * RATE):][:5760] += 0.6 * np.sin(2 * np.pi * 1600 * t[:5760]) * np.exp(-t[:5760] / 0.02)
        wav.write(folder / 'out/sfx/clock_01.wav', clock[:, None], rate=RATE, bits=16)
        alarm = 0.4 * np.sin(2 * np.pi * 660 * t[:int(1.2 * RATE)]) * np.minimum(1, np.minimum(t[:int(1.2 * RATE)] / 0.01, t[:int(1.2 * RATE)][::-1] / 0.03))
        wav.write(folder / 'out/sfx/alarm_01.wav', alarm[:, None], rate=RATE, bits=16)                                  # ends as it starts, and is to be heard once
        (folder / 'out/manifest.json').write_text(json.dumps({'schema': 'sound-effects-export/1', 'made_by': 'sound-effects 0.6.0', 'sounds': [
            {'id': name, 'use': use, 'files': [{'path': f'sfx/{name}_01.wav'}]} for name, use in (('wind', 'loop'), ('puff', 'one_shot'), ('clock', 'loop'), ('alarm', 'one_shot'))]}), encoding='utf-8')
        page = listen.build([folder / 'out'], folder / 'heard.html')[0].read_text(encoding='utf-8')
        rows = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page, re.S)[1])['sounds']
        self.assertEqual([(row['name'], row['loop']) for row in rows], [('sfx/alarm_01.wav', False), ('sfx/clock_01.wav', True), ('sfx/puff_01.wav', False), ('sfx/wind_01.wav', True)])
        with contextlib.redirect_stdout(io.StringIO()):                                                                 # `keep` asks for its silence, not that it plays once
            sfx.main(['fit', f'{folder / "out/sfx/wind_01.wav"},keep', '--into', str(folder / 'kept/sounds')])
        kept = json.loads((folder / 'kept/sounds.origin.json').read_text(encoding='utf-8'))['sounds']['wind_01.wav']
        self.assertEqual((kept['loop'], kept['level'], wav.info(folder / 'kept/sounds/wind_01.wav')['frames']), (True, -30, len(gust)))
        with contextlib.redirect_stdout(io.StringIO()):
            sfx.main(['fit', str(folder / 'out/sfx'), f'part={folder / "out/sfx/wind_01.wav"},to=1.5', '--into', str(folder / 'game/sounds')])
            sfx.main(['fit', f'part={folder / "out/sfx/wind_01.wav"},to=1.5', '--into', str(folder / 'game/sounds')])
        made = json.loads((folder / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual({name: row['loop'] for name, row in made.items()}, {'alarm_01.wav': False, 'clock_01.wav': True, 'puff_01.wav': False, 'part.wav': False})
        with contextlib.redirect_stdout(io.StringIO()):
            sfx.main(['fit', str(folder / 'out/sfx'), '--into', str(folder / 'again/sounds')])
        made = json.loads((folder / 'again/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual({name: row['loop'] for name, row in made.items()}, {'alarm_01.wav': False, 'clock_01.wav': True, 'puff_01.wav': False, 'wind_01.wav': True})
        self.assertEqual([wav.info(folder / 'again/sounds' / f'{name}_01.wav')['frames'] for name in ('clock', 'wind')], [len(clock), len(gust)])

    def test_a_notice_the_import_does_not_keep_is_not_said_to_be_in_the_library(self):
        folder = helpers.scratch('samples_notice')
        notice = b'Copyright 2026 Example Recordist. Supplied without warranty. Earlier changes: trimmed.\n'
        samples.add(as_folder(folder / 'pack', pack_members(licence_text=BY_TEXT, extra={'NOTICE.txt': notice})), folder / 'library', licence='CC-BY-4.0', author='A. Recordist')
        self.assertEqual([p.name for p in (folder / 'library').glob('pack/LICENCE-*')], ['LICENCE-1-License.txt'])
        text = licences.note([samples.Library(folder / 'library').provenance('pack', 'woodKnock_light_000')])
        self.assertIn('(pack/LICENCE-*); look for others in the packs as they came.', text)
        guide = ' '.join((helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'designing.md').read_text(encoding='utf-8').split())
        self.assertIn("the documents the import kept are in the pack's folder of the library (`LICENCE-*`), others only in the pack as it came", guide)

    def test_wav_recordings_need_no_ffmpeg_whatever_the_configuration_names(self):
        from sfxlib import render
        folder = helpers.scratch('samples_no_ffmpeg')
        samples.add(as_folder(folder / 'test-sounds', pack_members()), folder / 'library', licence='CC0-1.0')
        proj = project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 1, 'sounds': [
            {'id': 'knock', 'category': 'impact', 'layers': [
                {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.3}]}]})
        for n, config in enumerate(({'soundfonts': {}}, {'ffmpeg': {'path': str(folder / 'gone.exe')}})):
            report = render.render(proj, folder / f'render_{n}', config=config, samples=folder / 'library', page=False)
            self.assertEqual(report['files'], 1)

    def test_a_render_without_recordings_records_none(self):
        from sfxlib import render
        folder = helpers.scratch('samples_none')
        proj = project.validate({'schema': 'sound-effects/1', 'title': 't', 'variants': 1, 'sounds': [
            {'id': 'beep', 'category': 'ui', 'layers': [
                {'source': {'type': 'osc', 'wave': 'triangle'}, 'length': 0.1, 'pitch': 880}]}]})
        render.render(proj, folder / 'render')
        resolved = json.loads((folder / 'render' / 'resolved.json').read_text(encoding='utf-8'))
        self.assertNotIn('recordings', resolved)


class CommandLine(unittest.TestCase):
    def run_sfx(self, *args, env=None):
        import subprocess
        import sys
        return subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), *map(str, args)], capture_output=True,
                              text=True, encoding='utf-8', errors='replace', env=env or helpers.child_env(),
                              timeout=300)

    def test_samples_explains_imports_finds_and_renders(self):
        folder = helpers.scratch('samples_cli')
        env = dict(helpers.child_env(), SFX_SKILL_LIBRARY=str(folder / 'default_library'))
        proc = self.run_sfx('samples', env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('--download-fsd50k', proc.stdout)
        self.assertIn('--add FOLDER_OR_ZIP', proc.stdout)
        src = as_folder(folder / 'Wood Pack', pack_members())
        proc = self.run_sfx('samples', '--add', src, env=env)               # it asks first, quoting the licence file
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn('Creative Commons Zero', proc.stdout)
        self.assertFalse((folder / 'default_library' / samples.INDEX).exists())
        proc = self.run_sfx('samples', '--add', src, '--licence', 'CC0-1.0', env=env)       # into the default library
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('wood-pack: 3 recordings added', proc.stdout)
        self.assertIn('licence CC0-1.0', proc.stdout)
        self.assertTrue((folder / 'default_library' / samples.INDEX).is_file())
        proc = self.run_sfx('samples', '--find', 'wood knock', env=env)
        self.assertIn('wood-pack/woodKnock_light_000', proc.stdout)
        footsteps = [line for line in proc.stdout.splitlines() if 'footstep' in line]          # two hold both words: those holding one follow, marked
        self.assertTrue(footsteps and all('(holds only: wood)' in line for line in footsteps), proc.stdout)
        self.assertLess(proc.stdout.index('woodKnock_light_000'), proc.stdout.index('footstep'))
        unsure = as_folder(folder / 'unsure', pack_members(licence_text=None))
        proc = self.run_sfx('samples', '--add', unsure, env=env)
        self.assertEqual(proc.returncode, 1)
        self.assertIn('ask the person', proc.stdout)
        project_path = folder / 'project.json'
        project_path.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 't', 'variants': 1, 'sounds': [
            {'id': 'knock', 'category': 'impact', 'layers': [
                {'source': {'type': 'sample', 'library': 'wood-pack', 'file': 'woodKnock_light_000'},
                 'length': 0.3}]}]}), encoding='utf-8')
        proc = self.run_sfx('render', project_path, '--output', folder / 'render', env=env)   # default library
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_a_search_says_how_many_sounds_a_recording_holds(self):
        """To find the four steps they wanted, agents cut the recordings up and drew their levels first."""
        folder = helpers.scratch('samples_cli_holds')
        t = np.arange(int(0.45 * RATE)) / RATE
        knock = 0.5 * np.sin(2 * np.pi * 700 * t) * np.exp(-t / 0.03)
        (folder / 'Knocks').mkdir()
        wav.write(folder / 'Knocks' / 'wood_knock_five.wav', np.tile(knock, 5)[:, None], rate=RATE, bits=16)
        wav.write(folder / 'Knocks' / 'wood_knock_nine.wav', np.tile(knock, 9)[:, None], rate=RATE, bits=16)
        wav.write(folder / 'Knocks' / 'wood_knock_one.wav', knock[:, None], rate=RATE, bits=16)
        wav.write(folder / 'Knocks' / 'wood_knock_long.wav', np.tile(knock, 140)[:, None], rate=RATE, bits=16)          # 63 s: not read for it
        for name, count in (('rain', 24), ('few', 6)):                     # quick ones in a hiss
            quick = np.tile(knock[:int(0.2 * RATE)], count) + 10 ** (-36 / 20) * np.random.default_rng(1).standard_normal(count * int(0.2 * RATE)) / 4
            wav.write(folder / 'Knocks' / f'wood_knock_{name}.wav', quick[:, None], rate=RATE, bits=16)
        samples.add(folder / 'Knocks', folder / 'library', licence='own')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sfx.main(['samples', '--library', str(folder / 'library'), '--find', 'wood knock']), 0)
        lines = {name: next(line for line in out.getvalue().splitlines() if name in line) for name in ('wood_knock_five', 'wood_knock_nine', 'wood_knock_one', 'wood_knock_long', 'wood_knock_rain', 'wood_knock_few')}
        self.assertRegex(lines['wood_knock_nine'], r'; 9 sounds, the best 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s$')
        self.assertRegex(lines['wood_knock_five'], r'; 5 sounds, 0\.\d\d(?: to 0\.\d\d)? s long, at 0\.00-0\.[12]\d 0\.4[45]-0\.[56]\d 0\.(?:89|90)-1\.[01]\d 1\.3[45]-1\.[45]\d 1\.(?:79|80)-[12]\.[09]\d s$')
        self.assertRegex(lines['wood_knock_one'], r'; one sound of 0\.\d\d s$')
        self.assertNotRegex(lines['wood_knock_long'], 'sound|strikes')
        self.assertRegex(lines['wood_knock_rain'], r'; 24 strikes in one sound of 4\.\d\d s, the best 0\.\d\d to 0\.\d\d s long, at (?:\d\.\d\d-\d\.\d\d ){6}s$')
        self.assertRegex(lines['wood_knock_few'], r'; 6 strikes in one sound of 1\.\d\d s, 0\.\d\d to 0\.\d\d s long, at (?:\d\.\d\d-\d\.\d\d ){6}s$')
        steps = np.concatenate([p for _ in range(3) for p in (np.tile(knock[:int(0.3 * RATE)], 8), np.zeros(int(0.5 * RATE)))])
        (folder / 'Runs').mkdir()
        wav.write(folder / 'Runs' / 'hall_run.wav', steps[:, None], rate=RATE, bits=16)
        slow = 0.5 * np.sin(2 * np.pi * 700 * t) * np.exp(-t / 0.12)        # each rings into the next, and the end of a run dies away
        wav.write(folder / 'Runs' / 'stair_run.wav', np.concatenate([p for _ in range(2) for p in (np.tile(slow, 5), np.zeros(int(0.5 * RATE)))])[:, None], rate=RATE, bits=16)
        knocks = np.zeros(int(6.5 * RATE))                                   # three double knocks and a rest, twice: two close together are one take, and it is the single ones that are told
        for a in (0.0, 0.22, 0.95, 1.17, 1.9, 2.12, 3.3, 3.52, 4.25, 4.47, 5.2, 5.42):
            t = np.arange(int(0.8 * RATE)) / RATE
            knocks[int(a * RATE):][:len(t)] += 0.4 * np.sin(2 * np.pi * 700 * t) * np.exp(-t / 0.12)
        wav.write(folder / 'Runs' / 'door_run.wav', knocks[:, None], rate=RATE, bits=16)
        pairs = np.random.default_rng(2).standard_normal(3 * RATE) * 10 ** (-52 / 20)                       # double knocks in the noise of a room: four takes, eight strikes
        for a in (0.1, 0.32, 0.7, 0.92, 1.3, 1.52, 1.9, 2.12):
            t = np.arange(int(0.3 * RATE)) / RATE
            pairs[int(a * RATE):][:len(t)] += 0.5 * np.sin(2 * np.pi * 500 * t) * np.exp(-t / 0.05)
        wav.write(folder / 'Runs' / 'room_run.wav', pairs[:, None], rate=RATE, bits=16)
        samples.add(folder / 'Runs', folder / 'runs_library', licence='own')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sfx.main(['samples', '--library', str(folder / 'runs_library'), '--find', 'run']), 0)
        self.assertNotIn('What it holds is told of', out.getvalue())
        with contextlib.redirect_stdout(io.StringIO()) as some, mock.patch.object(library_cli, 'FIND_SHOWN', 3):
            self.assertEqual(sfx.main(['samples', '--library', str(folder / 'runs_library'), '--find', 'run', '--limit', '0']), 0)
        self.assertEqual([sum('strikes' in line for line in some.getvalue().splitlines() if line.startswith('  runs/')), some.getvalue().count('What it holds is told of the first 3 whose files have to be read for that, not of 1 more')], [3, 1])
        lines = {name: next(line for line in out.getvalue().splitlines() if name in line) for name in ('hall_run', 'stair_run', 'door_run', 'room_run')}
        self.assertRegex(lines['room_run'], r'; 8 strikes in one sound of 2\.\d\d s, the best 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s$')
        self.assertRegex(lines['hall_run'], r'; 24 strikes in 3 sounds, the best 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s$')
        self.assertRegex(lines['stair_run'], r'; 10 strikes in 2 sounds, the best 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s$')
        self.assertRegex(lines['door_run'], r'; 12 strikes in 2 sounds, the best 0\.\d\d(?: to 0\.\d\d)? s long, at (?:\d\.\d\d-\d\.\d\d ){6}s$')
        ff = helpers.ffmpeg_or_none()
        if ff:                                                             # a phone records in none of the formats that this skill reads by itself
            import subprocess
            (folder / 'Phone').mkdir()
            for ending in ('m4a', 'flac'):
                subprocess.run([str(ff), '-v', 'error', '-i', str(folder / 'Knocks/wood_knock_five.wav'), str(folder / f'Phone/door_knock_{ending}.{ending}')], check=True)
            samples.add(folder / 'Phone', folder / 'library', licence='own', ffmpeg=ff)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(sfx.main(['samples', '--library', str(folder / 'library'), '--find', 'door knock', '--ffmpeg', str(ff)]), 0)
            self.assertEqual([len(re.findall(r'; 5 sounds, 0\.\d\d(?: to 0\.\d\d)? s long, at 0\.0', line)) for line in out.getvalue().splitlines() if 'phone/door' in line], [1, 1], out.getvalue())
            (folder / 'Packed').mkdir()                                    # and an old game's WAV may be packed, which FFmpeg reads too
            subprocess.run([str(ff), '-v', 'error', '-i', str(folder / 'Knocks/wood_knock_five.wav'), '-c:a', 'adpcm_ms', str(folder / 'Packed/gate_knock.wav')], check=True)
            samples.add(folder / 'Packed', folder / 'packed_library', licence='own', ffmpeg=ff)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(sfx.main(['samples', '--library', str(folder / 'packed_library'), '--find', 'gate knock', '--ffmpeg', str(ff)]), 0)
            self.assertRegex(next(line for line in out.getvalue().splitlines() if 'packed/gate' in line), r'; 5 sounds, 0\.\d\d(?: to 0\.\d\d)? s long, at 0\.0')
        (folder / 'library' / next(f['path'] for f in samples.load_index(folder / 'library')['files'] if 'five' in f['file'])).write_bytes(b'not a sound')
        out = io.StringIO()
        with contextlib.redirect_stdout(out):                              # one that cannot be read is listed all the same
            self.assertEqual(sfx.main(['samples', '--library', str(folder / 'library'), '--find', 'wood knock']), 0)
        self.assertIn('wood_knock_five', out.getvalue())

    def test_several_searches_in_one_command(self):
        """A gate, its latch and the steps to it took an agent four commands to look for."""
        folder = helpers.scratch('samples_cli_several')
        library = folder / 'library'
        (folder / 'Yard').mkdir()
        for i, name in enumerate(('gate_creak', 'latch_click', 'snow_step')):
            wav.write(folder / 'Yard' / f'{name}.wav', np.sin(np.arange(4800) * (0.05 + 0.01 * i))[:, None] * 0.5, rate=RATE, bits=16)
        samples.add(folder / 'Yard', library, licence='own')

        def told(*args, code=0):
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                self.assertEqual(sfx.main(['samples', '--library', str(library), *args]), code, out.getvalue())
            return out.getvalue()
        out = told('--find', 'gate', '--find', 'snow')
        places = [out.index(words) for words in ("'gate':", 'yard/gate_creak', "'snow':", 'yard/snow_step')]
        self.assertEqual(places, sorted(places))
        self.assertNotIn('latch', out)
        self.assertEqual((out.count('fit NAME='), out.count('samples --events PACK/FILE'), out.count('--map PACK/FILE')), (1, 1, 1))
        self.assertNotIn("'gate':", told('--find', 'gate'))
        out = told('--find', 'gate', '--find', '揮劍', code=1)                              # what it cannot read keeps the other list back no more
        self.assertLess(out.index("'揮劍' holds no letters"), out.index('gate_creak'))
        self.assertNotIn('gate_creak', told('--find', 'gate', '--not', '揮劍', code=1))        # but not what was not to be in it
        both = json.loads(told('--find', 'gate', '--find', 'snow', '--json'))
        self.assertEqual([(one['find'], [f['file'] for f in one['files']]) for one in both], [('gate', ['gate_creak']), ('snow', ['snow_step'])])
        self.assertEqual(len(json.loads(told('--find', 'gate', '--json'))['files']), 1)
        with mock.patch.object(library_cli, 'FIND_EACH', 1):
            self.assertEqual(told('--find', 'yard', '--find', 'snow').count('yard/'), 2)
            self.assertEqual(told('--find', 'yard').count('yard/'), 3)

    def test_a_search_it_cannot_read_says_so(self):
        folder = helpers.scratch('samples_cli_no_words')
        env = dict(helpers.child_env(), SFX_SKILL_LIBRARY=str(folder / 'library'))
        samples.add(as_folder(folder / 'Wood Pack', pack_members()), folder / 'library', licence='CC0-1.0')
        for args in (['--find', '揮劍'], ['--find', ''], ['--find', 'wood', '--not', '音樂']):
            proc = self.run_sfx('samples', *args, env=env)
            self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
            self.assertIn('in English', proc.stdout)
            self.assertNotIn('woodKnock', proc.stdout)
        proc = self.run_sfx('samples', '--find', 'wood knock', '--not', 'footstep', env=env)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('woodKnock_light_000', proc.stdout)
        proc = self.run_sfx('samples', env=env)                             # a plain listing is not a search
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)


class ReverseOffset(unittest.TestCase):
    def test_with_reverse_the_offset_counts_from_the_recordings_end(self):
        # what project-format.md says: to play back from moment t of a d-second recording, offset is d - t
        folder = helpers.scratch('samples_reverse_offset')
        rate = 44100
        low = 0.5 * np.sin(2 * np.pi * 600 * np.arange(int(0.1 * rate)) / rate)
        high = 0.5 * np.sin(2 * np.pi * 3000 * np.arange(int(0.3 * rate)) / rate)
        src = as_folder(folder / 'two-tones', {'two.wav': wav_bytes(np.concatenate([low, high])[:, None]),
                                               'License.txt': CC0_TEXT.encode('utf-8')})
        samples.add(src, folder / 'library', licence='CC0-1.0')
        library = samples.Library(folder / 'library')
        layer = {'source': {'type': 'sample', 'library': 'two-tones', 'file': 'two', 'reverse': True, 'offset': 0.4 - 0.1},
                 'length': 0.08}
        y = synth.render_sound({'layers': [layer]}, seed=1, samples=library)
        self.assertAlmostEqual(dominant_hz(y[:3000]), 600, delta=60)


class JsonWithoutALibrary(unittest.TestCase):
    def test_json_without_a_library_is_an_empty_librarys_json(self):
        import subprocess
        import sys
        folder = helpers.scratch('samples_json_empty')
        env = dict(helpers.child_env(), SFX_SKILL_LIBRARY=str(folder / 'no_library'))

        def run(*args):
            return subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), 'samples', *args], capture_output=True,
                                  text=True, encoding='utf-8', errors='replace', env=env, timeout=300)

        listing = run('--json')
        self.assertEqual(listing.returncode, 0, listing.stdout + listing.stderr)
        self.assertEqual(json.loads(listing.stdout), {'packs': {}, 'files': [], 'matched': 0, 'some_words': []})
        self.assertIn('without --json', listing.stderr)                # the person still learns how to fill one
        found = json.loads(run('--find', 'wood knock', '--json').stdout)
        self.assertEqual((found['packs'], found['files'], found['matched'], found['some_words']), ({}, [], 0, []))
        self.assertTrue(all(f['licence'] == 'CC0-1.0' and f['bytes_to_fetch'] > 0 for f in found['to_fetch']))        # the release's
        self.assertGreater(len(found['to_fetch']), 50)
        self.assertEqual(json.loads(run('--labels', '--json').stdout), {})


if __name__ == '__main__':
    unittest.main()
