"""The folder of a game that sounds go into (folder.py): what it says of itself, and files written into it whole or not at all."""
import contextlib
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import unicodedata
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import numpy as np

import helpers  # noqa: F401
from sfxlib import clips, export, folder, licences, loudness, wav
from test_import_safety import link_dir

RATE = 48000


def tone(seconds=0.3, hz=600.0, rate=RATE, level=0.1, fall=0.1):
    t = np.arange(int(seconds * rate)) / rate
    return (level * np.sin(2 * np.pi * hz * t) * np.exp(-t / fall))[:, None]


def steady(seconds, rate=RATE, level=0.02, hz=90.0):
    return (level * np.sin(2 * np.pi * hz * np.arange(int(seconds * rate)) / rate))[:, None]


def at(x, lufs):
    """x at a loudness over its loudest 200 ms."""
    return x * 10 ** ((lufs - loudness.brief(x)) / 20)


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class InAFolder(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory(prefix='sfx_folder_')
        self.addCleanup(held.cleanup)
        self.top = Path(held.name)
        self.sounds = self.top / 'game' / 'sounds'

    def there(self, name, x, rate=RATE, bits=16, loop=None):
        path = self.sounds / name
        path.parent.mkdir(parents=True, exist_ok=True)
        wav.write(path, x, rate=rate, bits=bits, loop=loop)
        return path

    def new(self, name, x=None, ext='.wav', **row):
        made = {'made': 'recipe', 'recipe': 'retro.coin', 'asked': 'retro.coin', 'values': {}, 'seconds': 0.3, 'gain_db': 0.0}
        return {'name': name, 'ext': ext, 'data': wav.encode(tone() if x is None else x, bits=16), 'row': dict(made, **row)}

    def files(self):
        return sorted(p.relative_to(self.top).as_posix() for p in self.top.rglob('*') if p.is_file())


class Reading(InAFolder):
    def test_new_sounds_follow_the_usual_level_and_format(self):
        for i, lufs in enumerate((-22, -20, -14)):
            self.there(f's{i}.wav', at(tone(rate=RATE), lufs), rate=RATE)
        here = folder.Folder(self.sounds)
        self.assertAlmostEqual(here.hits['level'], -20, delta=0.1)
        self.assertEqual((here.hits['rate'], here.hits['channels'], here.hits['bits'], here.hits['ext']), (RATE, 1, 16, '.wav'))
        self.assertEqual(here.hits['count'], 3)

    def test_rate_channels_and_bits_are_those_of_most(self):
        for i in range(3):
            self.there(f'a{i}.wav', np.repeat(tone(rate=22050), 2, axis=1), rate=22050, bits=24)
        self.there('b.wav', tone())
        here = folder.Folder(self.sounds)
        self.assertEqual((here.hits['rate'], here.hits['channels'], here.hits['bits']), (22050, 2, 24))

    def test_a_loop_is_read_apart_from_the_one_shots(self):
        """An engine of two seconds goes round; a crash of eight does not. By their length alone the engine set the level of every coin."""
        self.there('coin.wav', at(tone(), -20))
        self.there('crash.wav', at(tone(8.0, fall=1.2), -20))
        self.there('engine.wav', steady(2.0))
        self.there('marked.wav', steady(0.8), loop=(0, int(0.8 * RATE)))
        here = folder.Folder(self.sounds)
        self.assertEqual(here.hits['count'], 2)
        self.assertEqual(here.loops['count'], 2)
        self.assertAlmostEqual(here.hits['level'], -20, delta=0.1)
        self.assertLess(here.loops['level'], -30)
        self.there('distant.wav', steady(22.0, level=0.002) * np.linspace(1, 0.01, 22 * RATE)[:, None])      # a long one is a bed, whatever its ends
        here = folder.Folder(self.sounds)
        self.assertEqual((here.hits['count'], here.loops['count']), (2, 3))

    def test_beds_lie_under_the_one_shots_where_there_are_none_yet(self):
        self.there('coin.wav', at(tone(), -20))
        here = folder.Folder(self.sounds)
        self.assertAlmostEqual(here.loops['level'], -20 - folder.BED_UNDER_DB, delta=0.1)
        self.assertEqual(here.loops['count'], 0)

    def test_music_sets_no_level(self):
        self.there('coin.wav', at(tone(), -20))
        self.there('music/battle.wav', steady(3.0, level=0.5))
        self.there('BossTheme.wav', steady(3.0, level=0.5))
        here = folder.Folder(self.sounds)
        self.assertEqual(here.loops['count'], 0)
        self.assertEqual(here.hits['count'], 1)

    def test_an_empty_folder_has_the_level_of_a_set_made_here(self):
        here = folder.Folder(self.sounds)
        self.assertEqual((here.hits['level'], here.hits['rate'], here.hits['channels'], here.hits['bits'], here.hits['ext'], here.hits['count']),
                         (folder.LEVEL, RATE, 1, 16, '.wav', 0))

    def test_an_empty_folder_beside_others_follows_them(self):
        self.there('ui/click.wav', at(tone(), -23))
        here = folder.Folder(self.sounds / 'weapons')
        self.assertAlmostEqual(here.hits['level'], -23, delta=0.1)
        self.assertEqual(here.followed, self.sounds)

    def test_but_not_a_whole_project(self):
        self.there('click.wav', at(tone(), -23))
        (self.top / 'game' / 'project.godot').write_text('', encoding='utf-8')
        here = folder.Folder(self.top / 'game' / 'new')
        self.assertEqual(here.hits['level'], folder.LEVEL)

    def test_nor_a_folder_that_is_none_of_sounds(self):
        self.there('click.wav', at(tone(), -23))
        self.assertEqual(folder.Folder(self.top / 'game' / 'new').hits['level'], folder.LEVEL)

    def test_a_folder_that_holds_only_what_is_written_again_still_follows_the_one_above(self):
        self.there('click.wav', at(tone(), -23))
        first = folder.Folder(self.sounds / 'new', but=('a',))
        first.put([self.new('a')])
        again = folder.Folder(self.sounds / 'new', but=('a',))
        self.assertEqual(again.hits, first.hits)

    def test_like_names_another_folder(self):
        self.there('coin.wav', at(tone(), -20))
        other = self.top / 'other'
        other.mkdir()
        wav.write(other / 'x.wav', at(tone(rate=44100), -26), rate=44100, bits=16)
        here = folder.Folder(self.sounds, like=other)
        self.assertAlmostEqual(here.hits['level'], -26, delta=0.4)
        self.assertEqual(here.hits['rate'], 44100)
        with self.assertRaises(folder.FolderError):
            folder.Folder(self.sounds, like=self.top / 'nowhere')

    def test_a_broken_file_is_passed_over(self):
        self.there('coin.wav', at(tone(), -20))
        (self.sounds / 'bad.wav').write_bytes(b'RIFF')
        here = folder.Folder(self.sounds)
        self.assertEqual(here.hits['count'], 1)
        self.assertEqual(here.unread, ['bad.wav'])

    def test_a_sound_made_soft_on_purpose_does_not_lower_the_next(self):
        """A hover 9 dB under the rest, then another: read as it stands, the folder's level sank by 9 dB with each."""
        here = folder.Folder(self.sounds)
        here.put([self.new('hover', at(tone(), folder.LEVEL - 9), level=folder.LEVEL, gain_db=-9.0, loop=False)])
        self.assertAlmostEqual(folder.Folder(self.sounds).hits['level'], folder.LEVEL, delta=0.05)

    def test_what_is_about_to_be_written_again_sets_no_level(self):
        self.there('a.wav', at(tone(), -20))
        self.there('b.wav', at(tone(), -30))
        self.assertAlmostEqual(folder.Folder(self.sounds, but=('b',)).hits['level'], -20, delta=0.1)

    def test_the_engine_is_read_from_the_folders_above(self):
        for mark, engine in (('project.godot', 'godot'), ('Game.uproject', 'unreal'), ('default.project.json', 'roblox'), ('package.json', 'web'), ('index.html', 'web')):
            top = self.top / engine / mark.replace('.', '_')
            (top / 'a' / 'b').mkdir(parents=True)
            (top / mark).write_text('{}', encoding='utf-8')
            self.assertEqual(folder.engine_of(top / 'a' / 'b'), engine, mark)
        unity = self.top / 'unity'
        (unity / 'ProjectSettings').mkdir(parents=True)
        (unity / 'Assets' / 'Audio').mkdir(parents=True)
        self.assertEqual(folder.engine_of(unity / 'Assets' / 'Audio'), 'unity')
        self.assertIsNone(folder.engine_of(self.top / 'nothing' / 'here'))


class WhereTheRecordIs(InAFolder):
    """`make ... --into .` in an empty folder left its record in the folder above: whoever came back to the work did not find it."""

    def put(self, folder_, *names):
        here = folder.Folder(folder_)
        here.put([self.new(name, tone(), loop=False) for name in names])
        return here

    def run_from(self, place):
        before = os.getcwd()
        os.chdir(place)
        self.addCleanup(os.chdir, before)

    def test_the_folder_one_works_in_holds_its_own(self):
        work, marked = self.top / 'work', folder._is_project
        work.mkdir()
        self.run_from(work)
        with mock.patch.object(folder, '_is_project', lambda at: self.top in (at, *at.parents) and marked(at)):       # the tests' own temporary folder may lie in a project
            self.put('.', 'coin')
            self.put('sounds', 'jump')
        self.assertEqual(sorted(p.name for p in work.iterdir() if p.suffix == '.json'), ['origin.json'])
        self.assertEqual([p.name for p in self.top.iterdir()], ['work'])
        os.chdir(self.top)                                         # and from elsewhere it is found where it is
        self.assertIsNotNone(folder.told(work / 'coin.wav', {}))
        self.put(work, 'door')
        self.assertEqual([p.name for p in self.top.iterdir()], ['work'])

    def test_a_folder_named_by_a_link_has_it_where_it_lies(self):
        """What a link led to had no record there: whom to credit for a sound was forgotten on the way into a game, and what was written through the link was the user's own by its other name."""
        real, link = self.top / 'assets/sounds', self.top / 'game/sounds'
        real.mkdir(parents=True)
        link.parent.mkdir()
        link_dir(link, real)
        self.put(link, 'coin')
        self.put(real, 'jump')
        self.assertEqual([[p.name for p in at.parent.glob('*.json')] for at in (real, link)], [['sounds.origin.json'], []])
        for at in (real, link):
            self.assertEqual([folder.Folder(at).row(f'{name}.wav')['asked'] for name in ('coin', 'jump')], ['retro.coin'] * 2)
            self.assertEqual(folder.Folder(at).put([self.new('coin', tone(hz=300 + len(at.parts[-2])), loop=False)], replace=True)['replaced'], ['coin.wav'])
        (real.parent / 'sounds.origin.json').write_text('{"made_by": "sound-effects 0.6.0"', encoding='utf-8')
        for at in (real, link):
            self.assertRaisesRegex(folder.FolderError, 'cannot be read', folder.readable, at)

    def test_a_folder_moved_away_with_a_link_left_in_its_place_keeps_it(self):
        old, new = self.top / 'game/sounds', self.top / 'assets/sounds'
        self.put(old, 'coin')
        new.parent.mkdir()
        old.rename(new)
        link_dir(old, new)
        here = self.put(old, 'jump')
        self.assertEqual([here.row(f'{name}.wav')['asked'] for name in ('coin', 'jump')], ['retro.coin'] * 2)
        self.assertEqual(here.put([self.new('coin', tone(hz=900), loop=False)], replace=True)['replaced'], ['coin.wav'])
        self.assertEqual(folder.Folder(new).row('jump.wav')['asked'], 'retro.coin')

    def test_in_a_project_it_stays_beside_the_sounds(self):
        sounds = self.top / 'game' / 'sounds'
        sounds.mkdir(parents=True)
        (self.top / 'game' / 'project.godot').write_text('')
        self.run_from(sounds)
        self.put('.', 'coin')
        self.assertTrue((self.top / 'game' / 'sounds.origin.json').is_file())
        self.assertFalse((sounds / 'origin.json').exists())

    def test_one_that_is_beside_already_goes_on(self):
        work = self.top / 'work'
        self.put(work, 'coin')
        self.assertTrue((self.top / 'work.origin.json').is_file())
        self.run_from(work)
        self.put('.', 'jump')
        self.assertFalse((work / 'origin.json').exists())
        self.assertEqual(sorted(json.loads((self.top / 'work.origin.json').read_text(encoding='utf-8'))['sounds']), ['coin.wav', 'jump.wav'])
        self.assertIsNotNone(self.put('.', 'land').row('land.wav'))

    def test_somebody_elses_origin_json_is_left_alone(self):
        sounds = self.top / 'sounds'
        sounds.mkdir()
        (sounds / 'origin.json').write_text('{"country": "FR"}')
        self.put(sounds, 'coin')
        self.assertEqual((sounds / 'origin.json').read_text(), '{"country": "FR"}')
        self.assertTrue((self.top / 'sounds.origin.json').is_file())


class Names(unittest.TestCase):
    def test_names_a_system_would_not_take(self):
        for name in ('', 'a/', '../a', 'a/../b', '/a', 'C:/a', 'a:b', 'a?', 'con', 'ui/NUL', 'a.', 'a ', '.a', 'a\\b', 'x' * 200, 'tab\t', 'a\x7f', 'a\x9bb', 'a\u2028b', 'a\u2029'):
            self.assertTrue(folder.wrong_name(name), repr(name))
        for name in ('coin', 'ui/click', 'Coin Pickup 01', '金幣', 'a.b', 'door-open'):
            self.assertEqual(folder.wrong_name(name), '', repr(name))


class Writing(InAFolder):
    def test_files_go_in_and_the_record_lies_beside_the_folder(self):
        done = folder.Folder(self.sounds).put([self.new('coin', recipe='retro.coin'), self.new('ui/click')])
        self.assertEqual(self.files(), ['game/sounds.origin.json', 'game/sounds/coin.wav', 'game/sounds/ui/click.wav'])
        self.assertEqual(done['new'], ['coin.wav', 'ui/click.wav'])
        rows = json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual(rows['coin.wav']['recipe'], 'retro.coin')
        self.assertEqual(rows['ui/click.wav']['sha256'], digest(self.sounds / 'ui/click.wav'))

    def test_the_record_stays_inside_a_folder_that_is_a_project(self):
        root = self.top / 'game'
        root.mkdir()
        (root / 'index.html').write_text('', encoding='utf-8')
        folder.Folder(root).put([self.new('coin')])
        self.assertTrue((root / 'origin.json').is_file())

    def test_a_folder_inside_one_with_a_record_writes_into_that(self):
        folder.Folder(self.sounds).put([self.new('ui/click')])
        folder.Folder(self.sounds / 'ui').put([self.new('hover')])
        self.assertEqual([f for f in self.files() if f.endswith('.json')], ['game/sounds.origin.json'])
        rows = json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual(sorted(rows), ['ui/click.wav', 'ui/hover.wav'])
        self.assertEqual(folder.Folder(self.sounds / 'ui').row('hover.wav')['made'], 'recipe')

    def test_a_file_that_is_a_link_is_left_as_it_is(self):
        """A sound of the folder that was a link to a candidate made here passed for the candidate: the link went, and the candidate's record told of the new sound."""
        choice, link = self.top / 'choice', self.sounds / 'door.wav'
        made = {'name': 'door', 'ext': '.wav', 'data': b'x', 'row': {'made': 'clip', 'clip': 'x.wav', 'licence': 'CC-BY-4.0', 'author': 'A. Recordist'}}
        folder.Folder(choice).put([made])
        self.sounds.mkdir(parents=True, exist_ok=True)
        with contextlib.ExitStack() as more:
            try:
                os.symlink(choice / 'door.wav', link)
            except OSError:                                # Windows lets few people make them: there it is only said to be one
                link.write_bytes(b'x')
                more.enter_context(mock.patch.object(folder, 'is_link', lambda p: Path(p) == link))
            before = (self.top / 'choice.origin.json').read_bytes()
            for replace in (False, True):
                with self.assertRaisesRegex(folder.Taken, r'door\.wav is a link: it is left as it is'):
                    folder.Folder(self.sounds).put([dict(made, data=b'other')], replace=replace)
        self.assertEqual(((self.top / 'choice.origin.json').read_bytes(), link.read_bytes()), (before, b'x'))

    def test_what_a_folder_links_to_is_not_part_of_it(self):
        self.there('step.wav', tone())
        self.there('../../elsewhere/loud.wav', tone())
        link_dir(self.sounds / 'ui', self.top / 'elsewhere')
        with contextlib.suppress(OSError):                               # Windows lets few accounts link a file
            os.symlink(self.top / 'elsewhere/loud.wav', self.sounds / 'linked.wav')
        self.assertEqual([p.name for p in folder.sounds_in(self.sounds)], ['step.wav'])
        with self.assertRaisesRegex(folder.FolderError, r'ui is a link to another folder: name that one after --into'):
            folder.Folder(self.sounds).put([self.new('coin'), self.new('ui/menu/click')])
        self.assertEqual([p.name for p in sorted((self.top / 'elsewhere').iterdir())], ['loud.wav'])
        self.assertFalse((self.sounds / 'coin.wav').exists())
        self.assertEqual(folder.Folder(self.sounds / 'ui').put([self.new('click')])['new'], ['click.wav'])

    def test_what_lies_in_no_game_lies_in_a_folder_of_this_user_alone(self):
        """A temporary folder that everybody writes into may hold a link, or somebody else's folder, of the name it goes by."""
        shared, home = self.top / 'shared', self.top / 'home'
        shared.mkdir()
        home.mkdir()
        me, look = os.lstat(shared).st_uid, os.lstat

        def as_if(other):
            return lambda path: SimpleNamespace(**{'st_mode': look(path).st_mode, 'st_uid': me, **(other if shared in Path(path).parents else {})})
        with mock.patch.object(folder.tempfile, 'gettempdir', return_value=str(shared)), mock.patch.object(folder.os.path, 'expanduser', return_value=str(home)), \
                mock.patch.object(os, 'getuid', create=True, return_value=me):
            self.assertEqual(folder.own_folder(), shared / f'sfx-skill-{me}')
            for other in ({'st_uid': me + 1}, {'st_mode': stat.S_IFLNK | 0o777}):
                with mock.patch.object(os, 'lstat', side_effect=as_if(other)):
                    self.assertEqual(folder.own_folder(), home / '.sfx-skill')
            with mock.patch.object(os, 'getuid', create=True, return_value=me + 1), self.assertRaisesRegex(folder.FolderError, 'a folder of your own'):
                folder.own_folder()

    def test_the_record_is_read_once_for_any_number_of_files(self):
        folder.Folder(self.sounds).put([self.new('coin')])
        here = folder.Folder(self.sounds)
        with mock.patch.object(folder, '_rows', wraps=folder._rows) as read:
            here.put([self.new(f'hit_{i}') for i in range(5)])
        self.assertEqual(read.call_count, 1)

    def test_what_is_there_is_never_changed(self):
        mine = self.there('Coin.wav', tone(0.2))
        before = digest(mine)
        for name in ('Coin', 'coin', 'COIN'):
            with self.assertRaises(folder.Taken) as caught:
                folder.Folder(self.sounds).put([self.new('jump'), self.new(name)], replace=True)
            self.assertIn('Coin.wav', str(caught.exception))
        self.assertEqual(digest(mine), before)
        self.assertEqual(self.files(), ['game/sounds/Coin.wav'])

    def test_a_file_that_comes_in_between_is_not_written_over(self):
        mine = self.there('coin.wav', tone(0.2))
        before = digest(mine)
        with mock.patch.object(folder.Folder, 'standing', return_value=[]), self.assertRaises(OSError):
            folder.Folder(self.sounds).put([self.new('coin'), self.new('jump')])
        self.assertEqual(digest(mine), before)
        self.assertEqual(self.files(), ['game/sounds/coin.wav'])

    def test_a_name_is_taken_in_any_format_and_spelling(self):
        (self.sounds).mkdir(parents=True)
        (self.sounds / 'jump.ogg').write_bytes(b'OggS')
        (self.sounds / unicodedata.normalize('NFD', 'café.wav')).write_bytes(b'RIFF')
        for name in ('jump', unicodedata.normalize('NFC', 'café')):
            with self.assertRaises(folder.Taken):
                folder.Folder(self.sounds).put([self.new(name)])
        with self.assertRaises(folder.FolderError):
            folder.Folder(self.sounds).put([self.new('Land'), self.new('land')])

    def test_the_same_again_is_done_already(self):
        here = folder.Folder(self.sounds)
        here.put([self.new('coin')])
        (self.top / 'game/sounds.origin.json').rename(self.top / 'gone.json')       # stopped before its record was written
        done = folder.Folder(self.sounds).put([self.new('coin'), self.new('jump', tone(0.2))])
        self.assertEqual((done['same'], done['new']), (['coin.wav'], ['jump.wav']))
        rows = json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual(sorted(rows), ['coin.wav', 'jump.wav'])

    def test_its_own_unchanged_file_is_replaced_when_asked_and_keeps_its_story(self):
        folder.Folder(self.sounds).put([self.new('coin', recipe='retro.coin', values={'base_hz': 1000})])
        higher = self.new('coin', tone(hz=900), recipe='retro.coin', values={'base_hz': 1100})
        with self.assertRaises(folder.Taken) as caught:
            folder.Folder(self.sounds).put([higher])
        self.assertIn('--replace', str(caught.exception))
        self.assertIn('retro.coin', str(caught.exception))
        done = folder.Folder(self.sounds).put([higher], replace=True)
        self.assertEqual(done['replaced'], ['coin.wav'])
        self.assertEqual((self.sounds / 'coin.wav').read_bytes(), higher['data'])
        row = folder.Folder(self.sounds).row('coin.wav')
        self.assertEqual(row['values'], {'base_hz': 1100})
        self.assertEqual(row['before'][0]['values'], {'base_hz': 1000})

    def test_one_that_somebody_changed_is_not(self):
        folder.Folder(self.sounds).put([self.new('coin')])
        wav.write(self.sounds / 'coin.wav', tone(0.5), bits=16)
        before = digest(self.sounds / 'coin.wav')
        with self.assertRaises(folder.Taken) as caught:
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900))], replace=True)
        self.assertIn('changed', str(caught.exception))
        self.assertEqual(digest(self.sounds / 'coin.wav'), before)

    def test_a_fault_half_way_takes_everything_back(self):
        """A disk that fills, a file another program holds: a set half in, with no record of which half, is worse than none."""
        folder.Folder(self.sounds).put([self.new('coin')])
        before = {f: digest(self.top / f) for f in self.files()}
        settle, calls = folder._settle, []

        def failing(*args):
            calls.append(args)
            if len(calls) == 3:
                raise OSError(28, 'No space left on device')
            return settle(*args)
        with mock.patch.object(folder, '_settle', failing), self.assertRaises(OSError):
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900)), self.new('new/a'), self.new('b')], replace=True)
        self.assertEqual({f: digest(self.top / f) for f in self.files()}, before)
        self.assertFalse((self.sounds / 'new').exists())

    def test_a_record_that_cannot_be_written_takes_everything_back(self):
        with self.full_after(0), self.assertRaises(OSError):
            folder.Folder(self.sounds).put([self.new('a'), self.new('b')])
        self.assertEqual(self.files(), [])

    def full_after(self, records):
        """A disk with room for the sounds and for that many of their records."""
        write, written = Path.write_bytes, []

        def writing(path, data):
            if len(written) == records:
                raise OSError(28, 'No space left on device')
            written.append(path)
            return write(path, data)
        return mock.patch.object(Path, 'write_bytes', writing)

    def test_of_two_records_none_is_changed_when_one_cannot_be_written(self):
        """The first said that its sounds were new ones, which had been taken back: from then on they were somebody's changes, and stayed as they were."""
        folder.Folder(self.sounds / 'ui').put([self.new('a')])
        folder.Folder(self.sounds).put([self.new('coin')])
        before = {f: digest(self.top / f) for f in self.files()}
        self.assertEqual([f for f in before if f.endswith('.json')], ['game/sounds.origin.json', 'game/sounds/ui.origin.json'])
        for names in (('coin', 'ui/a'), ('ui/a', 'coin')):
            with self.full_after(1), self.assertRaises(OSError):
                folder.Folder(self.sounds).put([self.new(name, tone(hz=900)) for name in names], replace=True)
            self.assertEqual({f: digest(self.top / f) for f in self.files()}, before)

    def test_of_two_records_the_first_goes_back_when_the_second_is_held(self):
        """Another program had the second one open: the sounds were taken back, and the first record went on telling of the new ones, by somebody else's name."""
        (game := self.top / 'game').mkdir()
        folder.Folder(self.sounds / 'ui').put([self.new('a', clip='oak/a', licence='CC-BY-4.0', author='Alice')])
        for first in (False, True):                        # the outer folder has no record yet, and has one
            if first:
                folder.Folder(self.sounds).put([self.new('coin', clip='oak/coin', licence='CC-BY-4.0', author='Bob')])
            before, replace = {f: digest(self.top / f) for f in self.files()}, os.replace
            for names in (('coin', 'ui/a'), ('ui/a', 'coin')):
                for held in (game / 'sounds.origin.json', self.sounds / 'ui.origin.json'):

                    def held_open(tmp, to):
                        if os.path.realpath(to) == os.path.realpath(held):                                          # a temporary folder may go by two names
                            raise PermissionError(13, 'The process cannot access the file')
                        return replace(tmp, to)
                    with self.subTest(f'{names} {held.name} {first}'), mock.patch.object(folder.os, 'replace', held_open), mock.patch.object(folder, 'TRIES', 1), self.assertRaises(PermissionError):
                        folder.Folder(self.sounds).put([self.new(name, tone(hz=900), clip='oak/new', licence='CC-BY-4.0', author='Cas') for name in names], replace=True)
                    self.assertEqual({f: digest(self.top / f) for f in self.files()}, before)

    def test_a_record_that_cannot_go_back_is_named(self):
        folder.Folder(self.sounds / 'ui').put([self.new('a')])
        folder.Folder(self.sounds).put([self.new('coin')])
        first, second, replace, asked = os.path.realpath(self.top / 'game/sounds.origin.json'), os.path.realpath(self.sounds / 'ui.origin.json'), os.replace, []
        for stop in (PermissionError(13, 'held'), KeyboardInterrupt()):
            asked.clear()

            def held_open(tmp, to):
                asked.append(os.path.realpath(to))
                if asked[-1] == second:
                    raise stop
                if asked.count(first) > 1:                 # it went to its place, and is held when it is to go back
                    raise PermissionError(13, 'held')
                return replace(tmp, to)
            with self.subTest(type(stop).__name__), mock.patch.object(folder.os, 'replace', held_open), mock.patch.object(folder, 'TRIES', 1), self.assertRaises(folder.FolderError) as said:
                folder.Folder(self.sounds).put([self.new('coin', tone(hz=900)), self.new('ui/a', tone(hz=900))], replace=True)
            self.assertIn('sounds.origin.json', str(said.exception))
            self.assertNotIn('ui.origin.json', str(said.exception))
            kept = self.top / 'game' / next(word for word in str(said.exception).split() if word.endswith('.tmp'))
            self.assertEqual(json.loads(kept.read_text(encoding='utf-8'))['sounds']['coin.wav']['sha256'], digest(self.sounds / 'coin.wav'))
            replace(kept, first)
            self.assertEqual(self.files(), ['game/sounds.origin.json', 'game/sounds/coin.wav', 'game/sounds/ui.origin.json', 'game/sounds/ui/a.wav'])

    def test_what_somebody_saves_in_the_last_moment_is_kept(self):
        """An editor saved the sound while the new one was being written, after the old one had been looked at: what it had saved was gone."""
        folder.Folder(self.sounds).put([self.new('zap'), self.new('coin')])
        theirs, made = tone(0.5, hz=700), folder.Folder._made

        def meanwhile(here, at):
            wav.write(self.sounds / 'zap.wav', theirs, bits=16)
            return made(here, at)
        coin = digest(self.sounds / 'coin.wav')
        with mock.patch.object(folder.Folder, '_made', meanwhile), self.assertRaises(folder.Taken) as caught:
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900)), self.new('zap', tone(hz=900)), self.new('b')], replace=True)
        self.assertIn('zap.wav was changed', str(caught.exception))
        self.assertEqual(len(wav.read(self.sounds / 'zap.wav')[0]), len(theirs))
        self.assertEqual(digest(self.sounds / 'coin.wav'), coin)
        self.assertEqual([f for f in self.files() if 'tmp' in f or f.endswith('b.wav')], [])

    def test_what_somebody_saves_while_it_is_taken_back_is_kept(self):
        """A record that another program held open: the sounds were taken back, and with them one that had been saved over in between."""
        folder.Folder(self.sounds).put([self.new('old')])
        theirs, replace = tone(0.5, hz=700), os.replace

        def held_open(tmp, at_):
            if not str(at_).endswith('origin.json'):
                return replace(tmp, at_)
            for name in ('new', 'old'):
                wav.write(self.sounds / f'{name}.wav', theirs, bits=16)
            raise PermissionError(13, 'The process cannot access the file')
        with mock.patch.object(folder.os, 'replace', held_open), self.assertRaises(PermissionError):
            folder.Folder(self.sounds).put([self.new('a'), self.new('new'), self.new('old', tone(hz=900))], replace=True)
        for name in ('new', 'old'):
            self.assertEqual(len(wav.read(self.sounds / f'{name}.wav')[0]), len(theirs), name)
        self.assertEqual(self.files(), ['game/sounds.origin.json', 'game/sounds/new.wav', 'game/sounds/old.wav'])

    def test_what_somebody_saves_just_before_it_would_be_taken_away_is_kept(self):
        """The new sound was still the one just written when it was looked at, and an editor's by the time it was taken back."""
        here, theirs, away, written = self.sounds / 'new.wav', tone(0.5, hz=700), folder._own_away, []

        def meanwhile(path):
            if not written and Path(path).suffix in ('.wav', '.tmp') and Path(path).is_file() and hashlib.sha256(Path(path).read_bytes()).hexdigest() == ours:
                written.append(path)
                wav.write(here, theirs, bits=16)
            away(path)
        made = self.new('new')
        ours = hashlib.sha256(made['data']).hexdigest()
        with mock.patch.object(folder, '_own_away', meanwhile), mock.patch.object(folder.os, 'replace', side_effect=PermissionError(13, 'held')), self.assertRaises(PermissionError):
            folder.Folder(self.sounds).put([made])
        self.assertTrue(written)
        self.assertEqual(len(wav.read(here)[0]), len(theirs))
        self.assertEqual(self.files(), ['game/sounds/new.wav'])

    def test_a_new_sound_that_is_held_for_a_moment_is_waited_for_when_it_goes_away_again(self):
        """A virus scanner looks into every new file: what it had open just then was to be left there."""
        folder.Folder(self.sounds).put([self.new('coin')])
        before, read, held = {f: digest(self.top / f) for f in self.files()}, Path.read_bytes, {}

        def scanned(path):                                 # twice at its place, and twice by the name it goes away by
            if held.get(path.suffix) and path.parent == self.sounds:
                held[path.suffix] -= 1
                raise PermissionError(13, 'The process cannot access the file')
            return read(path)

        def no_record(*_):
            held.update({'.wav': 2, '.tmp': 2})
            raise OSError(28, 'No space left on device')
        with (mock.patch.object(Path, 'read_bytes', scanned), mock.patch.object(os, 'replace', no_record), mock.patch.object(folder, 'TRIES', 3), mock.patch.object(folder, 'WAIT_S', 0),
              self.assertRaisesRegex(OSError, 'No space left')):
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900))], replace=True)
        self.assertEqual(held, {'.wav': 0, '.tmp': 0})
        self.assertEqual({f: digest(self.top / f) for f in self.files()}, before)

    def test_what_somebody_saves_between_two_looks_at_it_goes_back(self):
        folder.Folder(self.sounds).put([self.new('coin')])
        theirs, rename, stopped = tone(0.5, hz=700), os.rename, []

        def no_record(*_):
            stopped.append(1)
            raise PermissionError(13, 'The process cannot access the file')

        def meanwhile(old, new):
            if stopped and Path(old).name == 'coin.wav':   # it was ours when it was looked at
                wav.write(self.sounds / 'coin.wav', theirs, bits=16)
            return rename(old, new)
        with mock.patch.object(os, 'replace', no_record), mock.patch.object(os, 'rename', meanwhile), mock.patch.object(folder, 'TRIES', 1), self.assertRaises(PermissionError):
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900))], replace=True)
        self.assertEqual(len(wav.read(self.sounds / 'coin.wav')[0]), len(theirs))
        self.assertEqual(self.files(), ['game/sounds.origin.json', 'game/sounds/coin.wav'])

    def test_a_disk_that_fills_up_while_a_file_is_copied_to_its_place_loses_nothing(self):
        """Where a file system has no hard links: half the new sound stood there, was taken for one that somebody had saved, and the old one was gone."""
        folder.Folder(self.sounds).put([self.new('coin')])
        before = {f: digest(self.top / f) for f in self.files()}

        class System:
            name = 'posix'

            def __getattr__(self, what):
                return getattr(os, what)

            def link(self, *_):
                raise OSError(1, 'Operation not permitted')

        class Full:
            def __init__(self, path):
                self.file = open(path, 'xb')

            def __enter__(self):
                return self

            def __exit__(self, *_):
                self.file.close()

            def write(self, data):
                self.file.write(data[:len(data) // 2])
                raise OSError(28, 'No space left on device')

        def opened(path, mode='r', *given, **named):
            return Full(path) if mode == 'xb' and Path(path).suffix == '.wav' else open(path, mode, *given, **named)
        with mock.patch.object(folder, 'os', System()), mock.patch.object(folder, 'open', opened, create=True), self.assertRaises(OSError):
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900))], replace=True)
        self.assertEqual({f: digest(self.top / f) for f in self.files()}, before)

    def test_a_place_that_is_taken_while_it_is_written_keeps_what_took_it(self):
        folder.Folder(self.sounds).put([self.new('coin')])
        theirs, settle = tone(0.5, hz=700), folder._settle

        def meanwhile(tmp, target):
            if not target.exists():
                wav.write(target, theirs, bits=16)
            return settle(tmp, target)
        with mock.patch.object(folder, '_settle', meanwhile), self.assertRaises(FileExistsError):
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900))], replace=True)
        self.assertEqual(len(wav.read(self.sounds / 'coin.wav')[0]), len(theirs))
        self.assertEqual(self.files(), ['game/sounds.origin.json', 'game/sounds/coin.wav'])

    def test_one_that_cannot_be_put_back_keeps_no_other_from_it(self):
        folder.Folder(self.sounds).put([self.new('a'), self.new('b')])
        first, settle, rename, calls = {n: digest(self.sounds / n) for n in ('a.wav', 'b.wav')}, folder._settle, os.rename, []

        def held(tmp, target):
            calls.append(target.name)
            if len(calls) == 3:                            # the last of them was not to be had, ...
                raise OSError(28, 'No space left on device')
            if len(calls) == 4:                            # ... and the one before it is held by another program when it goes back, ...
                raise PermissionError(13, 'The process cannot access the file')
            return settle(tmp, target)

        def by_name(old, new):
            if len(calls) == 4 and Path(new).name == 'b.wav':                                    # ... under whatever name it stands
                raise PermissionError(13, 'The process cannot access the file')
            return rename(old, new)
        with mock.patch.object(folder, '_settle', held), mock.patch.object(os, 'rename', by_name), self.assertRaises(folder.Left) as left:
            folder.Folder(self.sounds).put([self.new('a', tone(hz=900)), self.new('b', tone(hz=900)), self.new('c')], replace=True)
        self.assertEqual(calls, ['a.wav', 'b.wav', 'c.wav', 'b.wav', 'a.wav'])
        self.assertEqual(digest(self.sounds / 'a.wav'), first['a.wav'])
        self.assertRegex(str(left.exception), r'No space left on device; b\.wav could not be put back: \.\w+\.tmp beside it is how it was, so put that in its place$')
        self.assertEqual(digest(self.sounds / re.search(r'\.\w+\.tmp', str(left.exception))[0]), first['b.wav'])

    def test_a_new_sound_that_cannot_be_taken_back_is_named(self):
        """The game's engine was reading in the new sound and held it: it stayed, the one it had replaced was gone, and the record told of that one without a word."""
        folder.Folder(self.sounds).put([self.new('coin'), self.new('zap')])
        before, rename, stopped = {f: digest(self.top / f) for f in self.files()}, os.rename, []

        def no_record(*_):
            stopped.append(1)
            raise PermissionError(13, 'The process cannot access the file')

        def held(old, new):
            if stopped and Path(old).name in ('coin.wav', 'new.wav'):
                raise PermissionError(13, 'The process cannot access the file')
            return rename(old, new)
        with mock.patch.object(os, 'replace', no_record), mock.patch.object(os, 'rename', held), mock.patch.object(folder, 'TRIES', 1), self.assertRaises(folder.Left) as left:
            folder.Folder(self.sounds).put([self.new('coin', tone(hz=900)), self.new('zap', tone(hz=900)), self.new('new')], replace=True)
        said, kept = str(left.exception), 'game/sounds/' + re.search(r'\.\w+\.tmp', str(left.exception))[0]
        self.assertRegex(said, r'; new\.wav is there already and could not be taken away again; coin\.wav is the new one already and could not be taken back: \.\w+\.tmp beside it is how it '
                               r'was, so put that in its place$')
        now = {f: digest(self.top / f) for f in self.files()}
        self.assertEqual(now.pop(kept), before['game/sounds/coin.wav'])
        self.assertEqual((now.pop('game/sounds/new.wav'), now.pop('game/sounds/coin.wav')), (hashlib.sha256(self.new('new')['data']).hexdigest(), hashlib.sha256(self.new('coin', tone(hz=900))['data']).hexdigest()))
        self.assertEqual(now, {f: v for f, v in before.items() if not f.endswith('coin.wav')})

    def test_a_command_stopped_or_refused_at_any_step_has_done_it_all_or_nothing(self):
        """Stopped just after a sound had come to its place, and before that was noted down: it stayed, and the one before it was taken for somebody's later one and thrown away."""
        steps = ('rename', 'replace', 'link', 'unlink')

        class System:
            """The os module, where the n-th step on the disk is refused, or the command is stopped as soon as it is done."""
            def __init__(self, name, n, error):
                self.name, self.left, self.error = name, n, error

            def __getattr__(self, what):
                real = getattr(os, what)

                def step(*given):
                    self.left -= 1
                    if not self.left and self.error is not KeyboardInterrupt:
                        raise self.error(28, 'No space left on device')
                    out = real(*given)
                    if not self.left:
                        raise KeyboardInterrupt
                    return out
                return step if what in steps else real

        def files(game):
            return {p.relative_to(game).as_posix(): digest(p) for p in game.rglob('*') if p.is_file() and p.suffix != '.tmp'}
        folder.Folder(self.sounds / 'ui').put([self.new('a')])
        folder.Folder(self.sounds).put([self.new('coin')])
        before, new, seen = files(self.sounds.parent), [self.new(at, tone(hz=900)) for at in ('coin', 'ui/a', 'z')], set()
        for name, error in ((name, error) for name in sorted({os.name, 'posix'}) for error in (KeyboardInterrupt, OSError)):
            for n in range(1, 40):
                game, system = self.top / f'{name}{n}{error.__name__}', System(name, n, error)
                shutil.copytree(self.sounds.parent, game)
                with mock.patch.object(folder, 'os', system), contextlib.suppress(KeyboardInterrupt, OSError):
                    folder.Folder(game / 'sounds').put(new, replace=True)
                after, rows = files(game), {f'{inside}/{at}': row['sha256'] for inside in ('sounds', 'sounds/ui')
                                            for at, row in json.loads((game / f'{inside}.origin.json').read_text(encoding='utf-8'))['sounds'].items()}
                with self.subTest(f'{name}, step {n}, {error.__name__}'):
                    self.assertEqual({k: v for k, v in after.items() if k.endswith('.wav')}, rows)
                    self.assertTrue(after == before or len(rows) == 3, sorted(after))
                seen.add(after == before)
                if system.left > 0:                        # it was through before it could be stopped
                    break
        self.assertEqual(seen, {True, False})

    def test_whoever_was_ever_credited_for_a_file_stays_credited(self):
        def by(who):
            return {'clip': f'{who}.wav', 'licence': 'CC-BY-4.0', 'author': who}
        said = folder._said_again({'made': 'clip', **by('a'), 'also': [by('b')]}, {'made': 'clip', **by('c'), 'also': [by('d'), by('b')]}, False)
        self.assertEqual([(r['author'], r['file']) for r in folder.owed(said)], [('c', 'c'), ('d', 'd'), ('b', 'b'), ('a', 'a')])
        odd = folder._said_again({'made': 'clip', 'also': 'somebody'}, {'made': 'clip', **by('c'), 'also': 3}, False)
        self.assertEqual([r['author'] for r in folder.owed(odd)], ['c'])

    def test_a_record_somebody_edited_does_not_stop_the_reading_of_who_is_owed(self):
        row = {'clip': 'pack/knock', 'licence': 'CC-BY-4.0', 'author': 'A. Recordist'}
        for odd in ({'parts': None}, {'parts': [None, row], 'origin': 'x'}, {'parts': row}, {'origin': row}):
            self.assertEqual([one['author'] for one in folder.owed(odd)], ['A. Recordist'] if odd in ({'parts': [None, row], 'origin': 'x'}, {'origin': row}) else [])
        for odd in ({'licence': ['CC-BY-4.0'], 'clip': None}, {'licence': 'CC-BY-4.0', 'author': {'name': 'A'}, 'clip': 5, 'page': None}):
            self.assertIn('by ', licences.credit(*folder.owed(odd)))
            self.assertEqual({type(v) for one in folder.owed(odd) for v in one.values()}, {str})

    def test_a_list_whose_names_are_no_names_cannot_be_read(self):
        out = helpers.scratch('folder_no_names') / 'out'
        (out / 'sfx').mkdir(parents=True)
        wav.write(out / 'sfx/knock.wav', np.zeros((64, 1)), bits=16)
        for name in (5, 0.5, ['sfx/knock.wav'], True):
            (out / 'manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'recordings': [], 'sounds': [{'id': 'knock', 'files': [{'path': name}]}]}), encoding='utf-8')
            with self.subTest(name), self.assertRaisesRegex(folder.FolderError, r'manifest\.json cannot be read'):
                folder.rendered(out / 'sfx/knock.wav', {}, strict=True)

    def test_two_names_that_differ_in_capitals_are_two_files_of_an_export(self):
        """On a disk that tells them apart Door.wav was credited to whoever had door.wav, which came later in the list."""
        out = self.top / 'export'
        listed = {'sfx/Door.wav': 'Alice', 'sfx/door.wav': 'Bob', 'sfx/Knock.wav': 'Cas'}
        (out / 'sfx').mkdir(parents=True)
        for name in ('manifest.json', 'resolved.json'):
            rows = [{'id': f's{i}', 'files' if name == 'manifest.json' else 'variants': [{'path' if name == 'manifest.json' else 'file': path, 'recordings': [f'oak/{who}']}]}
                    for i, (path, who) in enumerate(listed.items())]
            (out / name).write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'sounds': rows, 'recordings': [
                {'library': 'oak', 'file': who, 'licence': 'CC-BY-4.0', 'author': who} for who in listed.values()]}), encoding='utf-8')
            with self.subTest(name):
                for path, who in listed.items():
                    self.assertEqual([one['author'] for one in folder.answer(out / path, lambda: b'', {}, {})['owed']], [who], path)
                self.assertEqual([one['author'] for one in folder.answer(out / 'sfx/knock.wav', lambda: b'', {}, {})['owed']], ['Cas'])       # that name is no other file's: this one, called otherwise since
            (out / name).unlink()

    def test_a_sound_is_known_by_what_it_is_where_its_name_says_nothing(self):
        for name in ('game/sounds', 'game/music'):
            (self.top / name).mkdir(parents=True)
        path, blob = self.top / 'game/music/gate.wav', wav.encode(tone(0.3), bits=16)
        path.write_bytes(blob)
        by = {'made': 'clip', 'clip': 'oak/knock', 'licence': 'CC-BY-4.0', 'author': 'Ann', 'sha256': hashlib.sha256(blob).hexdigest()}
        free, record = {'made': 'clip', 'clip': 'x.wav', 'sha256': by['sha256']}, self.top / 'game/sounds.origin.json'

        def known(**rows):
            read, real = {}, folder._rows
            record.write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'sounds': {f'{name}.wav': row for name, row in rows.items()}}), encoding='utf-8')

            def once_whole(record):                                                     # a page reads several files at a time, and one must not find what another has half read
                self.assertFalse([k for k in read if isinstance(k, tuple) and k[0] == record.parent])
                return real(record)
            with mock.patch.object(folder, '_rows', once_whole):
                return folder.known(path, path.read_bytes, read)
        for rows in ({'a': by, 'b': free}, {'a': free, 'b': by}):                       # of two that are the same sound the one that credits somebody
            self.assertEqual(known(**rows), (by, {}, True))
        self.assertEqual(known(a={k: v for k, v in by.items() if k != 'sha256'}), (None, {}, True))        # one that lost its sum tells of no other file
        self.assertEqual(known(a=dict(by, sha256='0' * 64)), (None, {}, True))
        there = dict(by, author='Ben', sha256='0' * 64)                                   # its name says one thing, and its sound another
        (self.top / 'game/music.origin.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'sounds': {'gate.wav': there}}), encoding='utf-8')
        self.assertEqual(known(a=by), (by, {}, True))
        self.assertEqual(known(a=dict(by, sha256='1' * 64)), (there, {}, False))
        self.assertEqual(known(a=dict(there, before=[dict(there, sha256='1' * 64), by])), (by, {}, True))            # as it was before it was made anew: somebody put it back
        self.assertEqual(known(a=dict(there, before=['x', dict(by, gain_db='loud')])), (there, {}, False))           # of what is not as it was written nothing is taken
        (self.top / 'game/music.origin.json').unlink()
        for text in ('{', '{"made_by": "somebody else", "sounds": {}}', ''):            # another folder's that cannot be read, or somebody else's, is no reason to stop
            record.write_text(text, encoding='utf-8')
            with self.subTest(text):
                self.assertEqual(folder.known(path, path.read_bytes, {}, strict=True), (None, {}, True))

    def test_only_what_it_wrote_itself_is_taken_away(self):
        """The one place in the skill that deletes is given its own drafts, files it has just written, which are to be taken back, and the folders it made for them:
        nothing else that lies there, whether all goes well or not."""
        self.there('song.wav', tone(0.4))
        folder.Folder(self.sounds).put([self.new('coin'), self.new('jump', tone(0.2))])
        away, settle = folder._own_away, folder._settle
        for full in (False, True):
            there, given, written, sounds = {p: digest(p) for p in self.sounds.rglob('*.wav')}, [], [], set()

            def seen(path):
                given.append(Path(path))
                if Path(path).is_file() and Path(path).read_bytes()[:4] == b'RIFF':
                    # on Linux and macOS a file is linked to its place, and its draft's name goes: that file still stands there
                    sounds.update({digest(path)} - {digest(p) for p in self.sounds.rglob('*.wav') if p != Path(path)})
                return away(path)

            def settled(tmp, target):
                if full and target.name == 'b.wav':
                    raise OSError(28, 'No space left on device')
                written.append(target)
                return settle(tmp, target)
            hz = 700 if full else 900
            files = [self.new('coin', tone(hz=hz)), self.new(f'fx{hz}/a', tone(hz=hz)), self.new('b', tone(hz=hz))]
            with mock.patch.object(folder, '_own_away', seen), mock.patch.object(folder, '_settle', settled), contextlib.suppress(OSError):
                folder.Folder(self.sounds).put(files, replace=True)
            others = [p for p in given if p.suffix != '.tmp']
            self.assertGreater(len(given), len(others))
            self.assertEqual(others, [self.sounds / f'fx{hz}'] if full else [])
            self.assertEqual({p.name for p in written}, {'coin.wav', 'a.wav'} if full else {'coin.wav', 'a.wav', 'b.wav'})
            new = {hashlib.sha256(f['data']).hexdigest() for f in files}
            self.assertEqual(sounds, new if full else {there[self.sounds / 'coin.wav']})
            for path, was in there.items():
                self.assertEqual(digest(path) == was, full or path.name != 'coin.wav', path)

    def test_nothing_temporary_is_left(self):
        folder.Folder(self.sounds).put([self.new('a'), self.new('b')])
        self.assertFalse([f for f in self.files() if '.tmp' in f or '/.' in f])

    def test_a_record_it_cannot_read_is_left_alone(self):
        self.sounds.mkdir(parents=True)
        record = self.top / 'game/sounds.origin.json'
        for text in ('<<<<<<< HEAD\n{', '{"made_by": "another tool"}', '[]', '{"made_by": "sound-effects 0.6.0", "sounds": {"a\\nTo do next": {"level": "x"}}}'):
            record.write_text(text, encoding='utf-8')
            with self.assertRaises(folder.FolderError) as told:
                folder.Folder(self.sounds).put([self.new('a')])
            self.assertEqual(len(str(told.exception).splitlines()), 1)                          # whatever the names in it hold
            self.assertEqual(record.read_text(encoding='utf-8'), text)
            self.assertFalse((self.sounds / 'a.wav').exists())

    def test_a_file_that_another_program_holds_for_a_moment_is_waited_for(self):
        """Windows neither renames nor replaces a file that a virus scanner, an engine's import or another command has open just then, nor opens one that is being replaced."""
        folder.Folder(self.sounds).put([self.new('coin')])
        for tries, times in ((3, 2), (3, 3)):
            refused = {}

            def held(do):
                def tried(*given, **named):
                    refused[do] = refused.get(do, 0) + os.path.lexists(given[0])            # nobody holds what is not there
                    if os.path.lexists(given[0]) and refused[do] <= times:
                        raise PermissionError(13, 'used by another program')
                    return do(*given, **named)
                return tried
            before = sorted(self.files())
            with mock.patch.object(folder, 'TRIES', tries), mock.patch.object(folder.time, 'sleep') as waited, mock.patch.object(folder.os, 'replace', held(os.replace)), \
                    mock.patch.object(folder.os, 'rename', held(os.rename)), mock.patch.object(folder.os, 'unlink', held(os.unlink)), \
                    mock.patch.object(folder.Path, 'read_text', held(Path.read_text)):
                if times < tries:
                    done = folder.Folder(self.sounds).put([self.new('coin', tone(level=0.2)), self.new('jump')], replace=True)
                    self.assertEqual((done['replaced'], done['new']), (['coin.wav'], ['jump.wav']))
                    self.assertGreaterEqual(waited.call_count, 8)
                    self.assertFalse([f for f in self.files() if f.endswith('.tmp')])
                else:
                    with self.assertRaisesRegex(PermissionError, 'used by another program'):
                        folder.Folder(self.sounds).put([self.new('beep')])
            if times == tries:
                self.assertEqual(sorted(self.files()), before)
        rows = json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual({name: row['sha256'] for name, row in rows.items()}, {name: digest(self.sounds / name) for name in ('coin.wav', 'jump.wav')})

    def test_two_at_once_lose_no_row(self):
        import threading
        errors = []

        def one(name):
            try:
                folder.Folder(self.sounds).put([self.new(name)])
            except Exception as error:                       # noqa: BLE001 - reported below
                errors.append(error)
        threads = [threading.Thread(target=one, args=(f's{i}',)) for i in range(6)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.assertEqual(len(json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']), 6)


class Finished(unittest.TestCase):
    form = {'level': -18.0, 'rate': RATE, 'channels': 1, 'bits': 16, 'ext': '.wav'}

    def test_a_file_is_measured_as_it_was_written(self):
        for rate in (48000, 44100, 22050):
            data, m = folder.finished(tone(level=0.3), dict(self.form, rate=rate), -20.0)
            x, info = wav.decode(data)
            self.assertEqual((info['rate'], info['channels'], info['bits']), (rate, 1, 16))
            self.assertAlmostEqual(m['lufs'], -20.0, delta=0.2)
            self.assertAlmostEqual(m['seconds'], 0.3, delta=0.001)
            self.assertLessEqual(m['peak'], -0.9)

    def test_a_loop_is_marked_and_stays_a_circle(self):
        x = np.roll(steady(2.0), -133, axis=0)             # it starts at the top of its wave: read as if silence lay round it, the join would be a step
        data, m = folder.finished(x, dict(self.form, rate=44100), -30.0, loop=True)
        with tempfile.TemporaryDirectory(prefix='sfx_loop_') as held:
            path = Path(held) / 'l.wav'
            path.write_bytes(data)
            self.assertEqual(wav.info(path)['loops'], [(0, 88200)])
            y, _ = wav.read(path)
        self.assertLess(abs(float(y[0, 0] - y[-1, 0])), 1.5 * float(np.max(np.abs(np.diff(y[1000:-1000, 0])))))
        self.assertTrue(m['joins'])

    def test_a_rest_at_the_join_is_the_loops_own_and_a_gap_that_came_with_writing_is_not(self):
        t = np.arange(3 * RATE) / RATE
        rests = 0.1 * np.random.default_rng(3).standard_normal(len(t)) * np.where((t > 0.1) & (t < 0.2), 0.1, 1)        # it holds its breath soon after its start
        self.assertTrue(clips.gap(rests[:, None]))
        self.assertTrue(folder._joins(rests[:, None], rests[:, None]))
        hum = 0.2 * np.sin(2 * np.pi * 100 * t)
        padded = hum.copy()
        padded[-400:] = 0                                                # what an encoder leaves at the end of a file
        self.assertTrue(folder._joins(hum[:, None], hum[:, None]))
        self.assertFalse(folder._joins(padded[:, None], hum[:, None]))

    def test_the_dither_in_a_loops_silence_is_no_gap_at_its_join(self):
        """A clock with nothing at all between its ticks: what a file holds there is dither, and its join was said not to be clean."""
        t = (np.arange(int(0.97 * RATE)) / RATE + 0.05) % 0.97 - 0.07                                 # from the tick on, which swells up across the join
        clock = 0.8 * np.sin(2 * np.pi * 900 * t) * np.exp(-np.abs(t) / np.where(t < 0, 0.004, 0.025)) * (t < 0.2)
        _, m = folder.finished(clock[:, None], self.form, -30.0, loop=True)
        self.assertTrue(m['joins'])

    def test_a_record_tells_of_which_clips_nobody_has_said_who_made_them(self):
        nobody, by = {'made': 'clip', 'clip': 'a.wav'}, {'made': 'clip', 'clip': 'pack/b', 'licence': 'CC0-1.0', 'author': 'A. Recordist'}
        made = {'made': 'recipe', 'recipe': 'retro.coin', 'by': 'synthesized by sound-effects 0.6.0'}
        for row, clips_ in ((nobody, ['a.wav']), (dict(nobody, **{'from': 'a friend'}), []), (by, []), (made, []),
                            ({'made': 'clip', 'clip': 'a.wav + pack/b', 'parts': [nobody, by]}, ['a.wav']), ({'made': 'clip', 'clip': 'x', 'parts': [nobody, dict(nobody, clip='c.wav')]}, ['a.wav', 'c.wav']),
                            ({'made': 'clip', 'clip': 'x.wav', 'origin': nobody}, ['a.wav']), ({'made': 'clip', 'clip': 'coin.wav', 'origin': made}, []),
                            ({'made': 'clip', 'clip': 'x.wav', 'origin': {'made': 'clip', 'clip': 'gate.wav', 'parts': [by, nobody]}}, ['a.wav']),
                            (dict(nobody, also=[by]), []), (dict(nobody, author=''), ['a.wav']), (dict(nobody, origin='mine', parts=3), ['a.wav'])):
            self.assertEqual(folder.unsaid(row), clips_, row)

    def test_godot_gets_its_first_frame_again(self):
        data, _ = folder.finished(steady(1.0), self.form, -30.0, loop=True, target='godot')
        x, _ = wav.decode(data)
        self.assertEqual(len(x), RATE + 1)
        self.assertEqual(float(x[0, 0]), float(x[-1, 0]))

    def test_one_channel_for_a_folder_of_one(self):
        both = np.concatenate([tone(), 0.5 * tone(hz=300)], axis=1)
        data, _ = folder.finished(both, self.form, -20.0)
        self.assertEqual(wav.decode(data)[1]['channels'], 1)
        data, _ = folder.finished(both, dict(self.form, channels=2), -20.0)
        self.assertEqual(wav.decode(data)[1]['channels'], 2)

    def test_the_same_twice_is_the_same(self):
        self.assertEqual(folder.finished(tone(), self.form, -20.0)[0], folder.finished(tone(), self.form, -20.0)[0])


if __name__ == '__main__':
    unittest.main()
