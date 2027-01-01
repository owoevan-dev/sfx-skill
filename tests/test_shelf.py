"""One's own library: what a kept sound brings along beside whose it is, by which words it is found again, and what is done to it there."""
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import unittest
import zipfile
from pathlib import Path
from unittest import mock

import numpy as np

import helpers  # noqa: F401
import sfx
from sfxlib import folder, samples, shelf, wav
from sfxlib.cli import library as library_cli
from test_import_safety import link_dir
from test_whose import BY, Whose


class Shelf(Whose):
    """A game with a sound of every kind in it, and a library that some of them are from."""

    def rows(self, library='library'):
        """{PACK/FILE: its row} of a library."""
        return {f"{f['library']}/{f['file']}": f for f in json.loads(Path(library, 'index.json').read_text(encoding='utf-8'))['files']}

    def record(self, folder):
        """{a file: its row} of what lies beside a game's folder of sounds."""
        return json.loads(Path(f'{folder}.origin.json').read_text(encoding='utf-8'))['sounds']

    def described(self, name, library='library', **words):
        """A recording of the library as the release's have words: tags and labels."""
        path = Path(library, 'index.json')
        index = json.loads(path.read_text(encoding='utf-8'))
        next(f for f in index['files'] if f"{f['library']}/{f['file']}" == name).update(words)
        path.write_text(json.dumps(index), encoding='utf-8')

    def first_game(self):
        """first-game/assets/sounds, as `make` and `fit` fill it."""
        self.tone('steps/snow.wav', 300, 0.5)
        self.tone('doors/oak.wav', 180, 0.6)
        self.keep('steps', 'library', 'CC0-1.0', 'Ann')
        self.keep('doors', 'library', BY, 'Bob', page='https://example.invalid/oak')
        self.described('steps/snow', tags=['winter', 'boots'], labels=['Walk_and_footsteps'])
        self.described('doors/oak', tags=['creak'], labels=['Door'])
        self.tone('mine/pan.wav', 900, 0.4)
        Path('first-game').mkdir()
        Path('first-game/project.godot').write_text('', encoding='utf-8')
        into = 'first-game/assets/sounds'
        self.run_it('make', 'coin=retro.coin,base_hz=700', 'rain=ambience.rain_light,seconds=2', 'hover=ui.hover', 'zap=scifi.zap', '--into', into)
        self.run_it('fit', 'step=steps/snow,to=0.4', 'door=doors/oak', 'crash=doors/oak,to=0.3+steps/snow', '--library', 'library', '--into', into)
        self.run_it('fit', 'pan=mine/pan.wav', '--into', into, '--from', 'my own kitchen')
        return Path(into)


    def stars(self, library='library'):
        index = json.loads(Path(library, 'index.json').read_text(encoding='utf-8'))
        return sorted(f"{f['library']}/{f['file']}" for f in index['files'] if f.get('starred')) + sorted(name for name, pack in index['packs'].items() if pack.get('starred'))

    def star(self, *names, library='library', code=0, **more):
        given = [str(part) for name, value in more.items() for part in (f'--{name}', value)]
        return self.run_it('samples', '--library', library, '--star', *names, *given, code=code)


class Kept(Shelf):
    def test_a_file_by_itself_goes_in(self):
        """`--add coin.wav` was refused: "neither a folder nor a zip archive"."""
        self.tone('mine/knock.wav', 400)
        self.assertRegex(self.keep('mine/knock.wav', 'library', 'own'), r'(?m)^mine: 1 recordings added .*licence own')
        self.assertEqual(self.kept('library'), {'knock': ('own', '')})
        self.assertRegex(self.keep('mine/nothing.wav', 'library', 'own', code=1), 'no such file|neither')
        Path('mine/list.xlsx').write_bytes(b'PK')
        self.assertIn('neither a folder, nor a zip archive, nor a sound', self.keep('mine/list.xlsx', 'library', 'own', code=1))

    def test_the_papers_that_lie_beside_a_file_are_its_papers(self):
        self.tone('bought/knock.wav', 400)
        Path('bought/licence.txt').write_text('Sounds by Mei, CC BY 4.0', encoding='utf-8')
        self.assertIn('CC-BY-4.0, not own', self.keep('bought/knock.wav', 'library', 'own', code=1))
        said = self.keep('bought/knock.wav', 'library', BY, 'Mei')
        self.assertNotIn('not read', said)                                                      # they were
        self.assertEqual(self.kept('library'), {'knock': (BY, 'Mei')})
        Path('found/sounds').mkdir(parents=True)
        self.tone('found/sounds/bang.wav', 500)
        Path('found/licence.txt').write_text('Sounds by Mei, CC BY 4.0', encoding='utf-8')      # over it: named, as of a folder
        self.assertIn('not read', self.keep('found/sounds/bang.wav', 'library', 'own'))
        self.tone('gift/hum.wav', 600)
        Path('gift/readme.txt').write_text('Have fun with it', encoding='utf-8')
        self.assertNotIn('readme.txt', next((line for line in self.keep('gift/hum.wav', 'library', 'own').splitlines() if 'not read' in line), ''))         # it was

    def test_of_the_texts_beside_a_file_only_its_papers_are_read(self):
        """A diary that lies in the same folder was quoted, and a licence that it spoke of stood against the one that was given; what has to do with a credit card was taken for credits, and went into
        the library with the sound."""
        self.tone('takes/bell.wav', 704)
        Path('takes/session.txt').write_text('The other tracks use CC BY 4.0.\nCall Maria about the rent.\n', encoding='utf-8')
        private = ('CreditScore.txt', 'creditcard.txt', 'credit card.txt', 'credit agreement.txt', 'legalcase.txt', 'legal letter.txt', 'terms of my lease.txt', 'my driving licence.txt', 'license plate.txt',
                   'licence renewal.md', 'license-keys.txt', 'Docs/credit-report.md', 'Credit-\u4fe1\u7528\u5361.txt', '\u8eca\u724c license.txt', 'Terms \u79df\u7d04.txt')
        Path('takes/Docs').mkdir()
        for name in private:
            Path('takes', name).write_text('Maria owes 4000. CC BY-NC 4.0', encoding='utf-8')
        opened, really = [], {how: getattr(Path, how) for how in ('open', 'read_bytes', 'read_text')}

        def noted(how):
            return lambda path, *given, **named: (opened.append(path.name), really[how](path, *given, **named))[1]
        with contextlib.ExitStack() as every:
            for how in really:
                every.enter_context(mock.patch.object(Path, how, noted(how)))
            said = self.keep('takes/bell.wav', 'library', None, code=1)
            self.assertTrue('ask the person' in said and not any(word in said for word in ('Maria', 'session', 'card')), said)
            self.keep('takes/bell.wav', 'library', 'own')
            self.assertIn('bell.wav', opened)
        self.assertEqual([name for name in opened if name.endswith(('.txt', '.md'))], [])
        self.assertEqual(sorted(p.name for p in Path('library/takes').iterdir()), ['bell.wav'])
        self.assertEqual(self.kept('library'), {'bell': ('own', '')})
        for n, (name, text) in enumerate((('LicenseInfo.txt', 'CC BY 4.0'), ('FREE LICENCE.txt', 'CC BY 4.0'), ('Licence of the hum.txt', 'CC BY 4.0'))):                # which may be about it: named, and not read
            self.tone(f'gift{n}/hum.wav', 300 + 50 * n)
            Path(f'gift{n}', name).write_text(text, encoding='utf-8')
            self.assertRegex(self.keep(f'gift{n}/hum.wav', 'named', 'own'), rf'not read: [^\n]*{name}')
            Path(f'gift{n}/credits.txt').write_text('Hummed by Mei, CC BY 3.0', encoding='utf-8')
            said = self.keep(f'gift{n}/hum.wav', 'asked', None, code=1)
            self.assertTrue('Hummed by Mei' in said and f'{name}: ' in said and 'CC BY 4.0' not in said, said)            # also where another was read
        for n, name in enumerate(('LICENSE', 'license.md', 'LICENSE-CC0.txt', 'Readme_first.txt', 'README.en.md', '00_README.txt', 'credits.txt', 'Terms.txt', 'COPYING', 'Attribution.txt', 'Terms of Use.txt',
                                  'Terms and Conditions.txt', 'terms-of-service.md', 'License Agreement.txt', 'Licence_CC-BY-4.0.txt', 'licence terms.txt', 'LICENSE (1).txt',
                                  'LICENSE - Non-Commercial.txt', 'license_noncommercial.txt')):
            self.tone(f'bought{n}/hum.wav', 400 + 50 * n)
            Path(f'bought{n}', name).write_text('These sounds are under CC BY 4.0, by Mei', encoding='utf-8')
            self.assertIn('CC-BY-4.0, not own', self.keep(f'bought{n}/hum.wav', 'read', 'own', code=1), name)
        self.assertIn('Maria', self.keep('takes', 'other', None, code=1))                                      # of a folder that is given every text is read

    def test_whose_a_sound_is_does_not_hang_on_the_way_it_comes_in(self):
        """A folder, a zip of it and each file by itself: one answer, from the game's record."""
        sounds, first = self.first_game(), None
        with zipfile.ZipFile('game.zip', 'w') as z:
            for p in sorted(p for p in Path('first-game').rglob('*') if p.is_file()):
                z.write(p, p.relative_to('first-game').as_posix())
        for way, sources in (('folder', [sounds]), ('zip', ['game.zip']), ('file', sorted(sounds.glob('*.wav')))):
            for source in sources:
                self.keep(source, way, 'own')
            rows = {f['file']: {k: f.get(k) for k in ('licence', 'author', 'page', 'title', 'from', 'tags', 'labels', 'record')} for f in self.rows(way).values()}
            first = first or rows
            with self.subTest(way):
                self.assertEqual(set(rows), {'coin', 'rain', 'hover', 'zap', 'step', 'door', 'crash', 'pan'})
                self.assertEqual(rows, first)
        whose = {name: (row['licence'], row['author']) for name, row in first.items()}
        self.assertEqual(whose, {'coin': ('own', ''), 'rain': ('own', ''), 'hover': ('own', ''), 'zap': ('own', ''), 'step': ('CC0-1.0', 'Ann'), 'door': (BY, 'Bob'), 'crash': (BY, 'Bob'), 'pan': ('own', '')})
        self.assertEqual((first['pan']['from'], first['door']['page']), ('my own kitchen', 'https://example.invalid/oak'))

    def test_what_this_skill_made_of_nothing_else_needs_no_question(self):
        """Its record says whose it is: nobody has to be asked under what licence a coin of `make` is."""
        sounds = self.first_game()
        for name in ('coin', 'step', 'door'):
            with self.subTest(name):
                self.keep(sounds / f'{name}.wav', 'library', None)
        self.assertEqual({k: (f['licence'], f['author']) for k, f in self.rows().items() if k.startswith('first')},
                         {'first-game/coin': ('own', ''), 'first-game/step': ('CC0-1.0', 'Ann'), 'first-game/door': (BY, 'Bob')})
        self.assertIn('ask the person', self.keep(sounds / 'pan.wav', 'library', None, code=1))              # of that one it has the person's words and no licence
        self.assertIn('ask the person', self.keep(sounds, 'library', None, code=1))
        self.tone(sounds / 'found.wav', 640)
        self.assertIn('found.wav', self.keep(sounds / 'found.wav', 'library', None, code=1))
        self.tone(sounds / 'coin.wav', 641)                                                                    # by its name alone it is no sound of `make`
        self.assertIn('ask the person', self.keep(sounds / 'coin.wav', 'library', None, code=1))
        self.keep(sounds / 'coin.wav', 'library', 'own', pack='edited')
        self.assertEqual({'record', 'tags'} & set(self.rows()['edited/coin']), set())                          # and how the other was made says nothing of it

    def test_a_paper_beside_what_is_known_is_about_the_others(self):
        sounds = self.first_game()
        (sounds / 'licence.txt').write_text('Sounds by Mei, CC BY 4.0', encoding='utf-8')
        self.keep(sounds / 'coin.wav', 'library', None)
        self.keep(sounds / 'coin.wav', 'other', 'own')
        for library in ('library', 'other'):
            self.assertEqual({k: (f['licence'], f['author']) for k, f in self.rows(library).items() if k.endswith('/coin')}, {'first-game/coin': ('own', '')})
        self.tone(sounds / 'found.wav', 640)
        self.assertIn('CC-BY-4.0', self.keep(sounds / 'found.wav', 'library', 'own', code=1))

    def test_a_recipe_that_this_version_does_not_know_stops_nothing(self):
        self.run_it('make', 'coin=retro.coin', '--into', 'game/sounds')
        path = Path('game/sounds.origin.json')
        path.write_text(path.read_text(encoding='utf-8').replace('"retro.coin"', '"kitchen.kettleWhistle"'), encoding='utf-8')
        self.keep('game/sounds', 'library', None, pack='mine')
        self.assertEqual(self.rows()['mine/coin']['tags'], ['kitchen', 'kettle', 'whistle'])

    def test_a_pack_is_called_after_the_game(self):
        """Every game's folder is called sounds: the second game's went into the first one's pack."""
        named = {'Snow Quest/assets/audio/sfx': 'Snow Quest', 'Snow Quest/assets/enemies/sounds': 'Snow Quest', 'Snow Quest/assets/audio/Doors': 'Doors', 'web/src/sounds': 'web',
                 'jam/game/audio': 'jam', 'My Pack/Audio': 'My Pack', '\u96ea\u5730/\u97f3\u6548': '\u96ea\u5730'}                       # a game and its sounds, in Chinese
        for i, source in enumerate(named):
            self.tone(f'{source}/a.wav', 300 + i * 50)
        Path('Snow Quest/project.godot').write_text('', encoding='utf-8')
        Path('web/package.json').write_text('{}', encoding='utf-8')
        with zipfile.ZipFile('web/src/sounds.zip', 'w') as z:
            z.write('web/src/sounds/a.wav', 'a.wav')
        for source, name in {**named, 'web/src/sounds.zip': 'web'}.items():
            for way in (source, f'{source}/a.wav')[:1 + Path(source).is_dir()]:
                with self.subTest(way):
                    self.assertEqual(shelf.named_after(way), name)
        self.assertRegex(self.keep('Snow Quest/assets/audio/sfx', 'library', 'own'), '(?m)^snow-quest: 1 ')
        self.assertIn('snow-quest: Snow Quest (', self.run_it('samples', '--library', 'library'))
        self.assertRegex(self.keep('web/src/sounds', 'library', 'own', pack='mine'), '(?m)^mine: 1 ')

    def test_two_games_in_chinese_are_two_packs(self):
        """No letter of either name can be in a pack's id."""
        for i, game in enumerate(('\u96ea\u5730', '\u68ee\u6797', '\u96ea\u5730')):
            self.tone(f'{game}/sounds/{"abc"[i]}.wav', 300 + i * 50)
            self.keep(f'{game}/sounds', 'library', 'own')
        packs = json.loads(Path('library/index.json').read_text(encoding='utf-8'))['packs']
        self.assertEqual({name: (pack['title'], pack['files']) for name, pack in packs.items()}, {'sounds': ('\u96ea\u5730', 2), 'sounds-2': ('\u68ee\u6797', 1)})

    def test_no_pack_is_called_after_a_person(self):
        """The pack's name goes into the record of every game that uses a sound of it: a file on somebody's desktop would have carried their name there."""
        home = Path('Users/robin')
        for folder in (home, home / 'Desktop', home / 'Downloads/sounds'):
            self.tone(folder / 'knock.wav', 400)
        (home / '.git').mkdir()
        clouds = [Path(f'{home}/{cloud}/sounds') for cloud in ('OneDrive - Ada Lovelace', 'Dropbox (Ada)')]
        for folder in clouds:
            self.tone(folder / 'knock.wav', 400)
        named = {home / 'knock.wav', home / 'Desktop/knock.wav', home / 'Downloads/sounds', home / 'Desktop', *clouds}
        link_dir('People', Path('Users').resolve())                 # the same folders by another name, as a drive of their own or a temporary folder has them
        linked = {Path('People', *folder.parts[1:]) for folder in named}
        with unittest.mock.patch.dict(os.environ, {'HOME': str(home.resolve()), 'USERPROFILE': str(home.resolve())}):
            self.assertEqual({folder: shelf.named_after(folder) for folder in named | linked}, dict.fromkeys(named | linked, 'sounds'))
        self.assertEqual({folder: name for folder in named if 'robin' in (name := shelf.named_after(folder)).lower()}, {})           # nor in another user's folder


