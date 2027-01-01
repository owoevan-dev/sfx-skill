"""Whose a sound is: every command that asks it gets one answer (folder.answer), whichever way it comes to the sound."""
import json
import os
import re
import shutil
import tempfile
import unittest
import zipfile
from pathlib import Path

from unittest import mock

import numpy as np

import helpers  # noqa: F401
from sfxlib import folder, licences, samples, wav
from test_quick import InAGame

BY_SA, BY_NC, BY = 'CC-BY-SA-4.0', 'CC-BY-NC-4.0', 'CC-BY-4.0'


class Whose(InAGame):
    """A folder of its own for each test, in which the commands are run as an agent runs them."""

    def setUp(self):
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.top)

    def tone(self, path, hz, seconds=0.36, gain=0.38):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        t = np.arange(int(48000 * seconds)) / 48000
        wav.write(path, gain * np.sin(2 * np.pi * hz * t) * np.exp(-7 * t), bits=16, dither=False)
        return path

    def keep(self, folder, library, licence, author=None, code=0, **more):
        given = [str(part) for name, value in more.items() for part in (f"--{name.replace('_', '-')}", value)]
        return self.run_it('samples', '--add', folder, '--library', library, *(['--licence', licence] if licence else []), *(['--author', author] if author else []), *given, code=code)

    def kept(self, library):
        """{a file of a library: (its licence, its author)}"""
        return {f['file']: (f['licence'], f['author']) for f in json.loads(Path(library, 'index.json').read_text(encoding='utf-8'))['files']}

    def on_page(self, *paths):
        """(the credits on the page of `listen`, the sounds of which it says that nobody has said who made them)"""
        self.run_it('listen', *paths, '--output', 'page.html')
        text = Path('page.html').read_text(encoding='utf-8')
        data = json.JSONDecoder().raw_decode(text[text.index('{"title"'):])[0]
        return data['credits'], [s['name'] for s in data['sounds'] if s['unsaid']]

    def softer(self, path):
        """Another program made a sound softer."""
        x, head = wav.read(path)
        wav.write(path, 0.85 * np.asarray(x, float), rate=head['rate'], bits=16, dither=False)

    def project(self, *sounds):
        """A project of sounds that each play one recording, or several at once: (id, pack, file, and a pack and a file for each that is more)."""
        layer = {'length': 0.2, 'env': [[0, 0], [0.001, 1], [0.18, 1], [0.2, 0]]}
        Path('test.sfx.json').write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'Test', 'variants': 1, 'sounds': [
            {'id': name, 'category': 'ui', 'layers': [{'source': {'type': 'sample', 'library': pack, 'file': file}, **layer} for pack, file in zip(of[::2], of[1::2])]} for name, *of in sounds]}), encoding='utf-8')

    def two_makers(self):
        """The recordings of two makers whose licences do not go together, in one library."""
        self.tone('alice/tone.wav', 723)
        self.tone('bob/tone.wav', 991)
        self.keep('alice', 'library', BY_SA, 'Alice', pack='alice')
        self.keep('bob', 'library', BY_NC, 'Bob', pack='bob')


class InItsLibrary(Whose):
    def test_a_recording_is_whose_its_library_says_however_it_is_named(self):
        """A record over a library knew the same sound by what it is, and what it said (where it was recorded, or nothing) went before the library's own word: credited to nobody."""
        self.tone('a/door.wav', 653)
        self.tone('c/cue.wav', 1187)
        self.keep('c', 'other', BY_NC, 'Charlie')
        for game, library, said in (('told', 'told/lib', ['--from', 'Session 7, studio A']), ('told', 'home/lib', ['--from', 'Session 7, studio A']), ('silent', 'silent/lib', [])):
            with self.subTest(library):
                if not Path(game).exists():
                    self.run_it('fit', 'door=a/door.wav', '--into', f'{game}/sounds', *said)
                self.keep(f'{game}/sounds', library, BY_SA, 'Alice', pack='sounds')
                for way in ('sounds/door', f'{library}/sounds/door.wav'):
                    self.assertIn('BY-SA', self.run_it('fit', f't={way}+other/c/cue.wav', '--library', library, '--into', f'out_{game}', code=1), way)
                    into = f"one_{library.replace('/', '_')}_{'path' if way.endswith('.wav') else 'name'}"
                    self.assertIn('Alice', self.run_it('fit', f't={way}', '--library', library, '--into', into))
                    self.assertEqual(self.on_page(into)[1], [])
                credits, nobodys = self.on_page(library)
                self.assertEqual((len(credits), nobodys), (1, []))
                self.assertIn('by Alice', credits[0])
                again = f"again_{library.replace('/', '_')}"
                self.keep(library, again, 'own')
                self.assertEqual(set(self.kept(again).values()), {(BY_SA, 'Alice')})

    def test_a_file_that_was_changed_in_a_library_is_not_taken(self):
        self.tone('a/door.wav', 653)
        self.keep('a', 'lib', BY, 'Alice')
        self.tone('lib/a/door.wav', 700)
        self.assertIn('has changed since it was imported', self.run_it('fit', 'lib/a/door.wav', '--into', 'game', code=1))
        self.assertIn('has changed since it was imported', self.keep('lib', 'new', 'own', code=1))
        self.assertEqual(self.on_page('lib/a')[1], ['door.wav'])

    def test_a_recording_that_is_replaced_while_it_is_taken_is_not_taken(self):
        """Another program laid Bob's recording in the place of Ann's between the look at it and the reading: his went into the game as hers, and into one sound with Cam's, which his licence rules out."""
        for who, licence, hz in (('ann', BY, 310), ('bob', BY_SA, 750), ('cam', BY_NC, 1200)):
            self.tone(f'{who}/tone.wav', hz)
            self.keep(who, 'library', licence, who.title())
        lies, his = Path('library/ann/tone.wav'), Path('library/bob/tone.wav').read_bytes()
        hers, checked = lies.read_bytes(), samples.Library.checked
        layer = {'length': 0.2, 'env': [[0, 0], [0.001, 1], [0.18, 1], [0.2, 0]]}
        Path('test.sfx.json').write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'Test', 'variants': 1, 'sounds': [
            {'id': 'both', 'category': 'ui', 'layers': [{'source': {'type': 'sample', 'library': who, 'file': 'tone'}, **layer} for who in ('ann', 'cam')]}]}), encoding='utf-8')

        def then_replaced(library, pack, file):
            found = checked(library, pack, file)
            if pack == 'ann':
                lies.write_bytes(his)
            return found
        for asked in (['fit', 'both=ann/tone+cam/tone', '--library', 'library', '--into', 'game'], ['fit', 'one=ann/tone', '--library', 'library', '--into', 'game'],
                      ['render', 'test.sfx.json', '--samples', 'library', '--output', 'take']):
            lies.write_bytes(hers)
            with self.subTest(asked[1]), mock.patch.object(samples.Library, 'checked', then_replaced):
                self.assertRegex(self.run_it(*asked, code=1), 'tone.*(changed while|has changed since)')
        self.assertFalse(list(Path('game').glob('*.wav')))

    def test_two_libraries_that_call_a_sound_the_same_are_two(self):
        """The second one's word went for the first one's too: Alice was off the record, and with her licence what could not be joined was."""
        self.tone('a/s.wav', 700)
        self.tone('b/s.wav', 700)
        for who, licence, library in (('Alice', BY_SA, 'sa'), ('Alice', BY, 'by'), ('Bob', BY_NC, 'nc'), ('Bob', BY, 'also_by')):
            self.keep(who[0].lower(), library, licence, who, pack='shared')
        fit = lambda library, into, **more: self.run_it('fit', 'hit=shared/s', '--library', library, '--into', into, **more)
        for first, second in (('sa', 'nc'), ('nc', 'sa')):
            fit(first, f'{first}_first/sounds')
            said = fit(second, f'{first}_first/sounds', code=1)
            self.assertTrue(all(who in said for who in ('Alice', 'Bob', 'which')), said)
        for library in ('by', 'also_by', 'by'):
            said = fit(library, 'game/sounds')
        self.assertTrue('by Alice' in said and 'by Bob' in said, said)
        credits = lambda game='game': sorted(re.search(r'by (.*?), (CC.*?),', line).groups() for line in self.on_page(f'{game}/sounds')[0])
        fit('by', 'late/sounds')
        self.assertEqual(credits(), [('Alice', BY), ('Bob', BY)])
        for last, changed in (('by', ['--title', 'Snare']), ('by', ['--author', 'Alice Lund']), ('also_by', ['--licence', 'CC-BY-3.0']), ('also_by', [])):         # one that says itself that it was wrong before is believed, and so is one that only calls it otherwise now
            self.run_it('samples', '--library', 'by', '--change', 'shared/s', *changed) if changed else self.run_it('samples', '--library', 'also_by', '--change', 'shared/s', '--author', 'Bo')
            for library in ('also_by', 'by') if last == 'by' else ('by', 'also_by'):
                fit(library, 'game/sounds')
            self.assertEqual(credits(), [{'--title': ('Alice', BY), '--author': ('Alice Lund', BY)}.get(next(iter(changed), ''), ('Alice Lund', 'CC-BY-3.0')), ('Bob' if changed else 'Bo', BY)], changed)
        self.keep('by', 'moved', None)                                               # and in another library too
        self.run_it('samples', '--library', 'moved', '--change', 'shared/s', '--author', 'A. Lund')
        fit('moved', 'game/sounds')
        self.assertEqual(credits(), [('A. Lund', 'CC-BY-3.0'), ('Bo', BY)])
        fit('moved', 'late/sounds')                                                  # which knows too what had been said before it came there
        self.assertEqual(credits('late'), [('A. Lund', 'CC-BY-3.0')])