class Found(Shelf):
    def test_a_kept_sound_is_found_by_what_it_is(self):
        """A coin that a recipe had made was found by "coin" and by nothing else, and a cut out of a recording by the name it had in the game."""
        self.keep(self.first_game(), 'library', 'own')
        rows = self.rows()
        for name, tags in (('coin', {'retro', 'pickup'}), ('rain', {'ambience', 'light'}), ('step', {'winter', 'boots'}), ('crash', {'winter', 'creak'}), ('pan', set())):
            self.assertLessEqual(tags, set(rows[f'first-game/{name}'].get('tags', [])), name)
        self.assertEqual((rows['first-game/step']['labels'], rows['first-game/crash']['labels']), (['Walk_and_footsteps'], ['Door', 'Walk_and_footsteps']))
        for words, name in (('pickup', 'coin'), ('winter boots', 'step'), ('light rain', 'rain'), ('door creak', 'door'), ('sci-fi laser', 'zap'), ('oak snow', 'crash')):
            line, = (line for line in self.run_it('samples', '--library', 'library', '--find', words).splitlines() if line.startswith(f'  first-game/{name} '))
            self.assertNotIn('holds only', line)

    def test_a_number_at_the_end_of_a_name_hides_no_word(self):
        """A search for a knock found none of twenty-seven called knock00 to knock26, nor did the starred step1 come up for a step."""
        for number, name in enumerate(('knock01', 'Door_knock2', 'FanOff01', 'mp3', 'tr808')):
            self.tone(f'mine/{name}.wav', 300 + 70 * number)
        self.keep('mine', 'library', 'own', pack='bag')
        found = lambda text, *more: sorted(re.findall(r'(?m)^  bag/(\S+)', self.run_it('samples', '--library', 'library', '--find', text, *more)))
        for text, files in (('knock', ['Door_knock2', 'knock01']), ('knocks', ['Door_knock2', 'knock01']), ('door knock', ['Door_knock2', 'knock01']), ('knock01', ['knock01']), ('knock1', []), ('fan off', ['FanOff01']), ('mp', []), ('mp3', ['mp3']), ('tr', []), ('808', [])):
            with self.subTest(text):
                self.assertEqual(found(text), files)
        self.assertEqual(found('knock', '--not', 'door'), ['knock01'])
        self.assertRegex(self.run_it('samples', '--library', 'library', '--find', 'fan on'), r'(?m)^  bag/FanOff01 .*\(holds only: fan\)')
        self.assertNotIn('no recording', self.run_it('samples', '--library', 'library', '--find', 'knock, zorgle').split('zorgle')[0])
        self.star('bag/knock01', 'bag/Door_knock2')
        self.run_it('samples', '--library', 'library', '--tag', 'bag/mp3=door7, knock8, wood9')
        said = self.run_it('fit', 'a=bag/mp3', '--library', 'library', '--into', 'game/sounds')
        self.assertRegex(said, r'(?m)^Say in your answer: "You have starred .* instead: a \(bag/Door_knock2\)" \(fit ')                    # two words, as of door and knock
        for name in ('knock07', 'knock'):
            self.assertRegex(self.run_it('make', f'{name}=impact.wood_knock', '--library', 'library', '--into', f'{name}/sounds'), rf'(?m)^Say in your answer: "You have starred .* instead: {name} \(bag/knock01\)" \(fit ')

    def test_what_the_person_says_of_it_speaks_against_the_opposite(self):
        """SFX_042, which they had tagged as a fan that goes off and starred, came first for one that goes on."""
        for name, hz in (('SFX_042', 704), ('SFX_043', 420), ('SFX_044', 560)):
            self.tone(f'mine/{name}.wav', hz)
        self.keep('mine', 'library', 'own', pack='bag')
        self.run_it('samples', '--library', 'library', '--tag', 'bag/SFX_042=fan off', 'bag/SFX_043=fan on', 'bag/SFX_044=fan, on and off')
        self.star('bag/SFX_042')
        for text in ('fan on', 'fan on, fan start'):
            said = [(line[6:13], 'holds only' in line) for line in self.run_it('samples', '--library', 'library', '--find', text).splitlines() if line.startswith('  bag/')]
            self.assertEqual((sorted(name for name, part in said if not part), said[-1]), (['SFX_043', 'SFX_044'], ('SFX_042', True)), text)

    def test_a_list_for_a_program_says_what_it_did_not_look_at(self):
        """Of the thirtieth sound that the words were in, `--json` had nothing of what it holds, and said nothing of that."""
        for number in range(30):
            self.tone(f'mine/knock_{number:02d}.wav', 300 + 9 * number, 0.2)
        self.keep('mine', 'library', 'own', pack='bag')
        Path('library/bag/knock_03.wav').write_bytes(b'RIFF')
        ask = lambda *more: json.loads(self.run_it('samples', '--library', 'library', '--find', 'knock', '--json', *more))['files']
        for more, count in (((), 30), (('--limit', '7'), 7)):
            files = ask(*more)
            self.assertEqual((len(files), {'holds' in f for f in files}), (count, {True}))
            self.assertEqual({f['file'] for f in files if f['holds'] is None}, {'knock_03'} & {f['file'] for f in files})
        out, told = io.StringIO(), io.StringIO()                                                             # and of very many it says that it stopped
        with mock.patch('sfxlib.cli.library.HELD_AT_MOST', 12), contextlib.redirect_stdout(out), contextlib.redirect_stderr(told):
            sfx.main(['samples', '--library', 'library', '--find', 'knock', '--json'])
        nothing = sum(f['holds'] is None for f in json.loads(out.getvalue())['files'])
        self.assertIn(nothing, (18, 19))                                                                    # the broken one may be among those
        self.assertIn('holds is null for 18 more', told.getvalue())

    def test_a_files_ending_is_no_word_for_a_sound(self):
        """A door that was cut out of "HeavyDoor_Close.wav" was kept with the tag `wav`."""
        game = self.first_game()
        self.described('doors/oak', title='HeavyDoor_Close.WAV')
        self.described('steps/snow', title='snow, take 2.5')
        self.keep(game, 'library', 'own')
        rows = self.rows()
        self.assertEqual((rows['first-game/door']['tags'], rows['first-game/step']['tags']), (['heavy', 'door', 'close', 'creak'], ['snow', 'take', '2', '5', 'winter', 'boots']))

    def test_what_is_known_of_a_sound_goes_with_it_into_another_library(self):
        self.keep(self.first_game(), 'library', 'own', tags='snowy')
        self.keep('library/first-game', 'other', None, pack='mine')
        known, now = self.rows(), self.rows('other')
        for name in ('coin', 'step', 'crash'):
            self.assertEqual({k: now[f'mine/{name}'].get(k) for k in ('record', 'tags', 'own_tags', 'labels')}, {k: known[f'first-game/{name}'].get(k) for k in ('record', 'tags', 'own_tags', 'labels')}, name)

    def test_words_are_given_to_all_that_goes_in(self):
        self.tone('bought/SFX_042.wav', 400)
        self.keep('bought', 'library', 'own', tags='heavy gate, slam')
        self.assertEqual(self.rows()['bought/SFX_042']['own_tags'], ['heavy', 'gate', 'slam'])
        said = self.run_it('samples', '--library', 'library', '--find', 'gate slam')
        self.assertRegex(said, r"bought/SFX_042 .*\[heavy, gate, slam\]")
        self.assertIn('English', self.keep('bought', 'other', 'own', tags='\u9580', code=1))
        self.assertFalse(Path('other/index.json').exists())
        self.assertIn('0 recordings added', self.keep('bought', 'library', 'own', tags='iron gate'))         # more of them for one that is there
        self.assertEqual(self.rows()['bought/SFX_042']['own_tags'], ['heavy', 'gate', 'slam', 'iron'])


def recording(name, title, tags='', **more):
    """A row of a library, PACK/FILE, as clean as any."""
    pack, _, file = name.partition('/')
    return {'library': pack, 'file': file, 'path': f'{name}.wav', 'sha256': file * 8, 'seconds': 1.0, 'channels': 1, 'rate': 48000, 'title': title, 'tags': tags.split(), 'labels': [], 'author': 'x', 'licence': 'CC0-1.0',
            'measures': {'range_db': 60.0}, **more}


def index_of(*rows, **packs):
    return {'schema': samples.SCHEMA, 'packs': {f['library']: {'title': f['library'], 'licence': 'CC0-1.0', 'files': 1, 'passing': 1, **packs.get(f['library'].replace('-', '_'), {})} for f in rows}, 'files': list(rows)}


class Starred(Shelf):
    def test_sounds_packs_and_files_are_starred(self):
        sounds = self.first_game()
        self.keep(sounds, 'library', 'own')
        self.assertIn('first-game/coin', self.star('first-game/coin', 'steps'))
        self.assertEqual(self.stars(), ['first-game/coin', 'steps'])
        self.star('mine/pan.wav', licence='own', pack='kitchen')                                       # which was not in the library
        self.star(sounds / 'zap.wav')                                                                  # and one that was: there
        self.star('library/first-game/rain.wav')                                                       # as it lies in the library
        self.assertEqual(self.stars(), ['first-game/coin', 'first-game/rain', 'first-game/zap', 'kitchen/pan', 'steps'])
        said = self.run_it('samples', '--library', 'library', '--unstar', 'first-game/coin', 'steps', 'first-game/rain')
        self.assertIn('first-game/coin', said)
        self.assertEqual(self.stars(), ['first-game/zap', 'kitchen/pan'])
        self.run_it('samples', '--library', 'library', '--unstar', sounds / 'zap.wav')
        self.assertEqual(self.stars(), ['kitchen/pan'])
        self.keep(self.tone('second-game/sounds/found.wav', 700), 'library', 'CC0-1.0')
        self.run_it('make', 'pop=ui.hover', '--into', 'second-game/sounds')                               # one's own, in a pack that has the name of another licence
        self.star('second-game/sounds/pop.wav')
        packs = json.loads(Path('library/index.json').read_text(encoding='utf-8'))['packs']
        self.assertEqual((packs['second-game']['licence'], self.rows()['second-game/pop']['licence'], self.rows()['second-game/found']['licence']), ('CC0-1.0', 'own', 'CC0-1.0'))

    def test_a_pack_is_whose_all_of_it_is_whichever_of_it_is_starred(self):
        """Of two recordings by two people the first was starred, and the list said 'forest by Ann (CC-BY-4.0: attribution), 2 files'."""
        for name, hz in (('wood0', 300), ('wood1', 500)):
            self.tone(f'forest/{name}.wav', hz)
        self.run_it('samples', '--add', 'forest', '--library', 'library', '--licence', 'CC-BY-4.0', '--author', 'Ann')
        self.run_it('samples', '--library', 'library', '--change', 'forest/wood1', '--licence', 'CC-BY-NC-4.0', '--author', 'Bob')
        self.star('forest/wood0')
        for words in ((), ('wood',)):
            said = self.run_it('samples', '--library', 'library', '--starred', *words)
            self.assertIn('forest: forest (CC-BY-4.0: attribution (1 of them); CC-BY-NC-4.0: attribution, non-commercial (1 of them)), 2 files', said)
            self.assertTrue('forest/wood0' in said and 'forest/wood1' not in said, said)

    def test_what_is_there_already_is_starred_in_a_line(self):
        """Five sounds of a game that had been kept were starred by their files, and ten lines said that none was added."""
        sounds = self.first_game()
        self.keep(sounds, 'library', 'own')
        said = self.star(*(sounds / f'{name}.wav' for name in ('coin', 'step', 'door')))
        self.assertIn('starred: first-game/coin, first-game/step, first-game/door', said)
        self.assertNotRegex(said, 'added|duplicates')
        self.assertRegex(self.star(self.tone('found/ping.wav', 720), licence='own', pack='mine'), 'mine: 1 recordings added')

    def test_what_cannot_be_starred_says_why_and_keeps_none_of_the_others_back(self):
        self.keep(self.first_game(), 'library', 'own')
        self.tone('found/bang.wav', 555)
        path = Path('library/index.json')
        index = json.loads(path.read_text(encoding='utf-8'))
        index['files'].append(recording('fsd50k-dev/1', 'boots'))
        index['packs']['fsd50k-dev'] = {'title': 'FSD50K', 'licence': 'CC0-1.0', 'files': 1, 'passing': 1}
        path.write_text(json.dumps(index), encoding='utf-8')
        said = self.star('first-game/coin', 'fsd50k-dev', 'first-game/cion', 'nowhere.wav', 'found/bang.wav', 'fsd50k-dev/1', code=1)
        self.assertEqual(self.stars(), ['first-game/coin', 'fsd50k-dev/1'])
        for name, why in (('fsd50k-dev', 'whole'), ('first-game/cion', 'first-game/coin'), ('nowhere.wav', 'no'), ('bang.wav', 'ask the person')):
            self.assertRegex(said, rf'{re.escape(name)}: .*{why}')
        self.assertIn('name what to star', self.star(code=1))
        shutil.copy('library/doors/oak.wav', self.top / 'mine.wav')
        self.assertIn('ask the person which is right', self.star('mine.wav', licence='own', code=1))              # the same sound, and by somebody else there
        self.star('first-game')
        self.assertIn('--unstar first-game', self.run_it('samples', '--library', 'library', '--unstar', 'first-game/rain', code=1))          # which is its pack's

    def test_a_folder_goes_in_with_its_stars_and_keeps_them(self):
        sounds = self.first_game()
        self.run_it('samples', '--add', sounds, '--library', 'library', '--licence', 'own', '--star')
        every = [f'first-game/{p.stem}' for p in sorted(sounds.glob('*.wav'))]
        self.assertEqual(self.stars(), every)
        self.run_it('samples', '--library', 'library', '--unstar', *every[1:])
        self.star('first-game')
        self.tone(sounds / 'late.wav', 432)
        self.keep(sounds, 'library', 'own')                                                                # which writes the pack anew
        self.assertEqual(self.stars(), [every[0], 'first-game'])
        self.run_it('samples', '--add', sounds, '--library', 'library', '--licence', 'own', '--star')      # those that are there too
        self.assertEqual(len(self.stars()), len(every) + 2)

    def test_what_is_the_persons_own_comes_first_where_it_holds_every_word(self):
        """A drawer of one's own came 37th of 46, and most of what `make` had made was never shown to a search as the guide teaches it: the screens are for strangers' recordings."""
        index = index_of(recording('fsd50k-dev/1', 'wooden door'), recording('fsd50k-dev/2', 'wooden door', starred=True, screen=['noisy']), recording('game/a', 'x', 'wooden door', screen=['noisy']),
                         recording('fsd50k-dev/3', 'wooden door', screen=['noisy']), recording('liked/b', 'y', 'wooden door', screen=['short']), recording('game/c', 'door', starred=True), liked={'starred': True})
        for passing in (False, True):
            found = samples.find(index, 'wooden door', passing=passing, project='any')
            names = [f"{f['library']}/{f['file']}" for f in found]
            with self.subTest(passing=passing):
                self.assertEqual(sorted(names[:2]), ['fsd50k-dev/2', 'liked/b'])
                self.assertEqual(names[2:], ['game/a', 'fsd50k-dev/1'] + ['fsd50k-dev/3'] * (not passing) + ['game/c'])          # what the search is for comes before a star
                self.assertEqual([f['file'] for f in found if 'matched_words' in f], ['c'])

    def test_what_a_game_is_called_says_nothing_of_its_sounds(self):
        """The first game was called paper-kites: a search for paper gave its door, its bell and its steps, starred, before every recording of paper."""
        paper = [recording(f'fsd50k-dev/{n}', 'paper rustle') for n in range(3)]
        made = [dict(recording(f'paper-kites/{name}', name, starred=name == 'door'), record={'made': 'recipe'}) for name in ('door', 'bell')]
        index = index_of(*paper, *made, recording('wooden-doors/creak_01', 'creak_01'), recording('wooden-doors/slam_01', 'slam_01'), wooden_doors={'title': 'Wooden doors of a farm'})
        files = lambda text: [f['file'] for f in samples.find(index, text) if 'matched_words' not in f]
        self.assertEqual(sorted(files('paper')), ['0', '1', '2'])
        self.assertEqual([f['file'] for f in samples.find(index, 'paper sliding')], files('paper rustle'))
        self.assertEqual((sorted(files('paper kites')), files('paper kites door')), (['bell', 'door'], ['door']))             # the game itself can be asked for
        self.assertEqual(samples.held_by_none(index, index['files'], ['paper kites', 'farm stapler', 'creaking creaks']), ['kites', 'stapler', 'creaking'])         # 'creaks' finds a creak
        with contextlib.redirect_stdout(io.StringIO()) as said:
            library_cli._none_has(index, [], 'paper kites, stapler', samples.find(index, 'paper kites, stapler'))
        self.assertIn('has the word stapler: a search for it', said.getvalue())                                                  # and is found by that name
        index['files'].append(recording('fsd50k-dev/9', 'a paper kite in the wind'))
        self.assertEqual([files('paper kites'), files('paper kites, iron bell')], [['9', 'door', 'bell']] * 2)                  # after what is of one
        self.assertEqual([f['file'] for f in samples.find(index, 'door', exclude=['paper']) if f['library'] == 'paper-kites'], ['door'])
        self.assertEqual((sorted(files('wooden door')), files('wooden door creak')), (['creak_01', 'slam_01'], ['creak_01']))       # a set that somebody sells is called after what is in it
        self.assertEqual(sorted(files('farm')), ['creak_01', 'slam_01'])

    def test_a_cut_comes_before_the_recording_that_it_was_cut_from(self):
        """Where a search is met in part, a game's own cut of a door stood behind the recording of that door, which is as much what was asked for and a little cleaner."""
        kept = lambda name, *of, **more: recording(name, 'Heavy door', measures={'range_db': 20.0}, record={'made': 'clip', 'parts': [{'clip': one} for one in of]} if len(of) > 1 else {'made': 'clip', 'clip': of[0]}, **more)
        index = index_of(recording('fsd50k-dev/1', 'Heavy door'), recording('fsd50k-dev/2', 'Heavy door'), recording('fsd50k-dev/3', 'door', measures={'range_db': 50.0}), kept('game/shut_1', 'fsd50k-dev/2'),
                         kept('game/shut_2', 'fsd50k-dev/2'), kept('game/bang', 'fsd50k-dev/3', 'fsd50k-dev/1'), kept('next/again', 'game/shut_1'), recording('bag/other', 'Heavy door', measures={'range_db': 20.0}))
        index['files'][-2]['record']['origin'] = {'made': 'clip', 'clip': 'fsd50k-dev/2'}
        found = [f['file'] for f in samples.find(index, 'heavy oak door')]
        before = lambda one, other: self.assertLess(found.index(one), found.index(other), found)
        before('bang', '1')
        for cut in ('shut_1', 'shut_2', 'again'):
            self.assertIn(found.index('2') - found.index(cut), (1, 2, 3), found)
        before('1', 'other')                                                                             # which is no cut of any: a sound of one's own has no lift among those that hold some of the words
        self.assertEqual([f for f in found if f in ('1', '2', '3', 'other')], [f['file'] for f in samples.find(dict(index, files=[f for f in index['files'] if 'record' not in f]), 'heavy oak door')])

    def test_a_dataset_is_not_called_after_what_is_in_it(self):
        """'tea set' gave every cup of tea, and all else that is starred: FSD50K's own title has the word."""
        index = index_of(recording('fsd50k-dev/1', 'a cup of tea'), recording('fsd50k-dev/2', 'tea set'), recording('fsd50k-dev/3', 'door', starred=True))
        index['packs']['fsd50k-dev']['title'] = 'FSD50K development set, CC0 recordings'
        self.assertEqual([(f['file'], f.get('matched_words')) for f in samples.find(index, 'tea set')], [('2', None), ('1', ['tea'])])

    def test_a_starred_one_with_some_of_the_words_is_named_however_many_have_all(self):
        rows = [recording(f'fsd50k-dev/{n}', 'metal gate') for n in range(samples.FULL_MATCHES + 3)]
        index = index_of(*rows, recording('game/mine', 'gate', starred=True), recording('game/other', 'gate'))
        self.assertEqual([f['file'] for f in samples.find(index, 'metal gate') if 'matched_words' in f], ['mine'])
        Path('library').mkdir()
        Path('library/index.json').write_text(json.dumps(index), encoding='utf-8')
        find = lambda *more: self.run_it('samples', '--library', 'library', '--find', *more)
        self.assertIn('Starred, with some of these words: game/mine (gate)', find('metal gate', '--limit', '4'))
        said = find('metal gate')                                                                          # there is room for it in the list itself
        self.assertRegex(said, r'(?m)^  game/mine .*, starred .*holds only: gate')
        for listed in (said, find('gate', '--limit', '2')):
            self.assertNotIn('Starred, with', listed)

    def test_what_is_starred_can_be_listed(self):
        self.keep(self.first_game(), 'library', 'own')
        listed = lambda *more: self.run_it('samples', '--library', 'library', '--starred', *more)
        self.assertIn('Nothing is starred', listed())
        self.star('first-game/coin', 'steps', 'doors/oak')
        said = listed()
        self.assertRegex(said, r'(?m)^doors: .*attribution')
        self.assertRegex(said, r'(?m)^steps: .*starred')
        self.assertRegex(said, r'(?m)^  first-game/coin .*starred')
        self.assertNotIn('first-game/rain', said)
        self.assertNotIn('  steps/snow', said)                                                           # which its pack's line stands for
        self.assertNotIn('Not on this computer', listed('--find', 'coin'))
        self.assertNotIn('first-game/rain', listed('--find', 'rain'))
        self.assertRegex(listed('--find', 'boots'), r'(?m)^  steps/snow .*starred')
        found = self.run_it('samples', '--library', 'library', '--find', 'light rain')
        self.assertRegex(found, r'(?m)^  first-game/rain  \d+\.\d\d s mono, kept ')