class InAnArchive(Whose):
    def test_names_that_differ_in_capitals_are_two_sounds_there_too(self):
        """The records of an archive are laid into a folder of their own to be read, and no sound of it: that the other name is a file there was asked of a folder that has none."""
        self.tone('maker/bell.wav', 880)
        self.keep('maker', 'library', BY, 'Mei', pack='bells')
        self.project(('bell', 'bells', 'bell'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.run_it('export', 'take', '--target', 'generic', '--output', 'drop')
        self.tone('mine/Bell_01.wav', 667, .337, .231)
        for name, whose in (('Bell_01.wav', ('own', '')), ('my_bell.wav', ('own', ''))):
            with self.subTest(name):
                archive = f'{name[:-4]}.zip'
                with zipfile.ZipFile(archive, 'w') as z:
                    for p in sorted(p for p in Path('drop').rglob('*') if p.is_file()):
                        z.write(p, p.relative_to('drop').as_posix())
                    z.write('mine/Bell_01.wav', f'sfx/16bit/{name}')
                self.keep(archive, archive[:-4], 'own')
                by_place = {f['source_path']: (f['licence'], f['author']) for f in json.loads(Path(archive[:-4], 'index.json').read_text(encoding='utf-8'))['files']}
                self.assertEqual(by_place, {'sfx/16bit/bell_01.wav': (BY, 'Mei'), 'sfx/24bit/bell_01.wav': (BY, 'Mei'), f'sfx/16bit/{name}': whose})


class OfTwoMakers(Whose):
    def the_same_cut(self, first='x=alice/tone,to=0.18', second='y=bob/tone,to=0.18'):
        """Two makers' recordings that begin the same, and what is cut out of them the same to the bit."""
        self.tone('alice/tone.wav', 704, .531)
        self.tone('bob/tone.wav', 704, .673)
        self.keep('alice', 'library', BY_SA, 'Alice', pack='alice')
        self.keep('bob', 'library', BY_NC, 'Bob', pack='bob')
        self.run_it('fit', first, second, '--library', 'library', '--into', 'game')
        self.assertEqual(Path('game/x.wav').read_bytes(), Path('game/y.wav').read_bytes())

    def test_two_recordings_of_one_maker_are_both_named(self):
        """What is cut of either is the same to the bit, and a credit names the recording."""
        for name, seconds in (('tone', .531), ('other', .673)):
            self.tone(f'{name}/{name}.wav', 704, seconds)
            self.keep(name, 'library', BY, 'Ann', pack=name)
        self.run_it('fit', 'x=tone/tone,to=0.18', 'y=other/other,to=0.18', '--library', 'library', '--into', 'game')
        self.assertEqual(Path('game/x.wav').read_bytes(), Path('game/y.wav').read_bytes())
        self.assertEqual(sorted(line.partition(' by Ann')[0] for line in self.on_page('game/x.wav')[0]), ['"other"', '"tone"'])

    def test_a_sound_that_is_two_makers_is_credited_to_both_whatever_it_is_called(self):
        """Only the one whose row was read last was credited, and what may not be joined was."""
        for order in (('x=alice/tone,to=0.18', 'y=bob/tone,to=0.18'), ('x=bob/tone,to=0.18', 'y=alice/tone,to=0.18')):
            with self.subTest(order), tempfile.TemporaryDirectory(prefix='sfx_whose_') as top:
                os.chdir(top)
                try:
                    self.the_same_cut(*order)
                    self.assertIn('BY-SA', self.run_it('fit', 'join=game/x.wav+game/y.wav', '--into', 'control', code=1))
                    for name in 'xy':                                                        # by its name too, though the row of that name knows of one
                        self.assertEqual([self.on_page(f'game/{name}.wav')[1], sum(f'by {who}' in line for who in ('Alice', 'Bob') for line in self.on_page(f'game/{name}.wav')[0])], [[], 2])
                        for said in (self.run_it('fit', f'z=game/{name}.wav', '--into', 'one', code=1), self.keep(f'game/{name}.wav', 'alone', 'own')):
                            self.assertTrue(all(who in said for who in ('Alice', 'Bob', 'which')), said)
                    for name in 'xy':
                        os.rename(f'game/{name}.wav', f'game/n{name}.wav')
                        credits, nobodys = self.on_page('game')
                        self.assertEqual(nobodys, [])
                        for who in ('Alice', 'Bob'):
                            named = next(line for line in credits if f'by {who}' in line)
                            self.assertIn(f'n{name}.wav', named)
                        said = self.run_it('fit', f'z=game/n{name}.wav', '--into', 'one', code=1)
                        self.assertTrue(all(who in said for who in ('Alice', 'Bob', 'which')), said)
                    self.assertIn('BY-SA', self.run_it('fit', 'join=game/nx.wav+game/ny.wav', '--into', 'next', code=1))
                    said = self.keep('game', 'after', 'own')
                    self.assertTrue(all(who in said for who in ('left out', 'Alice', 'Bob', 'which')), said)
                    self.assertFalse(Path('after/index.json').is_file() and self.kept('after'))
                finally:
                    os.chdir(self.top)

    def test_one_whose_licences_go_together_goes_on_with_both(self):
        self.tone('alice/tone.wav', 704, .531)
        self.tone('bob/tone.wav', 704, .673)
        self.keep('alice', 'library', BY, 'Alice', pack='alice')
        self.keep('bob', 'library', BY, 'Bob', pack='bob')
        self.run_it('fit', 'x=alice/tone,to=0.18', 'y=bob/tone,to=0.18', '--library', 'library', '--into', 'game')
        said = self.run_it('fit', 'z=game/x.wav', '--into', 'named')
        self.assertTrue('by Alice' in said and 'by Bob' in said, said)
        row = json.loads(Path('named.origin.json').read_text(encoding='utf-8'))['sounds']['z.wav']
        self.assertEqual((row['author'], [other['author'] for other in row['also']], row['origin']['clip']), ('Alice', ['Bob'], 'alice/tone'))         # how it was made its own row says
        os.rename('game/x.wav', 'game/nx.wav')
        said = self.run_it('fit', 'z=game/nx.wav', '--into', 'next')
        self.assertTrue('by Alice' in said and 'by Bob' in said, said)
        self.assertTrue(all(any(f'by {who}' in line for line in self.on_page('next')[0]) for who in ('Alice', 'Bob')))
        self.keep('next', 'after', 'own')
        self.assertEqual({licence for licence, _ in self.kept('after').values()}, {BY})
        self.assertTrue(all('Alice' in who and 'Bob' in who for _, who in self.kept('after').values()))

    def test_one_that_somebody_is_known_to_have_made_is_not_said_to_be_nobodys(self):
        """Of two records of a sound one may say whose it is and the other nothing: what is known holds."""
        self.tone('found/gate.wav', 640)
        self.tone('alice/gate.wav', 640)
        self.keep('alice', 'library', BY, 'Alice', pack='alice')
        self.run_it('fit', 'found/gate.wav', '--into', 'game/one')
        self.run_it('fit', 'shut=alice/gate', '--library', 'library', '--into', 'game/two')
        shutil.copyfile('game/one/gate.wav', 'game/gone.wav')
        credits, nobodys = self.on_page('game/gone.wav')
        self.assertEqual((len(credits), nobodys), (1, []))
        self.assertIn('by Alice', credits[0])


class OfARender(Whose):
    def test_finished_files_that_were_changed_about_are_credited_as_what_they_are(self):
        """An export called both changed and kept the makers by name, so that each was credited with the other's sound from there on."""
        self.two_makers()
        self.project(('a', 'alice', 'tone'), ('b', 'bob', 'tone'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        os.rename('take/master/a_01.wav', 'saved.wav')
        os.rename('take/master/b_01.wav', 'take/master/a_01.wav')
        os.rename('saved.wav', 'take/master/b_01.wav')
        said = self.run_it('export', 'take', '--target', 'generic', '--output', 'drop')
        self.assertIn('b_01', next(line for line in said.splitlines() if 'a_01' in line and 'changed' in line))
        manifest = json.loads(Path('drop/manifest.json').read_text(encoding='utf-8'))
        for sound in manifest['sounds']:
            self.assertEqual({tuple(f['recordings']) for f in sound['files']}, {('bob/tone' if sound['id'] == 'a' else 'alice/tone',)})
        self.assertIn('BY-SA', self.run_it('fit', 'peal=drop/sfx/24bit/a_01.wav+alice/tone', '--library', 'library', '--into', 'game', code=1))
        self.keep('drop', 'fresh', 'own')
        by_place = {f['source_path']: f['author'] for f in json.loads(Path('fresh/index.json').read_text(encoding='utf-8'))['files']}
        self.assertEqual(by_place, {f'sfx/{bits}bit/{name}_01.wav': who for bits in (16, 24) for name, who in (('a', 'Bob'), ('b', 'Alice'))})
        self.assertIn('BY-SA', self.run_it('fit', 'peal=fresh/drop/a_01.wav+library/alice/tone.wav', '--into', 'last', code=1))

    def test_a_list_that_another_program_saved_says_as_much(self):
        """Windows PowerShell begins what it saves with a byte order mark: the sums of a render were passed over, and a sound that lay in the place of another was taken for that one, and for the person's own."""
        self.two_makers()
        self.tone('mine/beep.wav', 1400)
        self.keep('mine', 'library', 'own', pack='mine')
        self.project(('a', 'bob', 'tone'), ('b', 'mine', 'beep'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        shutil.copyfile('take/master/a_01.wav', 'take/master/b_01.wav')
        listed = Path('take/files.json')
        text = listed.read_text(encoding='utf-8')
        listed.write_text(text, encoding='utf-8-sig')
        self.keep('take/master/b_01.wav', 'next', None, pack='kept')
        self.assertEqual(self.kept('next'), {'b_01': (BY_NC, 'Bob')})
        self.run_it('export', 'take', '--target', 'web', '--output', 'drop')
        manifest = json.loads(Path('drop/manifest.json').read_text(encoding='utf-8'))
        self.assertEqual([f['recordings'] for s in manifest['sounds'] for f in s['files']], [['bob/tone']] * 2)
        for name in ('resolved.json', 'check.json'):                               # and so with what else it wrote
            Path('take', name).write_text(Path('take', name).read_text(encoding='utf-8'), encoding='utf-8-sig')
        self.run_it('export', 'take', '--target', 'web', '--output', 'again')
        self.run_it('audition', 'take')
        for spoiled in (text[:-9], '[1]', '[{"path": 1}]', ''):                    # one that cannot be read is no leave to go by the names
            listed.write_text(spoiled, encoding='utf-8')
            for said in (self.run_it('export', 'take', '--target', 'web', '--output', 'none', code=1), self.run_it('audition', 'take', code=1), self.keep('take/master/b_01.wav', 'none', None, pack='kept', code=1),
                         self.run_it('fit', 'b=take/master/b_01.wav', '--into', 'none', code=1)):
                self.assertRegex(said, r'files\.json cannot be read \(')
            self.assertFalse(Path('none').exists())
        listed.unlink()                                                            # one that is not there says nothing, as in a render of an early version
        self.run_it('export', 'take', '--target', 'web', '--output', 'none')

    def test_the_pages_of_a_render_credit_them_so_too(self):
        self.two_makers()
        self.tone('cas/tone.wav', 300)
        self.keep('cas', 'library', 'CC0-1.0', 'Cas', pack='cas')
        self.project(('a', 'alice', 'tone'), ('c', 'cas', 'tone'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        shutil.copyfile('take/master/a_01.wav', 'take/master/c_01.wav')            # hers lies in the place of one that asks for nothing
        self.run_it('audition', 'take')
        page = Path('take/audition.html').read_text(encoding='utf-8')
        said = json.JSONDecoder().raw_decode(page[page.index('{"title"'):])[0]['recordings_note']
        self.assertIn('Alice', said)
        self.assertNotIn('Only these sounds use them', said)                       # both do now

    def test_whoever_is_in_none_of_the_files_any_more_is_not_credited_for_them(self):
        """Her hit was laid over by another sound in every file, and the page and the manifest went on naming her."""
        self.two_makers()
        self.project(('hit', 'alice', 'tone'), ('bell', 'bob', 'tone'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        shutil.copyfile('take/master/bell_01.wav', 'take/master/hit_01.wav')
        self.run_it('audition', 'take')
        self.run_it('export', 'take', '--target', 'generic', '--output', 'drop')
        page = Path('take/audition.html').read_text(encoding='utf-8')
        page, manifest = json.JSONDecoder().raw_decode(page[page.index('{"title"'):])[0], json.loads(Path('drop/manifest.json').read_text(encoding='utf-8'))
        for said in (page, manifest):
            self.assertEqual([r['author'] for r in said['recordings']], ['Bob'])
            self.assertTrue('Bob' in said['recordings_note'] and 'Alice' not in said['recordings_note'], said['recordings_note'])
        self.tone('take/master/hit_01.wav', 555)                                   # of one that nobody knows she may still be a part
        self.run_it('export', 'take', '--target', 'generic', '--output', 'drop2')
        self.assertIn('Alice', json.loads(Path('drop2/manifest.json').read_text(encoding='utf-8'))['recordings_note'])

    def test_what_the_person_had_said_goes_on_through_a_render(self):
        """That Bob's clip is in the door, which his licence asks for, was in the lists of the render and its export and came out of them nowhere."""
        self.two_makers()
        self.tone('other/b.wav', 420)
        self.tone('other/c.wav', 250)
        self.run_it('fit', 'door=alice/tone+other/b.wav', '--library', 'library', '--from', 'Bea, CC BY-SA 4.0', '--into', 'game/sounds')
        self.run_it('fit', 'latch=other/c.wav', '--library', 'library', '--from', 'my old shed', '--into', 'game/sounds')
        self.run_it('samples', '--library', 'library', '--add', 'game/sounds', '--pack', 'gates', '--licence', 'own')
        self.project(('gate', 'gates', 'door'), ('shut', 'gates', 'latch'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.run_it('export', 'take', '--target', 'generic', '--output', 'drop')
        page = Path('take/audition.html').read_text(encoding='utf-8')
        for note in (json.JSONDecoder().raw_decode(page[page.index('{"title"'):])[0]['recordings_note'], json.loads(Path('drop/manifest.json').read_text(encoding='utf-8'))['recordings_note']):
            self.assertTrue('b.wav: Bea, CC BY-SA 4.0' in note and 'my old shed' in note, note)
        for source in ('take/master/gate_01.wav', 'drop/sfx/16bit/gate_01.wav'):
            self.run_it('listen', source, '--output', 'page.html')
            self.assertIn('b.wav: Bea, CC BY-SA 4.0', Path('page.html').read_text(encoding='utf-8'), source)
            self.assertIn('b.wav: Bea, CC BY-SA 4.0', self.run_it('fit', f'door={source}', '--into', f'next{len(source)}'))
            self.assertIn('BY-SA', self.run_it('fit', f'peal={source}+bob/tone', '--library', 'library', '--into', 'never', code=1))
        said = self.run_it('fit', 'shut=drop/sfx/16bit/shut_01.wav', '--into', 'next')
        self.assertTrue('my old shed' in said and 'To be credited' not in said and 'Not on record' not in said, said)
        self.assertIn('my old shed', self.run_it('fit', 'next/shut.wav', '--into', 'after'))
        self.project(('shut', 'gates', 'latch'))                                   # where nothing asks for a credit it is said all the same
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'mild')
        page = Path('mild/audition.html').read_text(encoding='utf-8')
        self.assertIn('my old shed', json.JSONDecoder().raw_decode(page[page.index('{"title"'):])[0]['recordings_note'])

    def test_the_page_of_two_rounds_credits_the_earlier_one_by_what_it_holds(self):
        """The earlier render's door was laid over its hit by hand, and the new one has no door any more: the hit was credited to whoever had recorded the hit."""
        self.two_makers()
        self.project(('hit', 'alice', 'tone'), ('door', 'bob', 'tone'), ('gone', 'bob', 'tone'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'one')
        shutil.copyfile('one/master/door_01.wav', 'one/master/hit_01.wav')
        self.tone('cas/tone.wav', 300)
        self.keep('cas', 'library', 'CC0-1.0', 'Cas', pack='cas')
        self.project(('hit', 'cas', 'tone'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'two')

        def before():
            self.run_it('audition', 'two', '--previous', 'one')
            page = Path('two/audition.html').read_text(encoding='utf-8')
            return json.JSONDecoder().raw_decode(page[page.index('{"title"'):])[0]['before']['recordings_note']
        said = before()
        self.assertTrue('by Bob' in said and 'by Alice' not in said, said)
        os.rename('one/master/gone_01.wav', 'gone.wav')                             # one that is on neither page
        self.assertEqual(before(), said)

    def test_one_that_no_render_knows_is_still_said_to_be_changed(self):
        self.two_makers()
        self.project(('a', 'alice', 'tone'), ('b', 'bob', 'tone'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.tone('take/master/a_01.wav', 555)
        said = self.run_it('export', 'take', '--target', 'generic', '--output', 'drop')
        self.assertIn('[changed]', said)
        files = {f['path']: f for s in json.loads(Path('drop/manifest.json').read_text(encoding='utf-8'))['sounds'] for f in s['files']}
        self.assertEqual([bool(f.get('changed')) for path, f in sorted(files.items())], ['a_01' in path for path in sorted(files)])


class OfSeveralClips(Whose):
    def test_of_a_joined_sound_that_is_on_record_twice_nothing_is_passed_over(self):
        """One record says that it is Ann's alone, another that it is hers and somebody's of whom nobody knows: that a clip in it is nobody's yet stays said."""
        self.tone('ann/tick.wav', 700)
        self.tone('found/tock.wav', 500)
        self.keep('ann', 'library', BY, 'Ann', pack='ann')
        self.run_it('fit', 'both=ann/tick+found/tock.wav', '--library', 'library', '--into', 'game/one')
        said = json.loads(Path('game/one.origin.json').read_text(encoding='utf-8'))
        alone = {k: v for k, v in said['sounds']['both.wav'].items() if k != 'parts'} | {'clip': 'ann/tick', 'licence': BY, 'author': 'Ann'}
        for i, (first, second) in enumerate(((alone, said['sounds']['both.wav']), (said['sounds']['both.wav'], alone))):
            shutil.copytree('game', f'game{i}')
            for name, row in (('one', first), ('two', second)):
                Path(f'game{i}/{name}.origin.json').write_text(json.dumps(dict(said, sounds={'other.wav': row})), encoding='utf-8')
            out = self.run_it('fit', f'x=game{i}/one/both.wav', '--into', f'next{i}')
            self.assertIn('by Ann', out)
            self.assertIn('Not on record: who made tock.wav', out)


class OnTheWay(Whose):
    """What is known of a sound goes with it through every command that comes after."""

    def in_a_library(self, **licences):
        """A library of one recording by each: name=(licence, hz)."""
        for who, (licence, hz) in licences.items():
            self.tone(f'{who}/tone.wav', hz)
            self.keep(who, 'library', licence, who.title(), pack=who)

    def test_what_was_said_of_a_clip_is_not_lost_in_a_joined_sound(self):
        """That one of its clips is somebody's by the person's own word went unsaid from there on, and with a licence that does not go with it."""
        self.in_a_library(ben=(BY_NC, 900), ann=(BY, 1100))
        self.tone('found/knock.wav', 500)
        self.run_it('fit', 'knock=found/knock.wav', '--from', 'Mei, CC BY-SA 4.0', '--into', 'game')
        for given in (['both=game/knock.wav+ben/tone'], ['both=found/knock.wav+ben/tone', '--from', 'Mei, CC BY-SA 4.0']):
            said = self.run_it('fit', *given, '--library', 'library', '--into', 'game', code=1)
            self.assertTrue(BY_SA in said and BY_NC in said and 'Mei, CC BY-SA 4.0' in said, said)
        said = self.run_it('fit', 'mild=game/knock.wav+ann/tone', '--library', 'library', '--into', 'next')
        self.assertIn('knock.wav: Mei, CC BY-SA 4.0', said)
        self.assertIn('by Ann', said)
        for folder, further in (('next', 'after'), ('after', 'third')):                  # it is told again wherever the sound goes
            self.assertTrue(any('knock.wav: Mei, CC BY-SA 4.0' in line and 'mild.wav' in line for line in self.said_on_page(folder)), folder)
            self.assertIn('knock.wav: Mei, CC BY-SA 4.0', self.run_it('fit', f'{folder}/mild.wav', '--into', further))
        said = self.keep('after', 'mine', 'own', code=1)                                # and is held against what they say of it now
        self.assertTrue(all(words in said for words in ('mild.wav', 'Mei, CC BY-SA 4.0', BY_SA)), said)
        self.run_it('samples', '--add', 'after', '--library', 'mine', '--licence', 'own', '--confirm-licence')
        self.assertEqual(self.kept('mine'), {'mild': (BY, 'Ann')})
        self.assertIn('knock.wav: Mei, CC BY-SA 4.0', self.run_it('fit', 'mine/after/mild.wav', '--into', 'last'))

    def said_on_page(self, *paths):
        """What the page of `listen` has of the person's own words."""
        self.run_it('listen', *paths, '--output', 'page.html')
        text = Path('page.html').read_text(encoding='utf-8')
        return json.JSONDecoder().raw_decode(text[text.index('{"title"'):])[0]['said']

    def test_the_persons_words_are_of_the_clips_that_are_on_no_record(self):
        """Given for one of several clips, they were written down of all: that Ann's recording was found in a drawer."""
        self.in_a_library(ann=(BY, 1100))
        self.tone('found/knock.wav', 500)
        self.run_it('fit', 'found/knock.wav', 'peal=ann/tone', 'both=ann/tone+found/knock.wav', '--from', 'found in a drawer', '--library', 'library', '--into', 'game')
        rows = json.loads(Path('game.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual([rows[f'{name}.wav'].get('from') for name in ('knock', 'peal', 'both')], ['found in a drawer', None, None])
        self.assertEqual([part.get('from') for part in rows['both.wav']['parts']], [None, 'found in a drawer'])
        self.run_it('fit', 'peal=ann/tone', '--from', 'the bell of the old church', '--library', 'library', '--into', 'game')     # and of hers where they are of nothing else
        self.assertEqual(json.loads(Path('game.origin.json').read_text(encoding='utf-8'))['sounds']['peal.wav']['from'], 'the bell of the old church')

    def test_a_list_without_sums_does_not_go_before_what_is_known_to_the_bit(self):
        """An export of a version before there were sums said of the file under its name how it was made, and it was another by now."""
        self.in_a_library(ann=(BY, 1100))
        self.run_it('fit', 'peal=ann/tone', '--library', 'library', '--into', 'game/sounds')
        Path('test.sfx.json').write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'Test', 'variants': 2, 'sounds': [{'id': 'door', 'category': 'ui', 'recipe': 'ui.back'}]}), encoding='utf-8')
        self.run_it('render', 'test.sfx.json', '--output', 'take')
        self.run_it('export', 'take', '--target', 'generic', '--output', 'game/old')
        os.rename('game/old/files.json', 'files.json')
        shutil.copyfile('game/sounds/peal.wav', 'game/old/sfx/16bit/door_01.wav')
        credits, nobodys = self.on_page('game/old/sfx/16bit')
        self.assertEqual((len(credits), nobodys), (1, []))
        self.assertIn('by Ann', credits[0])
        self.assertIn('by Ann', self.run_it('fit', 'x=game/old/sfx/16bit/door_01.wav', '--into', 'next'))
        self.assertNotIn('Not on record', self.run_it('fit', 'y=game/old/sfx/16bit/door_02.wav', '--into', 'next'))

    def test_what_is_told_of_a_file_that_was_there_is_what_its_record_says(self):
        """The same sound from another place: the command named the one maker, and its record had both."""
        self.in_a_library(ann=(BY, 700), ben=(BY, 700), cas=(BY_SA, 700), dee=(BY_NC, 700))
        self.assertEqual(len(self.kept('library')), 1)                                  # the same to the bit is one row of a library
        for who, licence in (('ben', BY), ('cas', BY_SA), ('dee', BY_NC)):
            self.keep(who, who, licence, who.title(), pack=who)
        self.run_it('fit', 'peal=ann/tone', '--library', 'library', '--into', 'game')
        said = self.run_it('fit', 'peal=ben/tone', '--library', 'ben', '--into', 'game')
        self.assertTrue('by Ann' in said and 'by Ben' in said, said)
        self.assertEqual(len(self.on_page('game')[0]), 2)
        self.run_it('fit', 'toll=cas/tone', '--library', 'cas', '--into', 'game')
        for way in ([], ['--replace']):
            said = self.run_it('fit', 'toll=dee/tone', '--library', 'dee', '--into', 'game', *way, code=1)
            self.assertTrue(all(words in said for words in ('toll.wav', 'Cas', 'Dee', 'which')), said)
        self.assertEqual(sorted(re.search(r'by (\w+)', line)[1] for line in self.on_page('game/toll.wav')[0]), ['Ann', 'Ben', 'Cas'])       # peal.wav is this very sound, and its row knows of the others


    def test_what_was_said_of_a_clip_in_it_holds_when_a_sound_was_changed(self):
        """That Bea's clip is in it, whose licence rules out Cam's, was known of the joined sound until somebody made that softer: from there on it was Ann's alone."""
        self.in_a_library(ann=(BY, 700), cam=(BY_NC, 330), dee=('CC0-1.0', 470))
        self.tone('found/chirp.wav', 1100)
        fit = lambda *asked, into, code=0: self.run_it('fit', *asked, '--library', 'library', '--into', into, code=code)
        fit('gate=ann/tone+found/chirp.wav', 'free=dee/tone+found/chirp.wav', '--from', 'Bea, CC BY-SA 4.0', into='game')
        for name in ('gate', 'free'):                                               # of the second one nobody is to be credited by any record
            self.softer(f'game/{name}.wav')
            with self.subTest(name):
                self.assertTrue(all(words in (said := fit(f'mix=game/{name}.wav+cam/tone', into='never', code=1)) for words in (BY_SA, BY_NC, 'Bea')), said)
                for before, after in (('game', 'next'), ('next', 'last')):
                    said = fit(f'{before}/{name}.wav', into=after)
                    self.assertIn('chirp.wav: Bea, CC BY-SA 4.0', said)
                    self.assertEqual(f'taken to be by the same people still: {name}.wav' in said, before == 'game', said)
                self.assertIn('Bea', fit(f'mix=last/{name}.wav+cam/tone', into='never', code=1))
                self.assertIn('chirp.wav: Bea, CC BY-SA 4.0', self.keep(f'last/{name}.wav', 'mine', 'own', code=1))
        self.assertIn('no recipe', self.run_it('make', 'free2=last/free.wav', '--into', 'last', code=1))          # and nobody takes the words for a credit


class PutRight(Whose):
    """What the person puts right in their library holds for the sound wherever it went from there, and for nobody else's."""

    def credits(self, *paths):
        """[(whom the page of `listen` credits, under what)]"""
        return sorted(re.search(r'by (.*?), (CC.*?),', line).groups() for line in self.on_page(*paths)[0])

    def meis(self, licence=BY):
        self.tone('a/tap.wav', 700)
        self.keep('a', 'library', licence, 'Mei', pack='bells')

    def put(self, *asked, into='game/sounds', code=0):
        return self.run_it('fit', *asked, '--library', 'library', '--into', into, code=code)

    def right(self, *said, name='bells/tap', library='library'):
        return self.run_it('samples', '--library', library, '--change', name, *said)

    def test_one_of_two_libraries_that_have_it_is_put_right(self):
        """Bob had given his recording away, and the person wrote that down: the same `fit` once more, and the game went on crediting him, since Alice was to be credited there too."""
        self.tone('a/s.wav', 700)
        for who in ('alice', 'bob'):
            self.keep('a', f'of_{who}', BY, who.title(), pack='shared')
            self.run_it('fit', 'hit=shared/s', '--library', f'of_{who}', '--into', 'game/sounds')
        self.assertEqual(self.credits('game/sounds'), [('Alice', BY), ('Bob', BY)])
        self.right('--licence', 'CC0-1.0', name='shared/s', library='of_bob')
        said = self.run_it('fit', 'hit=shared/s', '--library', 'of_bob', '--into', 'game/sounds')
        self.assertTrue('by Alice' in said and 'by Bob' not in said, said)
        self.assertEqual(self.credits('game/sounds'), [('Alice', BY)])
        self.keep('game/sounds', 'next', None)
        self.assertEqual(self.kept('next'), {'hit': (BY, 'Alice')})
        self.right('--licence', BY_SA, name='shared/s', library='of_bob')                   # he had not, after all
        self.run_it('fit', 'hit=shared/s', '--library', 'of_bob', '--into', 'game/sounds')
        self.assertEqual(self.credits('game/sounds'), [('Alice', BY), ('Bob', BY_SA)])

    def test_the_last_word_holds_however_often_it_was_taken_out(self):
        """A recording came in three times, under a pack's name of its own each time, and was not for sale in the end: the page made anew of it said that it needs no credit."""
        self.tone('a/tap.wav', 700)

        def comes(pack, licence):
            self.run_it('samples', '--library', 'library', '--add', 'a/tap.wav', '--pack', pack, '--licence', licence, '--author', 'Ada')

        def goes(pack):
            self.run_it('samples', '--library', 'library', '--drop', f'{pack}/tap')

        def render(pack, into):
            self.project(('hit', pack, 'tap'))
            self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', into)
        with mock.patch.dict(os.environ, SFX_SKILL_LIBRARY=str(self.top / 'library')):
            comes('zed', BY)
            goes('zed')
            comes('alpha', BY_NC)
            self.right('--licence', 'CC0-1.0', name='alpha/tap')
            render('alpha', 'old')
            goes('alpha')
            comes('zed', BY)
            self.right('--licence', BY_NC, name='zed/tap')
            render('zed', 'fresh')
            self.run_it('audition', 'fresh')
            page = Path('fresh/audition.html').read_text(encoding='utf-8')
            self.assertEqual([r['licence'] for r in json.JSONDecoder().raw_decode(page[page.index('{"title"'):])[0]['recordings']], [BY_NC])
            self.run_it('export', 'fresh', '--target', 'web', '--output', 'first')
            self.assertIn('CC0-1.0 by Ada -> CC-BY-NC-4.0 by Ada', self.run_it('export', 'old', '--target', 'web', '--output', 'second', code=1))

    def test_an_export_of_what_was_rendered_before_waits_for_a_new_render(self):
        """Given away, the person had written down, and it was not for sale after all: `listen` said so of the render, and a new export of it, and its page, that no credit is needed."""
        self.meis('CC0-1.0')
        self.project(('hit', 'bells', 'tap'))

        def render(into, *more):
            return self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', into, *more)

        def note(of):
            page = Path(of, 'audition.html').read_text(encoding='utf-8')
            data = json.JSONDecoder().raw_decode(page[page.index('{"title"'):])[0]
            return [(r['licence'], r['author'], bool(r['conditions'])) for r in data['recordings']], data['recordings_note'], data.get('before', {}).get('recordings_note', '')
        with mock.patch.dict(os.environ, SFX_SKILL_LIBRARY=str(self.top / 'library')):
            render('take')
            self.run_it('export', 'take', '--target', 'web', '--output', 'first')
            self.right('--licence', BY_NC)
            said = self.run_it('export', 'take', '--target', 'web', '--output', 'second', code=1)
            self.assertRegex(said, r'bells/tap: CC0-1\.0 by Mei -> CC-BY-NC-4\.0 by Mei.*render it again')
            self.assertFalse(Path('second').exists())
            self.run_it('audition', 'take')
            self.assertEqual(note('take')[0], [(BY_NC, 'Mei', True)])
            self.assertIn('may not be used commercially', note('take')[1])
            design = Path('test.sfx.json')
            design.write_text(design.read_text(encoding='utf-8').replace('0.18', '0.05'), encoding='utf-8')          # another sound by now, so that the page plays what it was before beside it
            render('anew', '--previous', 'take')
            for said in note('anew')[1:]:
                self.assertIn('may not be used commercially', said)
            self.run_it('audition', 'anew', '--previous', 'take')
            for said in note('anew')[1:]:
                self.assertIn('may not be used commercially', said)
            self.run_it('export', 'anew', '--target', 'web', '--output', 'second')
            self.assertIn(BY_NC, Path('second/manifest.json').read_text(encoding='utf-8'))
            self.right('--title', 'Tap')                                           # which is nobody's licence
            self.run_it('export', 'anew', '--target', 'web', '--output', 'third')
        self.assertIn('render it again', self.run_it('export', 'take', '--target', 'web', '--samples', 'library', '--output', 'fourth', code=1))          # where the library is another than the usual one
        self.run_it('audition', 'take')
        self.assertEqual(note('take')[0], [('CC0-1.0', 'Mei', False)])
        self.run_it('audition', 'take', '--samples', 'library')
        self.assertEqual(note('take')[0], [(BY_NC, 'Mei', True)])

    def test_an_earlier_cut_that_comes_back_is_whose_it_is_by_now(self):
        """The record keeps what a file was before it was replaced. One that became that again was credited to whoever the library had named wrongly then, and with two licences that rule each other
        out nothing could be done with it."""
        self.meis(BY_SA)
        self.put('hit=bells/tap')
        self.put('hit=bells/tap,semitones=2', '--replace')
        self.right('--author', 'Bob', '--licence', BY_NC)
        said = self.put('hit=bells/tap', '--replace')
        self.assertTrue('by Bob' in said and 'Mei' not in said, said)
        self.assertEqual(self.credits('game/sounds'), [('Bob', BY_NC)])
        self.assertIn('by Bob', self.run_it('fit', 'other=game/sounds/hit.wav', '--into', 'next/sounds'))
        self.keep('game/sounds', 'mine', None)
        self.assertEqual(self.kept('mine'), {'hit': (BY_NC, 'Bob')})

    def test_a_sound_that_is_left_as_it_is_is_put_right_too(self):
        """Named with --even, a sound that is as loud as the others already is not made again, but what is written down of it is whose it is by now."""
        self.meis()
        self.tone('b/low.wav', 300)
        self.keep('b', 'library', BY, 'Bea', pack='drums')
        self.put('hit=bells/tap', 'gate=bells/tap+drums/low')
        self.right('--author', 'Mei Lin')
        self.put('hit=bells/tap')
        before = (self.top / 'game/sounds/gate.wav').read_bytes()
        said = self.put('gate', 'hit', '--even')
        self.assertIn('2 were there already, the same', said)
        self.assertTrue((self.top / 'game/sounds/gate.wav').read_bytes() == before)
        record = (self.top / 'game/sounds.origin.json').read_text(encoding='utf-8')
        self.assertEqual((record.count('Mei Lin'), record.count('"Mei"')), (2, 0), record)
        self.assertEqual([part['author'] for part in json.loads(record)['sounds']['gate.wav']['parts']], ['Mei Lin', 'Bea'])

    def test_the_library_at_hand_says_whose_a_games_sound_is_by_now(self):
        """A game keeps what it wrote down. A sound taken out of it into the next one, and a page made of it, went on crediting the one whom the person had put right."""
        self.meis()
        self.put('hit=bells/tap')
        self.right('--author', 'Mei Lin')
        old = self.credits('game/sounds')
        said = self.run_it('fit', 'hit=game/sounds/hit.wav', '--library', 'library', '--into', 'next/sounds')
        self.assertIn('To be credited: "tap" by Mei Lin, CC-BY-4.0', said)
        self.assertEqual((old, self.credits('next/sounds')), ([('Mei', BY)], [('Mei Lin', BY)]))
        self.assertEqual(self.credits('game/sounds', '--library', 'library'), [('Mei Lin', BY)])
        self.run_it('samples', '--library', 'library', '--drop', 'bells/tap')                          # what was taken out since is known too
        self.assertIn('by Mei Lin', self.run_it('fit', 'hit=game/sounds/hit.wav', '--library', 'library', '--into', 'third/sounds'))
        self.assertIn('by Mei Lin', self.run_it('fit', 'hit,semitones=2', '--library', 'library', '--into', 'game/sounds'))
        self.assertEqual(self.credits('game/sounds'), [('Mei Lin', BY)])

    def test_a_library_that_cannot_be_read_stops_no_sound_of_a_game(self):
        self.meis()
        self.put('hit=bells/tap')
        self.right('--author', 'Mei Lin')
        index = self.top / 'library/index.json'
        index.write_text(index.read_text(encoding='utf-8')[:-20], encoding='utf-8')
        self.assertIn('by Mei,', self.run_it('fit', 'hit=game/sounds/hit.wav', '--library', 'library', '--into', 'next/sounds'))
        self.assertEqual(self.credits('game/sounds', '--library', 'library'), [('Mei', BY)])

    def test_it_goes_on_from_game_to_game(self):
        """The second game has the sound out of the first one, by its file there: the same commands once more credited both the right maker and the wrong one from there on."""
        self.meis()
        games = ('one', 'two', 'three')

        def once_more():
            self.put('hit=bells/tap', 'low=bells/tap,semitones=-3', into='one/sounds')
            for before, now in zip(games, games[1:]):
                self.run_it('fit', f'hit={before}/sounds/hit.wav', f'low={before}/sounds/low.wav', '--into', f'{now}/sounds')
        once_more()
        self.right('--author', 'Mei Lin')
        once_more()
        for game in games:
            self.assertEqual(self.credits(f'{game}/sounds'), [('Mei Lin', BY)], game)
        self.keep('three/sounds', 'mine', None, pack='three')                       # and through a library of another name
        self.run_it('fit', 'hit=three/hit', '--library', 'mine', '--into', 'four/sounds')
        self.right('--author', 'Mei Lin Ho', name='three/hit', library='mine')
        self.run_it('fit', 'hit=three/hit', '--library', 'mine', '--into', 'four/sounds')
        self.run_it('fit', 'hit=four/sounds/hit.wav', '--into', 'three/sounds', '--replace')
        self.assertEqual(self.credits('four/sounds'), [('Mei Lin Ho', BY)])
        self.assertEqual(self.credits('three/sounds/hit.wav'), [('Mei Lin Ho', BY)])

    def test_every_sound_of_a_game_that_was_cut_from_it_is_put_right_by_one(self):
        """Two sounds of a game are of one recording, and one of them was fitted again: the page credited two people for it."""
        self.meis()
        self.tone('b/bell.wav', 1200)
        self.keep('b', 'library', BY, 'Ola', pack='more')
        self.put('short=bells/tap,to=0.12', 'long=bells/tap', 'both=bells/tap+more/bell')
        self.run_it('fit', 'both=game/sounds/both.wav', '--into', 'later/sounds')
        self.right('--author', 'Mei Lin')
        self.assertEqual(self.credits('game/sounds'), [('Mei', BY), ('Ola', BY)])        # nothing was done in this game yet
        self.put('short=bells/tap,to=0.12')
        self.assertEqual(self.credits('game/sounds'), [('Mei Lin', BY), ('Ola', BY)])
        self.put('short=bells/tap,to=0.12', into='later/sounds')                         # where a joined one came out of the first game
        self.assertEqual(self.credits('later/sounds'), [('Mei Lin', BY), ('Ola', BY)])
        said = self.run_it('fit', 'long=game/sounds/long.wav', 'both=game/sounds/both.wav', '--into', 'next/sounds')
        self.assertTrue('by Mei Lin' in said and 'by Ola' in said and 'by Mei,' not in said, said)
        self.keep('game/sounds', 'mine', None)
        self.assertEqual(self.kept('mine'), {'short': (BY, 'Mei Lin'), 'long': (BY, 'Mei Lin'), 'both': (BY, 'Mei Lin and Ola')})

    def test_a_render_that_was_made_once_more(self):
        """Its list says of each recording in a file whose it is, and not that this was put right: what the game had from the earlier one stayed beside it."""
        self.meis(BY_SA)
        self.project(('hit', 'bells', 'tap'))
        for changed in ((), ('--author', 'Bob', '--licence', BY_NC), ('--licence', 'CC0-1.0')):
            if changed:
                self.right(*changed)
            self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', f'take{len(changed)}')
            self.run_it('fit', f'hit=take{len(changed)}/master/hit_01.wav', '--into', 'game/sounds')
            self.run_it('fit', 'hit=game/sounds/hit.wav', '--into', 'next/sounds')
            for game in ('game', 'next'):
                self.assertEqual(self.credits(f'{game}/sounds'), {0: [('Mei', BY_SA)], 4: [('Bob', BY_NC)], 2: []}[len(changed)], game)

    def test_what_lies_in_the_library_and_was_cut_from_it_is_put_right_too(self):
        """A sound that was kept from a game has a row of its own there: it stayed the other one's, and went into the next game so."""
        self.meis()
        self.tone('b/bell.wav', 1200)
        self.keep('b', 'library', BY, 'Ola', pack='more')
        self.put('hit=bells/tap', 'low=bells/tap,semitones=-3', 'both=bells/tap+more/bell', 'ring=more/bell', into='one/sounds')
        self.keep('one/sounds', 'library', None, pack='one')
        self.right('--author', 'Somebody', name='one/low')                          # of which the person had said so by itself
        said = self.right('--author', 'Mei Lin', '--title', 'Tap on a bowl')
        self.assertRegex(said, r'(?m)^one/hit, which was cut from it: author Mei -> Mei Lin$')
        self.assertRegex(said, r'one/both[^\n]*--change')                           # which has two makers in one line
        self.assertEqual(self.kept('library'), {'tap': (BY, 'Mei Lin'), 'bell': (BY, 'Ola'), 'hit': (BY, 'Mei Lin'), 'low': (BY, 'Somebody'), 'both': (BY, 'Mei and Ola'), 'ring': (BY, 'Ola')})
        self.assertEqual(next(f['title'] for f in json.loads(Path('library/index.json').read_text(encoding='utf-8'))['files'] if f['file'] == 'hit'), 'tap')

    def test_a_library_that_was_put_right_is_not_asked_again_by_a_game_that_was_not(self):
        """The game still had what the person had called wrong, and its sound was refused: "ask the person which is right". What came in new went in as the wrong one's."""
        self.meis()
        self.put('hit=bells/tap', into='one/sounds')
        self.keep('one/sounds', 'library', None, pack='one')
        self.put('low=bells/tap,semitones=-3', into='one/sounds')
        self.put('high=bells/tap,semitones=3', into='three/sounds')
        self.keep('three/sounds', 'second', None, pack='three')                     # another library of theirs
        self.right('--author', 'Mei Lin')
        said = self.run_it('samples', '--library', 'library', '--star', 'one/sounds/hit.wav')
        self.assertNotIn('which is right', said)
        self.keep('one/sounds', 'library', None, pack='one')
        self.assertEqual(self.kept('library'), {name: (BY, 'Mei Lin') for name in ('tap', 'hit', 'low')})
        self.keep('second/three', 'library', None, pack='three')
        self.assertEqual(self.kept('library')['high'], (BY, 'Mei Lin'))

    def test_another_recording_of_that_maker_stays_theirs(self):
        self.tone('a/gong.wav', 210)
        self.meis()
        self.put('hit=bells/tap', 'gong=bells/gong')
        self.right('--author', 'Ola')
        self.put('hit=bells/tap')
        self.assertEqual(self.credits('game/sounds'), [('Mei', BY), ('Ola', BY)])
        self.assertEqual(self.credits('game/sounds/gong.wav'), [('Mei', BY)])

    def test_the_last_thing_that_was_said_of_it_holds(self):
        """Three sounds of a game were cut at three times, and each time the library named somebody else."""
        self.meis()
        for n, who in enumerate(('Mei', 'Ann', 'Ola')):
            if n:
                self.right('--author', who)
            self.put(f'hit{"abc"[n]}=bells/tap,semitones={2 * n}')
            self.assertEqual(self.credits('game/sounds'), [(who, BY)])
        row = {'clip': 'bells/tap', 'clip_sha256': 'a', 'licence': BY, 'author': 'Mei', 'was': [licences.claim({'licence': BY, 'author': who}) for who in ('Ann', 'Mei')]}
        said_before = {**row, 'author': 'Ann', 'was': row['was'][1:]}
        self.assertEqual(folder.put_right(row, [said_before])['author'], 'Mei')     # Ann's for a while, and Mei's again: who still has the first half of that is behind
        freed, barred = ({**row, 'licence': licence, 'was': [licences.claim(row)]} for licence in ('CC0-1.0', BY_NC))
        for since in ([freed, barred], [barred, freed]):                            # both were said of it, and nothing tells which was the last: the one that asks for more
            self.assertEqual(folder.put_right({**row, 'was': []}, since)['licence'], BY_NC)

    def test_what_was_put_right_back_again_holds(self):
        """It was Bob's for a while, by mistake, and the game took it then."""
        self.meis()
        self.right('--author', 'Bob')
        self.put('hit=bells/tap')
        self.right('--author', 'Mei')
        self.assertEqual(self.credits('game/sounds', '--library', 'library'), [('Mei', BY)])

    def test_whoever_is_credited_beside_it_is_put_right_alone(self):
        """One file is Mei's tap by one record and Cam's by another, and Cam's was taken for Mei's once: that this was put right says nothing of hers."""
        whose = lambda who: licences.claim({'licence': BY, 'author': who})
        cams = {'clip': 'box/tap', 'clip_sha256': 'b', 'licence': BY, 'author': 'Cam'}
        now = folder.put_right({'clip': 'bells/tap', 'clip_sha256': 'a', 'licence': BY, 'author': 'Mei', 'also': [cams]}, [{**cams, 'author': 'Bea', 'was': [whose('Mei'), whose('Cam')]}])
        self.assertEqual((now['author'], [one['author'] for one in now['also']]), ('Mei', ['Bea']))

    def test_it_is_known_by_its_sound_whatever_it_is_called(self):
        """The same recording lies in two libraries under two names. A game that had it out of the one went on with the wrong maker after the other was put right."""
        self.meis()
        self.keep('library/bells', 'second', None, pack='copper')
        self.assertEqual(self.kept('second'), {'tap': (BY, 'Mei')})
        self.run_it('fit', 'hit=copper/tap', '--library', 'second', '--into', 'game/sounds')
        self.right('--author', 'Mei Lin')
        self.keep('game/sounds', 'library', None, pack='game')
        self.assertEqual(self.kept('library'), {'tap': (BY, 'Mei Lin'), 'hit': (BY, 'Mei Lin')})
        for author in ('Mei Lin Ho', 'Mei Lin Hu'):                                 # and how often that was: the other library knows nothing of the last two
            self.right('--author', author)
        self.keep('second/copper', 'library', None, pack='copper')
        self.keep('library/bells', 'third', None, pack='bells')
        self.keep('game/sounds', 'third', None, pack='game')
        self.assertEqual(self.kept('third'), {'tap': (BY, 'Mei Lin Hu'), 'hit': (BY, 'Mei Lin Hu')})
        self.run_it('samples', '--library', 'second', '--change', 'copper/tap', '--author', 'Mei Lin')
        self.run_it('fit', 'low=copper/tap,semitones=-3', '--library', 'second', '--into', 'low/sounds')
        self.keep('low/sounds', 'second', None, pack='low')
        self.keep('second/low', 'library', None, pack='low')                        # of which that one had heard once that it was put right, and this one three times
        low, = (f for f in json.loads(Path('library/index.json').read_text(encoding='utf-8'))['files'] if f['file'] == 'low')
        self.assertEqual((low['author'], len(low['was'])), ('Mei Lin Hu', 3))

    def test_what_was_rendered_of_it_is_put_right_too(self):
        """A rendered sound that was kept said whose it is, and not what is in it: whoever had been named wrongly stayed, and nobody was told that it has to be put right as well. One of a recording
        that asked for nothing until it was put right went on as the person's own."""
        self.meis()
        self.tone('b/bell.wav', 1200)
        self.keep('b', 'library', 'CC0-1.0', 'Ola', pack='more')
        self.project(('hit', 'bells', 'tap'), ('duo', 'bells', 'tap', 'more', 'bell'), ('ring', 'more', 'bell'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        fitted = [f'{name}=take/master/{name}_01.wav' for name in ('hit', 'duo', 'ring')]
        self.run_it('fit', *fitted, '--into', 'one/sounds')
        self.run_it('fit', *(f'{one},gain_db=-3' for one in fitted), '--into', 'two/sounds')
        self.keep('one/sounds', 'library', 'own', pack='one')
        self.keep('take/master', 'library', 'own', pack='take')
        as_before = {'tap': (BY, 'Mei'), 'bell': ('CC0-1.0', 'Ola'), 'hit': (BY, 'Mei'), 'duo': (BY, 'Mei'), 'ring': ('own', ''), 'hit_01': (BY, 'Mei'), 'duo_01': (BY, 'Mei'), 'ring_01': ('own', '')}
        self.assertEqual(self.kept('library'), as_before)
        said = self.right('--author', 'Mei Lin')
        for one in ('one/hit', 'take/hit_01'):
            self.assertIn(f'\n{one}, which was cut from it: author Mei -> Mei Lin\n', said)
        self.assertRegex(said, r'(?m)^In it too, and as before: one/duo \(CC-BY-4\.0 by Mei\), take/duo_01 \(CC-BY-4\.0 by Mei\)\. [^\n]*--change')
        said = self.right('--licence', BY, name='more/bell')                        # which asked for nothing
        self.assertRegex(said, r'(?m)^In it too, and as before: one/duo [^\n]*one/ring \(own\)[^\n]*take/duo_01 [^\n]*take/ring_01 \(own\)')
        self.put('ring=take/master/ring_01.wav', into='four/sounds')                # the render's list has it as it was, and the library at hand says so once
        also = json.loads(Path('four/sounds.origin.json').read_text(encoding='utf-8'))['sounds']['ring.wav']['also']
        self.assertEqual([(one['licence'], one['author']) for one in also], [(BY, 'Ola')])
        shutil.copytree('library', 'other')
        for names in (('more/bell', 'one/ring'), ('one/ring', 'more/bell')):        # one that is named with it is no more as before
            said = self.run_it('samples', '--library', 'other', '--change', *names, '--licence', BY_SA, '--author', names[0])
            self.assertTrue('one/duo (' in said and 'one/ring (' not in said, said)
        self.assertEqual(self.kept('library'), {**as_before, 'tap': (BY, 'Mei Lin'), 'bell': (BY, 'Ola'), 'hit': (BY, 'Mei Lin'), 'hit_01': (BY, 'Mei Lin')})
        right = {'hit': (BY, 'Mei Lin'), 'duo': (BY, 'Mei Lin and Ola'), 'ring': (BY, 'Ola')}
        self.keep('two/sounds', 'library', 'own', pack='two')                       # what comes in after that is theirs at once, from a game
        self.assertEqual({name: self.kept('library')[name] for name in right}, right)
        shutil.copytree('library', 'next')
        for name in ('take/hit_01', 'take/duo_01', 'take/ring_01'):
            self.run_it('samples', '--library', 'next', '--drop', name)
        shutil.copytree('take', 'again')
        for name in right:                                                          # and from a render, each by itself as it was taken out before
            self.run_it('samples', '--library', 'next', '--add', f'again/master/{name}_01.wav', '--licence', 'own', '--pack', 'again')
        kept = {f['file']: (f['licence'], f['author']) for f in json.loads(Path('next/index.json').read_text(encoding='utf-8'))['files'] if f['library'] == 'again'}
        self.assertEqual(kept, {f'{name}_01': whose for name, whose in right.items()})

    def test_a_design_that_was_kept_says_in_every_game_what_is_in_it(self):
        """A sound out of a render's own folder came from the library into a game with whose it is, and not of what: what was put right of the recording in it did not reach it there."""
        self.meis()
        self.project(('hit', 'bells', 'tap'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.keep('take/master', 'library', 'own', pack='take')
        self.put('hit=take/hit_01,semitones=2', into='one/sounds')
        self.run_it('fit', 'hit=one/sounds/hit.wav', '--into', 'two/sounds')
        self.assertEqual(json.loads(Path('two/sounds.origin.json').read_text(encoding='utf-8'))['sounds']['hit.wav']['origin']['asked'], 'take/hit_01,semitones=2')
        self.run_it('fit', 'hit=take/master/hit_01.wav', '--into', 'zero/sounds')   # and one that was kept from a game, which had it from there
        self.keep('zero/sounds', 'library', 'own', pack='zero')
        self.put('hit=zero/hit,semitones=1', into='three/sounds')
        self.right('--author', 'Mei Lin')
        for game in ('one', 'two', 'three'):
            self.put('low=bells/tap,semitones=-3', into=f'{game}/sounds')
            self.assertEqual(self.credits(f'{game}/sounds'), [('Mei Lin', BY)], game)
        self.put('hit=take/hit_01', into='four/sounds')
        self.softer('four/sounds/hit.wav')
        self.run_it('fit', 'hit=four/sounds/hit.wav', '--into', 'five/sounds')
        self.right('--author', 'Mei Lin Ho', name='take/hit_01')                    # and it is known by what it was in that library, too, also where somebody changed it by hand
        for game in ('two', 'five'):
            self.put('high=take/hit_01,semitones=3', into=f'{game}/sounds')
            self.assertEqual(self.credits(f'{game}/sounds/hit.wav'), [('Mei Lin Ho', BY)], game)

    def test_what_was_given_away_since_asks_for_nothing(self):
        """A render's list says what it was told when it was made."""
        self.meis()
        self.project(('hit', 'bells', 'tap'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.right('--licence', 'CC0-1.0')
        self.keep('take/master', 'library', 'own', pack='take')
        self.assertEqual(self.kept('library'), {'tap': ('CC0-1.0', 'Mei'), 'hit_01': ('own', '')})
        self.assertEqual((self.credits('take/master'), self.credits('take/master', '--library', 'library')), ([('Mei', BY)], []))

    def test_an_export_beside_a_games_sounds_says_it_for_them_too(self):
        """It lies over the folder that `fit` fills, and was made after Mei had given the recording away."""
        self.meis()
        self.put('low=bells/tap,semitones=-3', into='game/audio/more')
        self.right('--licence', 'CC0-1.0')
        self.project(('hit', 'bells', 'tap'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.run_it('export', 'take', '--target', 'generic', '--output', 'drop')
        self.assertEqual(self.credits('game/audio/more'), [('Mei', BY)])            # which nothing there says otherwise
        shutil.copytree('drop', 'game/audio', dirs_exist_ok=True)
        self.assertEqual(self.credits('game/audio/more'), [])

    def test_a_sound_of_one_recording_twice_is_put_right_with_it(self):
        self.meis()
        self.put('twice=bells/tap+bells/tap,at=0.5', into='one/sounds')
        self.keep('one/sounds', 'library', None, pack='one')
        said = self.right('--author', 'Mei Lin')
        self.assertIn('one/twice, which was cut from it: author Mei -> Mei Lin', said)
        self.assertNotIn('In it too', said)
        self.assertEqual(self.kept('library')['twice'], (BY, 'Mei Lin'))

    def test_a_command_credits_by_what_the_folder_knows(self):
        """The record of a folder said whose a recording is by now, and what came in from another game that did not know it was credited by the command to somebody else than by the page."""
        self.meis()
        self.put('hit=bells/tap', into='one/sounds')
        self.right('--author', 'Mei Lin')
        self.put('hit=bells/tap', into='two/sounds')
        said = self.run_it('fit', 'low=one/sounds/hit.wav,semitones=-3', '--into', 'two/sounds')
        self.assertTrue('by Mei Lin' in said and 'by Mei,' not in said, said)
        self.assertEqual(self.credits('two/sounds'), [('Mei Lin', BY)])

    def test_who_was_named_before_is_known_to_the_next_library_too(self):
        """A game's sound was put right and kept in another library: what was cut of that sound before, for one more game, came in there as the wrong one's."""
        self.meis()
        self.put('hit=bells/tap', into='one/sounds')
        self.run_it('fit', 'low=one/sounds/hit.wav,semitones=-3', '--into', 'two/sounds')
        self.right('--author', 'Mei Lin')
        self.put('hit=bells/tap', into='one/sounds')
        self.keep('one/sounds', 'mine', None, pack='one')
        self.keep('two/sounds', 'mine', None, pack='two')
        self.assertEqual(self.kept('mine'), {'hit': (BY, 'Mei Lin'), 'low': (BY, 'Mei Lin')})

    def test_one_that_was_taken_out_comes_back_as_it_was_put_right(self):
        """The game still says what it said at first, and the library had forgotten with the sound what the person had put right of it."""
        self.meis()
        self.put('hit=bells/tap', into='one/sounds')
        self.keep('one/sounds', 'library', None, pack='one')
        self.run_it('fit', 'low=one/hit,semitones=-3', '--library', 'library', '--into', 'two/sounds')
        self.right('--author', 'Mei Lin', name='one/hit')
        self.run_it('samples', '--library', 'library', '--drop', 'one/hit')
        self.keep('one/sounds/hit.wav', 'library', None, pack='one')
        self.assertEqual(self.kept('library')['hit'], (BY, 'Mei Lin'))
        self.keep('two/sounds', 'library', None, pack='two')
        self.assertEqual(self.kept('library')['low'], (BY, 'Mei Lin'))
        self.run_it('samples', '--library', 'library', '--drop', 'one/hit')
        plain = Path('by hand/hit.wav')
        plain.parent.mkdir()
        shutil.copyfile('one/sounds/hit.wav', plain)
        self.keep(plain, 'library', BY, 'Mei Lin', pack='one')                      # by the person's word alone, and still it is known who was wrong
        self.run_it('samples', '--library', 'library', '--drop', 'two/low')
        self.keep('two/sounds/low.wav', 'library', None, pack='two')
        self.assertEqual({name: self.kept('library')[name] for name in ('hit', 'low')}, {'hit': (BY, 'Mei Lin'), 'low': (BY, 'Mei Lin')})

    def test_one_that_is_put_in_again_is_whose_the_person_says_now(self):
        """Taken out, and put in again out of its own file under the same name or another: the last word on it holds for what the library has that was cut from it, and for the games that have it from
        before, here and in the next library."""
        self.meis()
        self.tone('b/bell.wav', 1200)
        self.keep('b', 'library', BY, 'Ann', pack='more')
        self.put('hit=bells/tap', 'duo=bells/tap+more/bell', into='one/sounds')
        self.keep('one/sounds', 'library', None, pack='cuts')
        self.right('--author', 'Mei Lin')
        for was, author in (('Mei Lin', 'Mei Lin'), ('Mei Lin', 'Ola'), ('Ola', 'Mei Lin')):
            self.run_it('samples', '--library', 'library', '--drop', 'bells/tap')
            said = self.run_it('samples', '--library', 'library', '--add', 'a/tap.wav', '--licence', BY, '--author', author, '--pack', 'bells')
            self.assertEqual(f'\nbells/tap: author {was} -> {author}\ncuts/hit, which was cut from it: author {was} -> {author}\nIn it too, and as before: cuts/duo (CC-BY-4.0 by Mei and Ann). ' in said, was != author, said)
            self.assertEqual('until the same command is run there again' in said, was != author, said)
            self.assertNotIn('it says so already', said)
            self.assertEqual(self.kept('library')['hit'], (BY, author))
            self.assertEqual(self.credits('one/sounds/hit.wav', '--library', 'library'), [(author, BY)])
            with tempfile.TemporaryDirectory(prefix='sfx_whose_') as next_one:
                self.keep('library/bells', next_one, None, pack='bells')
                self.keep('one/sounds/hit.wav', next_one, None, pack='one')
                self.assertEqual(self.kept(next_one), {'tap': (BY, author), 'hit': (BY, author)})

    def test_another_record_takes_nothing_back(self):
        """A sound was taken out as Mei's, and comes in again from a game whose record has Ola: that is two who are said to have made it, and nobody was wrong by the person's word."""
        self.meis()
        self.keep('a', 'other', BY, 'Ola', pack='bells')
        self.put('hit=bells/tap', into='one/sounds')
        self.run_it('fit', 'hit=bells/tap', '--library', 'other', '--into', 'two/sounds')
        self.keep('one/sounds', 'library', None, pack='one')
        self.run_it('samples', '--library', 'library', '--drop', 'one/hit')
        said = self.run_it('samples', '--library', 'library', '--add', 'two/sounds/hit.wav', '--pack', 'two')
        self.assertNotIn(' -> ', said)
        self.assertEqual(self.kept('library'), {'tap': (BY, 'Mei'), 'hit': (BY, 'Ola')})
        self.assertEqual(self.credits('one/sounds', '--library', 'library'), [('Mei', BY)])

    def test_a_design_that_comes_back_says_nothing_of_the_recording_in_it(self):
        """What was rendered of a recording that asks for nothing is the person's own. Taken out and put in again, it was told of the recording as well, and so of all that was cut from that."""
        self.meis()
        self.project(('hit', 'bells', 'tap'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.put('hit=take/master/hit_01.wav', into='one/sounds')
        self.keep('one/sounds', 'library', 'own', pack='one')
        self.right('--licence', 'CC0-1.0')
        self.put('hit=take/master/hit_01.wav', into='one/sounds')
        self.run_it('samples', '--library', 'library', '--drop', 'one/hit')
        said = self.run_it('samples', '--library', 'library', '--add', 'one/sounds/hit.wav', '--licence', 'own', '--pack', 'one')
        self.assertNotIn(' -> ', said)
        self.put('hit=one/hit', 'plain=bells/tap', into='two/sounds')
        self.keep('two/sounds', 'next', 'own', pack='two')
        self.assertEqual((self.kept('library'), self.kept('next')), ({'tap': ('CC0-1.0', 'Mei'), 'hit': ('own', '')}, {'hit': ('own', ''), 'plain': ('CC0-1.0', 'Mei')}))

    def test_a_pack_and_what_was_cut_from_it_there_are_put_right_as_one(self):
        """Each of them is in what was named: none is told of a second time."""
        self.meis()
        self.put('hit=bells/tap', into='one/sounds')
        self.keep('one/sounds', 'library', None, pack='bells')
        for said in (('--page', 'https://example.org/mei'), ('--author', 'Mei Lin')):
            self.assertNotIn('cut from it', self.right(*said, name='bells'))
        self.assertEqual(self.kept('library'), {'tap': (BY, 'Mei Lin'), 'hit': (BY, 'Mei Lin')})

    def test_it_holds_in_a_room_too(self):
        """With --room a sound of a game is looked up before anything else is done, and went in under what the person had taken back: free for every use, and beside what its licence rules out."""
        self.meis('CC0-1.0')
        self.put('hit=bells/tap')
        self.tone('b/low.wav', 300)
        self.keep('b', 'library', BY_SA, 'Bea', pack='drums')
        self.right('--author', 'Bob', '--licence', BY_NC)
        self.assertIn('by Bob, CC-BY-NC', self.put('far=game/sounds/hit.wav', '--room', '0.8', into='next/sounds'))
        self.assertEqual(self.credits('next/sounds'), [('Bob', BY_NC)])
        self.assertIn('BY-SA', self.put('both=game/sounds/hit.wav+drums/low', '--room', '0.8', into='next/sounds', code=1))

    def test_one_that_was_moved_in_its_game_is_kept_as_what_it_is_by_now(self):
        """No record has it by the name that it has there, but the game's knows its sound: it went into the library under what had been taken back in that very library."""
        self.meis('CC0-1.0')
        self.put('hit=bells/tap')
        self.right('--author', 'Bob', '--licence', BY_NC)
        Path('game/ui').mkdir()
        os.replace('game/sounds/hit.wav', 'game/ui/pop.wav')
        self.run_it('samples', '--library', 'library', '--add', 'game/ui/pop.wav', '--star')
        self.assertEqual(self.kept('library')['pop'], (BY_NC, 'Bob'))

    def test_an_older_copy_of_the_library_brings_back_nothing(self):
        """A file of it was told to be Bob's, and written down as Mei's."""
        self.meis('CC0-1.0')
        self.keep('library/bells', 'older', None, pack='copy')
        self.right('--author', 'Bob', '--licence', BY_NC)
        self.assertIn('by Bob, CC-BY-NC', self.put('hit=older/copy/tap.wav'))
        self.assertEqual(self.credits('game/sounds'), [('Bob', BY_NC)])
        self.assertEqual(self.credits('older/copy', '--library', 'library'), [('Bob', BY_NC)])
        self.right('--licence', 'CC0-1.0')
        self.assertEqual(self.credits('older/copy', '--library', 'library'), [])

    def test_it_holds_however_often_it_was_put_right_before(self):
        """Ten times were written down, and the eleventh did not hold for what a game had from before."""
        self.meis('CC0-1.0')
        self.put('first=bells/tap')
        self.put('first=bells/tap', into='other/sounds')                                                # a game that nothing else went into
        for n in range(12):
            self.right('--author', f'Mei {n}')
        self.put('hit=bells/tap,semitones=2')
        self.right('--licence', BY_NC)
        self.assertEqual(self.credits('game/sounds', '--library', 'library'), [('Mei 11', BY_NC)])
        self.assertEqual(self.credits('game/sounds/first.wav', '--library', 'library'), [('Mei 11', BY_NC)])
        self.run_it('samples', '--library', 'library', '--drop', 'bells/tap')
        self.keep('a/tap.wav', 'library', BY_SA, 'Mei 11', pack='bells')                                # and put in again
        self.assertEqual(self.credits('game/sounds/first.wav', '--library', 'library'), [('Mei 11', BY_SA)])
        os.rename('library/.sfx-trash', 'emptied')                                                      # and what was taken out thrown away for good
        for game in ('game', 'other'):
            self.assertEqual(self.credits(f'{game}/sounds/first.wav', '--library', 'library'), [('Mei 11', BY_SA)])

    def test_what_another_library_has_put_right_once_as_well_holds(self):
        """Each of the two had one word taken back, so neither seemed the later; but only the second took back what the game says."""
        self.meis('CC0-1.0')
        self.right('--author', 'Mei Lin')
        self.put('hit=bells/tap')
        self.keep('a', 'other', 'CC0-1.0', 'Mei Lin', pack='bells')
        self.right('--licence', BY_NC, library='other')
        self.assertEqual(self.credits('game/sounds', '--library', 'other'), [('Mei Lin', BY_NC)])
        self.keep('a', 'third', 'CC0-1.0', 'Mei Lin', pack='bells')
        self.right('--author', 'M. Lin', library='third')                    # nor does it ask for more than what the game says
        self.keep('game/sounds', 'third', None, pack='cuts')
        self.assertEqual(self.kept('third'), dict.fromkeys(('hit', 'tap'), ('CC0-1.0', 'M. Lin')))

    def test_a_word_that_was_itself_taken_back_does_not_hold(self):
        """In a second library the person had set it free, and the game had a sound out of that one as well. In the library at hand that was taken back, and the sound went into it as free all the same. Where both had but one word
        taken back nothing tells which was the later: the one that asks for more holds."""
        self.meis(BY_NC)
        self.right('--author', 'Mei Lin')
        self.put('one=bells/tap')
        self.keep('a', 'second', BY_NC, 'Mei Lin', pack='bells')
        self.right('--licence', 'CC0-1.0', library='second')
        self.run_it('fit', 'two=bells/tap,semitones=2', '--library', 'second', '--into', 'game/sounds')
        for library, first, said in (('longer', 'Mei', ('--author', 'Mei Lin')), ('as_long', 'Mei Lin', ())):
            self.keep('a', library, 'CC0-1.0', first, pack='bells')
            if said:
                self.right(*said, library=library)
            self.right('--licence', BY_NC, library=library)
            self.keep('game/sounds', library, None, pack='cuts')
            self.assertEqual(self.kept(library), dict.fromkeys(('one', 'tap', 'two'), (BY_NC, 'Mei Lin')), library)
            self.assertEqual(set(self.credits('game/sounds', '--library', library)), {('Mei Lin', BY_NC)}, library)

    def test_two_games_that_are_taken_in_at_once(self):
        """They have the same sound, to the bit, and one of them was told whose it is: the library credited both."""
        self.meis()
        self.put('hit=bells/tap', into='games/one/sounds')
        self.right('--author', 'Mei Lin')
        self.put('hit=bells/tap', into='games/two/sounds')
        self.keep('games', 'mine', None, pack='both')
        self.assertEqual(self.kept('mine'), {'hit': (BY, 'Mei Lin')})

    def test_a_sound_that_was_changed_by_hand_keeps_who_gave_theirs_away(self):
        """What it was joined of is known after that only by what is taken over: the game that it went into went on crediting the one who had given the recording away."""
        self.meis()
        self.tone('b/bell.wav', 1200)
        self.keep('b', 'library', BY, 'Ola', pack='more')
        self.put('ring=more/bell', into='two/sounds')
        self.right('--licence', 'CC0-1.0', name='more/bell')
        self.put('both=bells/tap+more/bell', into='one/sounds')
        x, about = wav.read('one/sounds/both.wav')
        wav.write('one/sounds/both.wav', 0.8 * x, rate=about['rate'], bits=16)
        self.run_it('fit', 'both=one/sounds/both.wav', '--into', 'two/sounds')
        self.assertEqual(self.credits('two/sounds'), [('Mei', BY)])

    def test_a_name_that_was_taken_back_is_repeated_nowhere(self):
        """That it was said otherwise before is known by a sum: a game's record may be public."""
        self.meis()
        self.right('--author', 'Wrongname')
        self.put('hit=bells/tap', into='one/sounds')
        self.right('--author', 'Mei')
        self.put('hit=bells/tap', into='one/sounds')
        self.run_it('fit', 'hit=one/sounds/hit.wav', '--into', 'two/sounds')
        self.project(('hit', 'bells', 'tap'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.assertEqual([p.as_posix() for p in Path('.').rglob('*') if p.suffix in ('.json', '.html') and 'Wrongname' in p.read_text(encoding='utf-8')], [])
        self.assertEqual(self.credits('two/sounds'), [('Mei', BY)])


class ToldOfAnImport(Whose):
    def test_how_many_went_in_under_each_licence_is_told(self):
        """Above thirty sounds that keep what the record says of them the rest was a number, and that one of these may be in nothing that is sold stood nowhere."""
        for n in range(31):
            self.tone(f'mei/f{n}.wav', 300 + 20 * n, 0.12)
        self.tone('bob/z.wav', 1500, 0.12)
        self.tone('mine/hum.wav', 130, 0.12)
        self.keep('mei', 'noc', BY, 'Mei')
        self.keep('bob', 'noc', BY_NC, 'Bob')
        self.run_it('fit', *(f'f{n}=mei/f{n}' for n in range(31)), 'z=bob/z', '--library', 'noc', '--into', 'game/sounds')
        said = self.keep('game/sounds', 'kept', None, pack='fx')
        self.assertRegex(said, r'31 under CC-BY-4\.0 \(attribution\), 1 under CC-BY-NC-4\.0 \(attribution, non-commercial\)')
        shutil.copyfile('mine/hum.wav', 'game/sounds/hum.wav')
        said = self.keep('game/sounds', 'other', 'own', pack='fx')
        for one in ('31 under CC-BY-4.0 (', ', 1 under CC-BY-NC-4.0 (', ', 1 under own (no credit needed)'):
            self.assertIn(one, said)
        self.assertRegex(self.keep('mine', 'third', 'own'), r'^mine: 1 recordings added [^\n]*licence own[^\n]*asks: nothing')

    def test_what_went_in_is_what_is_told(self):
        """The line that closes an import, and the pack in the list, spoke of the licence and the author that were given for the others."""
        self.tone('a/door.wav', 999)
        self.tone('c/cue.wav', 734)
        self.keep('a', 'z3', BY, 'Alice')
        self.keep('c', 'noc', 'CC0-1.0', 'Charlie')
        self.run_it('fit', 'latch=c/cue', '--library', 'noc', '--into', 'game/sounds')
        shutil.copyfile('a/door.wav', 'game/sounds/door.wav')
        said = self.keep('game/sounds', 'z3', BY, 'Alice', pack='sounds')
        told = '\n'.join(said.splitlines()[:2])                                     # what lies round the folder of a test is named after it
        self.assertIn('latch.wav, by Charlie, "cue": CC0-1.0', told)
        self.assertNotIn(BY, told)
        self.assertNotIn('attribution', told)
        pack = next(line for line in self.run_it('samples', '--library', 'z3', '--limit', '0').splitlines() if line.startswith('sounds:'))
        self.assertIn('Charlie', pack)
        self.assertNotIn('Alice', pack)
        self.assertEqual(self.kept('z3'), {'door': (BY, 'Alice'), 'latch': ('CC0-1.0', 'Charlie')})
        index = json.loads(Path('z3/index.json').read_text(encoding='utf-8'))
        index['packs']['sounds']['author'] = 'Alice'                                # as 0.6.0 wrote it: whoever made the first of them
        index['files'].append(dict(next(f for f in index['files'] if f['library'] == 'sounds'), file='ring', path='sounds/ring.wav', author='Dee', sha256='0' * 64))
        Path('z3/index.json').write_text(json.dumps(index), encoding='utf-8')
        pack = next(line for line in self.run_it('samples', '--library', 'z3', '--limit', '0').splitlines() if line.startswith('sounds:'))
        self.assertNotRegex(pack, 'by (Alice|Charlie|Dee)')

    def test_a_game_of_its_own_sounds_and_one_that_is_not(self):
        self.tone('c/cue.wav', 734)
        self.tone('m/ring.wav', 520)
        self.keep('c', 'noc', 'CC0-1.0', 'Charlie')
        self.keep('m', 'noc', BY, 'Mei')
        self.run_it('make', 'coin=retro.coin', 'jump=retro.jump', '--into', 'game/sounds')
        self.run_it('fit', 'latch=c/cue', 'ring=m/ring', '--library', 'noc', '--into', 'game/sounds')
        said = self.keep('game/sounds', 'mine', 'own', pack='sounds')
        self.assertIn('own', said.splitlines()[0])
        for line in ('latch.wav, by Charlie', 'ring.wav, by Mei'):
            self.assertIn(line, said)
        self.assertRegex(said, r'^sounds: 4 recordings added \(4 in the pack, \d pass every screen\); 2 of them under licence own \(named by the person\), which asks: nothing \(no credit needed\), but 2 of them keep what')
        pack = next(line for line in self.run_it('samples', '--library', 'mine', '--limit', '0').splitlines() if line.startswith('sounds:'))
        self.assertNotRegex(pack, r'by (Charlie|Mei)')
        self.assertIn(BY, pack)

    def test_a_pack_is_under_the_licence_of_what_is_in_it(self):
        """All of it is Mei's by the game's record, and nobody had to be asked: the pack was called the person's own and made with this skill, and her next recording was refused."""
        self.tone('m/ring.wav', 520)
        self.tone('n/gong.wav', 210)
        self.keep('m', 'noc', BY, 'Mei')
        self.run_it('fit', 'ring=m/ring', '--library', 'noc', '--into', 'game/sounds')
        pack = lambda: json.loads(Path('mine/index.json').read_text(encoding='utf-8'))['packs']['fx']
        self.keep('game/sounds', 'mine', None, pack='fx')
        self.assertEqual((pack()['licence'], pack()['author'], pack()['conditions']), (BY, 'Mei', ['attribution']))
        self.assertNotIn('made with', pack()['licence_status'])
        self.keep('n', 'mine', BY, 'Mei', pack='fx')
        self.assertEqual(self.kept('mine'), {'ring': (BY, 'Mei'), 'gong': (BY, 'Mei')})
        was = pack()
        self.run_it('samples', '--library', 'mine', '--star', 'fx')
        self.run_it('samples', '--library', 'mine', '--change', 'fx', '--title', 'Bronze')
        self.run_it('samples', '--library', 'mine', '--drop', 'fx')
        self.keep('mine/.sfx-trash/fx', 'mine', None)
        self.assertEqual({k: pack()[k] for k in was if k not in ('source', 'updated')} | {'starred': pack().get('starred')}, {k: was[k] for k in was if k not in ('source', 'updated')} | {'title': 'Bronze', 'starred': True})
        self.run_it('make', 'coin=retro.coin', '--into', 'coins/sounds')
        self.keep('coins/sounds', 'mine', None, pack='fx')                          # one of another licence has its own, and the pack keeps what it was under
        self.assertEqual((self.kept('mine')['coin'], pack()['licence'], pack()['author']), (('own', ''), BY, ''))
        self.tone('p/hum.wav', 130)
        self.keep('p', 'mine', 'CC0-1.0', 'Ola', pack='fx')                         # nobody named one for it: it takes what comes
        self.run_it('samples', '--library', 'mine', '--drop', 'fx/coin', 'fx/hum')
        self.run_it('samples', '--library', 'mine', '--change', 'fx', '--licence', 'CC0-1.0', '--author', '')
        self.assertEqual((pack()['licence'], pack()['conditions'], pack()['licence_status']), ('CC0-1.0', [], 'named by the person'))
        self.assertIn('already in the library under CC0-1.0', self.keep('n', 'mine', 'own', pack='fx', code=1))       # and now somebody did

    def test_a_pack_of_which_nothing_is_left_stays_under_its_own(self):
        """Somebody took its sounds out of the list by hand, and the next import, of one that the library has already, ended in a traceback."""
        self.tone('m/ring.wav', 520)
        self.tone('n/gong.wav', 210)
        self.keep('m', 'mine', BY, 'Mei', pack='fx')
        self.keep('n', 'mine', 'own', pack='mine')
        index = json.loads(Path('mine/index.json').read_text(encoding='utf-8'))
        Path('mine/index.json').write_text(json.dumps(dict(index, files=[f for f in index['files'] if f['library'] != 'fx'])), encoding='utf-8')
        self.assertIn('0 recordings added', self.keep('n', 'mine', BY, 'Mei', pack='fx'))
        self.assertEqual(json.loads(Path('mine/index.json').read_text(encoding='utf-8'))['packs']['fx']['licence'], BY)

    def test_the_licence_that_was_given_for_the_others_is_not_the_packs_where_there_are_none(self):
        """Given to be safe for a folder all of which is on record, it stood for the pack, and what came next under the sounds' own one was refused."""
        self.tone('m/ring.wav', 520)
        self.tone('n/gong.wav', 210)
        self.tone('o/hum.wav', 130)
        self.keep('m', 'noc', BY, 'Mei')
        self.keep('o', 'noc', 'CC0-1.0', 'Ola')
        self.run_it('fit', 'ring=m/ring', '--library', 'noc', '--into', 'game/sounds')
        self.run_it('fit', 'ring=m/ring', 'hum=o/hum', '--library', 'noc', '--into', 'both/sounds')
        pack = lambda: json.loads(Path('mine/index.json').read_text(encoding='utf-8'))['packs']
        for _ in range(2):                                                          # once more for what is new in it
            self.keep('game/sounds', 'mine', 'own', pack='fx')
        self.keep('n', 'mine', BY, 'Mei', pack='fx')
        self.assertEqual((pack()['fx']['licence'], pack()['fx']['author']), (BY, 'Mei'))
        self.keep('o', 'bought', 'CC0-1.0', 'Ola', pack='fx')
        for _ in range(2):                                                          # of these none goes in under the licence that is given
            self.keep('both/sounds', 'bought', 'own', pack='fx')
        self.assertIn('already in the library under CC0-1.0', self.keep('n', 'bought', BY, 'Mei', pack='fx', code=1))
        self.keep('both/sounds', 'theirs', None, pack='two')
        pack = lambda: json.loads(Path('theirs/index.json').read_text(encoding='utf-8'))['packs']
        self.assertEqual((pack()['two']['licence'], pack()['two']['conditions'], pack()['two']['author']), (BY, ['attribution'], ''))
        self.run_it('samples', '--library', 'theirs', '--drop', 'two/ring')
        self.assertEqual((pack()['two']['licence'], pack()['two']['conditions'], pack()['two']['author']), ('CC0-1.0', [], 'Ola'))

    def test_what_is_changed_while_it_is_looked_at_is_not_taken_for_what_it_was(self):
        """Another command put Bob's sound in the place of Alice's between the look at the record and the copy: his went in as hers, under her licence."""
        self.two_makers()
        self.run_it('fit', 'hit=alice/tone', '--library', 'library', '--into', 'game/sounds')
        self.run_it('make', 'coin=retro.coin', '--into', 'game/sounds')
        really, done = samples.locked, []

        def late(folder, *args, **more):
            if Path(folder).name == 'kept' and not done:
                done.append(self.run_it('fit', 'hit=bob/tone', '--library', 'library', '--replace', '--into', 'game/sounds'))
            return really(folder, *args, **more)
        with mock.patch('sfxlib.samples.locked', side_effect=late):
            said = self.keep('game/sounds', 'kept', 'own')
        self.assertEqual((len(done), self.kept('kept')), (1, {'coin': ('own', '')}))
        self.assertRegex(said, r'left out hit\.wav: .*changed while')
        self.keep('game/sounds', 'kept', 'own')
        self.assertEqual(self.kept('kept'), {'coin': ('own', ''), 'hit': (BY_NC, 'Bob')})

    def test_nothing_new_asks_for_nothing(self):
        self.tone('a/door.wav', 999)
        self.keep('a', 'lib', BY, 'Alice')
        said = self.keep('a', 'lib', BY, 'Alice').splitlines()[0]
        self.assertIn('0 recordings added', said)
        self.assertNotIn('it asks', said)


class InTheirOwnWords(Whose):
    def test_what_is_said_of_a_sound_later_reaches_the_library_that_has_it(self):
        """The person found out whose the clip in it was, and the game's record had it: that the library still said "studio" of it was told nobody, and the next game had it from there."""
        self.tone('ann/tone.wav', 700)
        self.tone('found/chirp.wav', 1100)
        self.keep('ann', 'noc', BY, 'Ann')
        for n, words in enumerate(('studio', 'Bea, CC BY 4.0')):
            self.run_it('fit', 'gate=ann/tone+found/chirp.wav', '--library', 'noc', '--from', words, '--into', 'game')
            said = self.keep('game', 'mine', 'own', pack='gates') if not n else self.run_it('samples', '--library', 'mine', '--star', 'game/gate.wav')
        self.assertRegex(said, r'gate[^\n]*chirp\.wav: Bea, CC BY 4\.0')
        row, = json.loads(Path('mine/index.json').read_text(encoding='utf-8'))['files']
        self.assertEqual((row['from'], row['starred']), ('chirp.wav: studio; chirp.wav: Bea, CC BY 4.0', True))
        self.assertNotIn('Bea', self.keep('game', 'mine', 'own', pack='gates'))     # by now it has that
        self.assertIn('chirp.wav: Bea, CC BY 4.0', self.run_it('fit', 'x=gates/gate', '--library', 'mine', '--into', 'next'))

    def test_words_that_name_another_licence_keep_a_sound_out_until_somebody_has_looked(self):
        """What a person had said of a sound with --from was passed over when a folder was kept as their own."""
        self.tone('found/bell.wav', 880)
        self.tone('found/gate.wav', 440)
        self.tone('found/step.wav', 220)
        self.run_it('fit', 'found/bell.wav', '--into', 'game', '--from', 'Ann on a sound site, CC BY 4.0')
        self.run_it('fit', 'found/gate.wav', '--into', 'game', '--from', 'my own gate, in May')
        self.run_it('fit', 'found/step.wav', '--into', 'game', '--from', 'a pack I bought: not for resale')
        said = self.keep('game', 'lib', 'own')
        self.assertEqual(self.kept('lib'), {'gate': ('own', '')})
        for words in ('bell', 'Ann on a sound site, CC BY 4.0', 'step', 'not for resale'):
            self.assertIn(words, said)
        self.assertIn('my own gate, in May', said)                                   # shown, for whoever keeps it to hold against what they said now
        self.assertRegex(said, r'--licence CC-BY-4\.0')
        self.keep('game', 'theirs', BY, 'Ann')
        self.assertEqual(self.kept('theirs'), {'bell': (BY, 'Ann'), 'gate': (BY, 'Ann')})
        self.run_it('samples', '--add', 'game', '--library', 'sure', '--licence', 'own', '--confirm-licence')
        self.assertEqual(set(self.kept('sure').values()), {('own', '')})
        self.assertEqual(set(self.kept('sure')), {'bell', 'gate', 'step'})

    def test_what_words_say_against_a_licence(self):
        for words, licence, says in (('Ann on a sound site, CC BY 4.0', 'own', [BY]), ('Ann, CC BY 4.0', BY, []), ('Ann, CC0', 'own', []), ('my phone', 'own', []), ('my own, and I give it as CC0', 'CC0-1.0', []),
                                     ('CC BY-NC 4.0, by Ben', BY, [BY_NC]), ('found, CC0', BY, ['CC0-1.0']), ('bought from Dee, not for resale', 'own', ['no redistribution']), ('bought from Dee, not for resale', 'other', []),
                                     ('not for commercial use', BY_NC, []), ('not for commercial use', BY, ['non-commercial']), ('not to be used to train AI models', 'own', []), ('', 'own', [])):
            with self.subTest(words=words, licence=licence):
                self.assertEqual(licences.against(words, licence), says)


if __name__ == '__main__':
    unittest.main()