class Tidied(Shelf):
    """Words, credits and what is taken out: all by the names that a person or an agent has for a sound."""

    def library_of(self, *more, code=0):
        return self.run_it('samples', '--library', 'library', *more, code=code)

    def meis(self):
        """A pack of two sounds by one person, who asks for credit."""
        for name, hz in (('deep', 310), ('late', 350)):
            self.tone(f'winter steps/{name}.wav', hz, 0.5)
        self.keep('winter steps', 'library', BY, 'Mei', pack='winter')

    def words_of(self, name):
        row = self.rows()[name]
        return row.get('own_tags', []), [*row.get('tags', []), *row.get('labels', [])]

    def test_words_are_given_by_any_name_that_a_sound_has(self):
        self.keep(self.first_game(), 'library', 'own')
        for name in ('\u958b\u9580', '\u95dc\u9580', 'SFX_042'):
            self.tone(f'bought/{name}.wav', 500 + 10 * len(name) + ord(name[0]) % 97)
        said = self.keep('bought', 'library', 'own')
        self.assertRegex(said, 'no search finds by what they are: (?=.*bought/\u958b\u9580)(?=.*bought/\u95dc\u9580)(?=.*bought/SFX_042).*--tag "bought/')
        self.library_of('--tag', 'first-game/coin=shiny, small treasure', 'bought/\u958b\u9580=door open', self.top / 'bought/SFX_042.wav=metal', 'crash', 'steps=winter')
        self.assertEqual(self.words_of('first-game/coin')[0], ['shiny', 'small', 'treasure'])
        self.assertEqual(self.words_of('bought/SFX_042')[0], ['metal', 'crash'])                          # a word that stands behind a space goes with those before it
        self.assertEqual({name for name, row in self.rows().items() if 'winter' in row.get('own_tags', ())}, {'steps/snow'})
        self.assertRegex(self.library_of('--find', 'door open'), '(?m)^  bought/sounds')
        Path('words.txt').write_text('# what the names say\nbought/\u95dc\u9580=door close\n\n"first-game/coin=gold"\n', encoding='utf-16')
        self.library_of('--list', 'words.txt')
        self.assertEqual(self.words_of('first-game/coin')[0], ['shiny', 'small', 'treasure', 'gold'])
        self.assertRegex(self.library_of('--find', 'door close'), "(?m)^  bought/sounds.* '\u95dc\u9580'")
        self.assertNotIn('no search finds', self.keep('bought', 'library', 'own'))
        self.tone('more/SFX_043.wav', 630)
        self.assertNotIn('no search finds', self.keep('more', 'library', 'own', tags='metal'))
        for folder_, hz in (('in', 610), ('out', 620)):
            self.tone(f'more/{folder_}/\u9396.wav', hz)
        self.assertRegex(self.keep('more', 'library', 'own'), 'no search finds by what they are: more/sounds, more/sounds_2')
        self.assertIn('no such sound', self.library_of('--tag', 'more/\u9396=lock', code=1))                 # two of them are called so

    def test_a_word_or_a_name_that_is_wrong_keeps_none_of_the_others_back(self):
        self.keep(self.first_game(), 'library', 'own')
        said = self.library_of('--tag', 'first-game/coin=\u91d1', 'first-game/rian=wet', 'steps/snow=winter', code=1)
        self.assertEqual((self.words_of('first-game/coin')[0], self.words_of('steps/snow')[0]), ([], ['winter']))
        self.assertRegex(said, '(?m)^first-game/coin: .*English')
        self.assertRegex(said, '(?m)^first-game/rian: .*first-game/rain')
        for nothing in (['winter'], []):
            self.assertIn('SOUND=WORDS', self.library_of('--tag', *nothing, code=1))

    def test_words_that_are_taken_away_stay_away(self):
        sounds = self.first_game()
        self.keep(sounds, 'library', 'own', tags='snowy')
        self.library_of('--tag', 'first-game/coin=', 'first-game/step=', 'first-game/step=boot')
        self.assertEqual((self.words_of('first-game/coin'), self.words_of('first-game/step')), (([], []), (['boot'], [])))
        self.keep(sounds, 'library', 'own')
        self.assertEqual((self.words_of('first-game/coin'), self.words_of('first-game/step')), (([], []), (['boot'], [])))
        self.library_of('--drop', 'first-game/coin')
        self.keep('library/.sfx-trash/first-game/coin.wav', 'library', 'own')
        self.keep(sounds, 'library', 'own')
        self.assertEqual(self.words_of('first-game/coin'), ([], []))
        path = Path('library/index.json')
        index = json.loads(path.read_text(encoding='utf-8'))
        index['files'].append(recording('fsd50k-dev/1', 'boots', 'snow', labels=['Walk'], own_tags=['cellar']))
        index['packs']['fsd50k-dev'] = {'title': 'FSD50K', 'licence': 'CC0-1.0', 'files': 1, 'passing': 1}
        path.write_text(json.dumps(index), encoding='utf-8')
        self.library_of('--tag', 'fsd50k-dev/1=')
        self.assertEqual(self.words_of('fsd50k-dev/1'), ([], ['snow', 'Walk']))                            # what it came with stays
        self.assertIn('whole set', self.library_of('--tag', 'fsd50k-dev=cellar', code=1))

    def test_whose_a_sound_is_can_be_put_right_and_the_game_that_has_it_too(self):
        self.keep(self.first_game(), 'library', 'own')
        self.meis()
        joined = 'both=winter/deep+doors/oak'
        self.run_it('fit', 'step=winter/deep', joined, '--library', 'library', '--into', 'second/sounds')
        said = self.library_of('--change', 'winter/deep', '--author', 'Mei Lin', '--page', 'https://example.org/mei', '--title', 'Snow step')
        for words in ('author Mei -> Mei Lin', 'page none -> https://example.org/mei', 'title deep -> Snow step', 'A game or a render that has one of them keeps what it wrote down, until the same command is run there again'):
            self.assertIn(words, said)
        self.assertEqual({name: (f['author'], f['licence']) for name, f in self.rows().items() if name in ('winter/deep', 'winter/late')}, {'winter/deep': ('Mei Lin', BY), 'winter/late': ('Mei', BY)})
        self.assertRegex(self.library_of('--find', 'snow step'), "(?m)^  winter/deep .*'Snow step' by Mei Lin")
        self.run_it('fit', 'step=winter/deep', joined, '--library', 'library', '--into', 'second/sounds')
        credits, _ = self.on_page('second/sounds')
        self.assertEqual({(m[1], m[2]) for line in credits if (m := re.search(r'by ([^,(]*?)(?: \([^)]*\))?,.*\((.*)\)$', line))}, {('Mei Lin', 'both.wav, step.wav'), ('Bob', 'both.wav')}, credits)
        self.library_of('--change', 'winter/deep', '--licence', 'own', '--author', '')                      # it was the person's own all along
        self.run_it('fit', 'step=winter/deep', joined, '--library', 'library', '--into', 'second/sounds')
        credits, _ = self.on_page('second/sounds')
        self.assertEqual((len(credits), 'by Bob' in credits[0], self.record('second/sounds')['step.wav']['licence']), (1, True, 'own'), credits)

    def test_a_clip_that_is_named_by_its_path_forgets_nobody(self):
        """Only the library says of its own recordings that it was wrong before."""
        row = lambda who: {'made': 'clip', 'clip': 'step.wav', 'clip_sha256': 'a', 'also': [{'clip': 'winter/deep', 'licence': BY, 'author': who}]}
        self.assertEqual([one['author'] for one in folder._said_again(row('Mei'), row('Mei Lin'), False)['also']], ['Mei Lin', 'Mei'])
        row = lambda who: {'made': 'clip', 'clip': 'step.wav', 'clip_sha256': 'a', 'licence': BY, 'author': who}
        now = folder._said_again(row('Mei'), row('Mei Lin'), False)
        self.assertEqual((now['author'], [one['author'] for one in now['also']]), ('Mei Lin', ['Mei']))

    def test_what_is_not_named_stays_as_it_was(self):
        """A library of an earlier version says some of it only of the whole pack."""
        self.meis()
        path = Path('library/index.json')

        def as_before():
            index = json.loads(path.read_text(encoding='utf-8'))
            for row in (f for f in index['files'] if f['library'] == 'winter'):
                del row['author'], row['page'], row['licence']
            index['packs']['winter']['page'] = 'https://example.org/mei'
            path.write_text(json.dumps(index), encoding='utf-8')
        whose = lambda library='library': {name: (f['author'], f['page'], f['licence']) for name, f in self.rows(library).items()}
        as_before()
        self.library_of('--change', 'winter/deep', '--author', 'Mei Lin')
        self.assertEqual(whose(), {'winter/deep': ('Mei Lin', 'https://example.org/mei', BY), 'winter/late': ('Mei', 'https://example.org/mei', BY)})
        self.library_of('--drop', 'winter/deep')
        pack = json.loads(path.read_text(encoding='utf-8'))['packs']['winter']
        self.assertEqual((pack['author'], pack['page'], pack['files'], pack['passing']), ('Mei', 'https://example.org/mei', 1, 1))
        self.keep('library/.sfx-trash/winter/deep.wav', 'library', None)
        self.assertEqual(whose()['winter/deep'], ('Mei Lin', 'https://example.org/mei', BY))
        self.library_of('--drop', 'winter/deep')
        as_before()
        self.library_of('--drop', 'winter/late')
        self.assertEqual(whose('library/.sfx-trash')['winter/late'], ('Mei', 'https://example.org/mei', BY))

    def test_a_pack_that_one_person_made_is_put_right_as_a_whole(self):
        self.meis()
        self.library_of('--change', 'winter', '--author', 'Mei Lin', '--title', 'Walks')
        index = json.loads(Path('library/index.json').read_text(encoding='utf-8'))
        self.assertEqual((index['packs']['winter']['title'], index['packs']['winter']['author'], {f['author'] for f in index['files'] if f['library'] == 'winter'}, self.rows()['winter/deep']['title']),
                         ('Walks', 'Mei Lin', {'Mei Lin'}, 'deep'))
        self.library_of('--change', 'winter/late', '--licence', 'CC0-1.0', '--author', '')
        self.assertIn('name the sounds that are meant', self.library_of('--change', 'winter', '--author', 'Eve', code=1))
        self.assertEqual({(f['author'], f['licence'], tuple(f['conditions'])) for f in self.rows().values() if f['library'] == 'winter'}, {('Mei Lin', BY, ('attribution',)), ('', 'CC0-1.0', ())})
        self.assertRegex(self.library_of(), r'(?m)^winter: Walks \((?=.*CC-BY-4.0: attribution)(?=.*CC0-1.0: no credit needed)')
        self.assertIn('title Walks -> Snow', self.library_of('--change', 'winter', '--title', 'Snow'))

    def test_what_cannot_be_so_is_refused_and_changes_nothing(self):
        self.keep(self.first_game(), 'library', 'own')
        self.tone('gift/bell.wav', 777)
        self.run_it('fit', 'gift/bell.wav', '--from', 'Bob sells these, not for resale', '--into', 'third/sounds')
        self.keep('third/sounds/bell.wav', 'library', 'other', pack='third')
        path = Path('library/index.json')
        index = json.loads(path.read_text(encoding='utf-8'))
        index['files'].append(recording('fsd50k-dev/1', 'boots'))
        index['packs']['fsd50k-dev'] = {'title': 'FSD50K', 'licence': 'CC0-1.0', 'files': 1, 'passing': 1}
        path.write_text(json.dumps(index), encoding='utf-8')
        before = path.read_bytes()
        for wrong, why in ((['first-game/coin', '--licence', 'CC-BY-4.0'], 'asks for credit'), (['first-game/coin', '--licence', 'mine all mine'], 'not a licence this skill knows'),
                           (['fsd50k-dev/1', '--author', 'Eve'], 'came with it'), (['third/bell', '--licence', 'CC0-1.0'], 'not for resale'), (['first-game/coin'], '--title'), (['nothing', '--title', 'x'], 'no such')):
            with self.subTest(wrong):
                self.assertIn(why, self.library_of('--change', *wrong, code=1))
                self.assertEqual(path.read_bytes(), before)
        self.library_of('--change', 'third/bell', '--licence', 'CC0-1.0', '--confirm-licence')
        self.assertEqual(self.rows()['third/bell']['licence'], 'CC0-1.0')

    def test_what_is_taken_out_comes_back_as_it_was(self):
        self.keep(self.first_game(), 'library', 'own', tags='snowy')
        self.star('first-game/rain')
        was = self.rows()
        data = Path('library/first-game/rain.wav').read_bytes()
        said = self.library_of('--drop', 'first-game/rain', 'steps/snow', 'nothing', code=1)
        self.assertIn('taken out: first-game/rain, steps/snow', said)
        self.assertEqual(set(was) - set(self.rows()), {'first-game/rain', 'steps/snow'})
        self.assertFalse(Path('library/first-game/rain.wav').exists())
        self.assertNotIn('first-game/rain', self.library_of('--find', 'rain'))
        back = Path(re.search('--add "([^"]*rain.wav)"', said)[1])
        self.assertEqual(back.read_bytes(), data)
        self.tone('first-game/assets/sounds/rain.wav', 333)
        self.keep('first-game/assets/sounds', 'library', 'own')                                            # another sound of that name: a project may play the one that lies in the trash by it
        self.assertEqual(self.rows()['first-game/rain_2']['title'], 'rain')
        self.keep(back, 'library', None)
        self.keep('library/.sfx-trash/steps', 'library', None)
        now = self.rows()
        for name in ('first-game/rain', 'steps/snow'):
            self.assertEqual(now[name], {**was[name], 'source_path': now[name]['source_path']}, name)
        self.library_of('--drop', 'first-game/rain')                                                       # once more, over the same bytes
        self.assertEqual((back.read_bytes(), 'first-game/rain' in self.rows()), (data, False))
        shutil.copy(back, 'drizzle.wav')
        self.keep('drizzle.wav', 'library', 'own', pack='first-game')
        self.assertIn('first-game/rain', self.rows())                                                      # by whatever name it comes, what plays it by that one has it again

    def test_what_was_taken_out_does_not_come_in_again_with_its_folder(self):
        """A game's folder is added again for what is new in it."""
        sounds = self.first_game()
        self.keep(sounds, 'library', 'own')
        self.star('first-game/coin')
        self.library_of('--tag', 'first-game/coin=shiny')
        was = self.rows()['first-game/coin']
        self.library_of('--drop', 'first-game/coin')
        self.tone(f'{sounds}/bell.wav', 990)
        said = self.keep(sounds, 'library', 'own')
        self.assertRegex(said, r'(?m)^  left out coin\.wav: .*by itself')
        self.assertEqual({name for name in ('first-game/bell', 'first-game/coin') if name in self.rows()}, {'first-game/bell'})
        self.run_it('make', 'coin=retro.coin,base_hz=700', '--into', 'one/sounds')
        for source in ('one/sounds', 'one.zip'):                                                           # nor with a folder that holds nothing else
            if source.endswith('.zip'):
                with zipfile.ZipFile(source, 'w') as z:
                    z.write('one/sounds/coin.wav', 'coin.wav')
            self.assertIn('by itself', self.keep(source, 'library', 'own', pack='first-game'))
            self.assertNotIn('first-game/coin', self.rows())
        self.keep(sounds / 'coin.wav', 'library', None)
        self.assertEqual(self.rows()['first-game/coin'], was)

    def test_two_that_had_one_name_both_lie_in_the_trash(self):
        """A version before this one gives the name of what was taken out to another."""
        self.meis()
        digest = lambda path: hashlib.sha256(Path(path).read_bytes()).hexdigest()
        first = digest('library/winter/deep.wav')
        self.library_of('--drop', 'winter/deep')
        aside = Path('library/.sfx-trash/index.json').rename('aside.json')
        self.tone('winter steps/deep.wav', 440, 0.5)
        self.keep('winter steps', 'library', BY, 'Mei', pack='winter')
        aside.rename('library/.sfx-trash/index.json')
        second = digest('library/winter/deep.wav')
        self.library_of('--drop', 'winter/deep')
        self.assertEqual({name: (row['sha256'], digest(f"library/.sfx-trash/{row['path']}")) for name, row in self.rows('library/.sfx-trash').items()},
                         {'winter/deep': (first, first), 'winter/deep.1': (second, second)})

    def test_one_whose_file_is_gone_goes_out_of_the_list(self):
        self.meis()
        Path('library/winter/deep.wav').rename('away.wav')
        said = self.library_of('--drop', 'winter/deep')
        self.assertEqual((set(self.rows()), 'Nothing is deleted' in said, self.rows('library/.sfx-trash')), ({'winter/late'}, False, {}))

    def test_what_lies_behind_a_link_stays_where_it_is(self):
        """A folder of the person's that they linked into the library as a pack: its files were moved out of it."""
        self.meis()
        Path('library/winter').rename('walks of mine')
        link_dir(Path('library/winter'), Path('walks of mine').resolve())
        for name in ('winter/deep', 'winter'):
            self.assertIn('is a link', self.library_of('--drop', name, code=1))
        self.assertTrue(Path('walks of mine/deep.wav').is_file())
        self.assertIn('winter/deep', self.rows())

    def test_a_whole_pack_goes_and_comes_back_as_that_pack(self):
        self.meis()
        self.library_of('--change', 'winter', '--title', 'Walks')
        self.library_of('--drop', 'winter')
        self.assertNotIn('winter', self.library_of('--limit', '0'))
        self.keep('library/.sfx-trash/winter', 'another', None)                     # a library that has never had it takes it as what it was called
        self.assertRegex(self.run_it('samples', '--library', 'another'), r'(?m)^winter: Walks by Mei \(')
        self.keep('library/.sfx-trash/winter', 'library', None)
        self.assertRegex(self.library_of(), r'(?m)^winter: Walks by Mei \(CC-BY-4.0: attribution\), 2 files$')

    def test_whatever_stops_it_no_list_has_a_sound_without_its_file(self):
        self.first_game()
        with mock.patch('os.replace', side_effect=[None, OSError('stop')]) as moving:                       # the trash's list is written, the library's is not
            moving.side_effect = self.stop_at(2)
            with self.assertRaises(KeyboardInterrupt):
                shelf.drop('library', ['steps/snow'])
        self.assertIn('steps/snow', self.rows())
        self.assertTrue(Path('library/steps/snow.wav').is_file())
        with mock.patch('os.replace', side_effect=self.stop_at(3)):                                        # both are, and the file has not gone yet
            with self.assertRaises(KeyboardInterrupt):
                shelf.drop('library', ['steps/snow'])
        self.assertNotIn('steps/snow', self.rows())
        self.assertTrue(Path('library/steps/snow.wav').is_file())
        self.keep('library/steps/snow.wav', 'library', BY, 'Mei', pack='steps')
        self.assertEqual(self.rows()['steps/snow']['path'], 'steps/snow.wav')

    def stop_at(self, n, really=os.replace):
        """os.replace that stops the program at its nth call."""
        calls = []

        def replace(*args):
            calls.append(args)
            if len(calls) == n:
                raise KeyboardInterrupt
            return really(*args)
        return replace

    def test_the_page_holds_sounds_of_the_library_by_their_names_there(self):
        self.keep(self.first_game(), 'library', 'own')
        names = lambda: [s['name'] for s in json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', Path('page.html').read_text(encoding='utf-8'), re.S)[1])['sounds']]
        listen = lambda *more, code=0: self.run_it('listen', *more, '--library', 'library', '--output', 'page.html', code=code)
        self.meis()
        listen('first-game/coin', 'winter', 'doors/oak')
        self.assertEqual(names(), ['doors/oak', 'first-game/coin', 'winter/deep', 'winter/late'])
        self.assertIn('Nothing is starred', listen('--starred', code=1))
        self.star('winter', 'first-game/rain', 'first-game/coin')
        (self.top / 'library/first-game/rain.wav').rename(self.top / 'away.wav')
        self.assertIn('Left out, 1: first-game/rain: its file is gone', listen('--starred'))
        self.assertNotIn('For the agent', Path('page.html').read_text(encoding='utf-8'))                  # whether to star them is no question
        self.assertEqual(names(), ['first-game/coin', 'winter/deep', 'winter/late'])
        self.assertRegex(listen('steps/snwo', code=1), 'steps/snwo: no such file or folder.*steps/snow')
        self.assertIn('name what is to be heard', listen(code=1))


class Anew(Shelf):
    """A recipe's sound is made again by its values, wherever it was kept, with something changed in it."""

    def again(self, *command, code=0):
        return ' '.join(self.run_it(*command, '--library', 'library', code=code).split())

    def the_only(self, folder):
        (name, row), = self.record(folder).items()
        return name, row

    def test_a_kept_one_is_made_again_with_a_value_changed(self):
        self.run_it('make', 'heal=magic.sparkle,seconds=1.2,gain_db=-4', '--into', 'one/sounds')
        self.keep('one/sounds', 'library', None)
        _, first = self.the_only('one/sounds')
        for n, token in enumerate(('cure=one/heal', 'one/heal', 'cure=one/sounds/heal.wav')):               # its name in the library, with a name for it here or without, or its file
            with self.subTest(token):
                self.again('make', token, '--into', f'same{n}/sounds')
                self.assertEqual(self.the_only(f'same{n}/sounds'), ('heal.wav' if n == 1 else 'cure.wav', first))         # to the bit: what is left to chance in it falls as it did
                self.again('make', f'{token},centre_hz=x1.5', '--into', f'higher{n}/sounds')
                _, row = self.the_only(f'higher{n}/sounds')
                self.assertEqual(row['values'], {**first['values'], 'centre_hz': 3000.0, 'length': row['values']['length']})          # which is what makes it last as long
                self.assertEqual({k: row[k] for k in ('of', 'gain_db', 'seconds')}, {k: first[k] for k in ('of', 'gain_db', 'seconds')})
        self.again('fit', 'cure=one/heal,centre_hz=x1.5', '--into', 'by_fit/sounds')                        # whichever command it is asked of
        self.assertEqual(self.the_only('by_fit/sounds')[1]['values'], row['values'])
        self.again('make', 'one/heal=retro.coin', '--into', 'both/sounds')                                  # the folder has one of that name: it is that
        self.again('make', 'one/heal,base_hz=x1.1', '--into', 'both/sounds')
        self.assertEqual((self.the_only('both/sounds')[0], self.the_only('both/sounds')[1]['recipe']), ('one/heal.wav', 'retro.coin'))

    def test_one_that_was_chosen_among_several_is_that_one(self):
        """The way of the guide: several are made beside the game, one is wanted, and that goes in under the game's name for it. It could not be changed any more."""
        self.run_it('make', 'spark=magic.sparkle,variants=3', 'chime=magic.heal,variants=2,seconds=0.5,gain_db=-6', '--into', 'choice')
        for n, (chosen, again) in enumerate((('spark_2', 'centre_hz=x1'), ('chime_2', 'base_hz=x1'))):        # the second was made faster to be that short, and without its echoes
            self.run_it('fit', f'it=choice/{chosen}.wav', '--into', f'as{n}/sounds')
            held = samples.decode(Path(f'as{n}/sounds/it.wav'), None)[0]
            self.run_it('make', f"{Path(f'as{n}/sounds/it.wav').resolve()},{again}", '--into', f'as{n}/sounds')
            made = samples.decode(Path(f'as{n}/sounds/it.wav'), None)[0]
            self.assertEqual((made.shape, self.the_only(f'as{n}/sounds')[1]['variant']), (held.shape, 2))
            self.assertLess(float(np.max(np.abs(made - held))), 3 / 32768)                                   # written once, not twice
        self.run_it('fit', 'heal=choice/spark_2.wav', '--into', 'game/sounds')
        self.keep('game/sounds', 'library', None, pack='game')
        self.again('make', 'cure=game/heal,centre_hz=x1.2', '--into', 'next/sounds')
        self.assertRegex(self.again('fit', 'cure=game/heal', '--into', 'later/sounds'), 'cure.wav [^;]*; from game/heal, [-0-9. s]*, made by magic.sparkle')
        self.run_it('make', 'cure,centre_hz=x1.2', '--into', 'later/sounds')                                # by its name there, as it came
        self.assertEqual(self.the_only('later/sounds')[1]['sha256'], self.the_only('next/sounds')[1]['sha256'])
        self.assertEqual({k: self.the_only('next/sounds')[1][k] for k in ('of', 'variant')}, {'of': 'spark', 'variant': 2})

    def test_one_that_was_cut_or_moved_on_its_way_is_not_made_as_if_it_had_not_been(self):
        self.run_it('make', 'spark=magic.sparkle', '--into', 'choice')
        for n, how in enumerate(('to=0.3', 'semitones=2', 'seconds=x0.8')):
            self.run_it('fit', f'heal=choice/spark.wav,{how}', '--into', f'g{n}/sounds')
            self.assertIn(how, self.again('make', 'heal,centre_hz=x1.1', '--into', f'g{n}/sounds', code=1))
            self.run_it('fit', f"cure=g{n}/sounds/heal.wav,gain_db=-2{',from=0.01' * (n == 1)}", '--into', f'h{n}/sounds')            # one step further on
            self.keep(f'h{n}/sounds', 'library', None, pack=f'h{n}')
            for command in (('make', 'cure,centre_hz=x1.1', '--into', f'h{n}/sounds'), ('make', f'x=h{n}/cure', '--into', 'third/sounds')):
                self.assertRegex(self.again(*command, code=1), re.escape(how) + ('.*from=0.01' if n == 1 else ''))
        self.assertFalse(Path('third').exists())

    def test_one_that_only_came_louder_is_still_the_recipes(self):
        self.run_it('make', 'spark=magic.sparkle', '--into', 'choice')
        self.run_it('fit', 'heal=choice/spark.wav,gain_db=-5', '--into', 'game/sounds')
        self.run_it('make', 'heal,centre_hz=x1.1', '--into', 'game/sounds')
        self.assertEqual({k: self.the_only('game/sounds')[1][k] for k in ('made', 'gain_db')}, {'made': 'recipe', 'gain_db': -5.0})

    def test_a_loop_that_is_asked_to_go_round_again_is_what_it_was(self):
        self.run_it('make', 'rain=ambience.rain_light,seconds=4', '--into', 'choice')
        self.run_it('fit', 'storm=choice/rain.wav,loop', '--into', 'game/sounds')
        self.assertIn("ambience.rain_light has no 'density'", self.run_it('make', 'storm,density=x1.2', '--into', 'game/sounds', code=1))
        self.run_it('make', 'storm,rate=x1.2', '--into', 'game/sounds')
        self.assertEqual({k: self.the_only('game/sounds')[1][k] for k in ('made', 'of', 'loop', 'seconds')}, {'made': 'recipe', 'of': 'rain', 'loop': True, 'seconds': 4.0})

    def test_one_that_an_earlier_version_put_in_says_what_to_ask_for(self):
        """0.6.0 did not write down for which name its noise was drawn, nor which one of several it was."""
        self.run_it('make', 'spark=magic.sparkle,density=20', '--into', 'choice')
        self.run_it('fit', 'heal=choice/spark.wav', '--into', 'game/sounds')
        path = Path('game/sounds.origin.json')
        record = json.loads(path.read_text(encoding='utf-8'))
        origin = record['sounds']['heal.wav']['origin']
        record['sounds']['heal.wav']['origin'] = {k: origin[k] for k in ('made', 'recipe', 'values', 'by', 'asked')}
        for values, words in (('high', 'nothing that a clip has'), (origin['values'], 'an earlier version')):        # the first is somebody's own edit
            record['sounds']['heal.wav']['origin']['values'] = values
            path.write_text(json.dumps(record), encoding='utf-8')
            said = self.run_it('make', 'heal,centre_hz=x1.1', '--into', 'game/sounds', code=1)
            self.assertIn(words, said)
        words = re.search(r'(heal=magic\.sparkle,[^ ]*density=20[^ ]*)', said)[1]
        self.run_it('make', words, '--into', 'game/sounds', '--replace')
        self.assertEqual(self.the_only('game/sounds')[1]['values'], origin['values'])

    def test_only_a_recipes_own_sound_is_made_by_values(self):
        self.keep(self.first_game(), 'library', 'own')
        self.tone('theirs/bell.wav', 700)
        self.keep('theirs', 'library', BY, 'Bob')
        for token in ('x=first-game/step', 'x=first-game/pan', 'x=theirs/bell', 'first-game/step', 'x=fsd50k-dev/347229', 'x=steps/snow.wav'):
            with self.subTest(token):
                self.assertRegex(self.again('make', token, '--into', 'second/sounds', code=1), f"is no recipe.* fit .*{token.partition('=')[2] or token} --into")
        self.assertIn('first-game/nothing: no recipe, and no sound of the library', self.again('make', 'x=first-game/nothing', '--into', 'second/sounds', code=1))
        self.again('fit', 'walk=first-game/step', '--into', 'third/sounds')
        Path('first-game/assets/sounds/zap.wav').write_bytes(Path('first-game/assets/sounds/coin.wav').read_bytes()[:-400])
        self.assertIn('was changed since make made it', self.again('make', 'x=first-game/assets/sounds/zap.wav,duty=0.5', '--into', 'third/sounds', code=1))
        self.assertIn('walk,base_hz=x1.1: base_hz is nothing that a clip has. After a clip can come', self.again('make', 'walk,base_hz=x1.1', '--into', 'third/sounds', code=1))
        path = Path('library/index.json')                                                                 # a friend's library: a sound of theirs, made with this skill
        index = json.loads(path.read_text(encoding='utf-8'))
        next(f for f in index['files'] if (f['library'], f['file']) == ('first-game', 'coin')).update(licence=BY, author='Bob')
        path.write_text(json.dumps(index), encoding='utf-8')
        self.assertRegex(self.again('make', 'x=first-game/coin,base_hz=x1.1', '--into', 'second/sounds', code=1), 'Bob.*CC-BY-4.0.*fit x=first-game/coin')
        self.again('fit', 'x=first-game/coin', '--into', 'second/sounds')
        self.assertRegex(self.again('make', 'x,base_hz=x1.1', '--into', 'second/sounds', code=1), 'Bob.*CC-BY-4.0')
        self.assertEqual(self.record('second/sounds')['x.wav']['author'], 'Bob')
        path.write_text('{"files"', encoding='utf-8')                                                     # one that cannot be read is told, whichever way it is asked for
        for command in (('make', 'y=first-game/coin'), ('fit', 'y=first-game/coin,base_hz=x1.1')):
            self.assertRegex(self.again(*command, '--into', 'second/sounds', code=1), 'index.json')

    def test_a_file_of_that_name_that_lies_here_is_not_taken_for_the_games(self):
        self.run_it('make', 'spark=magic.sparkle', '--into', 'choice')
        self.run_it('fit', 'heal=choice/spark.wav', '--into', 'game/sounds')
        self.tone('heal.wav', 500)
        self.run_it('fit', f"{Path('game/sounds/heal.wav').resolve()},gain_db=-3", '--into', 'game/sounds')
        self.assertEqual(self.the_only('game/sounds')[1]['origin']['recipe'], 'magic.sparkle')


class Told(Shelf):
    """The person need not know what a library can do: the agent is reminded of it where it helps."""

    def test_a_starred_sound_of_the_same_kind_is_named_when_one_is_made(self):
        self.keep(self.first_game(), 'library', 'own')
        make = lambda *tokens, into: self.run_it('make', *tokens, '--library', 'library', '--into', into)
        self.assertNotIn('tarred', make('coin=retro.coin', into='second/sounds'))
        self.star('first-game/coin', 'first-game/hover', 'first-game/door')
        said = make('pickup=retro.coin', 'gem=retro.coin', 'zap_door=scifi.zap', 'door_1=impact.wood_knock', into='third/sounds')
        self.assertRegex(said, r'(?m)^Say in your answer: "You have starred .* instead: pickup \(first-game/coin\), door_1 \(first-game/door\)" \(fit NAME=PACK/FILE --replace\)$')          # each is told of once
        for token, its in (('hover=retro.coin', 'hover'), ('bling=retro.coin', 'coin')):                 # by its name, or else by its recipe
            self.assertRegex(make(token, into=f'{its}/sounds'), rf'(?m)^Say in your answer: "You have starred .*: \w+ \(first-game/{its}\)"')
        self.tone('old/sfx_042.wav', 500)
        self.keep('old', 'library', 'own', pack='bag')
        self.star('bag/sfx_042')
        self.assertNotIn('tarred', make('sfx_1=scifi.zap', into='idle/sounds'))                           # which says nothing of what it is
        self.assertNotIn('tarred', make('gold=first-game/coin,base_hz=x1.1', into='third/sounds'))         # it is that one
        self.assertNotIn('tarred', make('pickup,base_hz=x1.1', into='third/sounds'))                       # and this one is there already
        self.run_it('fit', 'gold2=first-game/coin', '--library', 'library', '--into', 'third/sounds')
        self.assertNotIn('Say in your', make('bling=retro.coin', into='third/sounds'))                     # as the starred one is by now
        Path('library/index.json').write_text('{"starred"', encoding='utf-8')                             # a library that cannot be read stops no sound that has nothing to do with it
        self.assertNotIn('tarred', make('coin=retro.coin', into='fourth/sounds'))

    def test_it_is_named_when_one_that_was_made_elsewhere_goes_in(self):
        """A candidate that `make` had put into another folder went into the game, and a design with a coin was rendered, and the person heard nothing of the coin that they had starred."""
        self.keep(self.first_game(), 'library', 'own')
        self.star('first-game/coin', 'first-game/door', 'first-game/zap')
        self.run_it('make', 'coin=retro.coin', 'bling=retro.coin', 'blip=retro.blip', '--library', 'library', '--into', 'choices')
        fit = lambda *tokens, into: re.findall('(?m)^Say in your answer.*', self.run_it('fit', *tokens, '--library', 'library', '--into', into))
        self.assertEqual(fit('coin=choices/coin.wav', 'gem=choices/bling.wav', 'blip=choices/blip.wav', into='second/sounds'),
                         ['Say in your answer: "You have starred one of this kind, and it can go in instead: coin (first-game/coin)" (fit NAME=PACK/FILE --replace)'])
        self.assertEqual(fit('coin,semitones=2', into='second/sounds'), [])                                 # it is in the game, and only changed
        self.keep('choices', 'library', 'own')
        self.assertEqual(fit('gem=choices/bling', 'other=choices/coin.wav', into='both/sounds'),            # one out of the library and one from elsewhere: it is named for the first alone
                         ['Say in your answer: "You have starred one of this kind, and it can go in instead: gem (first-game/coin)" (fit NAME=PACK/FILE --replace)'])
        self.assertEqual(fit('coin=first-game/assets/sounds/coin.wav', 'shut=first-game/assets/sounds/door.wav', into='third/sounds'),        # which are those that they starred
                         ['Say in your answer: "I used what you had starred: coin (first-game/coin), shut (first-game/door)"'])
        self.assertEqual(fit('coin2=choices/coin.wav', into='third/sounds'), [])                            # by now the starred one is in this game,
        self.assertNotIn('tarred', self.run_it('make', 'coin3=retro.coin', '--library', 'library', '--into', 'third/sounds'))
        self.assertNotIn('tarred', self.run_it('make', 'coin3=retro.coin', '--library', 'library', '--into', 'first-game/assets/sounds'))          # and it was starred in that one
        Path('test.sfx.json').write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'Test', 'variants': 1, 'sounds': [{'id': name, 'category': 'retro', 'recipe': recipe} for name, recipe in
                                                     (('coin', 'retro.coin'), ('pling', 'retro.coin'), ('jump', 'retro.jump'))]}), encoding='utf-8')
        said = self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take', '--no-page')
        self.assertEqual(re.findall('(?m)^Say in your answer.*', said), ['Say in your answer: "You have starred one of this kind, and it can go in instead: coin (first-game/coin)" (as a layer)'])

    def test_that_a_starred_sound_is_used_is_said(self):
        self.keep(self.first_game(), 'library', 'own')
        self.star('first-game/coin', 'steps')
        said = self.run_it('fit', 'gold=first-game/coin', 'walk=steps/snow', 'rain=first-game/rain', 'both=steps/snow+doors/oak', '--library', 'library', '--into', 'second/sounds')
        self.assertRegex(said, r'(?m)^Say in your answer: "I used what you had starred: gold \(first-game/coin\), walk \(steps/snow\), both \(steps/snow\)"$')
        self.assertNotIn('tarred', self.run_it('fit', 'rain=first-game/rain', '--library', 'library', '--into', 'third/sounds'))

    def test_the_list_is_read_once_for_all_of_it(self):
        """Once to take a recording out of the library and once more for the stars in it: a quarter of a second longer for every cut, with the list of FSD50K."""
        self.keep(self.first_game(), 'library', 'own')
        self.star('first-game/coin')
        for number, tokens in enumerate((('fit', 'gold=first-game/coin'), ('fit', 'pan=first-game/pan'), ('make', 'gold=first-game/coin,base_hz=x1.1', 'zap=scifi.zap'))):
            read, really = [], Path.read_text
            with mock.patch.object(Path, 'read_text', lambda path, *given, **named: (read.append(path.name), really(path, *given, **named))[1]):
                self.run_it(*tokens, '--library', 'library', '--into', f'game{number}/sounds')
            self.assertEqual(read.count('index.json'), 1, tokens)

    def test_a_star_on_another_sound_stops_no_clip(self):
        """With one starred sound in the library, any at all, a recording of one's own went in and the command ended in a traceback: the licence that lay beside it was named by nobody."""
        self.tone('a/bell.wav', 700)
        self.keep('a', 'library', 'own')
        self.star('a/bell')
        for name, hz in (('door', 300), ('gate', 240)):
            self.tone(f'raw/{name}.wav', hz)
        Path('raw/LICENSE.txt').write_text('CC BY 4.0, by A. Recordist', encoding='utf-8')
        for into, asked in (('one', 'door=raw/door.wav'), ('two', 'raw'), ('three', 'both=raw/door.wav+raw/gate.wav')):
            said = self.run_it('fit', asked, '--library', 'library', '--into', f'{into}/sounds')
            self.assertRegex(said, r'Came with them: \S*raw/LICENSE\.txt')
            self.assertIn('Not on record: who made', said)
            self.assertNotIn('tarred', said)

    def test_so_it_is_of_one_that_lies_in_another_library(self):
        """The one that the command goes by has no star in it, or is not there at all."""
        self.keep(self.first_game(), 'library', 'own')
        self.star('first-game/coin')
        self.tone('old/thump.wav', 90)
        self.keep('old', 'other', 'own')
        for number, library in enumerate(('other', 'nowhere')):
            said = self.run_it('fit', 'gold=library/first-game/coin.wav', 'pan=library/first-game/pan.wav', '--library', library, '--into', f'game{number}/sounds')
            self.assertRegex(said, r'(?m)^Say in your answer: "I used what you had starred: gold \(first-game/coin\)"$')
            self.assertEqual(said.count('tarred'), 1)
            self.assertNotIn('tarred', self.run_it('fit', 'pan=library/first-game/pan.wav', '--library', library, '--into', f'other{number}/sounds'))

    def test_that_a_design_plays_a_starred_sound_is_said(self):
        self.keep(self.first_game(), 'library', 'own')
        self.star('first-game/crash', 'steps')
        self.project(('bang', 'first-game', 'crash'), ('walk', 'steps', 'snow'), ('shut', 'doors', 'oak'))
        said = self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.assertRegex(said, r'(?m)^Say in your answer: "I used what you had starred: bang \(first-game/crash\), walk \(steps/snow\), shut \(cut from the same recording as first-game/crash\)"$')
        self.assertNotIn('starred', Path('take/report.json').read_text(encoding='utf-8') + Path('take/files.json').read_text(encoding='utf-8'))

    def test_a_starred_recording_of_the_same_kind_is_named_when_another_goes_in(self):
        """Six of twenty runs put another recording of a gravel step or an oak door into the second game, and the person heard nothing of the one that they had starred."""
        self.keep(self.first_game(), 'library', 'own')
        kinds = {'heavy_door': ['Slam', 'Door'], 'gate': ['Slam', 'Door'], 'squeaky_doors': ['Squeak', 'Door'], 'door_bell': ['Bell'], 'bell_pan': ['Bell'], 'creaking_oak_table': ['Wood'],
                 'winter_snow_boots': ['Run'], 'step_steps_boot_boots': ['Run'], 'wintering_snow_boots_steps': ['Run']}
        for number, name in enumerate(kinds):
            self.tone(f'more/{name}.wav', 170 + 90 * number, 0.5)
        self.keep('more', 'library', 'CC0-1.0', 'Cem')
        for name, labels in {**{f'more/{name}': labels for name, labels in kinds.items()}, 'first-game/door': ['Slam', 'Door'], 'first-game/pan': ['Bell']}.items():
            self.described(name, labels=labels)
        fit = lambda *tokens, into: self.run_it('fit', *tokens, '--library', 'library', '--into', into)
        self.assertNotIn('tarred', fit('a=more/heavy_door', into='second/sounds'))
        self.star('first-game/door', 'first-game/step', 'first-game/pan')
        said = fit('iron=more/gate', 'ring=more/door_bell', 'attic=more/squeaky_doors', 'table=more/creaking_oak_table', 'castle=more/heavy_door', 'cellar=more/heavy_door,to=0.3', 'walk=steps/snow,to=0.3',
                   'coin=first-game/coin', 'gong=more/bell_pan', into='third/sounds')
        self.assertRegex(said, r'(?m)^Say in your answer: "You have starred .* instead: castle \(first-game/door\), gong \(first-game/pan\)" \(fit ')
        self.assertRegex(said, r'(?m)^Say in your answer: "I used what you had starred: walk \(cut from the same recording as first-game/step\)"$')          # the starred step is a cut of it
        said = fit('slow=more/winter_snow_boots', 'soft=more/step_steps_boot_boots', 'run=more/wintering_snow_boots_steps', into='run/sounds')      # of another class: four words, not three or two twice
        self.assertRegex(said, r'(?m)^Say in your answer: "You have starred .* instead: run \(first-game/step\)" \(fit ')
        said = fit('castle=more/heavy_door', 'other=first-game/door', into='fourth/sounds')                 # it is in this game already
        self.assertEqual(re.findall('(?m)^Say in your answer.*', said), ['Say in your answer: "I used what you had starred: other (first-game/door)"'])
        self.project(('bang', 'more', 'heavy_door'))
        self.assertRegex(self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take'), r'(?m)^Say in your answer: "You have starred .* instead: bang \(first-game/door\)" \(as a layer\)$')

    def test_what_a_starred_sound_was_cut_from_is_what_the_person_starred(self):
        """In eight runs of sixty an agent cut the sound anew out of the very recording that the starred one had been cut from, and the person was told that theirs could go in instead."""
        self.keep(self.first_game(), 'library', 'own')
        self.star('first-game/crash', 'first-game/step')
        fit = lambda *tokens, into: re.findall('(?m)^Say in your answer.*', self.run_it('fit', *tokens, '--library', 'library', '--into', into))
        self.assertEqual(fit('a=steps/snow', 'b=doors/oak', 'c=first-game/crash', into='second/sounds'),
                         ['Say in your answer: "I used what you had starred: c (first-game/crash), a (cut from the same recording as first-game/crash), b (cut from the same recording as first-game/crash)"'])
        self.run_it('samples', '--library', 'library', '--unstar', 'first-game/crash')
        self.tone('more/winter_snow_boots_step.wav', 640, 0.5)
        self.keep('more', 'library', 'CC0-1.0', 'Cem')
        self.assertIn('instead: walk (first-game/step)', fit('walk=more/winter_snow_boots_step', into='third/sounds')[0])
        self.assertEqual(fit('d=steps/snow+doors/oak', 'walk=more/winter_snow_boots_step', into='second/sounds'),             # and is told of once
                         ['Say in your answer: "I used what you had starred: d (cut from the same recording as first-game/step)"'])
        self.project(('walk', 'steps', 'snow'))
        self.assertIn('"I used what you had starred: walk (cut from the same recording as first-game/step)"', self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take'))

    def test_two_sounds_without_a_class_are_of_a_kind_by_two_words(self):
        for name, hz in (('farm/rusty_gate_open_foley.wav', 300), ('castle/gate_open_02.wav', 310), ('castle/lid_open_foley.wav', 900)):
            self.tone(name, hz, 0.5)
        for folder in ('farm', 'castle'):
            self.keep(folder, 'library', 'own')
        self.star('farm/rusty_gate_open_foley')
        said = self.run_it('fit', 'a=castle/lid_open_foley', 'b=castle/gate_open_02', '--library', 'library', '--into', 'game/sounds')
        self.assertRegex(said, r'(?m)^Say in your answer: "You have starred .* instead: b \(farm/rusty_gate_open_foley\)" \(fit ')
        said = self.run_it('fit', 'c=library/castle/gate_open_02.wav', '--into', 'other/sounds')                                # out of a library that this command does not go by
        self.assertNotIn('Say in your', said)

    def test_whoever_likes_a_sound_is_asked_about_a_star(self):
        """The guide says so at its end. Eight of ten runs of a small model had forgotten it when the person said that they liked one."""
        self.tone('mine/pan.wav', 900, 0.4)
        self.keep('mine', 'library', 'own')
        self.project(('bang', 'mine', 'pan'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take', '--no-page')
        into = ('--into', 'game/sounds')
        for asked, command in ((1, ('make', 'coin=retro.coin', *into)), (1, ('fit', 'pan=mine/pan.wav', *into)), (1, ('fit', 'coin,base_hz=900', 'pan2=mine/pan.wav', *into)),
                               (1, ('export', 'take', '--target', 'generic', '--output', 'drop')), (0, ('fit', 'pan=mine/none.wav', *into))):
            said = self.run_it(*command, code=not asked)
            self.assertEqual(len(re.findall(r'(?m)^Ask in your answer, if .* they like a sound: ".* star it .*\?" .*after a yes: samples --star FILE', said)), asked, said)

    def test_a_list_says_which_ones_a_recipe_made(self):
        self.keep(self.first_game(), 'library', 'own')
        said = self.run_it('samples', '--library', 'library', '--find', 'coin')
        self.assertRegex(said, r'(?m)^  first-game/coin  .*, made by retro\.coin')


class GoesOut(Shelf):
    def test_a_kept_sound_is_in_the_next_game_what_it_was(self):
        """Out of the library it was any clip: a loop played once, a soft sound came as loud as the rest, and a finished one was cut again."""
        self.keep(self.first_game(), 'library', 'own')
        self.run_it('fit', 'rain=first-game/rain', 'hover=first-game/hover', 'coin=first-game/coin', '--library', 'library', '--into', 'second/sounds')
        old, new = self.record('first-game/assets/sounds'), self.record('second/sounds')
        for name in ('rain', 'hover', 'coin'):
            with self.subTest(name):
                was, now = old[f'{name}.wav'], new[f'{name}.wav']
                self.assertEqual({k: now.get(k) for k in ('loop', 'gain_db', 'seconds', 'frames')}, {k: was.get(k) for k in ('loop', 'gain_db', 'seconds', 'frames')})
                self.assertEqual((now['clip'], now['licence'], now['origin']['recipe'], now['origin']['values']), (f'first-game/{name}', 'own', was['recipe'], was['values']))
        for into, source in (('second/a', 'first-game/rain'), ('second/b', 'first-game/assets/sounds/rain.wav')):                    # and a part of it is what a part of the game's own is
            self.run_it('fit', f'shower={source},from=0.2,to=0.9', f'drop={source},take=1', '--library', 'library', '--into', into)
        self.assertEqual([wav.read(f'second/a/{name}.wav')[0].tobytes() for name in ('shower', 'drop')], [wav.read(f'second/b/{name}.wav')[0].tobytes() for name in ('shower', 'drop')])
        self.assertEqual([self.record(f'second/{x}')[f'{name}.wav']['loop'] for x in 'ab' for name in ('shower', 'drop')], [True, False] * 2)

    def test_whose_it_is_comes_from_the_library_and_not_from_how_it_was_made(self):
        """What the record said of a clip in it would stand beside what the library says by now."""
        self.keep(self.first_game(), 'library', 'own')
        record = self.rows()['first-game/crash']['record']
        self.assertEqual([part['clip'] for part in record['parts']], ['doors/oak', 'steps/snow'])
        self.assertFalse(re.search('"(licence|author|page|title|recording|from|also)"', json.dumps(record)))
        said = self.run_it('fit', 'bang=first-game/crash', '--library', 'library', '--into', 'second/sounds')
        self.assertEqual(len(re.findall('by Bob', said)), 1)
        self.assertNotIn('Not on record', said)

    def test_a_page_of_the_library_shows_them_as_they_were(self):
        self.keep(self.first_game(), 'library', 'own')
        self.run_it('listen', 'library/first-game', 'library/doors', '--output', 'page.html')
        data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', Path('page.html').read_text(encoding='utf-8'), re.S)[1])
        rows = {Path(s['name']).stem: s for s in data['sounds']}
        self.assertEqual((rows['rain']['loop'], rows['step']['loop'], rows['coin']['made'], rows['pan']['unsaid']), (True, False, 'retro.coin,base_hz=700', False))
        credits = {re.search(r'\(([^()]*)\)$', line)[1]: 'changed for this sound' in line for line in data['credits']}
        self.assertEqual({name: changed for names, changed in credits.items() for name in map(lambda n: Path(n).stem, names.split(', '))}, {'crash': True, 'door': True, 'oak': False})

    def test_a_design_plays_one_and_its_records_say_nothing_of_how_it_was_made(self):
        self.keep(self.first_game(), 'library', 'own')
        self.project(('bang', 'first-game', 'crash'))
        self.run_it('render', 'test.sfx.json', '--samples', 'library', '--output', 'take')
        self.assertNotIn('"record"', Path('take/resolved.json').read_text(encoding='utf-8'))

    def test_a_finished_file_of_a_design_stays_a_loop(self):
        """A render says of its loops where they end: Godot's file holds one frame more."""
        t = np.arange(72000) / 48000
        Path('bed').mkdir()
        wav.write('bed/hum.wav', 0.3 * np.sin(2 * np.pi * 100 * t), bits=16)
        self.keep('bed', 'library', BY, 'Mei')
        self.described('bed/hum', tags=['kitchen'])
        layer = {'source': {'type': 'sample', 'library': 'bed', 'file': 'hum'}, 'length': 1.4}
        Path('bed.sfx.json').write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'Bed', 'variants': 1, 'sounds': [
            {'id': 'hum', 'category': 'ambience', 'use': 'loop', 'loop': {'seconds': 1}, 'layers': [layer], 'notes': 'An old fridge: it rattles'}]}), encoding='utf-8')
        self.run_it('render', 'bed.sfx.json', '--samples', 'library', '--output', 'take')
        self.run_it('export', 'take', '--target', 'godot', '--output', 'drop')
        path = next(Path('drop').rglob('hum*.wav'))
        self.keep(path, 'library', None, pack='designed')
        row = self.rows()['designed/' + path.stem]
        self.assertEqual((row['licence'], row['author'], row['record']['loop'], row['tags']), (BY, 'Mei', True, ['ambience', 'old', 'fridge', 'hum', 'kitchen']))
        self.run_it('fit', f'hum=designed/{path.stem}', '--library', 'library', '--into', 'second/sounds')
        now = self.record('second/sounds')['hum.wav']
        self.assertEqual((now['loop'], now['frames']), (True, 48000))


class Older(Shelf):
    def test_a_row_that_somebody_edited_says_nothing_of_how_it_was_made(self):
        self.keep(self.first_game(), 'library', 'own')
        record = self.rows()['first-game/hover']['record']
        for odd in ({'gain_db': 'soft'}, {'frames': 'all'}, {'values': 5}, 'a coin'):
            with self.subTest(str(odd)):
                self.described('first-game/hover', record=odd if isinstance(odd, str) else {**record, **odd})
                self.run_it('fit', 'hover=first-game/hover', '--library', 'library', '--into', 'second/sounds')
                self.assertEqual(self.record('second/sounds')['hover.wav']['gain_db'], 0.0)

    def test_a_library_of_an_earlier_version_goes_on_as_it_was(self):
        """No row of it has any of this, and none is needed."""
        self.keep(self.first_game(), 'library', 'own')
        path = Path('library/index.json')
        index = json.loads(path.read_text(encoding='utf-8'))
        for f in index['files']:
            for key in ('record', 'tags', 'own_tags', 'labels', 'starred'):
                f.pop(key, None)
        path.write_text(json.dumps(index), encoding='utf-8')
        self.run_it('samples', '--library', 'library', '--find', 'coin')
        self.run_it('fit', 'coin=first-game/coin', 'rain=first-game/rain', '--library', 'library', '--into', 'second/sounds')
        self.assertIn('0 recordings added', self.keep('first-game/assets/sounds', 'library', 'own'))              # which gives them what they lacked
        self.assertEqual((self.rows()['first-game/coin']['tags'], self.rows()['first-game/rain']['record']['loop']), (['retro', 'coin', 'pickup'], True))
        shutil.rmtree('second')
        samples.load_index('library')


if __name__ == '__main__':
    unittest.main()
