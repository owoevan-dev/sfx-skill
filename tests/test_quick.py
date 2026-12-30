"""`sfx.py make` and `sfx.py fit`: sounds straight into a game's folder, as loud and in the form of what is there."""
import contextlib
import hashlib
import io
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import helpers
import sfx
from sfxlib import clips, folder, instruments, loudness, recipes, samples, wav
from sfxlib.cli import quick
from test_clips import hit, hiss, seconds, silence
from test_folder import at, digest, steady, tone
from test_import_safety import link_dir

RATE = 48000


class InAGame(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory(prefix='sfx_quick_')
        self.addCleanup(held.cleanup)
        self.top = Path(held.name)
        self.sounds, self.clips = self.top / 'game' / 'sounds', self.top / 'from_ai'
        self.clips.mkdir()

    def run_it(self, *args, code=0):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            got = sfx.main([str(a) for a in args])
        self.assertEqual(got, code, said.getvalue())
        return said.getvalue()

    def make(self, *sounds, code=0, into=None):
        return self.run_it('make', *sounds, '--into', into or self.sounds, code=code)

    def fit(self, *clips, code=0, into=None):
        return self.run_it('fit', *clips, '--into', into or self.sounds, code=code)

    def clip(self, name, x, rate=RATE):
        path = self.clips / name
        path.parent.mkdir(parents=True, exist_ok=True)
        wav.write(path, x, rate=rate, bits=16)
        return path

    def there(self, name, x, rate=RATE):
        path = self.sounds / name
        path.parent.mkdir(parents=True, exist_ok=True)
        wav.write(path, x, rate=rate, bits=16)
        return path

    def loud(self, name, into=None):
        x, info = wav.read((into or self.sounds) / name)
        return loudness.brief(instruments.resample(np.asarray(x, float), info['rate'], RATE))

    def row(self, name):
        return json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds'][name]

    def help_of(self, command):
        said = io.StringIO()
        with contextlib.redirect_stdout(said), self.assertRaises(SystemExit):
            sfx.main([command, '--help'])
        return said.getvalue()

    def written(self):
        return sorted(p.relative_to(self.sounds).as_posix() for p in self.sounds.rglob('*') if p.is_file()) if self.sounds.is_dir() else []


class Make(InAGame):
    def test_what_could_not_be_taken_back_is_said_and_not_that_nothing_was_written(self):
        self.make('coin=retro.coin')
        with mock.patch.object(folder.Folder, 'put', side_effect=folder.Left('held; coin.wav could not be put back: .0a.tmp beside it is how it was, so put that in its place')):
            said = self.make('coin=retro.coin,base_hz=700', '--replace', code=1)
        self.assertIn('coin.wav could not be put back: .0a.tmp beside it is how it was, so put that in its place', said)
        self.assertNotIn('Nothing was written', said)

    def test_what_would_lose_a_note_is_not_made(self):
        self.make('alert=scifi.console_beep,beeps=6,seconds=0.2')
        before = digest(self.sounds / 'alert.wav')
        said = self.make('alert,seconds=x0.5', code=1)
        self.assertRegex(said, r'alert: 0\.1 s is too short: the last of its 6 notes would not be in it, and 0\.14 s holds them all')
        self.assertIn('Nothing was written', said)
        said = self.make('alert,seconds=x0.5', 'coin=retro.coin', 'far=scifi.console_beep,beeps=6,seconds=0.1,variants=2', code=1)
        self.assertRegex(said, r'(?s)Not made, 2 of 3; the others need not be named again:.*alert: 0\.1 s is too short.*far: 0\.1 s is too short')
        self.assertEqual((digest(self.sounds / 'alert.wav'), self.written()), (before, ['alert.wav', 'coin.wav']))
        self.make('alert,seconds=0.14')
        self.assertAlmostEqual(self.row('alert.wav')['seconds'], 0.14, delta=0.004)
        self.make('beep=scifi.console_beep,beeps=2,seconds=0.1,variants=2')                    # one of several, whose pace is kept
        before = digest(self.sounds / 'beep_1.wav')
        self.assertIn('0.1 s is too short: the last of its 6 notes', self.make('beep_1,beeps=6', code=1))
        self.assertEqual(digest(self.sounds / 'beep_1.wav'), before)
        self.assertNotIn('as long as', self.make('blip=retro.blip,seconds=0.1'))

    def test_each_of_several_short_ones_keeps_its_last_note(self):
        """Played as the first is, the last note of others would have begun where the file fades: they have times of their own."""
        self.make('up=retro.powerup,base_hz=293.66,rise=12,seconds=0.48,variants=5')
        names = [f'up_{n}.wav' for n in range(1, 6)]
        paces = [self.row(name).get('slower', 1.0) for name in names]
        self.assertGreater(len(set(paces)), 1)
        quick = names[paces.index(min(paces))]
        before = wav.read(self.sounds / quick)[0]
        self.make(f'{quick[:-4]},gain_db=-3')                                                                  # which keeps the pace it has
        after = wav.read(self.sounds / quick)[0]
        self.assertEqual((self.row(quick).get('slower', 1.0), len(after)), (min(paces), len(before)))
        self.assertRegex(self.make('far=scifi.console_beep,beeps=5,seconds=0.05,variants=5', code=1), r'far: 0\.05 s is too short: the last of its 5 notes')

    def test_sounds_go_straight_into_the_folder(self):
        said = self.make('coin=retro.coin,base_hz=1175', 'jump=retro.jump', 'ui/open=ui.open')
        self.assertEqual(self.written(), ['coin.wav', 'jump.wav', 'ui/open.wav'])
        self.assertAlmostEqual(self.loud('coin.wav'), folder.LEVEL, delta=0.15)
        self.assertEqual(self.row('coin.wav')['recipe'], 'retro.coin')
        self.assertEqual(self.row('coin.wav')['values']['base_hz'], 1175)
        self.assertEqual(self.row('coin.wav')['asked'], 'retro.coin,base_hz=1175')
        self.assertRegex(said, r'recipe.s own values.*jump')                 # every game that asks for it plain gets the same
        self.assertNotRegex(said, r'recipe.s own values.*coin')

    def test_an_empty_folder_is_told_what_comes(self):
        self.assertIn(f'yet: one-shots come at {folder.LEVEL:.0f} LUFS and loops at {folder.LEVEL - folder.BED_UNDER_DB:.0f}, 48 kHz mono WAV', self.make('coin=retro.coin,duty=0.5', into=self.top / 'a'))
        said = self.run_it('make', 'coin=retro.coin,duty=0.5', '--into', self.top / 'game' / 'b', '--level', '-24')
        self.assertIn(f'yet: one-shots come at -24 LUFS and loops at {-24 - folder.BED_UNDER_DB:.0f} as asked, 48 kHz mono WAV', said)

    def test_they_follow_what_is_there(self):
        for i, lufs in enumerate((-23, -22, -21)):
            self.there(f's{i}.wav', at(tone(rate=RATE), lufs)[::1], rate=RATE)
        before = {p: digest(self.sounds / p) for p in self.written()}
        self.make('coin=retro.coin', 'hover=ui.hover')
        self.assertAlmostEqual(self.loud('coin.wav'), -22, delta=0.2)
        self.assertAlmostEqual(self.loud('hover.wav'), -22 + recipes.get('ui.hover').trim_db, delta=0.2)
        self.assertEqual({p: digest(self.sounds / p) for p in before}, before)

    def test_a_file_is_the_same_whatever_is_made_beside_it(self):
        """A sound that cannot come up to the level once pulled the whole set down with it."""
        self.make('coin=retro.coin', into=self.top / 'a')
        self.make('coin=retro.coin', 'tick=ui.select,length=0.04', 'boom=scifi.explosion', into=self.top / 'b')
        self.assertEqual(digest(self.top / 'a/coin.wav'), digest(self.top / 'b/coin.wav'))

    def test_a_name_with_the_folder_in_it_goes_into_that_folder(self):
        """`make bridge/turn=... --into bridge` left a set of twelve in bridge/bridge, where its game did not look."""
        said = self.make('sounds/turn=ui.open', 'game/sounds/ui/tick=ui.tick', 'ui/back=ui.back')
        self.assertEqual(self.written(), ['turn.wav', 'ui/back.wav', 'ui/tick.wav'])
        self.assertIn('sounds/ at the start of a name is', said)
        self.assertNotIn('ui/ at the start', said)
        self.make('sounds/turn,seconds=0.3')
        self.assertAlmostEqual(self.row('turn.wav')['seconds'], 0.3, delta=0.01)
        (self.sounds / 'sounds').mkdir()                                    # there is one: then it is meant
        self.make('sounds/turn=ui.open')
        self.assertEqual(self.written(), ['sounds/turn.wav', 'turn.wav', 'ui/back.wav', 'ui/tick.wav'])

    def test_every_form_written_is_named(self):
        said = self.make('coin=retro.coin', 'rise=ui.open,channels=2', 'jump=retro.jump')
        self.assertIn('3 written, 48 kHz 16-bit mono WAV and 48 kHz 16-bit stereo WAV.', said)

    def test_a_fault_in_one_does_not_hold_the_others_back(self):
        """One value a little out of its range, and a set of twelve had to be typed again."""
        said = self.make('coin=retro.coin', 'warn=scifi.console_beep,base_hz=392', 'jump=retro.jump', 'x=retro.con', code=1)
        self.assertEqual(self.written(), ['coin.wav', 'jump.wav'])
        self.assertRegex(said, r'(?s)Not made, 2 of 4; the others need not be named again:\n  warn=.*392 is outside 400 to 3000\n  x=.*retro\.coin')
        self.make('warn=scifi.console_beep,base_hz=400')
        both = self.top / 'both'
        self.make('coin=retro.coin', 'warn=scifi.console_beep,base_hz=400', 'jump=retro.jump', into=both)
        self.assertEqual({n: digest(self.sounds / n) for n in self.written()}, {p.name: digest(p) for p in both.iterdir()})

    def test_every_fault_is_told_at_once_and_nothing_is_written(self):
        said = self.make('coin=retro.con', 'jump=retro.jump,base_hz=9000', 'a=retro.hit,pitch=3', 'b=retro.hit,length=long', 'x?=retro.blip',
                         'C=retro.blip', 'c=retro.blip', 'v=retro.blip,variants=99', code=1)                       # two of one name: which is meant?
        for words in ('retro.coin', '100 to 800', 'pitch', 'long', "'x?'", 'two', '1 to 16'):
            self.assertIn(words, said)
        self.assertFalse(self.sounds.exists())

    def test_variants_are_files_of_their_own(self):
        self.make('step=impact.thud,variants=3')
        self.assertEqual(self.written(), ['step_1.wav', 'step_2.wav', 'step_3.wav'])
        self.assertEqual(len({digest(self.sounds / n) for n in self.written()}), 3)
        self.assertAlmostEqual(self.loud('step_1.wav'), self.loud('step_3.wav'), delta=0.2)

    def test_the_same_command_again_changes_nothing(self):
        self.make('coin=retro.coin', 'step=impact.thud,variants=2')
        before = {p: digest(self.sounds / p) for p in self.written()}
        said = self.make('coin=retro.coin', 'step=impact.thud,variants=2', 'jump=retro.jump')
        self.assertIn('3 were there already', said)
        self.assertEqual({p: digest(self.sounds / p) for p in before}, before)
        self.assertIn('jump.wav', self.written())
        self.assertIn(': 1 was there already, the same, ', self.make('jump=retro.jump'))

    def test_a_list_grows_and_what_it_made_before_stays(self):
        """The folder's level moves with what comes in: made again by it, every sound of the list was another one."""
        listed = self.top / 'list.txt'
        listed.write_text('coin=retro.coin\nstep=impact.thud,variants=2\n', encoding='utf-8')
        self.run_it('make', '--list', listed, '--into', self.sounds)
        for i in range(5):
            self.there(f'late{i}.wav', np.repeat(at(tone(rate=44100), -26), 2, axis=1), rate=44100)
        before = {p: digest(self.sounds / p) for p in self.written()}
        listed.write_text('coin=retro.coin\nstep=impact.thud,variants=2\njump=retro.jump\n', encoding='utf-8')
        said = self.run_it('make', '--list', listed, '--into', self.sounds)
        self.assertIn('3 were there already', said)
        self.assertEqual({p: digest(self.sounds / p) for p in before}, before)
        self.assertEqual(wav.info(self.sounds / 'jump.wav')['rate'], 44100)
        listed.write_text('coin=retro.coin,base_hz=1300\nstep=impact.thud,variants=2\njump=retro.jump\n', encoding='utf-8')
        said = self.run_it('make', '--list', listed, '--into', self.sounds, '--replace')
        self.assertIn('1 made anew, 3 were there already', said)

    def test_a_little_higher_replaces_its_own_at_the_same_level(self):
        self.there('door.wav', at(tone(), -25))
        self.make('coin=retro.coin')
        self.there('boom.wav', at(tone(), -12))
        self.there('boom2.wav', at(tone(), -12))
        said = self.make('coin=retro.coin,base_hz=1200', code=1)
        self.assertIn('--replace', said)
        self.make('coin=retro.coin,base_hz=1200', '--replace')
        self.assertAlmostEqual(self.loud('coin.wav'), -25, delta=0.2)                    # that of its first making, not of what came after
        self.assertEqual(self.row('coin.wav')['before'][0]['asked'], 'retro.coin')

    def test_loops_lie_under_and_play_round_in_godot(self):
        (self.top / 'game').mkdir()
        (self.top / 'game/project.godot').write_text('', encoding='utf-8')
        said = self.make('rain=ambience.rain_light,seconds=3', 'coin=retro.coin')
        x, info = wav.read(self.sounds / 'rain.wav')
        self.assertEqual(len(x), 3 * RATE + 1)
        self.assertEqual(float(x[0, 0]), float(x[-1, 0]))
        self.assertAlmostEqual(loudness.loop_integrated(np.asarray(x[:-1], float)), folder.LEVEL - folder.BED_UNDER_DB, delta=0.3)
        self.assertRegex(said, r'rain.*Godot')

    def test_the_line_says_where_the_record_lies(self):
        self.assertIn('is in sounds.origin.json, beside the folder\n', self.make('coin=retro.coin'))
        self.assertIn(f"is in sounds.origin.json in {os.path.realpath(self.top / 'game')}\n", self.make('open=ui.open', into=self.sounds / 'ui'))
        (self.sounds / 'project.godot').write_text('')
        self.assertIn('is in sounds.origin.json, beside the folder\n', self.make('jump=retro.jump'))
        inside = self.top / 'other'
        inside.mkdir()
        (inside / 'project.godot').write_text('')
        self.assertIn('is in origin.json\n', self.make('coin=retro.coin', into=inside))

    def test_a_list_is_read_as_any_shell_writes_it(self):
        """Windows PowerShell writes UTF-16 with `>`: the command ended in a traceback."""
        text = 'coin=retro.coin,base_hz=1175\r\n# the menu\r\nui/open=ui.open,base_hz=520\r\n'
        for n, code in enumerate(('utf-16', 'utf-8', 'utf-8-sig', 'utf-16-le', 'utf-16-be')):
            path = self.top / f'{code}.txt'
            path.write_bytes(text.encode(code))
            self.make('--list', path, into=self.top / str(n))
            self.assertEqual(sorted(p.name for p in (self.top / str(n)).rglob('*.wav')), ['coin.wav', 'open.wav'])
        path = self.top / 'big5.txt'
        path.write_bytes('coin=retro.coin,base_hz=1175\r\n# 選單\r\n'.encode('cp950'))
        self.assertRegex(self.make('--list', path, code=1), r'big5\.txt: neither UTF-8 nor UTF-16: save it as UTF-8\n1 fault\. Nothing was written')
        self.assertRegex(self.make('--list', self.top / 'nowhere.txt', code=1), r'nowhere\.txt: .*\n1 fault\. Nothing was written')

    def test_a_list_holds_as_many_as_wanted(self):
        listed = self.top / 'list.txt'
        listed.write_text('# sounds\ncoin=retro.coin\n\njump=retro.jump,base_hz=250\n', encoding='utf-8')
        self.run_it('make', '--list', listed, 'blip=retro.blip', '--into', self.sounds)
        self.assertEqual(self.written(), ['blip.wav', 'coin.wav', 'jump.wav'])

    def test_a_folder_of_ogg_without_ffmpeg_gets_wav_and_says_so(self):
        self.sounds.mkdir(parents=True)
        (self.sounds / 'door.ogg').write_bytes(b'OggS')
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, None)):
            said = self.make('coin=retro.coin')
            self.assertIn('coin.wav', self.written())
            self.assertIn('FFmpeg', said)
            self.assertIn('FFmpeg', self.make('jump.ogg=retro.jump', code=1))

    def test_names_that_are_no_ids_have_their_own_noise(self):
        self.make('金幣=retro.hit', '銀幣=retro.hit', 'Hit 2=retro.hit', 'hit=retro.hit')
        self.assertEqual(len({digest(self.sounds / n) for n in self.written()}), 4)

    def test_what_the_world_makes_is_pointed_to_recordings(self):
        said = self.make('knock=impact.wood_knock')
        self.assertIn('samples --find "wood knock"', said)
        self.assertNotIn('--find', self.make('coin=retro.coin'))

    def test_no_recipe_has_a_value_named_as_the_commands_own(self):
        for recipe in recipes.all_recipes():
            self.assertFalse({p.name for p in recipe.params} & set(quick.OWN), recipe.name)

    def test_as_long_as_asked(self):
        words = 'tap=ui.select,seconds=0.15', 'chord=magic.cast,seconds=0.6,variants=2', 'zap=scifi.zap,seconds=0.1'
        said = self.make(*words)
        for name, seconds in (('tap', 0.15), ('chord_1', 0.6), ('zap', 0.1)):
            info = wav.info(self.sounds / f'{name}.wav')
            self.assertAlmostEqual(info['frames'] / info['rate'], seconds, delta=0.02 * seconds + 0.002)
            self.assertAlmostEqual(self.row(f'{name}.wav')['seconds'], info['frames'] / info['rate'], places=3)
        self.assertLess(wav.info(self.sounds / 'chord_2.wav')['frames'] / RATE, 0.61)
        self.assertRegex(said, r"recipe's own values, .*: tap \(but for its length\), chord \(but for its length\), zap \(but")          # as many a game has it, however long
        self.assertNotRegex(self.make('own=ui.select,seconds=0.15,base_hz=800'), 'own values')
        self.assertIn('4 were there already', self.make(*words))
        self.assertIn('as long as ui.tick goes', self.make('tick=ui.tick,seconds=3'))
        self.assertIn('0.02 to 20', self.make('x=ui.tick,seconds=150', code=1))

    def test_equally_loud_when_asked(self):
        said = self.make('hover=ui.hover,seconds=0.2', 'coin=retro.coin')
        self.assertAlmostEqual(self.loud('hover.wav'), self.loud('coin.wav') - 9, delta=0.2)
        self.assertRegex(said, r'hover\.wav.*9 dB softer')
        self.assertNotRegex(said, r'coin\.wav.*softer')
        said = self.run_it('make', 'hover=ui.hover,seconds=0.2', 'coin=retro.coin', '--even', '--into', self.top / 'even')
        self.assertNotIn('softer', said)
        x, _ = wav.read(self.top / 'even/hover.wav')
        self.assertAlmostEqual(loudness.brief(np.asarray(x, float)), folder.LEVEL, delta=0.2)

    def test_the_first_sounds_of_a_folder_lie_where_all_of_them_can(self):
        said = self.make('beep=ui.error', 'coin=retro.coin', 'rain=ambience.rain_light,seconds=2')
        self.assertIn('as loud as all of them can be', said)
        self.assertNotIn('under its level', said)
        self.assertAlmostEqual(self.loud('beep.wav'), self.loud('coin.wav'), delta=0.15)
        self.assertTrue(-21.2 < self.loud('coin.wav') < -20, self.loud('coin.wav'))
        self.assertEqual(self.row('coin.wav')['level'], self.row('beep.wav')['level'])
        self.assertAlmostEqual(self.row('rain.wav')['level'], self.row('coin.wav')['level'] - folder.BED_UNDER_DB, places=6)
        self.assertIn('3 were there already, the same', self.make('beep=ui.error', 'coin=retro.coin', 'rain=ambience.rain_light,seconds=2'))
        self.make('jump=retro.jump')
        self.assertAlmostEqual(self.loud('jump.wav'), self.loud('coin.wav'), delta=0.15)

    def test_new_ones_lie_beside_those_named_again(self):
        """A list with a slip in it, mended and run whole: what was new was levelled as if the folder were empty, 3 dB over the rest."""
        first = self.make('beep=ui.error', 'coin=retro.coin', 'jump=retro.nosuch', code=1)
        self.assertIn('as loud as all of them can be', first)
        level = self.row('coin.wav')['level']
        self.assertLess(level, folder.LEVEL - 2)
        said = self.make('beep=ui.error', 'coin=retro.coin', 'jump=retro.jump')
        self.assertIn('holds 2 one-shots', said)
        self.assertIn('1 written, 2 were there already, the same', said)
        self.assertEqual(self.row('jump.wav')['level'], level)
        self.make('beep,seconds=0.2', 'coin,base_hz=x1.1', 'jump,seconds=0.3', 'hit=retro.hit')           # changed by their names, and one more
        self.assertEqual({self.row(name)['level'] for name in self.written()}, {level})
        self.clip('a.wav', at(tone(), -20))
        self.fit(self.clips)
        self.make('a=retro.coin', 'b=retro.jump', '--replace')
        self.assertEqual({self.row(name)['level'] for name in self.written()}, {level})

    def test_those_named_again_do_not_count_where_another_folder_is_to_be_followed(self):
        self.there('click.wav', at(tone(), -23))
        ui = self.sounds / 'ui'
        self.run_it('make', 'a=retro.coin', 'b=retro.jump', '--level', '-12', '--into', ui)
        self.run_it('make', 'a=retro.coin', 'b=retro.jump', '--replace', '--like', self.sounds, '--into', ui)
        for row in json.loads((self.sounds / 'ui.origin.json').read_text(encoding='utf-8'))['sounds'].values():
            self.assertAlmostEqual(row['level'], -23, delta=0.2)

    def test_a_peak_holds_only_its_own_sound_back_where_there_is_a_level_to_follow(self):
        def held(into, *more):
            said = self.make('beep=ui.error', 'coin=retro.coin', *more, into=into)
            self.assertRegex(said, r'beep\.wav.*2\.\d dB under its level: its peaks reach the top')
            self.assertNotIn('as loud as all', said)
            self.assertAlmostEqual(self.loud('coin.wav', into), folder.LEVEL, delta=0.15)
        game = self.sounds.parent                                                                          # no folder of sounds, whose level would be followed
        held(game / 'asked', '--level', '-18')
        self.assertIn('2.6 dB under its level', self.make('beep=ui.error', into=game / 'alone'))             # by itself it is one sound, no set
        held(game / 'alone')                                                                                # and keeps its place when others join it
        self.there('door.wav', at(tone(), folder.LEVEL))
        held(self.sounds)

    def test_a_change_keeps_the_rest_of_a_sound(self):
        self.run_it('make', 'open=ui.open,base_hz=400,seconds=0.3', 'coin=retro.coin', 'hit=retro.hit,variants=2', '--even', '--into', self.sounds)
        before = {p: digest(self.sounds / p) for p in self.written()}
        said = self.make('open,base_hz=x1.5')
        self.assertIn('1 made anew', said)
        row = self.row('open.wav')
        self.assertEqual((row['recipe'], row['values']['base_hz'], row['gain_db'], row['asked']), ('ui.open', 600, 0, 'ui.open,base_hz=600,seconds=0.3,gain_db=0'))
        self.assertAlmostEqual(row['seconds'], 0.3, delta=0.008)
        self.assertAlmostEqual(self.loud('open.wav'), self.loud('coin.wav'), delta=0.2)
        self.assertEqual({p: digest(self.sounds / p) for p in before if p != 'open.wav'}, {p: d for p, d in before.items() if p != 'open.wav'})
        self.make('open=,seconds=x0.5')                                    # as an agent wrote it
        self.assertAlmostEqual(self.row('open.wav')['seconds'], 0.15, delta=0.005)
        self.assertEqual(self.row('open.wav')['values']['base_hz'], 600)
        self.make('open,length=0.5')                                     # a length of the recipe's own takes the place of the one asked for
        self.assertGreater(self.row('open.wav')['seconds'], 0.4)
        old = self.row('hit_2.wav')['values']
        self.make('hit_2,base_hz=x0.5')
        self.assertAlmostEqual(self.row('hit_2.wav')['values']['base_hz'], old['base_hz'] / 2, delta=0.01)
        self.assertEqual({k: v for k, v in self.row('hit_2.wav')['values'].items() if k != 'base_hz'}, {k: v for k, v in old.items() if k != 'base_hz'})

    def alike(self, a, b):
        """How much one sound is the other, whatever their levels: 1 for the same, 0 for two that have nothing in common."""
        n = min(len(a), len(b))
        a, b = np.asarray(a, float)[:n, 0], np.asarray(b, float)[:n, 0]
        return float(np.dot(a, b) / np.sqrt(np.dot(a, a) * np.dot(b, b)))

    def test_one_of_several_stays_itself_when_it_is_changed(self):
        """The second of three sparkles, softer: its grains fell elsewhere, and it was another sparkle, 26 ms shorter."""
        self.make('spark=magic.sparkle,variants=3', 'chord=magic.cast,seconds=0.9,variants=2', 'tap=ui.select,seconds=0.3,variants=2')
        for name in ('spark_1', 'spark_2', 'chord_2', 'tap_2'):
            first, _ = wav.read(self.sounds / f'{name}.wav')
            for change, level in (('gain_db=-6', -6), ('gain_db=-2', -2)):                                    # and once more, from what it is then
                self.make(f'{name},{change}')
                again, _ = wav.read(self.sounds / f'{name}.wav')
                self.assertAlmostEqual(len(again), len(first), delta=48, msg=name)
                self.assertGreater(self.alike(first, again), 0.999, (name, change))
                self.assertAlmostEqual(self.row(f'{name}.wav')['gain_db'], level)
        self.assertLess(self.alike(wav.read(self.sounds / 'spark_1.wav')[0], wav.read(self.sounds / 'spark_3.wav')[0]), 0.9)
        self.make('one=magic.cast')                                          # and one by itself, after a change that leaves many digits
        self.make('one,length=x1.0137131')
        first, _ = wav.read(self.sounds / 'one.wav')
        self.make('one,gain_db=-6')
        self.assertGreater(self.alike(first, wav.read(self.sounds / 'one.wav')[0]), 0.999)
        self.make('spark_2,variants=2')                                      # several of one of them are new ones
        self.assertEqual([name for name in self.written() if name.startswith('spark_2_')], ['spark_2_1.wav', 'spark_2_2.wav'])
        self.assertNotEqual(self.row('spark_2_1.wav')['values'], self.row('spark_2_2.wav')['values'])

    def test_noise_stays_what_it_is_whichever_folder_it_is_changed_from(self):
        """Made as ui/noise into fx, changed as noise in fx/ui: its noise is drawn from its name, and it was another one, a fifth longer."""
        fx = self.top / 'fx'
        self.make('ui/noise=retro.hit', into=fx)
        first, _ = wav.read(fx / 'ui/noise.wav')
        self.make('noise,gain_db=-6', into=fx / 'ui')
        again, _ = wav.read(fx / 'ui/noise.wav')
        self.assertEqual(len(again), len(first))
        self.assertGreater(self.alike(first, again), 0.999)

    def test_one_of_several_short_ones_stays_without_its_echo(self):
        self.make('zap=scifi.zap,variants=3,seconds=0.12')
        first, _ = wav.read(self.sounds / 'zap_2.wav')
        self.make('zap_2,gain_db=-6')
        again, _ = wav.read(self.sounds / 'zap_2.wav')
        self.assertAlmostEqual(len(again), len(first), delta=48)
        self.assertGreater(self.alike(first, again), 0.999)

    def test_even_counts_for_those_that_are_there_already(self):
        self.make('open=ui.open', 'coin=retro.coin', 'jump=retro.jump,gain_db=-6')
        self.assertLess(self.loud('open.wav'), self.loud('coin.wav') - 3)
        self.run_it('make', 'open', 'coin', 'jump', '--even', '--into', self.sounds)
        self.assertAlmostEqual(self.loud('open.wav'), self.loud('coin.wav'), delta=0.3)
        self.assertAlmostEqual(self.loud('jump.wav'), self.loud('coin.wav'), delta=0.3)
        self.run_it('make', 'jump,gain_db=-3', '--even', '--into', self.sounds)                              # but for what this command itself says
        self.assertAlmostEqual(self.loud('jump.wav'), self.loud('coin.wav') - 3, delta=0.3)

    def test_a_sound_further_in_is_changed_by_its_name(self):
        """'ui/open' is written like a recording of the library, PACK/FILE, and was looked for there."""
        self.make('ui/open=ui.open,base_hz=520')
        self.fit('ui/open,semitones=2')
        self.assertEqual(self.row('ui/open.wav')['made'], 'clip')
        self.clip('a.wav', hit()[:, None])
        self.fit(f'ui/step={self.clips / "a.wav"}')
        long = self.row('ui/step.wav')['seconds']
        self.make('ui/step,seconds=x0.6')
        self.assertAlmostEqual(self.row('ui/step.wav')['seconds'], 0.6 * long, delta=0.02)
        self.assertIn('no recording of the library', self.fit('ui/none,semitones=2', code=1))

    def test_several_made_of_one_replace_no_others_unasked(self):
        self.make('hit=retro.hit', 'hit_2=retro.coin')
        before = {p: digest(self.sounds / p) for p in self.written()}
        self.assertIn('hit_2.wav was made here (retro.coin', self.make('hit,variants=2', code=1))
        self.assertEqual({p: digest(self.sounds / p) for p in self.written()}, before)
        self.make('hit,variants=2', '--replace')
        self.assertEqual(self.row('hit_2.wav')['recipe'], 'retro.hit')

    def test_only_a_sound_made_here_can_be_changed(self):
        self.there('door.wav', at(tone(), -20))
        self.clip('a.wav', hit()[:, None])
        self.make('coin=retro.coin')
        self.fit(f'step={self.clips / "a.wav"}')
        said = self.make('door,seconds=0.2', 'retro.con,seconds=0.2', 'coin,base_hz=x9', 'step,base_hz=600', code=1)
        for words in ("'door' (sfx.py recipes lists them), and no sound made in", "'retro.coin'", '400 to 2500', 'After a clip can come'):
            self.assertIn(words, said)
        self.there('coin.wav', at(tone(), -20))                          # changed by somebody since
        self.assertIn('changed since', self.make('coin,base_hz=1200', code=1))

    def test_what_is_said_can_be_passed_on_without_measuring_again(self):
        said = self.make('coin=retro.coin', 'jump=retro.jump')
        here = Path.cwd()
        self.addCleanup(os.chdir, here)
        os.chdir(self.top)
        self.sounds = Path('game/sounds')                                # as it is typed: a folder meant to be another one shows in the whole path
        self.assertIn(str(self.top / 'game' / 'sounds') + ': ', self.make('blip=retro.blip'))
        self.assertRegex(said, r'coin\.wav .*peak +-\d+\.\d dB \[@[^\]]{29}\] 10\d\d( \d{4}){4} Hz')         # what it looks like: agents drew it for themselves
        self.assertRegex(said, r'2 written, 48 kHz 16-bit mono WAV\. Measured as written: they start within \d+ ms, none clips \(peaks up to -?\d+\.\d dB\)')

    def test_level_and_like(self):
        other = self.top / 'other'
        other.mkdir()
        wav.write(other / 'x.wav', at(tone(rate=44100), -26), rate=44100, bits=16)
        self.run_it('make', 'coin=retro.coin', '--into', self.sounds, '--like', other)
        self.assertEqual(wav.info(self.sounds / 'coin.wav')['rate'], 44100)
        self.assertAlmostEqual(self.loud('coin.wav'), -26, delta=0.5)
        self.run_it('make', 'jump=retro.jump,gain_db=-3', '--into', self.sounds, '--level', '-20')
        self.assertAlmostEqual(self.loud('jump.wav'), -23, delta=0.2)

    def test_a_new_game_has_nothing_to_follow_yet(self):
        """The first sounds of a game, several to choose from, as the guide has them made: --like named a folder with nothing in it, and none was made."""
        for there, words in ((False, 'no such folder'), (True, 'no sounds there')):
            if there:
                self.sounds.mkdir(parents=True)
            asked = 'make', 'coin_a=retro.coin', 'coin_b=ui.error', '--like', self.sounds, '--into', self.sounds.parent / f'choice_{there:d}'
            said = self.run_it(*asked)
            self.assertIn(f'{self.sounds}: {words} yet, so there is nothing to follow', said)
            self.assertIn('as loud as all of them can be', said)
            self.assertIn('2 were there already, the same', self.run_it(*asked))
        self.there('click.wav', at(tone(), -23))
        said = self.run_it('make', 'coin_c=retro.coin,duty=0.25', '--like', self.sounds, '--into', self.sounds.parent / 'choice_1')
        self.assertNotIn('nothing to follow', said)
        self.assertIn('usually -23', said)
        self.assertIn('no such folder to follow', self.run_it('make', 'x=retro.coin', '--like', self.sounds / 'click.wav', '--into', self.sounds, code=1))

    def test_a_form_that_is_not_written_here_is_said(self):
        self.there('a.wav', at(tone(rate=96000), -20), rate=96000)
        self.assertIn('48 kHz mono WAV: the new sounds follow them; those there are 96 kHz, which this skill does not write', self.make('coin=retro.coin'))
        phone = self.top / 'phone'
        phone.mkdir()
        (phone / 'a.m4a').write_bytes(b'\0' * 64)
        self.assertIn('48 kHz mono WAV; those there are M4A, which this skill does not write', self.make('coin=retro.coin', into=phone))
        self.assertNotIn('does not write', self.make('coin=retro.coin', into=self.top / 'new'))

    def test_a_stereo_folder_gets_stereo(self):
        for i in range(2):
            self.there(f's{i}.wav', np.repeat(at(tone(), -20), 2, axis=1))
        self.make('coin=retro.coin')
        self.assertEqual(wav.info(self.sounds / 'coin.wav')['channels'], 2)


    def test_a_sound_that_is_called_as_a_recipe_is_changed_by_its_name(self):
        """`ui.open` is a recipe and was a sound of the folder: changed by that name, an open.wav came beside it."""
        self.make('ui.open=ui.open,base_hz=520')
        self.make('ui.open,base_hz=650')
        self.assertEqual(self.written(), ['ui.open.wav'])
        self.assertEqual(self.row('ui.open.wav')['values']['base_hz'], 650)
        self.make('ui.tick,gain_db=-3')
        self.assertEqual(self.written(), ['tick.wav', 'ui.open.wav'])


class Fit(InAGame):
    def test_a_pack_goes_in_under_the_names_wanted(self):
        self.there('coin.wav', at(tone(), -20))
        self.clip('clip_01.wav', np.concatenate([silence(0.4), hit(), silence(0.6)])[:, None])
        self.clip('clip_02.wav', np.concatenate([silence(0.1), hit(hz=200), silence(0.6)])[:, None], rate=44100)
        before = {p: digest(p) for p in self.clips.rglob('*.wav')}
        said = self.run_it('fit', self.clips, f'door={self.clips / "clip_01.wav"}', '--into', self.sounds, '--from', 'made with another tool')
        self.assertEqual(self.written(), ['clip_02.wav', 'coin.wav', 'door.wav'])
        self.assertAlmostEqual(self.loud('door.wav'), -20, delta=0.2)
        self.assertEqual(wav.info(self.sounds / 'clip_02.wav')['rate'], RATE)
        x, _ = wav.read(self.sounds / 'door.wav')
        self.assertLess(int(np.argmax(np.abs(x) > 0.02)), 0.005 * RATE)
        row = self.row('door.wav')
        self.assertEqual((row['clip'], row['from'], row['clip_sha256']), ('clip_01.wav', 'made with another tool', before[self.clips / 'clip_01.wav']))
        self.assertAlmostEqual(row['cut_s'][0], 0.4, delta=0.01)
        self.assertNotIn(str(self.top), (self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))
        self.assertEqual({p: digest(p) for p in before}, before)
        self.assertIn('clip_01.wav', said)

    def test_a_take_that_was_far_softer_in_its_clip_is_said_to_be(self):
        def of(*levels):
            return np.concatenate([p for v in levels for p in (v * hit(), silence(0.4))])[:, None]
        said = self.fit(f"chop={self.clip('chop.wav', of(1, 0.05, 0.8, 0.1))},takes=4").split('\n')
        words = 'dB softer in the clip than the loudest of these: a bounce or an echo of it?'
        self.assertEqual([[n for n in (1, 2, 3, 4) if f'chop_{n}.wav' in line] for line in said if words in line], [[2], [4]])
        self.assertIn(f'; 26 {words}', next(line for line in said if 'chop_2.wav' in line))
        self.assertNotIn(words, self.fit(f"step={self.clip('step.wav', of(1, 0.4, 0.8))},takes=3"))
        slam = self.clip('slam.wav', of(1, 0.05))                                  # one that is asked for by its number, what fell back after a slam for the slam
        said = self.fit(f'first={slam},take=1', f'second={slam},take=2', f'shut={slam},take=2+{slam},take=1').split('\n')
        self.assertEqual([line.split()[0] for line in said if words in line], ['second.wav', 'shut.wav'])
        self.assertIn(f'; the 2nd of its 2 sounds; 26 {words}', next(line for line in said if 'second.wav' in line))

    def test_a_clip_that_nobody_has_said_the_maker_of_is_named(self):
        """The record held its name and nothing else, and the last line said that what each was made from stands there."""
        pack, library = self.top / 'pack', self.top / 'library'
        pack.mkdir()
        wav.write(pack / 'knock.wav', hit()[:, None], bits=16)
        samples.add(pack, library, licence='CC0-1.0', pack='doors', author='A. Recordist', page='https://example.invalid/p')
        a, b = self.clip('a.wav', hit(hz=300)[:, None]), self.clip('b.wav', hit(hz=500)[:, None])
        whole = f'gate=doors/knock+{b}', 'knock=doors/knock', '--library', library
        said = self.fit(a, *whole)
        self.assertIn('\nNot on record: who made a.wav, b.wav. Ask the user; the same command again with --from TEXT writes it down\n', said)
        before = {name: digest(self.sounds / name) for name in self.written()}
        self.assertNotIn('Not on record', self.fit(a, *whole, '--from', 'generated by the user'))
        self.assertEqual({name: digest(self.sounds / name) for name in before}, before)
        self.assertEqual([self.row(name)['from'] for name in ('a.wav', 'gate.wav')], ['generated by the user'] * 2)
        self.assertNotIn('Not on record', self.fit(a, *whole))                                                       # nor is it forgotten when it is not said again
        self.assertNotIn('Not on record', self.fit('a,semitones=2'))
        self.make('coin=retro.coin,base_hz=700', into=self.top / 'choice')
        self.assertNotIn('Not on record', self.fit(f'pay={self.top / "choice/coin.wav"}'))
        self.fit(f'low={b},semitones=-4', into=self.top / 'choice')
        self.assertIn('Not on record: who made b.wav. Ask', self.fit(f'door={self.top / "choice/low.wav"}'))            # what the candidate was made of
        steps = self.clip('steps.wav', np.concatenate([hit(hz=hz) if hz else silence(0.6) for hz in (300, 0, 400, 0, 500)])[:, None])
        self.assertIn('Not on record: who made steps.wav. Ask', self.fit(f'step={steps},takes'))                       # once, however many files it gives
        self.assertIn('step_3.wav', self.written())

    def test_a_name_with_the_folder_in_it_goes_into_that_folder(self):
        said = self.fit(f'Sounds/door={self.clip("a.wav", hit()[:, None])}', f'door_2={self.clip("b.wav", hit(hz=300)[:, None])}')
        self.assertEqual(self.written(), ['door.wav', 'door_2.wav'])
        self.assertIn('Sounds/ at the start of a name is', said)

    def test_every_clip_that_nobody_has_said_the_maker_of_is_told(self):
        """Of nine such clips the last was "1 more", and nobody could say which."""
        clips = [self.clip(f'raw/clip_{n}.wav', hit(hz=200 + 40 * n)[:, None]) for n in range(10)]
        self.make('coin=retro.coin', into=self.top / 'made')
        said = self.fit(*clips, self.top / 'made/coin.wav')
        self.assertIn(f"Not on record: who made {', '.join(p.name for p in clips)}. Ask", said)
        self.assertIn('Not on record: who made any of these 10 clips. Ask', self.fit(*clips, into=self.top / 'other'))        # and where it is every one, that
        self.assertIn('Not on record: who made clip_0.wav, clip_1.wav. Ask', self.fit(*clips[:2], into=self.top / 'third'))

    def test_every_sound_that_a_licence_binds_is_told(self):
        names = [f'step_{n}' for n in range(10)]
        for n, name in enumerate(names):
            self.clip(f'nc/{name}.wav', hit(hz=300 + 30 * n)[:, None])
        samples.add(self.clips / 'nc', self.top / 'library', licence='CC-BY-NC-4.0', pack='nc', author='A. Recordist')
        asked = [f'nc/{name}' for name in names]
        said = self.run_it('fit', *asked, self.clip('own.wav', hit(hz=900)[:, None]), '--into', self.sounds, '--library', self.top / 'library')
        self.assertIn(f"({', '.join(names)})", said)
        self.assertRegex(self.run_it('fit', *asked, '--into', self.top / 'all', '--library', self.top / 'library'), r'CC-BY-NC-4\.0: [^\n]* \(all 10\)')

    def test_a_licence_that_came_with_the_clips_is_named(self):
        """A pack that was bought or found says what it asks for in a text of its own, beside the sounds or some folders up."""
        door, step = self.clip('pack/wav/door.wav', hit()[:, None]), self.clip('other/step.wav', hit(hz=300)[:, None])
        for name in ('pack/License.txt', 'pack/credits.png', 'other/README.md', 'other/notes.txt', 'CREDITS.txt'):
            (self.clips / name).write_text('by A. Recordist, CC BY 4.0', encoding='utf-8')
        (self.top / 'game/raw').mkdir(parents=True)
        (self.top / 'game/README.md').write_text('a game', encoding='utf-8')
        wav.write(self.top / 'game/raw/own.wav', hit()[:, None], bits=16)
        said = self.fit(f'door={door}', f'step={step}', f'own={self.top / "game/raw/own.wav"}')
        self.assertRegex(said, r'Came with them: \S*/CREDITS\.txt, \S*other/README\.md, \S*pack/License\.txt\. Tell the user what it asks')       # a readme may say nothing of it
        self.assertNotIn('game/README.md', said)                                                               # that is the game the sounds go into
        run, _ = self.clip('big/Audio/Steps/run.wav', hit(hz=350)[:, None]), self.clip('huge/a/b/c/d/far.wav', hit(hz=450)[:, None])
        for name in ('big/License.txt', 'huge/License.txt', 'huge/a/b/Credits.txt', 'huge/a/b/c/readme.txt'):
            (self.clips / name).write_text('by A. Recordist, CC BY 4.0', encoding='utf-8')
        said = self.fit(f'run={run}', self.clips / 'huge')
        self.assertRegex(said, r'Came with them: \S*big/License\.txt, \S*huge/License\.txt, \S*huge/a/b/Credits\.txt, \S*huge/a/b/c/readme\.txt\.')
        self.assertNotIn('CREDITS.txt', said)                                                                       # which lies over what has a licence of its own
        self.assertNotIn(str(self.top), (self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.top / 'game')
        self.assertNotIn('Came with them', self.fit('here=raw/own.wav'))                                            # the game's own README
        os.chdir(self.clips / 'other')
        self.assertRegex(self.fit('there=step.wav'), r'Came with them: .*other/README\.md\.')                       # but not where one stands in the pack
        os.chdir(self.clips)
        self.clip('deep/1/2/3/4/5/6/seven.wav', hit(hz=550)[:, None])
        (self.clips / 'deep/License.txt').write_text('by A. Recordist, CC BY 4.0', encoding='utf-8')
        self.assertRegex(self.fit('seven=deep/1/2/3/4/5/6/seven.wav'), r'Came with them: \S*deep/License\.txt\.')    # far up, but its path from here leads through it
        (self.clips / 'pack/.git').mkdir()                                                                          # one that was cloned, or has a page to hear it on, is no game
        (self.clips / 'pack/wav/index.html').write_text('', encoding='utf-8')
        for asked in (f'cloned={door}', self.clips / 'pack'):
            self.assertRegex(self.fit(asked, into=self.top / 'cloned'), r'Came with them: \S*pack/License\.txt\.')
        self.assertNotIn('Came with them', self.fit('door,semitones=2'))
        link_dir(self.top / 'linked', self.clips / 'big/Audio')                                                     # and what stands over the place where a clip truly lies, once
        self.assertRegex(self.fit(f'far={self.top / "linked/Steps/run.wav"}', into=self.top / 'by_link'), r'Came with them: \S*big/License\.txt\.')
        link_dir(self.top / 'whole', self.clips / 'big')
        self.assertRegex(self.fit(f'far={self.top / "whole/Audio/Steps/run.wav"}', into=self.top / 'by_other'), r'Came with them: \S*whole/License\.txt\.')

    def test_every_licence_of_a_pack_is_named_however_it_is_put_in(self):
        """A clip of it was given a name of its own, or the sounds went into a folder inside it, and its licence was not named; of nine texts the last was not told."""
        for n in range(1, 10):
            self.clip(f'bundle/Effects/Door/{n}/strike.wav' if n == 1 else f'bundle/Effects/Door/{n}/strike_{n}.wav', hit(hz=300 + 20 * n)[:, None])
            (self.clips / f'bundle/Effects/Door/{n}/README.md').write_text('nine doors', encoding='utf-8')
        (self.clips / 'bundle/LICENSE.txt').write_text('by A. Recordist, CC BY 4.0', encoding='utf-8')
        only, tap = self.clip('one/Effects/Door/Metal/Old/Worn/knock.wav', hit(hz=700)[:, None]), self.clip('one/.more/tap.wav', hit(hz=720)[:, None])
        for name in ('one/LICENSE.txt', 'one/.more/LICENSE.txt'):
            (self.clips / name).write_text('by A. Recordist, CC BY 4.0', encoding='utf-8')
        self.assertRegex(self.fit(self.clips / 'one', f'ping={only}', into=self.top / 'c'), r'Came with them: \S*one/LICENSE\.txt\.')
        for into in (self.top / 'd', self.clips / 'one/.more/fitted'):                                                  # what starts with a dot is no part of the folder, but one of its clips was named
            self.assertRegex(self.fit(self.clips / 'one', f'tap={tap}', into=into), r'Came with them: \S*one/\.more/LICENSE\.txt, \S*one/LICENSE\.txt\.')
        for asked, into in (((self.clips / 'bundle',), self.top / 'a'), ((self.clips / 'bundle', f'ping={self.clips / "bundle/Effects/Door/1/strike.wav"}'), self.top / 'b'),
                            ((self.clips / 'bundle',), self.clips / 'bundle/fitted')):
            said = self.fit(*asked, into=into)
            told = re.search(r'Came with them: (.*?)\. Tell the user', said)[1].split(', ')
            self.assertEqual([len(told), sum(t.endswith('README.md') for t in told), sum(t.endswith('bundle/LICENSE.txt') for t in told)], [10, 9, 1], said)
        self.assertIn('9 were there already, the same', self.fit(self.clips / 'bundle', into=self.clips / 'bundle/fitted'))       # what it wrote there itself is no clip of the pack

    def came(self, *clips, **more):
        """The texts that `fit` says came with clips, as they lie in the folder of this test's clips."""
        told = re.search(r'Came with them: (.*?)\. Tell the user', self.fit(*clips, into=self.top / f'came_{len(list(self.top.iterdir()))}', **more))
        top = os.path.realpath(self.clips)
        return [Path(os.path.realpath(t)).relative_to(top).as_posix() for t in told[1].split(', ')] if told else []

    def test_a_licence_that_lies_beside_the_sounds_folder_is_named(self):
        """A pack with its sounds in Audio and its licence in Docs went in without a word of it."""
        for n, name in enumerate(('pack/Audio/door.wav', 'set/One/Audio/Steps/run.wav', 'set/Two/ping.wav', 'plain/a/tap.wav', 'odd/Audio/gate.wav')):
            self.clip(name, hit(hz=300 + 50 * n)[:, None])
        for name in ('CREDITS.txt', 'pack/Docs/LICENSE.txt', 'pack/More/Paper/Terms.pdf', 'pack/.git/License.txt', 'pack/More/song.txt', 'set/One/Legal/EULA.txt', 'plain/docs/readme.txt', 'far/License.txt', 'odd/Extras/Paper/Terms.txt'):
            (self.clips / name).parent.mkdir(parents=True, exist_ok=True)
            (self.clips / name).write_text('CC BY 4.0, by A. Recordist', encoding='utf-8')
        link_dir(self.clips / 'pack/Linked', self.clips / 'far')
        self.assertEqual(self.came(self.clips / 'pack'), ['pack/Docs/LICENSE.txt', 'pack/More/Paper/Terms.pdf'])         # and not what lies over a pack that has its own
        self.assertEqual(self.came(self.clips / 'odd'), ['odd/Extras/Paper/Terms.txt'])
        self.assertEqual(self.came(f'door={self.clips / "pack/Audio/door.wav"}'), ['pack/Docs/LICENSE.txt'])              # one of it: what is there for such texts by its name
        self.assertEqual(self.came(f'run={self.clips / "set/One/Audio/Steps/run.wav"}'), ['set/One/Legal/EULA.txt'])
        self.assertEqual(self.came(self.clips / 'set'), ['CREDITS.txt', 'set/One/Legal/EULA.txt'])                        # the second of the two has none of its own
        self.assertEqual(self.came(self.clips / 'set/One'), ['set/One/Legal/EULA.txt'])
        self.assertEqual(self.came(self.clips / 'plain'), ['CREDITS.txt', 'plain/docs/readme.txt'])                       # a readme may say nothing of it
        for top, name in (('tall', 'Sounds/Weapons/Guns/Small/shot.wav'), ('steep', 'Sounds/Weapons/Guns/Small/Old/Worn/shot.wav')):      # the one at the top of a pack with folders in folders
            self.clip(f'{top}/{name}', hit(hz=620)[:, None])
            (self.clips / top / 'License.txt').write_text('CC BY 4.0, by A. Recordist', encoding='utf-8')
        for asked in (f'shot={self.clips / "tall/Sounds/Weapons/Guns/Small/shot.wav"}', self.clips / 'tall/Sounds/Weapons/Guns/Small', self.clips / 'tall/Sounds/Weapons', self.clips / 'steep/Sounds'):
            with self.subTest(asked=str(asked)[-30:]):
                self.assertEqual(self.came(asked), [f'{"steep" if "steep" in str(asked) else "tall"}/License.txt'])
        within = self.clips / 'pack/fitted'
        within.mkdir()
        (within / 'License.txt').write_text('the game', encoding='utf-8')
        self.assertNotIn('fitted/License', self.fit(self.clips / 'pack', into=within))                                    # what goes in is not where it came from

    def test_a_part_is_not_held_against_itself(self):
        path = self.clip('step.wav', np.concatenate([hiss(1.0, -78), hit(0.1), hiss(0.7, -42), hiss(1.0, -78, seed=2)])[:, None])
        self.fit(f'step={path},from=1.0,to=1.75', f'second={path},take=1')
        self.assertGreater(self.row('step.wav')['cut_s'][1], 1.74)
        self.assertAlmostEqual(self.row('second.wav')['cut_s'][1], 1.8, delta=0.02)

    def test_a_clip_that_comes_late_is_named(self):
        """One that began a third of a second in was counted among those that "start within 3 ms", and an agent passed that on."""
        late = self.clip('lift.wav', np.concatenate([silence(0.3), hit(), silence(0.25)])[:, None])
        said = self.fit(f'door={self.clip("door.wav", hit()[:, None])}', f'lift={late},keep')
        self.assertRegex(said, r'they start within \d ms, lift only after 30\d ms, none clips')
        self.assertRegex(said, r'lift\.wav .*0\.30 s before it and 0\.\d\d s after it of silence kept: without keep the silence goes')
        self.assertNotIn('silence kept', self.fit(f'near={self.clip("near.wav", hit()[:, None])},keep'))
        self.assertRegex(self.fit(f'alone={late},keep'), r'Measured as written: alone only after 30\d ms, none clips')

    def test_a_clip_played_lower(self):
        path = self.clip('door.wav', np.concatenate([silence(0.2), tone(0.4, hz=400, fall=0.15)[:, 0], silence(0.2)])[:, None])
        said = self.fit(f'door={path}', f'low={path},semitones=-12', f'high={path},semitones=1')
        self.assertRegex(said, r'low\.wav .*played 12 semitones lower')
        self.assertRegex(said, r'high\.wav .*played 1 semitone higher')
        a, b = self.row('door.wav'), self.row('low.wav')
        self.assertAlmostEqual(b['seconds'] / a['seconds'], 2, delta=0.02)
        self.assertEqual((b['cut_s'], b['asked']), (a['cut_s'], 'door.wav,semitones=-12'))
        self.assertAlmostEqual(self.loud('low.wav'), self.loud('door.wav'), delta=0.2)
        self.assertIn('semitones=30', self.fit(f'x={path},semitones=30', code=1))

    def test_a_clip_made_as_long_as_asked(self):
        clip = self.clip('a.wav', hit(fall=0.1)[:, None])
        said = self.fit(f'a={clip},seconds=0.2', f'b={clip},seconds=x0.5', f'c={clip},semitones=12,seconds=x1', f'd={clip}')
        whole = self.row('d.wav')['seconds']
        for name, want in (('a', 0.2), ('b', whole / 2), ('c', whole)):
            self.assertAlmostEqual(self.row(f'{name}.wav')['seconds'], want, delta=0.001)
        self.assertRegex(said, r'a\.wav .*made 0\.20 s long at its own pitch')
        x = wav.read(self.sounds / 'c.wav')[0][:, 0]
        self.assertAlmostEqual(float(np.argmax(np.abs(np.fft.rfft(x, 1 << 17)))) * RATE / (1 << 17), 800, delta=10)
        self.assertIn('loop and seconds', self.fit(f'e={clip},loop,seconds=1', code=1))
        self.assertIn('can be made', self.fit(f'e={clip},seconds=9', code=1))

    def test_a_sound_put_there_is_changed_by_its_name(self):
        """'Yesterday's card sounds are in the game now. Please shorten turn.wav': it took the agents a copy, a stage and a look into the record."""
        own = self.there('door.wav', at(tone(), -20))
        step, hum = self.clip('a.wav', hit(0.6, fall=0.1)[:, None]), self.clip('b.wav', steady(3.0))
        self.run_it('fit', f'step={step},gain_db=-4', f'hum={hum},loop', f'other={step}', '--into', self.sounds, '--from', 'a friend')
        before = {p: digest(self.sounds / p) for p in self.written()}
        first, loud = self.row('step.wav'), self.loud('step.wav')
        self.assertIn('step was made of a clip, a.wav: fit that again', self.run_it('make', 'step', '--into', self.sounds, code=1))
        self.assertIn('1 made anew', self.fit('step,seconds=x0.5'))
        row = self.row('step.wav')
        self.assertAlmostEqual(row['seconds'], first['seconds'] / 2, delta=0.001)
        self.assertEqual((row['gain_db'], row['from'], row['origin']['clip'], row['before'][0]['sha256']), (-4, 'a friend', 'a.wav', first['sha256']))
        self.assertAlmostEqual(self.loud('step.wav'), loud, delta=0.3)
        was = wav.read(self.sounds / 'step.wav')[0]
        self.fit('step,gain_db=-10')                                        # and only that: what was cut and faded once is not cut and faded again
        now = wav.read(self.sounds / 'step.wav')[0]
        self.assertEqual(len(now), len(was))
        np.testing.assert_allclose(now, was * 10 ** (-6 / 20), atol=2 / 32768)
        self.assertIn('stops dead', self.fit('step,to=0.15,keep'))
        self.fit('step,gain_db=-4')
        self.fit(f"{self.sounds / 'step.wav'},semitones=2")                 # or by its file
        self.assertEqual(self.row('step.wav')['origin'], row['origin'])
        self.assertIn('1 made anew', self.fit('hum,semitones=-2'))
        self.assertTrue(self.row('hum.wav')['loop'])
        self.assertEqual({p: d for p, d in before.items() if p not in ('step.wav', 'hum.wav')}, {p: digest(self.sounds / p) for p in before if p not in ('step.wav', 'hum.wav')})
        said = self.fit('door,seconds=x0.5', code=1)                        # the game's own
        self.assertRegex(said, r'door\.wav .*not made here.*never changed\. A copy of it under another name can be: NAME=\S+door\.wav')
        self.assertEqual(digest(own), before['door.wav'])
        self.there('step.wav', at(tone(), -20))
        self.assertIn('changed since', self.fit('step,seconds=x0.5', code=1))

    def test_a_clock_goes_round_in_step(self):
        x = silence(5.5) + hiss(5.5, -72)
        for a in np.arange(0.25, 5.5, 1.0):
            part = x[int(a * RATE):][:9600]
            part += hit()[:len(part)]
        self.fit(f'clock={self.clip("clock.wav", x[:, None])},loop')
        y, _ = wav.read(self.sounds / 'clock.wav')
        self.assertAlmostEqual((len(y) / RATE) % 1.0, 0.0, delta=0.01)
        x = x[:int(5.0 * RATE), None]                                         # whole seconds of it: as it was
        self.assertIn('joined already', self.fit(f'four={self.clip("four.wav", x)},loop'))
        self.assertEqual(wav.info(self.sounds / 'four.wav')['frames'], len(x))
        short = silence(1.5) + hiss(1.5, -72)                                  # two ticks: they came a second and then half a one apart
        for a in (0.2, 1.2):
            short[int(a * RATE):][:5760] += hit(0.12, 1600, 0.02)
        said = self.fit(f'two={self.clip("two.wav", short[:, None])},loop')
        self.assertRegex(said, r'two\.wav .*goes round from strike to strike, 1 beat of 1\.00 s; its ends met as they were, out of step: loop,keep leaves it so')
        self.assertAlmostEqual(wav.info(self.sounds / 'two.wav')['frames'] / RATE, 1.0, delta=0.003)
        self.assertIn('joined already', self.fit(f'as_it_was={self.clip("two.wav", short[:, None])},loop,keep'))
        self.assertEqual(wav.info(self.sounds / 'as_it_was.wav')['frames'], len(short))
        self.assertRegex(self.fit(f'left={self.clip("two.wav", short[:, None])},loop,keep'), r'a loop that joined already; its beat is 1\.00 s, and 0\.50 s over its join')
        ends = silence(4.6) + hiss(4.6, -72)                                      # 0.8 s at each of its ends: they were taken for a rest of its own
        for a in 0.8 + np.arange(4):
            ends[int(a * RATE):][:5760] += hit(0.12, 1600, 0.02)
        self.assertRegex(self.fit(f'ends={self.clip("ends.wav", ends[:, None])},loop'), r'ends\.wav .*goes round from strike to strike, 3 beats of 1\.00 s; its ends met as they were, out of step')
        self.assertAlmostEqual(wav.info(self.sounds / 'ends.wav')['frames'] / RATE, 3.0, delta=0.012)
        self.assertRegex(self.fit(f'stops={self.clip("stops.wav", np.concatenate([ends, hiss(1.0, -72)])[:, None])},loop'), r'stops\.wav .*its beat is 1\.00 s, and 2\.60 s over its join')
        self.assertNotIn('its beat', self.fit(f'steady={self.clip("steady.wav", x)},loop'))
        self.fit(f'again={self.sounds / "as_it_was.wav"}')                        # nor is it put into step when it goes on from here
        self.assertEqual(wav.info(self.sounds / 'again.wav')['frames'], len(short))

    def test_a_clock_that_ends_half_a_beat_earlier_goes_round_with_a_beat_less(self):
        """A tick is not its tock: of an odd number of them two of a kind meet where it goes round. The help says how to leave one out."""
        self.assertIn('to= half a beat before the end that the line names leaves one out', ' '.join(self.help_of('fit').split()))
        for many, first in ((6, 0.2), (8, 0.25), (11, 0.45)):
            x = silence(many * 0.6 - 0.25) + hiss(many * 0.6 - 0.25, -72)
            for k in range(many):
                part = x[int((first + 0.6 * k) * RATE):][:5760]
                part += hit(0.12, (1600, 1100)[k % 2], 0.02)[:len(part)]
            clock, found = self.clip(f'clock{many}.wav', x[:, None]), []
            for name in ('whole', 'less'):
                to = f',to={found[0][0] - found[0][2] / 2:.2f}' if found else ''
                said = self.fit(f'{name}{many}={clock},loop{to}')
                line = re.search(r', [\d.]+-([\d.]+) s; goes round from strike to strike, (\d+) beats of ([\d.]+) s', said)
                self.assertTrue(line, said)
                found.append((float(line[1]), int(line[2]), float(line[3])))
            self.assertEqual(found[1][1], found[0][1] - 1, found)

    def test_a_loop_that_was_made_here_is_not_closed_again(self):
        """A fan of a third of a second, picked out of several: it was closed once more, to a fifth of one, and one a little shorter was refused."""
        t = seconds(0.6)
        for i, cut in enumerate((0.6, 0.45)):
            fan = (0.2 * np.sin(2 * np.pi * 110 * t) * (1 + 0.6 * np.sin(2 * np.pi * 7.3 * t)) + 0.05 * np.sin(2 * np.pi * 331 * t))[:int(cut * RATE), None]
            self.fit(f'fan_{i}={self.clip("fan.wav", fan)},loop', into=self.top / 'choice')
            picked = self.top / f'choice/fan_{i}.wav'
            self.fit(f'fan_{i}={picked}')
            self.fit(f'as_loop_{i}={picked},loop')
            for name in (f'fan_{i}.wav', f'as_loop_{i}.wav'):
                self.assertEqual(wav.info(self.sounds / name)['frames'], wav.info(picked)['frames'])
                self.assertTrue(self.row(name)['loop'])
        self.assertLess(wav.info(picked)['frames'], clips.LEAST_LOOP_S * RATE)

    def test_a_clip_that_lies_here_is_meant_before_a_sound_of_the_folder(self):
        """A recorded coin.wav where one works, and a coin made of values in the game: the recipe was made again, and the recording not looked at."""
        self.make('coin=retro.coin', 'jump=retro.jump')
        self.clip('coin.wav', np.concatenate([hit(), silence(0.2)])[:, None])
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.clips)
        self.assertIn('coin.wav was made here (retro.coin', self.fit('coin.wav,seconds=0.3', code=1))
        self.fit('coin.wav,seconds=0.3', '--replace')
        self.assertEqual((self.row('coin.wav')['made'], self.row('coin.wav')['clip']), ('clip', 'coin.wav'))
        os.chdir(self.sounds)                                            # the very file that stands there is that sound
        self.fit('jump.wav,seconds=0.12', into=Path('.'))
        self.assertEqual(self.row('jump.wav')['made'], 'recipe')

    def test_a_loop_that_no_beat_can_be_cut_from_stays_as_it_is(self):
        """Two knocks in a quarter of a second, whose ends meet: from the one to the other is too short to go round, and a fade would lay them over each other."""
        x = silence(0.4) + hiss(0.4, -72)
        for a in (0.05, 0.3):
            x[int(a * RATE):][:2400] += hit(0.05, 1600, 0.01)
        self.assertTrue(clips.joins(x[:, None]) and not clips.in_step(x[:, None]))
        self.assertIn('a loop that joined already', self.fit(f'knock={self.clip("knock.wav", x[:, None])},loop'))
        self.assertEqual(wav.info(self.sounds / 'knock.wav')['frames'], len(x))

    def test_single_sounds_of_a_games_own_recording(self):
        """Four steps in game/sounds/steps.wav: `fit steps.wav,takes=3` was refused, though none of what it writes is called that."""
        own = self.there('steps.wav', np.concatenate([np.r_[hit(0.2, fall=0.02), silence(0.45)] for _ in range(4)])[:, None])
        before = digest(own)
        self.fit('steps.wav,takes=3')
        self.fit('steps,strikes=2', '--replace')
        self.assertEqual(self.written(), ['steps.wav', 'steps_1.wav', 'steps_2.wav', 'steps_3.wav'])
        self.assertEqual([self.row(f'steps_{n}.wav')['asked'] for n in (1, 2, 3)], ['steps.wav,strikes=2'] * 2 + ['steps.wav,takes=3'])
        for asked in ('steps.wav,semitones=1', 'steps.wav,take=2', 'steps.wav,loop'):
            self.assertIn('was not made here, so it is never changed', self.fit(asked, code=1))
        self.there('one.wav', hit()[:, None])
        self.assertIn('one.wav is there already and was not made here', self.fit('one,takes', code=1))
        self.assertEqual(digest(own), before)

    def test_what_was_changed_meanwhile_is_not_lost(self):
        """Two commands that changed one sound at once: what the first had done to it was gone, and both said that they had done it."""
        self.fit(f'door={self.clip("door.wav", hit()[:, None])}')
        self.make('coin=retro.coin')
        real, others = quick._follows, {'door,gain_db=-6': 'door,semitones=3', 'coin,gain_db=-6': 'coin,base_hz=1500'}
        for asked, other in others.items():
            def first(args, here, files):
                with mock.patch.object(quick, '_follows', real):
                    self.fit(other)
                return real(args, here, files)
            with mock.patch.object(quick, '_follows', first):
                self.assertRegex(self.fit(asked, code=1), r'\w+\.wav was changed by another command while this one made it anew: run this again')
            self.fit(asked)
        self.assertEqual((self.row('coin.wav')['values']['base_hz'], self.row('coin.wav')['gain_db'], self.row('door.wav')['gain_db']), (1500, -6, -6))
        self.assertEqual([len(self.row(name)['before']) for name in ('coin.wav', 'door.wav')], [2, 2])

    def test_takes_of_a_sound_replace_no_others_unasked(self):
        self.make('step=impact.thud,variants=3')
        self.fit(f'step={self.clip("walk.wav", np.concatenate([np.r_[hit(), silence(0.4)] for _ in range(3)])[:, None])}')
        before = {p: digest(self.sounds / p) for p in self.written()}
        said = self.fit('step,takes=3', code=1)
        self.assertIn('step_1.wav was made here (impact.thud', said)
        self.assertEqual({p: digest(self.sounds / p) for p in self.written()}, before)
        self.fit('step,takes=3', '--replace')
        self.assertEqual({self.row(f'step_{i}.wav')['made'] for i in (1, 2, 3)}, {'clip'})
        self.fit('step,take=2')                                            # one of them takes its place, as it is asked to
        self.assertAlmostEqual(self.row('step.wav')['seconds'], self.row('step_2.wav')['seconds'], delta=0.01)

    @unittest.skipUnless(Path(__file__.upper()).exists(), 'here two spellings are two files')
    def test_a_folder_in_other_letters_is_the_same_folder(self):
        """UI/open, and then ui/open: the one file got a second row, without the author and the licence that the first had, and could be joined to what they forbid."""
        library = self.recordings()

        def fit(*asked, code=0):
            return self.run_it('fit', *asked, '--into', self.sounds, '--library', library, code=code)
        fit('UI/door=knock/knock')
        fit(f'ui/door={self.top / "knock/knock.wav"}')
        rows = json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual({name: row['author'] for name, row in rows.items()}, {'UI/door.wav': 'who recorded the knock'})
        self.assertIn('CC-BY-SA-4.0 asks that the sound carry it', fit('gate=ui/door.wav+latch/latch', code=1))
        fit('ui/door,semitones=2')                                         # and it is changed by either name
        fit('UI/DOOR,gain_db=-3')
        rows = json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual([(name, len(row['before'])) for name, row in rows.items()], [('UI/door.wav', 2)])
        (self.sounds / 'UI').rename(self.sounds / 'uI')                    # the folder's own name in other letters since
        fit('ui/door,gain_db=-2')
        rows = json.loads((self.top / 'game/sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual([(name, len(row['before'])) for name, row in rows.items()], [('UI/door.wav', 3)])

    @unittest.skipUnless(Path(__file__.upper()).exists(), 'here two spellings are two files')
    def test_a_candidate_is_the_same_in_another_spelling(self):
        """'choice/door.wav' for Door.wav: its author, its licence and its level were not found."""
        self.fit(f'Door={self.clip("a.wav", hit()[:, None])}', '--from', 'recorded by A. Person', '--level', '-24', into=self.top / 'choice')
        self.fit(f'door={self.top / "choice/door.wav"}')
        self.assertEqual(self.row('door.wav')['from'], 'recorded by A. Person')
        self.assertIn('origin', self.row('door.wav'))

    def test_a_clip_named_as_it_lies_in_the_games_folder_is_found_there(self):
        """'fit coin=coin.wav,semitones=-2 --into sounds': the clip meant is the one in sounds, where nothing of that name lies in the folder one works in."""
        self.fit(f"step={self.clip('a.wav', hit(0.6, fall=0.1)[:, None])}", f"latch={self.clip('b.wav', hit(0.3, hz=900)[:, None])}")
        long = self.row('step.wav')['seconds']
        self.assertIn('1 made anew', self.fit('step=step.wav,semitones=-12'))
        self.assertAlmostEqual(self.row('step.wav')['seconds'], 2 * long, delta=0.01)
        self.fit('both=step.wav+latch.wav')
        self.assertEqual([part['clip'] for part in self.row('both.wav')['parts']], ['step.wav', 'latch.wav'])
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.top)
        wav.write(self.top / 'step.wav', hit(0.2, hz=300)[:, None], rate=RATE, bits=16)         # but where one lies here it is that
        self.fit('here=step.wav')
        self.assertLess(self.row('here.wav')['seconds'], long)
        self.assertRegex(self.fit('x=nowhere.wav', code=1), r'nowhere\.wav: no such file, here or in \S+sounds')

    def test_which_files_came_of_a_clip_with_many_is_said(self):
        """Four clips from another tool gave 48 files, and the agent could not tell which of them was the dog."""
        strikes = np.concatenate([np.concatenate([hit(0.12, hz=300 + 10 * i), np.zeros(RATE // 2)]) for i in range(26)])[:, None]
        said = self.fit(f"{self.clip('dog.wav', strikes)},takes", str(self.clip('door.wav', hit(0.6)[:, None])))
        self.assertIn('Of dog.wav 26 files, dog_1 to dog_26', said)
        self.assertNotIn('Of door.wav', said)
        self.assertNotIn(' files, ', self.fit(f"few={self.clip('few.wav', strikes[:3 * RATE])},takes"))         # each has a line of its own

    def test_a_large_folder_is_not_called_a_smaller_one(self):
        """Only every second file of a folder with 56 was measured, and it was said to hold 28."""
        x = at(tone(0.1), -20)
        for i in range(folder.MEASURED + 2):
            self.there(f'n{i}.wav', x)
        half = folder.MEASURED // 2 + 1
        self.assertIn(f'sounds holds {2 * half} sounds, and of the {half} measured {half} one-shots, usually -20.0 LUFS',
                      self.make('coin=retro.coin').replace(str(self.sounds), 'sounds'))

    def test_how_loud_a_loop_comes_where_there_is_none_to_follow_is_said(self):
        self.there('door.wav', at(tone(), -20))
        self.assertIn('follow them, a loop 12 dB softer', self.fit(f"hum={self.clip('b.wav', steady(3.0))},loop"))
        self.assertNotIn('softer', self.fit(f"step={self.clip('a.wav', hit(0.6)[:, None])}"))
        self.assertNotIn('dB softer', self.fit(f"buzz={self.clip('c.wav', steady(3.0, hz=140))},loop"))             # there is one now

    def test_either_command_changes_what_the_other_made(self):
        self.fit(f"step={self.clip('a.wav', hit(0.6, fall=0.1)[:, None])}")
        self.make('coin=retro.coin', 'blip=retro.blip')
        self.fit('coin,seconds=0.2')                                         # made of values: they make it anew
        self.assertEqual(self.row('coin.wav')['made'], 'recipe')
        self.assertAlmostEqual(self.row('coin.wav')['seconds'], 0.2, delta=0.01)
        self.fit('coin,semitones=3')                                         # which only a clip can be given
        self.assertEqual((self.row('coin.wav')['made'], self.row('coin.wav')['origin']['recipe']), ('clip', 'retro.coin'))
        half = self.row('step.wav')['seconds'] / 2
        said = self.make('step,seconds=x0.5', 'blip,base_hz=900')
        self.assertEqual(said.count('1 made anew'), 2)
        self.assertAlmostEqual(self.row('step.wav')['seconds'], half, delta=0.001)
        self.assertEqual(self.row('blip.wav')['values']['base_hz'], 900)

    def test_a_loop_played_lower_still_joins(self):
        t = np.arange(2 * RATE) / RATE
        path = self.clip('hum.wav', at(np.sin(2 * np.pi * 100 * t) + 0.3 * np.sin(2 * np.pi * 250 * t), -20))
        self.there('old.wav', at(tone(), -20), rate=44100)
        said = self.fit(f'hum={path},loop', f'deep={path},loop,semitones=-7')
        self.assertIn('a loop that joined already', said)
        self.assertNotIn('does not meet', said)
        self.assertAlmostEqual(self.row('deep.wav')['seconds'] / self.row('hum.wav')['seconds'], 2 ** (7 / 12), delta=0.001)

    def test_a_clip_cut_while_it_sounds_fades_out(self):
        t = np.arange(2 * RATE) / RATE
        path = self.clip('ring.wav', (0.3 * np.sin(2 * np.pi * 330 * t) * np.exp(-t / 2))[:, None])
        said = self.fit(f'ring={path},to=0.5', f'dead={path},to=0.5,keep', f'all={path}')
        self.assertRegex(said, r'ring\.wav .*cut while it sounds: its last 0\.10 s fade out')
        self.assertRegex(said, r'dead\.wav .*stops dead while it sounds: without keep its last 0\.10 s would fade out')
        self.assertEqual(said.count('fade out'), 2)
        self.assertNotIn('fade out', self.fit(f'end={path},from=0.5,keep', f'late={path},from=0.5'))

    def test_a_clip_that_ends_while_it_sounds_is_said_to(self):
        rain = self.clip('rain.wav', hiss(3.0, -25)[:, None])
        t = np.arange(RATE) / RATE                                      # dies away to its very end, 35 dB down there
        ring = self.clip('ring.wav', (0.5 * np.sin(2 * np.pi * 440 * t) * 10 ** (-35 * t / 20))[:, None])
        said = self.fit(f'rain={rain}', f'ring={ring}', f'bell={self.clip("bell.wav", hit()[:, None])}')
        self.assertEqual(said.count('still sounds where the clip ends'), 1)
        words = re.search(r'rain\.wav .*still sounds where the clip ends: (to=2\.99) fades it out, loop makes it go round', said)
        self.assertIn('its last 0.15 s fade out', self.fit(f'rain={rain},{words[1]}', '--replace'))           # the very words it gave
        self.assertNotIn('still sounds', self.fit(f'round={rain},loop', f'kept={rain},keep'))

    def test_a_clip_with_a_fade_of_its_own_is_not_said_to_sound_still(self):
        """Ten of twelve cues that an agent had made with a fade of 36 ms each were said to sound still where they end, so that it made them all again."""
        beep = 0.4 * np.sin(2 * np.pi * 660 * np.arange(RATE // 4) / RATE)
        clips = {ms: self.clip(f'b{ms}.wav', (beep * np.minimum(1, np.arange(len(beep), 0, -1) * 1000 / RATE / ms))[:, None]) for ms in (4, 20, 36)}
        said = self.fit(*(f'b{ms}={path}' for ms, path in clips.items()))
        self.assertEqual(re.findall(r'(b\d+)\.wav .*still sounds where the clip ends', said), ['b4'])

    def test_one_that_was_made_here_brings_its_origin_along(self):
        """Of a candidate made from a recording that asks for a credit, the game's record said only the candidate's name."""
        pack, library, choice = self.top / 'pack', self.top / 'library', self.top / 'choice'
        pack.mkdir()
        wav.write(pack / 'knock.wav', np.concatenate([silence(0.2), hit(), silence(0.3)])[:, None], bits=16)
        samples.add(pack, library, licence='CC-BY-4.0', pack='doors', author='A. Recordist', page='https://example.invalid/p')
        self.run_it('fit', 'door_1=doors/knock', 'door_2=doors/knock,semitones=-3', '--into', choice, '--library', library)
        self.make('coin=retro.coin,base_hz=700', into=choice)
        self.assertIn('A. Recordist', self.fit(f'door={choice / "door_2.wav"}', f'pay={choice / "coin.wav"}'))
        door, pay = self.row('door.wav'), self.row('pay.wav')
        self.assertEqual((door['clip'], door['licence'], door['author'], door['page']), ('door_2.wav', 'CC-BY-4.0', 'A. Recordist', 'https://example.invalid/p'))
        self.assertEqual((door['origin']['clip'], door['origin']['asked']), ('doors/knock', 'doors/knock,semitones=-3'))
        self.assertEqual((pay['origin']['recipe'], pay['origin']['values']['base_hz']), ('retro.coin', 700))
        self.run_it('fit', f'door={self.sounds / "door.wav"},gain_db=-6', '--into', self.sounds, '--replace')            # and once more, out of the game itself
        again = self.row('door.wav')
        self.assertEqual((again['licence'], again['origin'], again['before'][0]['gain_db']), ('CC-BY-4.0', door['origin'], 0))
        self.there('door.wav', at(tone(), -20))
        other = self.fit_row(self.sounds / 'door.wav', 'other')                                                    # changed since: the record speaks of another,
        self.assertEqual(('origin' in other, 'author' in other, [r['author'] for r in folder.owed(other)]), (False, False, ['A. Recordist']))      # which may still be in it

    def fit_row(self, path, name):
        self.fit(f'{name}={path}')
        return self.row(f'{name}.wav')

    def test_the_seventh_of_quick_steps(self):
        steps = np.concatenate([p for _ in range(9) for p in (hit(0.12, fall=0.02), silence(0.2))])
        path = self.clip('steps.wav', np.concatenate([silence(0.3), hit(1.0, fall=0.2), silence(0.4), steps])[:, None])
        self.fit(f'seventh={path},take=7')
        self.assertAlmostEqual(self.row('seventh.wav')['cut_s'][0], 1.7 + 5 * 0.32, delta=0.02)

    def test_even_makes_those_alike_that_were_made_at_levels_of_their_own(self):
        """A coin made at -24 LUFS and a jump at -18 were named with --even, and stayed 6 dB apart."""
        self.make('coin=retro.coin', '--level', '-24')
        self.make('jump=retro.jump', '--level', '-18')
        self.make('coin', 'jump', '--even')
        self.assertAlmostEqual(self.loud('coin.wav'), self.loud('jump.wav'), delta=0.2)
        self.fit(f'knock={self.clip("a.wav", hit()[:, None])}', '--level', '-30')
        self.fit('knock', 'coin', 'jump', '--even')
        self.assertAlmostEqual(self.loud('knock.wav'), self.loud('jump.wav'), delta=0.2)
        level = self.loud('jump.wav')
        for name, over in (('a', 0.6), ('b', 0.7), ('c', 0.8), ('d', 0.9)):        # named once more they are what they are, though a little louder ones have come beside them
            self.there(f'own_{name}.wav', at(tone(0.3), level + over))
        self.assertIn('2 were there already, the same', self.make('coin', 'jump', '--even'))
        self.fit('knock', '--even')
        self.assertAlmostEqual(self.loud('knock.wav'), level, delta=0.1)
        self.make('new=ui.open', 'coin', '--even')                                 # and one that is new comes to them, not they to it
        self.assertAlmostEqual(self.loud('new.wav'), level, delta=0.1)
        for name in 'abcd':
            self.there(f'own_{name}.wav', at(tone(0.3), level + 6))
        for name in 'efghij':
            self.there(f'own_{name}.wav', at(tone(0.3), level + 6))
        self.make('coin', '--even')                                                # but one by itself comes to what the folder is
        self.assertAlmostEqual(self.loud('coin.wav'), level + 6, delta=0.3)

    def test_even_brings_a_recipes_sound_and_a_clip_to_one_level(self):
        """The coin came to what the folder was then, and the step to what it was with that coin: they stayed 1.5 dB apart."""
        for asked, by in ((('coin', 'step'), self.fit), (('step', 'coin'), self.make), (('step', 'coin', 'new=ui.open'), self.make)):
            self.make('coin=retro.coin', '--level', '-24', '--replace')
            self.fit(f'step={self.clip("step.wav", hit()[:, None])}', '--level', '-18', '--replace')
            said = by(*asked, '--even')
            self.assertAlmostEqual(self.loud('coin.wav'), self.loud('step.wav'), delta=0.15)
            self.assertAlmostEqual(self.loud('step.wav'), -21, delta=0.2)
        self.assertAlmostEqual(self.loud('new.wav'), -21, delta=0.2)
        self.assertRegex(said, r'come to -21 LUFS')

    def test_a_level_asked_for_a_loop_alone_is_the_loops(self):
        """`--level -32`, read off the hum that was there, brought the new one 12 dB under it."""
        hum = self.clip('hum.wav', np.convolve(hiss(4.0, -20), np.ones(8) / 8, mode='same')[:, None])
        self.there('coin.wav', at(tone(), -16))
        said = self.run_it('fit', f'hum={hum},loop', '--into', self.sounds, '--level', '-32')
        x, _ = wav.read(self.sounds / 'hum.wav')
        self.assertAlmostEqual(loudness.loop_integrated(np.asarray(x, float)), -32, delta=0.3)
        self.assertIn('sounds holds 1 one-shot, usually -16.0 LUFS, 48 kHz mono WAV: the new sounds follow them, at -32 LUFS as asked', said.replace(str(self.top / 'game') + os.sep, ''))
        self.run_it('fit', f'low={hum},loop', f'door={self.clip("door.wav", hit()[:, None])}', '--into', self.sounds, '--level', '-20')
        x, _ = wav.read(self.sounds / 'low.wav')
        self.assertAlmostEqual(loudness.loop_integrated(np.asarray(x, float)), -20 - folder.BED_UNDER_DB, delta=0.3)
        self.assertAlmostEqual(self.loud('door.wav'), -20, delta=0.2)

    def test_takes_loops_and_parts(self):
        steps = np.concatenate([p for v in (0.5, 0.06, 0.4) for p in (silence(0.3), hit(0.2, fall=0.03, level=v))])
        self.clip('steps.wav', steps[:, None])
        self.clip('rain.wav', (np.convolve(hiss(5.0, -20), np.ones(4) / 4, mode='same'))[:, None])
        c = self.clips
        self.fit(f'step={c / "steps.wav"},takes', f'rain={c / "rain.wav"},loop', f'one={c / "steps.wav"},from=0.7,to=1.05', f'raw={c / "steps.wav"},to=0.6,keep')
        self.assertEqual(self.written(), ['one.wav', 'rain.wav', 'raw.wav', 'step_1.wav', 'step_2.wav', 'step_3.wav'])
        self.assertTrue(wav.info(self.sounds / 'rain.wav')['loops'])
        self.assertAlmostEqual(wav.info(self.sounds / 'raw.wav')['frames'] / RATE, 0.6, delta=0.002)      # its silence is part of it
        self.assertLess(wav.info(self.sounds / 'one.wav')['frames'] / RATE, 0.26)                        # `from` and `to`: where to look for the sound
        self.assertEqual(self.row('rain.wav')['loop'], True)

    def test_one_of_the_sounds_of_a_clip(self):
        clip = self.clip('three.wav', np.concatenate([p for hz in (300, 600, 1200) for p in (silence(0.3), hit(0.2, hz=hz, fall=0.03))])[:, None])
        said = self.fit(f'mid={clip},take=2', f'all={clip}')
        x, _ = wav.read(self.sounds / 'mid.wav')
        self.assertLess(len(x) / RATE, 0.3)
        self.assertAlmostEqual(np.argmax(np.abs(np.fft.rfft(np.asarray(x, float)[:, 0]))) * RATE / len(x), 600, delta=12)
        self.assertRegex(said, r'mid\.wav.*the 2nd of its 3 sounds')
        self.assertRegex(said, r'all\.wav.*3 sounds .*0\.79-1\.0\d, 1\.')
        self.assertIn('it holds 3 sounds', self.fit(f'x={clip},take=4', code=1))
        self.assertIn('neither', self.fit(f'x={clip},take=2,loop', code=1))

    def test_strikes_in_pairs_are_counted_one_by_one(self):
        """Eight, in pairs, over the noise of a room: it said that there were four, and to take four of them, which gave pairs."""
        x = hiss(3.0, -52)
        for i in range(4):
            for a in (0.1 + 0.6 * i, 0.32 + 0.6 * i):
                x[int(a * RATE):][:14400] += hit(0.3, 500, 0.05)
        path = self.clip('pairs.wav', x[:, None])
        said = self.fit(f'pairs={path},takes')
        self.assertIn('one sound, for no silence parts it: strikes=4 cuts 4 of its 8 strikes out, loop makes it go round', said)
        self.fit(f'one={path},strikes=4')
        self.assertLess(max(self.row(f'one_{n}.wav')['seconds'] for n in (1, 2, 3, 4)), 0.24)

    def test_takes_leaves_what_no_silence_parts_as_it_is_and_says_what_a_number_does(self):
        """'These came from another tool: a door, a dog, rain that plays all the time': one `takes` for the whole folder put 35 pieces of the rain into the game."""
        rain = hiss(6.0, -34)
        for i in range(24):
            drop = hit(0.05, hz=700 + 90 * (i % 7), fall=0.008, level=0.25 + 0.05 * (i % 4))
            rain[int((0.1 + 0.23 * i + 0.01 * (i % 3)) * RATE):][:len(drop)] += drop
        self.clip('rain.wav', rain[:, None])
        self.clip('dog.wav', np.concatenate([p for _ in range(3) for p in (hit(0.3), silence(0.5))])[:, None])
        said = self.fit(self.clips, 'takes')
        self.assertEqual(self.written(), ['dog_1.wav', 'dog_2.wav', 'dog_3.wav', 'rain.wav'])
        self.assertRegex(said, r'rain\.wav .*one sound, for no silence parts it: takes=4 cuts 4 of its \d\d strikes out, loop makes it go round')
        self.fit(f"drop={self.clips / 'rain.wav'},takes=4")
        self.assertEqual([p for p in self.written() if p.startswith('drop')], [f'drop_{i}.wav' for i in (1, 2, 3, 4)])
        self.assertNotIn('silence between them', self.fit(f"all={self.clips / 'rain.wav'}"))
        self.assertRegex(self.fit(f"one={self.clip('door.wav', hit(0.6)[:, None])},takes"), r'one\.wav .*one sound only')

    def test_take_counts_what_a_search_lists(self):
        """A search told of ten steps; take=1 gave five seconds of them, the first of three with silence between them, and take=5 the fifth of ten."""
        x = np.concatenate([silence(0.3), *[p for _ in range(9) for p in (hit(0.12, fall=0.02), silence(0.2))], silence(0.4), hit(0.12, hz=900, fall=0.02), silence(0.2)])
        path = self.clip('steps.wav', x[:, None])
        listed = clips.held(x[:, None])
        self.assertEqual(len(listed), 10)
        self.fit(*[f's{n}={path},take={n}' for n in (1, 2, 10)])
        for n in (1, 2, 10):
            self.assertAlmostEqual(self.row(f's{n}.wav')['cut_s'][0], listed[n - 1][0], delta=0.01)
            self.assertLess(self.row(f's{n}.wav')['seconds'], 0.2)
        said = self.fit(f'all={path}')                                        # by silence there are two, so the times are what to go by
        self.assertRegex(said, r'holds 2 sounds with silence between them \(0\.\d\d-\d\.\d\d, 3\.\d\d-3\.\d\d s\), kept as one: takes writes a file each, from= and to= cut one out')

    def test_an_end_that_was_named_is_the_end(self):
        """Steps cut to the hundredth came out up to 90 ms shorter, their tails taken for the recording's hiss: three more commands to win them back."""
        step = hit(0.6, fall=0.05, level=0.5)
        path = self.clip('steps.wav', (np.concatenate([silence(0.4), step, silence(0.6)]) + hiss(1.6, -45))[:, None])
        self.fit(f'named={path},from=0.4,to=0.66', f'far={path},from=0.4,to=1.5', f'free={path}')
        self.assertAlmostEqual(self.row('named.wav')['cut_s'][1], 0.66, delta=0.002)
        self.assertEqual(self.row('far.wav')['cut_s'][1], self.row('free.wav')['cut_s'][1])         # a second of hiss is not what was meant
        self.assertLess(self.row('far.wav')['cut_s'][1], 0.70)
        clean = self.clip('clean.wav', np.concatenate([hit(0.1, fall=0.01), silence(0.4)])[:, None])
        noisy = self.clip('noisy.wav', (np.concatenate([silence(0.4), step]) + hiss(1.0, -45))[:int(0.66 * RATE), None])
        self.fit(f'short={clean},to=0.2', f'unnamed={noisy}')
        self.assertLess(self.row('short.wav')['seconds'], 0.09)                                    # silence is no tail, ...
        self.assertLess(self.row('unnamed.wav')['cut_s'][1], 0.60)                                 # and an end nobody named is the sound's

    def test_a_cut_out_of_a_rumble_has_no_offset(self):
        t = np.arange(3 * RATE) / RATE
        x = 0.08 * np.sin(2 * np.pi * 1.5 * t)
        x[RATE // 2:RATE // 2 + RATE // 5] += hit(0.2)
        path = self.clip('rumble.wav', x[:, None])
        said = self.fit(f'cut={path},from=0.49,to=0.7', f'kept={path},from=0.49,to=0.7,keep', f'low={path},from=0.49,to=0.7,semitones=-3', f'round={path},from=1.0,to=2.55,loop')
        self.assertNotIn('offset', said)
        for name in ('cut.wav', 'kept.wav', 'low.wav', 'round.wav'):
            y = wav.read(self.sounds / name)[0]
            self.assertLess(abs(float(np.mean(y))), 0.0005, name)
            if name != 'round.wav':
                self.assertLess(float(np.max(np.abs(y[[0, -1]]))), 0.001, name)                    # and no step at its ends instead

    def test_a_lopsided_thump_leaves_the_silence_after_it_silent(self):
        """Its mean was taken for an offset: the silence after it was lifted, and kept as its tail."""
        thump = 0.8 * np.exp(-np.arange(int(0.1 * RATE)) / (0.012 * RATE)) * np.sin(np.linspace(0, 3 * np.pi, int(0.1 * RATE)))
        path = self.clip('thump.wav', np.concatenate([thump, silence(0.4)])[:, None])
        self.fit(f'whole={path}', f'cut={path},to=0.3')
        for name in ('whole.wav', 'cut.wav'):
            self.assertLess(self.row(name)['seconds'], 0.12, name)
        offset = self.clip('offset.wav', 0.02 + np.concatenate([hit(0.2, fall=0.02), silence(0.3)])[:, None])      # one that is there all along is taken out
        self.fit(f'level={offset}')
        self.assertLess(self.row('level.wav')['seconds'], 0.2)

    def test_options_after_a_space(self):
        path, other = self.clip('a.wav', hit(0.6, fall=0.1)[:, None]), self.clip('b.wav', hit(hz=700)[:, None])
        self.fit(f'step={path}', 'seconds=0.2', 'gain_db=-3')
        self.assertAlmostEqual(self.row('step.wav')['seconds'], 0.2, delta=0.001)
        self.assertEqual((self.row('step.wav')['gain_db'], self.row('step.wav')['asked']), (-3, 'a.wav,seconds=0.2,gain_db=-3'))
        self.fit(f'round={self.clip("hum.wav", steady(2.0))}', 'loop')
        self.assertTrue(self.row('round.wav')['loop'])
        self.make('coin=retro.coin', 'base_hz=900')
        self.assertEqual(self.row('coin.wav')['values']['base_hz'], 900)
        (self.top / 'takes').mkdir()                                           # a folder of that name is no option
        wav.write(self.top / 'takes' / 'one.wav', hit(hz=500)[:, None])
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(self.top)
        self.fit('takes', f'step2={path}')
        self.assertIn('one.wav', self.written())
        before = self.written()
        said = self.fit(f'x={path}', f'y={other}', 'seconds=0.2', code=1)      # whose?
        self.assertIn(f'seconds=0.2 stands alone: an option follows its sound after a comma, x={path},seconds=0.2', said)
        self.assertEqual(self.written(), before)

    def test_what_was_picked_is_what_goes_in(self):
        choice = self.top / 'choice'
        door = np.concatenate([hiss(0.5, -80, 1), hiss(0.3, -56, 2), hit(), hiss(0.2, -54, 3), hiss(0.5, -80, 4)])           # a latch before it and a rattle after
        self.run_it('fit', f"door={self.clip('door.wav', door[:, None])}", f"rain={self.clip('rain.wav', hiss(4, -30, 5)[:, None])},loop", '--into', choice)
        self.run_it('make', 'coin=retro.coin', 'hover=ui.hover', '--into', choice)
        said = self.fit(f'door={choice / "door.wav"}', f'rain={choice / "rain.wav"}', f'coin={choice / "coin.wav"}', f'hover={choice / "hover.wav"}')
        for name in ('door', 'rain', 'coin', 'hover'):
            with self.subTest(name=name):
                a, b = (np.asarray(wav.read(folder_ / f'{name}.wav')[0], float) for folder_ in (choice, self.sounds))
                self.assertEqual(len(a), len(b))
                self.assertLess(np.max(np.abs(a - b)), 1e-3)
        self.assertGreater(wav.info(choice / 'door.wav')['frames'], 40000)
        self.assertTrue(self.row('rain.wav')['loop'])
        self.assertRegex(said, r'hover\.wav.*9 dB softer than the rest, as it was made')
        self.assertNotRegex(said, r'coin\.wav.*softer')
        again = self.fit(f'door={choice / "door.wav"},keep', f'latch={choice / "door.wav"},to=0.4', f'drops={choice / "rain.wav"},takes=1', f'bed={choice / "rain.wav"},keep', f'loud={choice / "hover.wav"},gain_db=0', code=0, into=self.top / 'game' / 'asked')
        self.assertNotIn('softer', again)
        self.assertLess(wav.info(self.top / 'game/asked/latch.wav')['frames'], 9600)
        rows = json.loads((self.top / 'game/asked.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual([name for name, row in rows.items() if row['loop']], ['bed.wav'])

    def test_a_part_with_nothing_but_hiss_is_said_to_hold_nothing(self):
        path = self.clip('door.wav', np.concatenate([hiss(0.5, -60, 1), hit(), hiss(0.5, -60, 2)])[:, None])
        said = self.fit(f'door={path},to=0.4', f'thud={path}', code=1)
        self.assertIn("Left out, 1 of 2 clips: door.wav: nothing there stands out of the recording's hiss: keep takes that part as it is", said)
        self.assertEqual(self.written(), ['thud.wav'])
        self.fit(f'door={path},to=0.4,keep')
        self.assertAlmostEqual(self.row('door.wav')['seconds'], 0.4, delta=0.001)

    def test_a_finished_sound_joined_to_another_is_as_loud_as_it(self):
        choice = self.top / 'choice'
        self.run_it('make', 'hover=ui.hover,seconds=0.2', 'coin=retro.coin', '--into', choice)
        self.run_it('fit', f"rain={self.clip('rain.wav', hiss(4, -30, 5)[:, None])},loop", '--into', choice)
        said = self.fit(f'both={choice / "hover.wav"}+{choice / "coin.wav"}', f'wet={choice / "rain.wav"},from=1,to=2+{choice / "coin.wav"},at=0.5')
        parts = self.row('both.wav')['parts']
        self.assertEqual([part['gain_db'] for part in parts], [0, 0])
        self.assertFalse(self.row('wet.wav')['loop'])
        self.assertAlmostEqual(self.row('wet.wav')['seconds'], 1, delta=0.02)
        self.assertRegex(said, r'wet\.wav.*cut while it sounds: its last 0\.15 s fade out')
        said = self.fit(f'no={choice / "rain.wav"},loop+{choice / "coin.wav"}', code=1)
        self.assertIn('joined clips are one sound that plays once', said)

    def test_one_click_does_not_take_the_first_sounds_down_by_more_than_six(self):
        click = np.zeros((9600, 1))
        click[100:130] = 0.9
        said = self.run_it('fit', f"door={self.clip('door.wav', hit()[:, None])}", f"click={self.clip('click.wav', click)},keep", '--into', self.sounds)
        self.assertAlmostEqual(self.loud('door.wav'), folder.LEVEL - 6, delta=0.15)
        self.assertRegex(said, r'click\.wav.* dB under its level: its peaks reach the top')
        self.assertEqual(said.count('No sounds in'), 1)

    def test_even_is_taken_by_both(self):
        self.run_it('fit', f"x={self.clip('a.wav', hit()[:, None])}", '--into', self.sounds, '--even')
        self.assertEqual(self.written(), ['x.wav'])
        choice = self.top / 'choice'
        self.make('open=ui.open', 'coin=retro.coin', into=choice)
        for more, apart in (((), -recipes.get('ui.open').trim_db), (('--even',), 0)):                        # a candidate stays as soft as it was, but when all are to be alike
            self.run_it('fit', f'open={choice / "open.wav"}', f'coin={choice / "coin.wav"}', '--into', self.sounds, '--replace', *more)
            self.assertAlmostEqual(self.loud('coin.wav') - self.loud('open.wav'), apart, delta=0.3)

    def test_a_file_of_the_folder_named_by_its_path_is_changed_where_it_lies(self):
        """'fit sounds/ui/door.wav,gain_db=-6 --into sounds' wrote a second door beside ui, and left the one that was meant as it was."""
        self.fit(f"ui/door={self.clip('a.wav', hit()[:, None])}", f"open={self.clip('b.wav', hit(hz=900)[:, None])}")
        before = self.loud('ui/door.wav')
        self.fit(f"{self.sounds / 'ui/door.wav'},gain_db=-6")
        self.assertEqual(self.written(), ['open.wav', 'ui/door.wav'])
        self.assertAlmostEqual(self.loud('ui/door.wav'), before - 6, delta=0.2)
        self.make('coin=retro.coin')
        self.fit(f"{self.sounds / 'coin.wav'},gain_db=-6")                         # and one that was made of values has them still
        self.make('coin,base_hz=1500')
        self.assertEqual((self.row('coin.wav')['made'], self.row('coin.wav')['gain_db'], self.written()), ('recipe', -6, ['coin.wav', 'open.wav', 'ui/door.wav']))
        (self.sounds / 'coin.wav').unlink()
        self.there('ui/own.wav', tone(0.3))                                        # the game's own is copied, as ever, never changed
        self.fit(f"{self.sounds / 'ui/own.wav'},gain_db=-6")
        self.assertEqual(self.written(), ['open.wav', 'own.wav', 'ui/door.wav', 'ui/own.wav'])

    def test_a_folder_named_by_a_link_does_not_give_what_came_out_of_it(self):
        """The game lies in the folder of clips; named through a link, its own sounds came in once more, or two of them had one name."""
        self.clip('a.wav', hit()[:, None])
        link_dir(self.top / 'mine', self.clips)
        for _ in range(2):
            self.fit(self.top / 'mine', into=self.clips / 'game/sounds')
        self.assertEqual([p.name for p in (self.clips / 'game/sounds').iterdir()], ['a.wav'])

    def test_a_loop_for_godot_stays_as_long_as_it_was(self):
        """Its file plays its first frame again after its end; every change of it took that for a frame of the sound, and added one more."""
        (self.top / 'game').mkdir(exist_ok=True)
        (self.top / 'game/project.godot').write_text('')
        self.fit(f"hum={self.clip('hum.wav', steady(1.0))},loop")
        first = wav.info(self.sounds / 'hum.wav')
        for k in range(3):
            self.fit(f'hum,gain_db={-k - 1}')
        self.assertEqual([wav.info(self.sounds / 'hum.wav')[k] for k in ('frames', 'loops')], [first[k] for k in ('frames', 'loops')])
        self.fit(f"far={self.sounds / 'hum.wav'},gain_db=-3", into=self.top / 'other')
        self.assertEqual(wav.info(self.top / 'other/far.wav')['frames'], first['frames'] - 1)

    def test_a_phone_that_was_cut_off_between_two_rings_rings_on_in_time(self):
        x, t = hiss(2.4, -42), seconds(0.4)
        for a in (0.1, 1.05, 2.0):
            x[int(a * RATE):][:len(t)] += (0.5 * np.sin(2 * np.pi * 300 * t) * np.sin(np.pi * t / 0.4) ** 2)[:len(x) - int(a * RATE)]
        path = self.clip('phone.wav', x[:, None])
        self.assertRegex(self.fit(f'phone={path},loop'), r'its ends met as they were, out of step: loop,keep leaves it so')
        self.assertAlmostEqual(self.row('phone.wav')['seconds'], 0.95, delta=0.005)
        self.assertIn('a loop that joined already', self.fit(f'whole={path},loop,keep'))
        self.assertEqual(self.row('whole.wav')['seconds'], 2.4)

    def test_a_loop_kept_whole_has_its_softer_ends(self):
        t = np.arange(6 * RATE) / RATE
        clip = self.clip('hum.wav', (0.2 * np.sin(2 * np.pi * 90 * t) * np.minimum(1, np.minimum(t, t[::-1]) / 1.0))[:, None])
        said = self.fit(f'hum={clip},loop,keep')
        self.assertIn('0.00-6.00 s', said)
        self.assertNotIn('left out', said)

    def test_a_loop_faded_at_its_ends_goes_round_without_a_gap(self):
        t = np.arange(6 * RATE) / RATE
        self.clip('hum.wav', (0.2 * np.sin(2 * np.pi * 90 * t) * np.minimum(1, np.minimum(t, t[::-1]) / 1.0))[:, None])
        said = self.fit(f'hum={self.clips / "hum.wav"},loop')
        x, _ = wav.read(self.sounds / 'hum.wav')
        x = np.asarray(x, float)[:, 0]
        levels = [float(np.sqrt(np.mean(np.square(np.roll(x, -i)[:2400])))) for i in range(0, len(x), 2400)]
        self.assertLess(20 * np.log10(max(levels) / min(levels)), 5.0)
        start, end = map(float, re.search(r'hum\.wav, ([\d.]+)-([\d.]+) s; its softer ends left out', said).groups())
        self.assertTrue(0.3 < start < 1.0 and 5.0 < end < 5.7, said)
        self.assertEqual([round(v, 1) for v in self.row('hum.wav')['cut_s']], [round(start, 1), round(end, 1)])

    def test_several_sounds_in_one_clip_are_said_and_kept_as_one(self):
        self.clip('steps.wav', np.concatenate([hit(0.2, fall=0.03), silence(0.4)] * 4)[:, None])
        said = self.fit(self.clips)
        self.assertEqual(self.written(), ['steps.wav'])
        self.assertRegex(said, r'4 sounds.*takes')

    def test_a_broken_clip_holds_nobody_back(self):
        for i in range(3):
            self.clip(f'good_{i}.wav', hit(hz=300 + 100 * i)[:, None])
        self.clip('empty.wav', np.zeros((4800, 1)))
        (self.clips / 'bad.wav').write_bytes(b'RIFF1234WAVE')
        said = self.fit(self.clips, code=1)
        self.assertEqual(self.written(), ['good_0.wav', 'good_1.wav', 'good_2.wav'])
        self.assertRegex(said, r'(?s)Left out.*bad\.wav.*empty\.wav.*silence')

    def test_what_was_left_out_of_a_clip_is_said_to_be_silence(self):
        """An agent took the 0.21 s before a faint start for a part of it, and kept them."""
        around = np.concatenate([np.zeros(RATE // 5), hit(0.4, fall=1.0), np.zeros(RATE // 5)])
        clip = self.clip('pull.wav', around[:, None])
        self.assertRegex(self.fit(f'a={clip}'), r'from pull\.wav, 0\.20-0\.6\d s, the rest silence\n')
        noisy = self.clip('noisy.wav', (around + np.random.default_rng(1).standard_normal(len(around)) * 1e-3)[:, None])
        self.assertRegex(self.fit(f'b={noisy}'), r'from noisy\.wav, 0\.\d\d-0\.\d\d s, the rest under -(4[5-9]|5[0-2]) dB\n')
        for name, options in (('c', ',keep'), ('d', ',from=0.1,to=0.5'), ('e', ',take=1')):
            self.assertNotIn('the rest', self.fit(f'{name}={clip}{options}'))
        self.assertNotIn('the rest', self.fit(f"f={self.clip('whole.wav', hit(0.4, fall=1.0)[:, None])}"))
        self.assertIn('0.20-0.60 s, the rest silence; still sounds where the clip ends', self.fit(f"g={self.clip('stops.wav', around[:-RATE // 5, None])}"))

    def test_a_clip_with_a_header_and_nothing_after_it_holds_nobody_back(self):
        """What an export that failed leaves behind ended the whole command in a traceback."""
        self.clip('good.wav', hit()[:, None])
        rate = RATE.to_bytes(4, 'little') + (2 * RATE).to_bytes(4, 'little')
        (self.clips / 'nothing.wav').write_bytes(b'RIFF$\0\0\0WAVEfmt \x10\0\0\0\1\0\1\0' + rate + b'\2\0\x10\0data\0\0\0\0')
        for options in ('', ',loop', ',takes', ',seconds=x0.5', ',from=0.1'):
            with self.subTest(options=options):
                said = self.run_it('fit', f"a={self.clips / 'nothing.wav'}{options}", f"b={self.clips / 'good.wav'}", '--into', self.sounds, '--replace', code=1)
                self.assertIn('Left out, 1 of 2 clips: nothing.wav: it has a header and no sound after it', said)
                self.assertEqual(self.written(), ['b.wav'])

    def test_numbers_that_are_no_sound_hold_nobody_back(self):
        good, odd, slow = self.clip('good.wav', hit()[:, None]), self.clips / 'odd.wav', self.clip('slow.wav', hit(0.01)[:, None], rate=100)
        x = hit().astype('<f4')
        x[7] = np.nan
        head = (1).to_bytes(2, 'little') + RATE.to_bytes(4, 'little') + (4 * RATE).to_bytes(4, 'little') + b'\4\0\x20\0'
        odd.write_bytes(b'RIFF' + (36 + x.nbytes).to_bytes(4, 'little') + b'WAVEfmt \x10\0\0\0\3\0' + head + b'data' + x.nbytes.to_bytes(4, 'little') + x.tobytes())
        said = self.fit(good, f'{odd},loop,keep', slow, code=1)
        self.assertIn('odd.wav: some of its samples are no numbers', said)
        self.assertIn('slow.wav: at 100 samples a second it is no sound', said)
        self.assertEqual(self.written(), ['good.wav'])

    def test_what_nobody_thought_of_in_one_clip_holds_nobody_back(self):
        good, odd = self.clip('good.wav', hit()[:, None]), self.clip('odd.wav', hit(0.3)[:, None])
        trimmed = clips.trimmed

        def fails(x, *args, **kwargs):
            if len(x) == 14400:
                raise IndexError('list index out of range')
            return trimmed(x, *args, **kwargs)
        with mock.patch.object(clips, 'trimmed', fails):
            said = self.fit(good, odd, code=1)
        self.assertIn('Left out, 1 of 2 clips: odd.wav: something in it was not foreseen (IndexError: list index out of range)', said)
        self.assertEqual(self.written(), ['good.wav'])

    def test_the_clips_themselves_are_no_folder_to_follow(self):
        """A pack beside a new sound folder, or inside the one it goes into, set the level it was to be brought to."""
        self.clip('loud.wav', at(tone(0.5, fall=3.0), -8))
        self.fit(self.clips, into=self.top / 'sounds')
        x, _ = wav.read(self.top / 'sounds/loud.wav')
        self.assertAlmostEqual(loudness.brief(np.asarray(x, float)), folder.LEVEL, delta=0.2)
        self.there('old.wav', at(tone(), -24))
        self.there('raw/new.wav', at(tone(0.5, fall=3.0), -8))
        self.there('raw/new2.wav', at(tone(0.5, fall=3.0), -8))
        self.fit(self.sounds / 'raw')
        self.assertAlmostEqual(self.loud('new.wav'), -24, delta=0.2)

    def test_a_name_that_is_taken_stops_all_of_them(self):
        self.there('coin.wav', at(tone(), -20))
        for name in ('coin.wav', 'jump.wav'):
            self.clip(name, hit()[:, None])
        said = self.fit(self.clips, code=1)
        self.assertEqual(self.written(), ['coin.wav'])
        self.assertIn('coin.wav is there already', said)
        self.assertIn('Nothing was written', said)

    def test_what_is_not_there_is_told_with_the_words_that_can_follow(self):
        self.clip('a.wav', hit()[:, None])
        said = self.fit(self.clips / 'a.wav,lop', self.clips / 'b.wav', f'y={self.clips / "a.wav"},takes=x', code=1)
        for words in ('a.wav,lop', 'takes', 'b.wav', 'takes=x'):
            self.assertIn(words, said)
        self.assertIn('0.40 s', self.fit(f'x={self.clips / "a.wav"},from=5', code=1))
        self.assertEqual(self.written(), [])

    def test_a_slip_is_answered_with_the_command_that_does_it(self):
        self.clip('a.wav', hit()[:, None])
        self.fit(f'door={self.clips / "a.wav"}')
        before = self.written()
        self.assertIn('sfx.py fit coin=choice/c2.wav --into', self.make('coin=choice/c2.wav', code=1))
        self.assertIn('sfx.py make coin=retro.coin,base_hz=900 --into', self.fit('coin=retro.coin,base_hz=900', code=1))
        self.assertEqual(self.written(), before)
        self.assertIn('no sound of that name in', self.fit('gate,semitones=-3', code=1))

    def test_a_comma_in_a_files_name(self):
        path = self.clip('door, old.wav', hit()[:, None])
        self.fit(f'{path},gain_db=-3')
        self.assertEqual(self.written(), ['door, old.wav'])
        self.assertAlmostEqual(self.loud('door, old.wav'), folder.LEVEL - 3, delta=0.2)

    def pitched(self, name, first, last):
        """The strongest pitch between two moments of a file."""
        x = wav.read(self.sounds / name)[0][int(first * RATE):int(last * RATE), 0]
        return float(np.argmax(np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 17)))) * RATE / (1 << 17)

    def test_clips_joined_into_one_sound(self):
        """A gate from its creak to its latch: of two recordings, four projects joined such themselves, and the agents of the trial wrote a design for it."""
        creak = self.clip('creak.wav', np.concatenate([silence(0.2), hit(0.6, hz=300, fall=0.08, level=0.05)])[:, None])
        latch = self.clip('latch.wav', np.concatenate([silence(0.1), hit(0.4, hz=900, fall=0.05, level=0.9)])[:, None])
        self.fit(f'creak={creak}', f'latch={latch}')
        long = [self.row(f'{n}.wav')['seconds'] for n in ('creak', 'latch')]
        said = self.fit(f'gate={creak}+{latch}')
        row = self.row('gate.wav')
        self.assertAlmostEqual(row['seconds'], sum(long), delta=0.002)       # one after the other
        self.assertAlmostEqual(self.pitched('gate.wav', 0, long[0]), 300, delta=5)
        self.assertAlmostEqual(self.pitched('gate.wav', long[0], sum(long)), 900, delta=5)
        x = wav.read(self.sounds / 'gate.wav')[0].astype(float)
        at_ = int(long[0] * RATE)
        self.assertAlmostEqual(loudness.brief(x[:at_]), loudness.brief(x[at_:]), delta=1.0)      # neither drowns the other
        self.assertAlmostEqual(self.loud('gate.wav'), folder.LEVEL, delta=0.2)
        self.assertEqual((row['clip'], [p['clip'] for p in row['parts']], row['parts'][1]['at']), ('creak.wav + latch.wav', ['creak.wav', 'latch.wav'], round(long[0], 3)))
        self.assertEqual(row['parts'][1]['clip_sha256'], digest(latch))
        self.assertIn('latch.wav, 0.10', said)
        self.fit(f'shut={creak}+{latch},at=0.1,gain_db=-12')
        self.assertAlmostEqual(self.row('shut.wav')['seconds'], max(long[0], 0.1 + long[1]), delta=0.002)
        x = wav.read(self.sounds / 'shut.wav')[0].astype(float)[4800:9600, 0]
        heard = np.abs(np.fft.rfft(x * np.hanning(len(x)), 1 << 17))
        both = [float(np.max(heard[int((hz - 30) * (1 << 17) / RATE):int((hz + 30) * (1 << 17) / RATE)])) for hz in (300, 900)]
        self.assertGreater(both[0], both[1])                                 # together, the second well under the first
        self.assertGreater(both[1], both[0] / 40)
        self.fit(f'three={creak}+{latch},at=0.05,to=0.2+{latch}')            # after the one before it, not after the longest
        self.assertAlmostEqual(self.row('three.wav')['parts'][2]['at'], 0.05 + self.row('three.wav')['parts'][1]['cut_s'][1] - self.row('three.wav')['parts'][1]['cut_s'][0], delta=0.002)
        self.fit('gate,seconds=x0.5')                                        # and it is one sound from then on
        self.assertAlmostEqual(self.row('gate.wav')['seconds'], sum(long) / 2, delta=0.002)
        self.assertEqual(self.row('gate.wav')['origin']['parts'], row['parts'])

    def test_a_loop_joined_to_what_ends_it_does_not_break_off(self):
        """A motor that goes round, and the sound of its stopping after it: where it was cut out of its round the wave jumped."""
        t = seconds(1.0)
        motor = 0.3 * np.sin(2 * np.pi * 100 * t + 1) + 0.1 * np.sin(2 * np.pi * 200 * t + 1)
        self.fit(f'motor={self.clip("motor.wav", motor[:, None])},loop', into=self.top / 'choice')
        stop = self.clip('stop.wav', hit(0.3, hz=150)[:, None])
        said = self.fit(f'off={self.top / "choice/motor.wav"}+{stop}')
        self.assertRegex(said, r'motor\.wav: cut while it sounds: its last 0\.\d\d s fade out')
        x = wav.read(self.sounds / 'off.wav')[0].astype(float)[:, 0]
        steps, end = np.abs(np.diff(x, prepend=0)), self.row('off.wav')['parts'][1]['at']
        inner = np.max(steps[int(0.2 * RATE):int(0.5 * RATE)])
        last = int(round(end * RATE)) - 1
        self.assertLess(np.max(steps[:480]), 1.5 * inner)
        self.assertLess(max(np.max(steps[last - 240:last]), abs(x[last - 1])), 1.5 * inner)

    def test_parts_of_one_recording_keep_their_proportion(self):
        clip = self.clip('two.wav', np.concatenate([hit(level=0.8), silence(0.5), hit(level=0.08, hz=700)])[:, None])
        self.fit(f'x={clip},take=1+{clip},take=2')
        x, cut = wav.read(self.sounds / 'x.wav')[0].astype(float), self.row('x.wav')['parts'][1]['at']
        self.assertAlmostEqual(loudness.brief(x[:int(cut * RATE)]) - loudness.brief(x[int(cut * RATE):]), 20, delta=1.5)

    def test_a_clip_whose_sides_cancel_is_heard_when_it_is_joined(self):
        """A latch in stereo, one side the other upside down, after a creak in mono: in a mono game it came 74 dB softer than by itself."""
        creak, latch = self.clip('creak.wav', hit(0.6, hz=300)[:, None]), self.clip('latch.wav', np.stack([hit(hz=900), -hit(hz=900)], axis=1))
        said = self.fit(f'gate={creak}+{latch}')
        x, cut = wav.read(self.sounds / 'gate.wav')[0].astype(float), self.row('gate.wav')['parts'][1]['at']
        self.assertAlmostEqual(loudness.brief(x[:int(cut * RATE)]), loudness.brief(x[int(cut * RATE):]), delta=1.0)
        self.assertRegex(said, r'latch\.wav: its sides cancel each other, so the (left|right) one is taken')
        self.assertAlmostEqual(self.pitched('gate.wav', cut, cut + 0.1), 900, delta=10)                      # the latch itself, and not what rounding left of it

    def test_a_file_that_breaks_off_is_not_taken_for_a_whole_one(self):
        """A download that stopped half way: what there was of it went in as if it were the sound."""
        whole = self.clip('whole.wav', (0.3 * np.sin(2 * np.pi * 300 * seconds(2.0)))[:, None]).read_bytes()
        half = self.clips / 'half.wav'
        half.write_bytes(whole[:44 + (len(whole) - 44) // 2])
        for ff, words in ((None, 'half.wav: Truncated chunk'), (helpers.ffmpeg_or_none(), 'half.wav: it breaks off: of its 2.00 s the first 1.00 are there. to=1.00 takes those')):
            with mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
                self.assertIn(words if ff else 'Truncated chunk', self.fit(f'hum={half}', code=1))
            self.assertEqual(self.written(), [])
        whole = whole[:40] + (len(whole) - 44 + 1).to_bytes(4, 'little') + whole[44:]                    # a byte that was not written is no loss
        half.write_bytes(whole)
        self.fit(f'hum={half}')

    @unittest.skipUnless(helpers.ffmpeg_or_none(), 'no FFmpeg')
    def test_what_is_there_of_a_file_can_be_taken(self):
        import subprocess
        ff = helpers.ffmpeg_or_none()
        whole = self.clip('whole.wav', (0.3 * np.sin(2 * np.pi * 300 * seconds(2.0)))[:, None])
        flac = self.clips / 'whole.flac'
        subprocess.run([str(ff), '-loglevel', 'error', '-i', str(whole), str(flac)], check=True)
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
            data = whole.read_bytes()
            whole.write_bytes(data[:44 + (len(data) - 44) // 2])
            self.fit(f'hum={whole},to=1')
            self.assertAlmostEqual(self.row('hum.wav')['seconds'], 1.0, delta=0.02)
            for size in (0x7FFFFFFF, 0x7FFFF000, 0xFFFFFFFF, 0xFFFFFFFF - 36):                # written by a program that could not go back to say how long it is
                whole.write_bytes(data[:40] + size.to_bytes(4, 'little') + data[44:])
                self.fit(f'long={whole}', '--replace')
                self.assertAlmostEqual(self.row('long.wav')['seconds'], 2.0, delta=0.02)
            self.fit(f'flac={flac}')
            flac.write_bytes(flac.read_bytes()[:flac.stat().st_size // 2])
            self.assertRegex(self.fit(f'part={flac}', code=1), r'whole\.flac: it breaks off: of its 2\.00 s the first \d\.\d\d are there')

    @unittest.skipUnless(helpers.ffmpeg_or_none(), 'no FFmpeg')
    def test_no_short_file_loses_its_end_without_a_word(self):
        """A double click of 80 ms without its second click, where a coder's own silence hid that, and a CAF, whose length FFmpeg reckons from what there is of it."""
        import subprocess
        ff, click = helpers.ffmpeg_or_none(), hit(0.04, fall=0.004)
        whole = self.clip('double.wav', np.concatenate([click, click, click, click])[:, None])
        for name, how in (('double.aiff', ()), ('double.caf', ()), ('double.m4a', ('-movflags', '+faststart')), ('double.mp4', ('-movflags', '+faststart'))):
            path = self.clips / name
            subprocess.run([str(ff), '-loglevel', 'error', '-i', str(whole), *how, str(path)], check=True)
            with mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
                self.fit(f'whole={path}', '--replace')
                data = path.read_bytes()
                sound = next(data.index(kind) for kind in (b'SSND', b'mdat', b'data') if kind in data)
                path.write_bytes(data[:len(data) - (len(data) - sound) * 2 // 5])
                self.assertRegex(self.fit(f'part={path}', code=1), re.escape(name) + r': it breaks off: of its 0\.1\d s the first 0\.(0|1)\d are there')
        self.assertEqual(self.written(), ['whole.wav'])

    @unittest.skipUnless(helpers.ffmpeg_or_none(), 'no FFmpeg')
    def test_half_an_mp3_is_not_taken_for_a_whole_one(self):
        """Two knocks, and a download that stopped before the second: it went in as one. A file that names no length, or whose pictures last longer than its sound, is whole."""
        import subprocess
        ff = helpers.ffmpeg_or_none()
        knocks = self.clip('knocks.wav', np.concatenate([hit(0.5), hit(0.5, hz=700)])[:, None])
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
            for name, how in (('knocks.mp3', ()), ('bare.mp3', ('-write_xing', '0')), ('knocks.m4a', ('-movflags', '+faststart')), ('knocks.aiff', ())):
                path = self.clips / name
                subprocess.run([str(ff), '-loglevel', 'error', '-i', str(knocks), '-metadata', 'title=  Duration: 00:00:09.00', *how, str(path)], check=True)
                self.fit(f'whole={path}', '--replace')
                path.write_bytes(path.read_bytes()[:path.stat().st_size // 2])
                if name != 'bare.mp3':
                    said = self.fit(f'part={path}', code=1)
                    self.assertRegex(said, re.escape(name) + r': it breaks off: of its 1\.\d\d s the first 0\.\d\d are there\. to=0\.\d\d takes those')
                    self.fit(f'part={path},{re.search("to=[0-9.]+", said).group()}', '--replace')
            film = self.clips / 'film.mp4'
            subprocess.run([str(ff), '-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc=size=64x64:rate=5:duration=2', '-i', str(knocks), str(film)], check=True)
            self.fit(f'filmed={film}')
            self.assertLess(self.row('filmed.wav')['seconds'], 1.2)

    def test_a_short_clip_that_breaks_off_is_not_taken_for_a_whole_one(self):
        """A double click of 80 ms without its second click."""
        click = hit(0.04, fall=0.004)
        whole = self.clip('double.wav', np.concatenate([click, click])[:, None])
        whole.write_bytes(whole.read_bytes()[:44 + len(click) * 2])
        for ff in (None, helpers.ffmpeg_or_none()):
            with mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
                self.assertRegex(self.fit(f'x={whole}', code=1), r'double\.wav: (it breaks off: of its 0\.08 s the first 0\.04 are there|Truncated chunk)')

    def test_joined_clips_are_equally_loud_in_the_channels_of_the_game(self):
        """A creak in mono and a latch recorded on the left alone: in a mono game the latch lost half its height, and in a stereo one the creak was twice as loud."""
        creak, latch = self.clip('creak.wav', hit(0.6, hz=300)[:, None]), self.clip('latch.wav', np.stack([hit(hz=900), 0 * hit(hz=900)], axis=1))
        for sides in (1, 2):
            self.fit(f'gate{sides}={creak}+{latch},channels={sides}')
            x, cut = wav.read(self.sounds / f'gate{sides}.wav')[0].astype(float), self.row(f'gate{sides}.wav')['parts'][1]['at']
            self.assertEqual(x.shape[1], sides)
            self.assertAlmostEqual(loudness.brief(x[:int(cut * RATE)]), loudness.brief(x[int(cut * RATE):]), delta=0.5, msg=sides)

    def test_clips_that_lie_in_the_games_folder_are_joined(self):
        for name, hz in (('door', 400), ('latch', 900)):
            self.there(f'{name}.wav', hit(hz=hz)[:, None])
        self.fit('gate=door.wav+latch.wav')
        self.assertEqual([part['clip'] for part in self.row('gate.wav')['parts']], ['door.wav', 'latch.wav'])

    def test_joined_clips_come_when_they_are_asked_to(self):
        switch, motor = self.clip('switch.wav', hit(0.1, fall=0.01)[:, None]), self.clip('motor.wav', hit(0.3, hz=150)[:, None])
        said = self.fit(f'hatch={switch},at=0.3+{motor},at=0.7')
        x = np.abs(wav.read(self.sounds / 'hatch.wav')[0].astype(float)[:, 0])
        self.assertAlmostEqual(np.argmax(x > x.max() / 20) / RATE, 0.3, delta=0.005)
        self.assertEqual([part['at'] for part in self.row('hatch.wav')['parts']], [0.3, 0.7])
        self.assertIn('hatch only after 30', said)                           # that it waits is said

    def recordings(self):
        """A library of three, under three licences and each by an author of its own."""
        library = self.top / 'library'
        for name, licence, hz in (('knock', 'CC-BY-SA-4.0', 400), ('latch', 'CC-BY-NC-4.0', 900), ('creak', 'CC-BY-4.0', 300)):
            pack = self.top / name
            pack.mkdir()
            wav.write(pack / f'{name}.wav', np.concatenate([silence(0.2), hit(hz=hz), silence(0.3)])[:, None], bits=16)
            samples.add(pack, library, licence=licence, pack=name, author=f'who recorded the {name}', page='https://example.invalid/p')
        return library

    def test_a_sound_called_otherwise_since_is_still_that_sound(self):
        """The record knew it by its name alone: renamed by hand, one that asks for share-alike went into one sound with one for no commercial use, and nobody was credited for it."""
        library, page, other = self.recordings(), self.top / 'page.html', self.top / 'other/sounds'

        def fit(*asked, code=0, into=other):
            return self.run_it('fit', *asked, '--into', into, '--library', library, code=code)
        fit('door=knock/knock', 'ui/bell=creak/creak', into=self.sounds)
        fit(f'gate={self.sounds / "door.wav"}', f'ring={self.sounds / "ui/bell.wav"}', into=self.top / 'by_name/sounds')
        gate, ring = (self.sounds / 'door.wav').rename(self.sounds / 'gate.wav'), (self.sounds / 'ui/bell.wav').rename(self.top / 'game/ring.wav')
        self.assertIn('CC-BY-SA-4.0 asks that the sound carry it', fit(f'both={gate}+latch/latch', code=1))
        said = fit(gate, ring)
        self.assertRegex(said, r'To be credited: .*who recorded the knock.*who recorded the creak')
        self.assertNotIn('Not on record', said)
        for name in ('gate.wav', 'ring.wav'):
            self.assertEqual((other / name).read_bytes(), (self.top / 'by_name/sounds' / name).read_bytes(), name)
        self.run_it('listen', gate, ring, '--output', page)
        data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page.read_text(encoding='utf-8'), re.S)[1])
        self.assertEqual([len(data['credits']), [s['unsaid'] for s in data['sounds']]], [2, [False, False]])
        wav.write(gate, hit(hz=700)[:, None], bits=16)                                         # saved anew too, it is known by nothing, and that is said
        self.assertIn('Not on record: who made gate.wav. Ask', fit(f'bell={gate}'))

    def test_a_sound_laid_in_the_place_of_another_is_still_what_it_is(self):
        """Asked by its name first, the record credited the creak, copied over the knock by hand, to whoever recorded the knock; and what lay in the place of a coin was ours."""
        library, page, out = self.recordings(), self.top / 'page.html', self.top / 'render_1'
        self.run_it('fit', 'door=knock/knock', 'bell=creak/creak', '--into', self.sounds, '--library', library)
        self.make('coin=retro.coin')
        door, bell, coin = (self.sounds / f'{name}.wav' for name in ('door', 'bell', 'coin'))
        was = door.read_bytes()
        door.write_bytes(bell.read_bytes()), bell.write_bytes(was)
        said = self.fit(f'gate={door}')
        self.assertRegex(said, r'\nTo be credited: "creak" by who recorded the creak[^;]*\n')
        self.assertNotIn('Changed since', said)
        wav.write(door, hit(hz=700)[:, None], bits=16), wav.write(coin, hit(hz=800)[:, None], bits=16)
        said = self.fit(f'ring={door}', f'pay={coin}')
        self.assertRegex(said, r'\nTo be credited: "knock" by who recorded the knock[^;]*\n')
        self.assertIn('\nChanged since they were written down, and taken to be by the same people still: door.wav. If one is another sound now, call it otherwise and run this again\n', said)
        self.assertIn('Not on record: who made coin.wav. Ask', said)

        def on_the_page(*sounds):
            self.run_it('listen', *sounds, '--output', page)
            data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page.read_text(encoding='utf-8'), re.S)[1])
            return sorted(re.sub(r'".*?by who recorded the (\w+).*\((.*)\)', r'\1: \2', c) for c in data['credits']), {s['name']: s['unsaid'] for s in data['sounds']}
        self.assertEqual(on_the_page(door, bell, coin), (['knock: bell.wav, door.wav [changed since that was written down]'], {'door.wav': False, 'bell.wav': False, 'coin.wav': True}))
        self.run_it('fit', 'lid=knock/knock', '--into', self.sounds, '--library', library)
        lid = self.sounds / 'lid.wav'
        was = lid.read_bytes()
        self.run_it('fit', 'lid=creak/creak', '--into', self.sounds, '--library', library, '--replace')
        lid.write_bytes(was)                                                                   # the one before it, put back by hand
        said = self.fit(f'cover={lid}')
        self.assertRegex(said, r'\nTo be credited: "knock" by who recorded the knock[^;]*\n')
        self.assertNotIn('Changed since', said)
        loose, both = self.clip('loose.wav', hit(hz=500)[:, None]), self.sounds / 'both.wav'
        self.run_it('fit', f'both=creak/creak+{loose}', '--into', self.sounds, '--library', library)
        wav.write(both, hit(hz=1000)[:, None], bits=16)                                         # joined with one that nobody has said the maker of, and changed since
        for asked in (f'twice={both}', f'thrice={self.sounds / "twice.wav"}'):
            said = self.fit(asked)
            self.assertRegex(said, r'\nTo be credited: "creak" by who recorded the creak[^;]*\n')
            self.assertIn('\nNot on record: who made loose.wav. Ask', said)
        self.assertEqual(on_the_page(both, self.sounds / 'thrice.wav')[1], {'both.wav': True, 'thrice.wav': True})
        (out / 'sfx').mkdir(parents=True)
        for name, hz in (('tick', 500), ('hum', 600)):
            wav.write(out / f'sfx/{name}.wav', hit(hz=hz)[:, None], bits=16)
        (out / 'manifest.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'recordings': [], 'sounds': [{'id': n, 'use': 'loop', 'files': [
            {'path': f'sfx/{n}.wav', 'loop': {'end': 4800}}]} for n in ('tick', 'hum')]}), encoding='utf-8')
        (out / 'files.json').write_text(json.dumps([{'path': f'sfx/{n}.wav', 'sha256': hashlib.sha256((out / f'sfx/{n}.wav').read_bytes()).hexdigest()} for n in ('tick', 'hum')]), encoding='utf-8')
        wav.write(out / 'sfx/tick.wav', hit(hz=900)[:, None], bits=16)
        said = self.fit(f'tock={out / "sfx/tick.wav"}', f'hums={out / "sfx/hum.wav"}')
        self.assertIn('Not on record: who made tick.wav. Ask', said)                            # an export's too: ours is only what we made
        self.assertEqual([self.row(f'{n}.wav').get('by') for n in ('tock', 'hums')], [None, 'designed with sound-effects 0.6.0'])
        self.assertEqual(on_the_page(out)[1], {'sfx/tick.wav': True, 'sfx/hum.wav': False})

    def test_that_a_sound_was_changed_since_is_said_wherever_its_word_is_taken(self):
        """Another's sound, laid by hand in the place of one of which the person had said whose it is, went on under that word, and nobody was told; and the page credited one that
        was changed since to whoever had made the one before, as if it were theirs."""
        library, page = self.recordings(), self.top / 'page.html'
        since = '\nChanged since they were written down, and taken to be by the same people still: {}. If one is another sound now, call it otherwise and run this again\n'
        self.run_it('fit', self.clip('step.wav', hit(hz=500)[:, None]), self.clip('hum.wav', hit(hz=550)[:, None]), '--into', self.sounds, '--from', 'Mei, for this game')
        self.run_it('fit', 'bell=knock/knock', 'door=knock/knock', '--into', self.sounds, '--library', library)
        step, hum, bell, door = (self.sounds / f'{name}.wav' for name in ('step', 'hum', 'bell', 'door'))
        for path, hz in ((step, 700), (door, 800)):
            wav.write(path, hit(hz=hz)[:, None], bits=16)
        self.assertIn(since.format('step.wav, door.wav'), self.fit(f'a={step}', f'b={hum}', f'c={door}', f'd={bell}'))
        self.assertIn(since.format('step.wav'), self.fit(f'both={hum}+{step}'))
        self.assertNotIn('Changed since', self.fit(f'e={hum}', f'f={bell}'))
        for name, path, told in (('g', step, False), ('h', door, True)):                        # said anew it holds, but for whom to credit
            said = self.run_it('fit', f'{name}={path}', '--into', self.sounds, '--from', 'Dee, on her phone')
            self.assertEqual(('Changed since' in said, self.row(f'{name}.wav')['from']), (told, 'Dee, on her phone'))
        self.run_it('listen', step, hum, bell, door, '--output', page)
        data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', page.read_text(encoding='utf-8'), re.S)[1])
        self.assertEqual([re.sub(r'.*changed for this sound ', '', c) for c in data['credits']], ['(bell.wav, door.wav [changed since that was written down])'])
        self.assertEqual({s['name']: s['unsaid'] for s in data['sounds']}, {'step.wav': True, 'hum.wav': False, 'bell.wav': False, 'door.wav': False})

    def test_a_recording_named_by_where_it_lies_is_still_that_recording(self):
        """knock/knock and latch/latch cannot share one sound by their licences; their files in the library, named by path, were joined, and nobody was credited for the knock."""
        library, page = self.recordings(), self.top / 'page.html'
        knock, creak = library / 'knock/knock.wav', library / 'creak/creak.wav'

        def fit(*asked, code=0, more=()):
            return self.run_it('fit', *asked, '--into', self.sounds, *more, code=code)
        self.assertIn('CC-BY-SA-4.0 asks that the sound carry it', fit(f'gate={knock}+latch/latch', more=('--library', library), code=1))
        self.assertIn('CC-BY-SA-4.0 asks that the sound carry it', fit(f'gate={knock}+{library / "latch/latch.wav"}', code=1))
        self.assertRegex(fit(f'door={knock}'), r'To be credited: "knock" by who recorded the knock')
        self.assertEqual([self.row('door.wav')[k] for k in ('clip', 'licence', 'author')], ['knock/knock', 'CC-BY-SA-4.0', 'who recorded the knock'])
        self.assertRegex(fit(library / 'creak'), r'To be credited: "creak" by who recorded the creak')                       # and all of a folder of it
        link_dir(self.top / 'mine', library)
        self.assertRegex(fit(f'far={self.top / "mine/creak/creak.wav"},gain_db=-6'), 'who recorded the creak')
        link_dir(self.top / 'cries', library / 'creak')                            # one that leads to a pack of it, with no library to be seen from there
        self.assertRegex(fit(f'near={self.top / "cries/creak.wav"},gain_db=-3'), 'who recorded the creak')
        self.assertIn('who recorded the creak', self.run_it('listen', creak, '--output', page) + page.read_text(encoding='utf-8'))
        (library / 'index.json').write_text((library / 'index.json').read_text(encoding='utf-8')[:300], encoding='utf-8')
        self.assertRegex(fit(f'late={creak}', code=1), r'index\.json is damaged')
        self.assertRegex(self.run_it('listen', creak, '--output', page), r'whom it credits is not on the page')
        (self.top / 'site/audio/ui').mkdir(parents=True)                           # a page's own list of what it has is no library
        (self.top / 'site/audio/index.json').write_text('{"files": [', encoding='utf-8')
        wav.write(self.top / 'site/audio/ui/open.wav', hit()[:, None], bits=16)
        fit(self.top / 'site/audio/ui/open.wav')

    def test_a_recording_of_the_library_keeps_its_licence_wherever_its_pack_lies(self):
        """With a pack moved to another disk and a link left in its place, a recording named by its pack, or by where it stands, had no licence any more."""
        library = self.recordings()
        (library / 'knock').rename(self.top / 'moved')
        link_dir(library / 'knock', self.top / 'moved')
        for n, asked in enumerate(('knock/knock', library / 'knock/knock.wav')):
            self.assertIn('CC-BY-SA-4.0 asks that the sound carry it', self.run_it('fit', f'gate={asked}+latch/latch', '--into', self.sounds, '--library', library, code=1))
            said = self.run_it('fit', f'door_{n}={asked}', '--into', self.sounds, '--library', library)
            self.assertRegex(said, r'To be credited: "knock" by who recorded the knock')
            self.assertEqual([self.row(f'door_{n}.wav')[k] for k in ('clip', 'licence', 'author')], ['knock/knock', 'CC-BY-SA-4.0', 'who recorded the knock'])
        (self.top / 'manifest.json').write_text('{"made_by": "sound-effects 0.6.0", "sounds": [', encoding='utf-8')            # what an export beside it left says nothing of a library
        self.assertRegex(self.run_it('fit', 'late=knock/knock', '--into', self.sounds, '--library', library), 'To be credited: "knock" by who recorded the knock')

    def test_a_recording_of_the_library_that_was_changed_is_not_taken_for_the_one_it_was(self):
        """Named by where it lies, a file that somebody had put in the place of another was credited to whoever recorded that; named by its pack it was refused."""
        library = self.recordings()
        creak = library / 'creak/creak.wav'
        creak.write_bytes((library / 'knock/knock.wav').read_bytes())
        for asked in (f'gate={creak}', f'gate={creak}+latch/latch'):
            self.assertRegex(self.run_it('fit', asked, '--into', self.sounds, '--library', library, code=1), r'creak\.wav has changed since it was imported: move it away, then fetch or import creak/creak again')
        said = self.run_it('listen', library / 'creak', '--output', self.top / 'page.html')
        self.assertRegex(said, r'creak\.wav: .*has changed since it was imported.*whom it credits is not on the page')
        self.assertNotIn('who recorded the creak', (self.top / 'page.html').read_text(encoding='utf-8'))
        (library / 'latch/latch.wav').rename(library / 'latch/away.wav')           # and one that is gone holds no other back, joined or not
        said = self.run_it('fit', 'door=knock/knock', 'shut=latch/latch', 'gate=creak/creak+latch/latch', '--into', self.sounds, '--library', library, code=1)
        self.assertEqual(self.written(), ['door.wav'])
        self.assertRegex(said, r'Left out, 2 of 3 clips: .*latch\.wav is missing: fetch or import latch/latch again')

    def test_a_candidate_that_was_changed_since_is_still_of_whom_it_was(self):
        """A little softer in another program, and whoever recorded the sound in it was gone from the game's record and from the page."""
        library, page = self.recordings(), self.top / 'page.html'
        self.run_it('fit', 'knock=knock/knock,gain_db=-6', 'gate=knock/knock+creak/creak', '--into', self.top / 'choice', '--library', library)
        for name in ('knock.wav', 'gate.wav'):
            x, info = wav.read(self.top / 'choice' / name)
            wav.write(self.top / 'choice' / name, x * 0.9, rate=info['rate'], bits=16)
        self.assertIn('who recorded the creak', self.run_it('listen', self.top / 'choice', '--output', page) + page.read_text(encoding='utf-8'))
        said = self.run_it('fit', f'door={self.top / "choice/knock.wav"}', self.top / 'choice/gate.wav', '--into', self.sounds)
        self.assertRegex(said, r'To be credited: .*who recorded the knock.*who recorded the creak')
        door = self.row('door.wav')                                                # what it is for stays, but how it was made is not known any more
        self.assertEqual(([r['author'] for r in folder.owed(door)], door['gain_db'], 'origin' in door), (['who recorded the knock'], -6, False))
        self.fit('door,gain_db=-3', f'near={self.sounds / "gate.wav"}')            # nor is it forgotten on the way
        self.assertEqual([sorted(r['author'] for r in folder.owed(self.row(f'{name}.wav'))) for name in ('door', 'near')], [['who recorded the knock'], ['who recorded the creak', 'who recorded the knock']])
        self.assertIn('CC-BY-SA-4.0 asks that the sound carry it', self.run_it('fit', f'shut={self.top / "choice/gate.wav"}+latch/latch', '--into', self.sounds, '--library', library, code=1))

    def test_a_title_written_into_a_sound_leaves_it_what_it_was(self):
        """A loop that was given a title went into the game cut and faded, 12 dB too loud, as a sound that is heard once."""
        def titled(path):
            data = path.read_bytes() + b'LIST' + (20).to_bytes(4, 'little') + b'INFOINAM the front door'[:20].ljust(20)
            path.write_bytes(data[:4] + (len(data) - 8).to_bytes(4, 'little') + data[8:])
        library, choice = self.recordings(), self.top / 'choice'
        rain = self.clip('rain.wav', np.convolve(hiss(3.0, -20), np.ones(6) / 6, mode='same')[:, None])
        self.run_it('fit', 'knock=knock/knock,gain_db=-6', f'rain={rain},loop', '--into', choice, '--library', library)
        for name in ('knock.wav', 'rain.wav'):
            titled(choice / name)
        self.assertRegex(self.fit(choice), r'rain\.wav .*a loop that joined already')
        knock, there = self.row('knock.wav'), self.row('rain.wav')
        self.assertEqual((knock['origin']['clip'], knock['author'], knock['gain_db']), ('knock/knock', 'who recorded the knock', -6))
        self.assertEqual((there['loop'], there['seconds'], there['origin']['asked']), (True, 3.0, 'rain.wav,loop'))
        x, info = wav.read(choice / 'rain.wav')                                    # and one that was changed in its sound is still for going round,
        y = np.array(x[:int(2.2 * RATE)], float)
        y[-RATE // 5:] *= np.linspace(1, 0, RATE // 5)[:, None]
        wav.write(choice / 'rain.wav', y, rate=info['rate'], bits=16)
        said = self.fit(f'wet={choice / "rain.wav"}', f'drop={choice / "rain.wav"},take=1')
        self.assertEqual((self.row('wet.wav')['loop'], self.row('drop.wav')['loop'], 'origin' in self.row('wet.wav')), (True, False, False), said)       # as a whole
        self.run_it('listen', choice, '--output', self.top / 'page.html')
        data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', (self.top / 'page.html').read_text(encoding='utf-8'), re.S)[1])
        self.assertEqual([(r['name'], r['loop'], bool(r['made'])) for r in data['sounds']], [('knock.wav', False, True), ('rain.wav', True, False)])
        self.make('hover=ui.hover', into=self.top / 'menu')                        # nor does it make a soft sound of the game set the level of the next one
        titled(self.top / 'menu/hover.wav')
        for into in ('menu', 'alone'):
            self.make('coin=retro.coin', into=self.top / into)
        self.assertEqual(digest(self.top / 'menu/coin.wav'), digest(self.top / 'alone/coin.wav'))
        titled(self.sounds / 'knock.wav')                                          # but what somebody wrote into a file of the game stays there
        self.assertRegex(self.make('knock=ui.tick', '--replace', code=1), r'knock\.wav.*(?:changed|not)')

    def test_a_record_that_was_emptied_does_not_let_a_licence_go(self):
        library = self.recordings()
        self.run_it('fit', 'knock=knock/knock', '--into', self.top / 'choice', '--library', library)
        record = self.top / 'choice.origin.json'
        whole = json.loads(record.read_text(encoding='utf-8'))
        nameless = {**whole, 'sounds': {'knock.wav': {k: v for k, v in whole['sounds']['knock.wav'].items() if k != 'licence'}}}
        joined = {**whole, 'sounds': {'knock.wav': {'made': 'clip', 'clip': 'two', 'parts': [nameless['sounds']['knock.wav']]}}}
        for held in ('', '{"sounds": {}}', json.dumps({**whole, 'sounds': {}}), json.dumps(nameless), json.dumps(joined)):
            record.write_text(held, encoding='utf-8')
            self.assertRegex(self.fit(f'door={self.top / "choice/knock.wav"}', code=1), r'choice\.origin\.json cannot be read \(.*\): mend it, or move it away, and run this again')
        (self.clips / 'index.html').write_text('')                                 # a page that has a list of that name of its own is no record of ours,
        a = self.clip('a.wav', hit()[:, None])
        for held, code in (('["Paris", "London"]', 0), ('', 1), (' \n', 1)):        # but of one with nothing in it nobody can say whose it was
            (self.clips / 'origin.json').write_text(held)
            said = self.fit(f'a{code}={a}', code=code)
            self.assertEqual('origin.json cannot be read' in said, bool(code), said)

    def test_a_clip_that_is_replaced_while_it_is_read_is_left_out(self):
        """Its author was that of the one that had been there, and its licence was not held against the others'."""
        library, decode = self.recordings(), samples.decode
        for name in ('creak', 'knock'):
            self.run_it('fit', f'{name}={name}/{name}', '--into', self.top / 'choice', '--library', library)
        creak, knock = ((self.top / f'choice/{name}.wav') for name in ('creak', 'knock'))
        was, other = creak.read_bytes(), knock.read_bytes()

        def swapped(path, *more, **named):
            if path == creak:
                creak.write_bytes(other)
            return decode(path, *more, **named)
        with mock.patch.object(samples, 'decode', swapped):
            self.assertRegex(self.fit(f'gate={creak}+{knock}', code=1), r'creak\.wav: it was changed while it was read: run this again')
            creak.write_bytes(was)
            self.assertRegex(self.fit(f'gate={creak}', f'other={knock}', code=1), r'Left out, 1 of 2 clips: creak\.wav: it was changed while it was read')
        self.assertEqual(self.written(), ['other.wav'])

    def test_a_candidate_reached_through_a_link_brings_whom_to_credit(self):
        library, link = self.recordings(), self.top / 'picked'
        self.run_it('fit', 'knock=knock/knock', '--into', self.top / 'choice/first', '--library', library)
        link_dir(link, self.top / 'choice/first')
        self.assertRegex(self.run_it('fit', f'door={link / "knock.wav"}', '--into', self.sounds), r'To be credited: .*who recorded the knock')
        self.assertRegex(self.run_it('fit', f'both={link / "knock.wav"}+latch/latch', '--into', self.sounds, '--library', library, code=1), 'CC-BY-SA-4.0')
        said = self.run_it('fit', 'latch=latch/latch', '--into', link, '--library', library)
        self.assertIn(f"What each was made from is in first.origin.json in {os.path.realpath(self.top / 'choice')}\n", said)

    def test_a_join_that_comes_out_the_same_credits_everybody_still(self):
        """A recording that others must share alike was joined to a second, and then the same again with the first as the plain file it had been: its author was forgotten,
        and what it must not be joined to went in."""
        library = self.recordings()

        def fit(*asked, code=0):
            return self.run_it('fit', *asked, '--into', self.sounds, '--library', library, code=code)
        fit('door=knock/knock+creak/creak')
        first = digest(self.sounds / 'door.wav')
        for _ in range(2):
            fit(f'door={self.top / "knock/knock.wav"}+creak/creak', '--replace')
            self.assertEqual(digest(self.sounds / 'door.wav'), first)
            self.assertEqual(sorted(r['author'] for r in folder.owed(self.row('door.wav'))), ['who recorded the creak', 'who recorded the knock'])
        fit('door,semitones=1')                                              # nor when it is changed by its name, or taken from
        fit(f'far={self.sounds / "door.wav"},semitones=-2')
        for name in ('door.wav', 'far.wav'):
            self.assertEqual(sorted(r['author'] for r in folder.owed(self.row(name))), ['who recorded the creak', 'who recorded the knock'], name)
        self.assertIn('CC-BY-SA-4.0 asks that the sound carry it', fit('shut=door.wav+latch/latch', code=1))

    def test_licences_that_no_one_sound_can_carry_are_not_joined(self):
        library = self.recordings()
        choice = self.top / 'choice'
        said = self.run_it('fit', 'knock=knock/knock', 'latch=latch/latch', '--into', choice, '--library', library)
        self.assertIn('CC-BY-NC-4.0: the sounds may not be used commercially (latch)', said)                  # besides the credit
        self.assertIn('CC-BY-SA-4.0: a sound made from it must be shared under the same licence', said)
        for asked in ('door=knock/knock+latch/latch', f'door={choice / "knock.wav"}+{choice / "latch.wav"}'):
            said = self.run_it('fit', asked, '--into', self.sounds, '--library', library, code=1)
            self.assertIn("CC-BY-SA-4.0 asks that the sound carry it, and CC-BY-NC-4.0's non-commercial term does not allow that", said)
            self.assertIn('Nothing was written', said)
        said = self.run_it('fit', 'door=knock/knock+creak/creak', '--into', self.sounds, '--library', library)
        self.assertNotIn('commercially', said)

    def test_what_is_newly_said_of_a_file_that_stays_the_same_is_kept(self):
        """A raw recording went in, then the same out of the library, with its author and licence: the record went on without them."""
        library, pack = self.top / 'library', self.top / 'doors'
        pack.mkdir()
        wav.write(pack / 'knock.wav', np.concatenate([silence(0.2), hit(), silence(0.3)])[:, None], bits=16)
        samples.add(pack, library, licence='CC-BY-4.0', pack='doors', author='A. Recordist', page='https://example.invalid/p')
        self.fit(f'door={pack / "knock.wav"}')
        first = digest(self.sounds / 'door.wav')
        self.run_it('fit', f'door={pack / "knock.wav"}', '--into', self.sounds, '--from', 'generated by the user')
        self.assertEqual(self.row('door.wav')['from'], 'generated by the user')
        self.run_it('fit', 'door=doors/knock', '--into', self.sounds, '--library', library, '--replace')
        self.assertEqual([self.row('door.wav').get(k) for k in ('clip', 'licence', 'author')], ['doors/knock', 'CC-BY-4.0', 'A. Recordist'])
        self.fit(f'door={pack / "knock.wav"}', '--replace')                  # and one that is to be credited is not forgotten again
        self.assertEqual(self.row('door.wav').get('author'), 'A. Recordist')
        self.assertEqual(digest(self.sounds / 'door.wav'), first)

    def test_single_strikes_out_of_runs_of_them(self):
        run = [hit(0.12, fall=0.02), np.zeros(int(0.2 * RATE))] * 8
        steps = self.clip('steps.wav', np.concatenate([np.zeros(4800), *run, np.zeros(24000), *run])[:, None])
        said = self.fit(f'run={steps},takes=2')
        self.assertIn('each holds 8 strikes: strikes=2 cuts single ones out', said)
        said = self.fit(f'step={steps},strikes=2')
        self.assertIn('2 of its 16 strikes', said)
        for n in (1, 2):
            self.assertLess(wav.info(self.sounds / f'step_{n}.wav')['frames'], 0.4 * RATE)
            self.assertGreater(wav.info(self.sounds / f'run_{n}.wav')['frames'], 2 * RATE)
        self.assertEqual(self.row('step_1.wav')['asked'], 'steps.wav,strikes=2')
        for odd, why in (('strikes=2,takes=2', 'with neither of them'), ('strikes=2,loop', 'with neither of them'), ('strikes', 'give it a value'), ('strikes=0', 'strikes')):
            self.assertIn(why, self.fit(f'odd={steps},{odd}', code=1))

    def test_a_folder_to_follow_counts_the_clip_that_is_taken_from_it(self):
        """Two versions of the only door of a game, to choose from: there was no sound to follow, and nothing was made."""
        door = self.there('door.wav', at(hit()[:, None], -23))
        choice = self.top / 'choice'
        self.run_it('fit', f'low={door},semitones=-3', f'high={door},semitones=3', '--into', choice, '--like', self.sounds)
        for name in ('low.wav', 'high.wav'):
            self.assertAlmostEqual(self.loud(name, choice), -23, delta=0.3)

    def test_a_second_version_of_a_games_only_sound_follows_it(self):
        """The folder was said to hold none, and the copy came 6 dB louder than the door it was made from, in mono."""
        self.run_it('fit', f'door={self.clip("door.wav", np.repeat(hit()[:, None], 2, axis=1), rate=44100)}', '--into', self.sounds, '--level', '-24', '--like', self.clips)
        self.assertEqual(wav.info(self.sounds / 'door.wav')['rate'], 44100)
        said = self.fit('alt=door.wav,semitones=-3')
        self.assertIn('1 one-shot, usually -24.0 LUFS', said)
        self.assertAlmostEqual(self.loud('alt.wav'), -24, delta=0.3)
        self.assertEqual([wav.info(self.sounds / 'alt.wav')[k] for k in ('rate', 'channels')], [44100, 2])
        self.assertIn('2 one-shots, usually -24.0 LUFS', self.fit(f'gate={self.there("raw.wav", at(hit(hz=250)[:, None], -14))}'))       # what lies there raw is not followed
        new = self.top / 'another/one'
        new.mkdir(parents=True)
        wav.write(new / 'raw.wav', at(hit()[:, None], -14), bits=16)
        self.assertIn('No other sounds in', self.fit(f'gate={new / "raw.wav"}', into=new))

    def test_even_alone_is_a_change_of_a_sound_that_stands_there(self):
        """By either command, whichever it was made with: `fit` turned a recipe's sound into a clip, whose pitch was no value any more, and `make` refused one made of a clip."""
        for by in (self.fit, self.make):
            self.fit(f'soft={self.clip("soft.wav", hit()[:, None])},gain_db=-9', '--replace')
            self.make('hover=ui.hover', '--replace')
            self.assertAlmostEqual(self.loud('soft.wav'), -27, delta=0.3)
            by('soft', 'hover', '--even')
            self.assertAlmostEqual(self.loud('soft.wav'), -18, delta=0.3)
            self.assertAlmostEqual(self.loud('hover.wav'), -20, delta=0.3)     # its peaks reach the top
            self.assertEqual((self.row('hover.wav')['made'], self.row('soft.wav')['made']), ('recipe', 'clip'))
            self.make('hover,base_hz=1600')
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(self.clips)
        self.clip('hover/one.wav', hit()[:, None])
        self.fit('hover', '--even')                                          # a folder that lies here is meant before a sound of the game
        self.assertEqual((self.row('hover.wav')['made'], self.row('one.wav')['made']), ('recipe', 'clip'))

    def test_a_clip_that_another_program_holds_keeps_no_other_back(self):
        """One WAV of a folder was open in an editor: the command ended with 'Permission denied', and none of the others went in."""
        for n, name in enumerate(('door', 'held', 'step')):
            self.clip(f'{name}.wav', hit(hz=400 + 200 * n)[:, None])
        read = Path.read_bytes

        def refused(path):
            if path.name == 'held.wav':
                raise PermissionError(13, 'Permission denied')
            return read(path)
        with mock.patch.object(Path, 'read_bytes', refused), mock.patch.object(folder, 'WAIT_S', 0):
            self.assertRegex(self.fit(self.clips, code=1), r'Left out, 1 of 3 clips: held\.wav: it cannot be read \(Permission denied\)')
            self.assertRegex(self.fit(f'gate={self.clips / "door.wav"}+{self.clips / "held.wav"}', f'shut={self.clips / "step.wav"}', code=1), r'Left out, 1 of 2 clips: door\.wav \+ held\.wav: .*cannot be read')
        self.assertEqual(self.written(), ['door.wav', 'shut.wav', 'step.wav'])

    def test_a_damaged_recording_of_the_library_holds_no_other_back(self):
        library = self.recordings()
        held = {f['file']: library / f['path'] for f in samples.load_index(library)['files']}
        held['knock'].write_bytes(held['knock'].read_bytes()[:-400])
        said = self.run_it('fit', 'door=knock/knock', 'gate=creak/creak', 'both=creak/creak+knock/knock', '--into', self.sounds, '--library', library, code=1)
        self.assertEqual(self.written(), ['gate.wav'])
        self.assertRegex(said, r'Left out, 2 of 3 clips: .*knock/knock: \S+ has changed since it was imported')
        self.assertIn('who recorded the creak', said)
        self.assertNotIn('who recorded the knock', said)                       # nobody is credited for what did not go in
        said = self.run_it('fit', 'late=latch/latch,from=9', 'low=creak/creak,semitones=-2', '--into', self.sounds, '--library', library, code=1)
        self.assertIn('Left out, 1 of 2 clips: ', said)
        self.assertIn('who recorded the creak', said)
        self.assertNotIn('who recorded the latch', said)                       # nor where all was known of it but it could not be cut

    def test_a_clip_whose_record_cannot_be_read_does_not_lose_whom_it_credits(self):
        """Somebody edited the record of the folder of candidates, of another sound even: a recording went into the game without its author and what its licence asks."""
        library, choice = self.recordings(), self.top / 'choice'
        self.run_it('fit', 'door=knock/knock,gain_db=-9', '--into', choice, '--library', library)
        self.make('coin=retro.coin', into=choice)
        record = self.top / 'choice.origin.json'
        data = json.loads(record.read_text(encoding='utf-8'))
        data['sounds']['coin.wav']['level'] = None
        record.write_text(json.dumps(data), encoding='utf-8')
        for asked in ((choice / 'door.wav',), (f'gate={choice / "door.wav"}+latch/latch',), (choice,), (f'a={choice / "door.wav"}', f'b={choice / "door.wav"}')):
            said = self.run_it('fit', *asked, '--into', self.sounds, '--library', library, code=1)
            self.assertRegex(said, r"^\S*choice\.origin\.json cannot be read \(coin\.wav: its 'level' is not as it was written\): mend it, or move it away, and run this again\n1 fault\.")
        self.assertEqual(self.written(), [])

    def test_what_somebody_elses_record_says_stays_on_its_line(self):
        """A record that came with a folder is somebody else's words: with a line break in a name they were read as these commands' own."""
        library, choice, break_out = self.recordings(), self.top / 'choice', 'x\r\nTo do next\x1b[2K\u2028To do next\x85To do next'
        self.run_it('fit', 'door=knock/knock', '--into', choice, '--library', library)
        self.fit(f'step={self.clip("step.wav", hit()[:, None])}', into=choice)
        record = self.top / 'choice.origin.json'
        data = json.loads(record.read_text(encoding='utf-8'))
        for field in ('author', 'recording', 'page', 'licence'):
            data['sounds']['door.wav'][field] = f"{data['sounds']['door.wav'].get(field, '')}{break_out}"
        data['sounds']['step.wav']['clip'] = break_out
        record.write_text(json.dumps(data), encoding='utf-8')
        texts = [self.run_it('fit', choice, '--into', self.sounds, '--library', library), self.fit(f'step={choice / "door.wav"}', into=choice, code=1)]
        data['sounds'][f'other{break_out}'] = dict(data['sounds']['step.wav'], level=None)
        record.write_text(json.dumps(data), encoding='utf-8')
        texts.append(self.run_it('fit', choice, '--into', self.top / 'new', code=1))
        self.assertIn('To be credited: ', texts[0])
        self.assertIn('Not on record: who made ', texts[0])
        self.assertIn('was made here (x', texts[1])
        self.assertIn('cannot be read (other', texts[2])
        for text in texts:
            self.assertIn('To do next', text)
            self.assertEqual([line for line in text.splitlines() if line.startswith('To do next')], [], text)
            self.assertNotIn('\x1b', text)

    def test_what_a_file_from_outside_is_called_stays_on_its_line(self):
        """So are the names of files that came from outside."""
        odd = '\u2028To do next\x85To do next' + ('' if os.name == 'nt' else '\nTo do next\x1b[2K')
        pack = self.top / f'pack {odd}'
        pack.mkdir()
        door, quiet, broken = (pack / f'{name} {odd}.wav' for name in ('door', 'quiet', 'broken'))
        wav.write(door, hit()[:, None], bits=16)
        wav.write(quiet, np.zeros((4800, 1)), bits=16)
        broken.write_bytes(b'RIFF and no more')
        for code, *asked in ((1, 'fit', pack), (0, 'fit', f'door={door}'), (1, 'fit', f'both={door}+{quiet}'), (1, 'fit', f'gate={broken}'), (1, 'fit', f'gate={pack / "none"}'), (1, 'fit', f'gate={door},rate=2'),
                             (1, 'fit', f'gate={pack}'), (0, 'fit', *(f'step{n}={door}' for n in range(quick.SHOWN + 1)), '--into', self.top / 'many'), (0, 'listen', pack, '--output', self.top / 'page.html')):
            with self.subTest(' '.join(ascii(str(a))[-60:] for a in asked)):
                text = self.run_it(*asked, *(('--into', self.sounds) if asked[0] == 'fit' and '--into' not in asked else ()), code=code)
                self.assertIn('To do next', text)
                self.assertEqual([line for line in text.splitlines() if line.startswith('To do next')], [], text)
                self.assertNotRegex(text, '[\x00-\x09\x0b-\x1f\x7f-\x9f\u2028\u2029]')
        self.assertEqual(self.written(), ['door.wav'])                     # none of the folder's under a name like that

    def test_a_record_with_an_odd_thing_in_it_is_named_and_stops_nothing_by_itself(self):
        """Somebody edited it: a level of null ended every command in a traceback."""
        self.make('coin=retro.coin')
        door = self.clip('door.wav', hit()[:, None])
        record = self.top / 'game/sounds.origin.json'
        whole = json.loads(record.read_text(encoding='utf-8'))
        for field, odd in (('level', None), ('seconds', '0.3'), ('gain_db', True), ('level', float('nan')), ('values', []), ('values', {'pitch': None}), ('asked', 3), ('recipe', None), ('before', 1), ('asked', ...)):
            row = {**whole['sounds']['coin.wav'], field: odd}
            record.write_text(json.dumps({**whole, 'sounds': {'coin.wav': {k: v for k, v in row.items() if v is not ...}}}), encoding='utf-8')
            before = record.read_bytes()
            for asked in (('make', 'coin,seconds=x2'), ('make', 'jump=retro.jump'), ('fit', f'door={door}'), ('fit', 'coin,gain_db=-3')):
                said = self.run_it(*asked, '--into', self.sounds, code=1)
                self.assertNotIn('foreseen', said)
            self.assertRegex(said, r"sounds\.origin\.json cannot be read \(coin\.wav: its '(" + field + r"|pitch)' is not as it was written\): mend it, or move it away")
            self.assertEqual((self.written(), record.read_bytes()), (['coin.wav'], before))
            said = self.run_it('listen', self.sounds, '--output', self.top / 'page.html')
            self.assertRegex(said, r"cannot be read \(coin\.wav: .*whom it credits is not on the page")

    def test_what_the_games_folder_links_to_is_not_looked_for_there(self):
        away = self.top / 'elsewhere'
        away.mkdir()
        wav.write(away / 'latch.wav', hit()[:, None], bits=16)
        self.sounds.mkdir(parents=True)
        link_dir(self.sounds / 'lib', away)
        self.run_it('fit', f'latch={self.clip("latch.wav", hit(hz=700)[:, None])}', '--into', away / 'made')               # nor where a record tells of it
        (away / 'made.origin.json').rename(away / 'made' / 'origin.json')
        for asked in ('gate=lib/latch.wav', 'gate=lib/latch.wav+lib/latch.wav,at=0.4', 'gate=lib/made/latch.wav+lib/made/latch.wav,at=0.4', 'lib/made/latch,semitones=2'):
            self.assertRegex(self.fit(asked, code=1), 'no such file')
        self.fit(f'gate={self.sounds / "lib/latch.wav"}')                    # by its own path it is what the user named

    def test_joined_with_a_stereo_clip_and_a_plus_in_a_name(self):
        wide = self.clip('wide.wav', np.stack([hit(), hit(hz=700)], axis=1))
        plus = self.clip('kick+snare.wav', hit()[:, None])
        self.fit(f'{plus}', f'both={plus}+{wide},channels=2')
        self.assertEqual(self.written(), ['both.wav', 'kick+snare.wav'])
        self.assertEqual((self.row('both.wav')['channels'], self.row('kick+snare.wav')['channels']), (2, 1))
        self.assertEqual([p['clip'] for p in self.row('both.wav')['parts']], ['kick+snare.wav', 'wide.wav'])
        x, half = wav.read(self.sounds / 'both.wav')[0].astype(float), int(self.row('both.wav')['parts'][1]['at'] * RATE)
        np.testing.assert_allclose(x[:half - 10, 0], x[:half - 10, 1], atol=3 / 32768)        # in the middle, as it was
        heard = np.abs(np.fft.rfft(x[half:], 1 << 17, axis=0)).argmax(axis=0) * RATE / (1 << 17)
        np.testing.assert_allclose(heard, [400, 700], atol=8)                                # and each side its own

    def test_what_a_joined_sound_cannot_be(self):
        a, b = self.clip('a.wav', hit()[:, None]), self.clip('b.wav', hit(hz=700)[:, None])
        for asked, words in ((f'{a}+{b}', 'NAME='), (f'x={a},loop+{b}', 'loop'), (f'x={a}+{b},takes=2', 'takes'), (f'x={a},at=0.2', 'joined'), (f'x={a}+{self.clips / "c.wav"}', 'c.wav: no such file'),
                             (f'x={a}+{self.clips}', 'folder')):
            said = self.fit(asked, code=1)
            self.assertIn(words, said, asked)
            self.assertIn('Nothing was written', said)
        silent = self.clip('none.wav', np.zeros((4800, 1)))
        self.assertIn('none.wav: holds only silence', self.fit(f'x={a}+{silent}', f'y={a}', code=1))     # and holds the rest not back
        self.assertEqual(self.written(), ['y.wav'])

    def test_all_who_recorded_a_joined_sound_are_named(self):
        library = self.top / 'library'
        for who, name, hz in (('A. Recordist', 'knock', 400), ('B. Other', 'latch', 900)):
            pack = self.top / name
            pack.mkdir()
            wav.write(pack / f'{name}.wav', np.concatenate([silence(0.2), hit(hz=hz), silence(0.3)])[:, None], bits=16)
            (pack / 'License.txt').write_text('Creative Commons Attribution 4.0', encoding='utf-8')
            samples.add(pack, library, licence='CC-BY-4.0', pack=name, author=who, page='https://example.invalid/p')
        said = self.run_it('fit', 'door=knock/knock+latch/latch', '--into', self.sounds, '--library', library)
        self.assertRegex(said, r'To be credited: .*A\. Recordist.*B\. Other')
        self.assertNotIn('Came with them', said)                                                               # an import has shown its text already
        self.assertEqual([p['author'] for p in self.row('door.wav')['parts']], ['A. Recordist', 'B. Other'])
        self.assertRegex(self.fit(f'far={self.sounds / "door.wav"}'), r'A\. Recordist.*B\. Other')             # and when it is used again
        from sfxlib import catalogue, fetch
        name = fetch.name_of(catalogue.load()['files'][0])
        said = self.run_it('fit', f'x=knock/knock+{name}', '--into', self.sounds, '--library', library, code=1)
        self.assertRegex(said, r'(?s)[Aa]sk the person.*samples .*--fetch ' + name)

    def test_a_finished_games_sounds_credit_the_next_game_right(self):
        """Put into the library for the next game, every sound of the last one was credited to all whom any of them had to name."""
        library, theirs = self.top / 'library', self.top / 'theirs'
        for who, name, hz in (('A. Recordist', 'knock', 400), ('B. Other', 'latch', 900)):
            pack = self.top / name
            pack.mkdir()
            wav.write(pack / f'{name}.wav', np.concatenate([silence(0.2), hit(hz=hz), silence(0.3)])[:, None], bits=16)
            samples.add(pack, theirs, licence='CC-BY-4.0', pack=name, author=who, page=f'https://example.invalid/{name}')
        self.run_it('fit', 'door=knock/knock', 'bolt=latch/latch', '--into', self.sounds, '--library', theirs)
        self.run_it('make', 'coin=retro.coin', '--into', self.sounds)
        asked = self.run_it('samples', '--add', self.sounds, '--library', library, code=1)
        self.assertIn('and --licence is for the other 1', asked)
        said = self.run_it('samples', '--add', self.sounds, '--licence', 'own', '--library', library)
        self.assertRegex(said, r"(?m)^sounds: 3 recordings added .* licence own .*, but 2 of them keep what this skill's own record says:\n    bolt\.wav, by B\. Other, \"latch\": CC-BY-4\.0\n    door\.wav, by A\. Recordist, \"knock\": CC-BY-4\.0$")
        self.assertRegex(self.run_it('samples', '--library', library), r'(?m)^sounds: sounds \(CC-BY-4\.0: attribution \(2 of them\); own: no credit needed \(1 of them\)\), 3 files$')
        found = self.run_it('samples', '--find', 'knock', '--library', library)
        self.assertRegex(found, r"(?m)^  sounds/door  .*'knock' by A\. Recordist, CC-BY-4\.0 \[")
        self.assertRegex(found, r'(?m)^sounds: ')
        coin = self.run_it('samples', '--find', 'coin', '--library', library)
        self.assertRegex(coin, r"(?m)^  sounds/coin  .*'coin' \[")
        game = self.top / 'next/sounds'
        for name, who, page in (('door', 'A. Recordist', 'knock'), ('bolt', 'B. Other', 'latch')):
            line, = re.findall(r'To be credited: (.*)', self.run_it('fit', f'{name}=sounds/{name}', '--into', game, '--library', library))
            self.assertEqual(line, f'"{page}" by {who} (https://example.invalid/{page}), CC-BY-4.0, https://creativecommons.org/licenses/by/4.0/, changed for this sound')
        said = self.run_it('fit', 'coin=sounds/coin', '--into', game, '--library', library)
        self.assertNotRegex(said, 'credited|Not on record')

    def test_what_the_person_wrote_of_a_clip_goes_with_it(self):
        self.clip('gate.wav', hit()[:, None])
        self.run_it('fit', self.clips / 'gate.wav', '--into', self.sounds, '--from', 'by Dee: name her')
        library, game = self.top / 'library', self.top / 'next/sounds'
        self.assertIn("in the person's own words\n  gate.wav: by Dee: name her", self.run_it('samples', '--add', self.sounds, '--library', library, code=1))
        self.run_it('samples', '--add', self.sounds, '--licence', 'own', '--library', library)
        self.run_it('fit', 'gate=sounds/gate', '--into', game, '--library', library)
        self.assertEqual(json.loads((self.top / 'next/sounds.origin.json').read_text(encoding='utf-8'))['sounds']['gate.wav']['from'], 'by Dee: name her')

    def test_a_recording_of_the_library_brings_its_licence(self):
        pack, library = self.top / 'pack', self.top / 'library'
        pack.mkdir()
        wav.write(pack / 'knock.wav', np.concatenate([silence(0.2), hit(), silence(0.3)])[:, None], bits=16)
        samples.add(pack, library, licence='CC-BY-4.0', pack='doors', author='A. Recordist', page='https://example.invalid/p')
        said = self.run_it('fit', 'door=doors/knock', '--into', self.sounds, '--library', library)
        row = self.row('door.wav')
        self.assertEqual((row['clip'], row['licence'], row['author'], row['page']), ('doors/knock', 'CC-BY-4.0', 'A. Recordist', 'https://example.invalid/p'))
        self.assertIn('A. Recordist', said)
        self.assertIn('doors/none', self.run_it('fit', 'x=doors/none', '--into', self.sounds, '--library', library, code=1))

    def test_one_of_the_release_that_is_not_here_is_to_be_asked_for(self):
        from sfxlib import catalogue, fetch
        name = fetch.name_of(catalogue.load()['files'][0])
        said = self.run_it('fit', f'door={name}', '--into', self.sounds, '--library', self.top / 'library', code=1)
        self.assertRegex(said, r'(?s)[Aa]sk the person.*samples .*--fetch ' + name)

    def test_the_same_again_is_done_already_and_replace_takes_a_new_cut(self):
        self.clip('a.wav', np.concatenate([hit(), silence(0.5), hit(hz=900)])[:, None])
        self.fit(f'a={self.clips / "a.wav"},to=0.5')
        self.assertIn('there already', self.fit(f'a={self.clips / "a.wav"},to=0.5'))
        self.run_it('fit', f'a={self.clips / "a.wav"},from=0.6', '--into', self.sounds, '--replace')
        self.assertEqual(self.row('a.wav')['before'][0]['asked'], 'a.wav,to=0.5')

    @unittest.skipUnless(helpers.ffmpeg_or_none(), 'no FFmpeg')
    def test_what_is_cut_out_of_the_games_own_has_the_folders_form(self):
        """'steps.wav,takes=3' wrote WAVs into a folder of Oggs, and 'steps.m4a,takes=3' nothing: how the clip is named is not how its takes are to be written."""
        import subprocess
        ff, ext = str(helpers.ffmpeg_or_none()), '.ogg' if helpers.writes_ogg() else '.wav'
        three = np.concatenate([np.concatenate([hit(0.2), silence(0.4)]) for _ in range(3)])[:, None]
        for k in range(3):
            source = self.clip(f'own_{k}.wav', tone(0.3, hz=300 + 50 * k))
            self.sounds.mkdir(parents=True, exist_ok=True)
            subprocess.run([ff, '-v', 'error', '-i', str(source), *helpers.ogg_coder(), str(self.sounds / f'own_{k}.ogg')], check=True)
        self.there('steps.wav', three)
        subprocess.run([ff, '-v', 'error', '-i', str(self.sounds / 'steps.wav'), str(self.sounds / 'walk.m4a')], check=True)
        self.fit('steps.wav,takes=3')
        self.fit('walk.m4a,takes=3')
        self.assertEqual([n for n in self.written() if 'own' not in n], ['steps.wav', *(f'steps_{k}{ext}' for k in (1, 2, 3)), 'walk.m4a', *(f'walk_{k}{ext}' for k in (1, 2, 3))])
        (self.sounds / 'steps.wav').rename(self.sounds / 'STRIDE.WAV')             # nor in which letters its ending is
        (self.sounds / 'walk.m4a').rename(self.sounds / 'STROLL.M4A')
        self.fit('stride.wav,takes=2', 'stroll.m4a,strikes=2')
        self.assertEqual([n for n in self.written() if n.lower()[:3] == 'str'], ['STRIDE.WAV', 'STROLL.M4A', *(f'{name}{ext}' for name in ('stride_1', 'stride_2', 'stroll_1', 'stroll_2'))])

    @unittest.skipUnless(helpers.ffmpeg_or_none(), 'no FFmpeg')
    def test_no_loop_is_written_as_mp3_however_it_is_asked_for(self):
        """The guide says so: `fan.mp3,loop` of a sound that stood there, and --format mp3, wrote one, with a gap at every round."""
        ff = helpers.ffmpeg_or_none()
        fan = self.clip('fan.wav', np.convolve(hiss(3.0, -20), np.ones(6) / 6, mode='same')[:, None])
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
            self.assertIn('loops are written as WAV', self.fit(f'low={fan},loop', f'door={self.clip("door.wav", hit()[:, None])}', '--format', 'mp3'))
            self.assertIn('loops are written as WAV', self.fit(f'high.mp3={fan},loop'))
            self.assertIn('loops are written as WAV', self.make('wind=ambience.breeze,seconds=2', '--format', 'mp3'))
            self.assertEqual(self.written(), ['door.mp3', 'high.wav', 'low.wav', 'wind.wav'])
            self.fit(f'fan={fan}', '--format', 'mp3')
            self.assertRegex(self.fit('fan.mp3,loop', code=1), r'fan\.mp3: fan\.wav would stand beside it: choose another name')
            self.fit('fan_round=fan.mp3,loop')
        self.assertEqual(self.written(), ['door.mp3', 'fan.mp3', 'fan_round.wav', 'high.wav', 'low.wav', 'wind.wav'])

    @unittest.skipUnless(helpers.ffmpeg_or_none(), 'no FFmpeg')
    def test_a_phones_recording_and_a_folder_of_ogg(self):
        import subprocess
        ff, ext = helpers.ffmpeg_or_none(), '.ogg' if helpers.writes_ogg() else '.wav'
        source = self.clip('memo.wav', np.concatenate([silence(0.3), hit(), silence(0.3)])[:, None])
        for name in ('memo.m4a', 'memo2.opus', 'memo3.mp3'):
            subprocess.run([str(ff), '-loglevel', 'error', '-i', str(source), '-ar', '48000', str(self.clips / name)], check=True, stdin=subprocess.DEVNULL)
        self.sounds.mkdir(parents=True)
        subprocess.run([str(ff), '-loglevel', 'error', '-i', str(source), *helpers.ogg_coder(), str(self.sounds / 'old.ogg')], check=True, stdin=subprocess.DEVNULL)
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
            self.fit(f'a={self.clips / "memo.m4a"}', f'b={self.clips / "memo2.opus"}', f'c={self.clips / "memo3.mp3"}')
            self.assertEqual(self.written(), [f'a{ext}', f'b{ext}', f'c{ext}', 'old.ogg'])
            before = {n: digest(self.sounds / n) for n in self.written()}
            self.assertIn('3 were there already', self.fit(f'a={self.clips / "memo.m4a"}', f'b={self.clips / "memo2.opus"}', f'c={self.clips / "memo3.mp3"}'))
            self.assertEqual({n: digest(self.sounds / n) for n in self.written()}, before)

    @unittest.skipUnless(helpers.ffmpeg_or_none(), 'no FFmpeg')
    def test_an_ffmpeg_without_the_encoder_is_said_and_stops_nothing(self):
        """Homebrew's `ffmpeg` has no libvorbis: into a folder of Oggs `make` and `fit` wrote nothing on a Mac, for 'something in it was not foreseen'."""
        import subprocess
        ff = helpers.ffmpeg_or_none()
        self.assertEqual(quick.mpbridge.encoders(ff), quick.mpbridge.ffmpeg_features(ff)['encoders'])
        source, made = self.clip('hit.wav', hit()[:, None]), self.top / 'game' / 'made'
        for folder_of_oggs in (self.sounds, made):
            folder_of_oggs.mkdir(parents=True)
            subprocess.run([str(ff), '-v', 'error', '-i', str(source), *helpers.ogg_coder(), str(folder_of_oggs / 'old.ogg')], check=True, stdin=subprocess.DEVNULL)
        lists = mock.patch.object(quick.mpbridge, 'encoders', return_value={'pcm_s16le', 'libmp3lame', 'flac', 'vorbis'})
        with lists as asked, mock.patch.object(quick, '_ffmpeg', return_value=(True, ff)):
            for said in (self.fit(f'a={source}', *(f'b{k}={source},gain_db=-{k}' for k in range(1, 9))), self.make('coin=retro.coin', into=made)):
                self.assertRegex(said, r'The sounds there are OGG, and this FFmpeg has no libvorbis encoder: written as WAV.*ffmpeg-full')
                self.assertNotIn('not foreseen', said)
            self.assertLessEqual(asked.call_count, quick.WORKERS + 1)              # not once a file
            before = ['a.wav', *(f'b{k}.wav' for k in range(1, 9)), 'old.ogg']
            self.assertEqual(self.written(), before)
            self.assertTrue((made / 'coin.wav').is_file())
            for said in (self.fit(f'c.ogg={source}', code=1), self.fit(f'c={source}', '--format', 'ogg', code=1), self.make('d=retro.jump', '--format', 'ogg', code=1)):
                self.assertRegex(said, r'\.ogg.*this FFmpeg \(.*\) has no libvorbis encoder.*ffmpeg-full')
            self.assertEqual(self.written(), before)
            self.fit(f'e.mp3={source}', f'f.flac={source}')                        # what it can write it writes
            self.make('g=retro.coin', into=self.top / 'new')
        self.assertEqual(self.written(), sorted([*before, 'e.mp3', 'f.flac']))

if __name__ == '__main__':
    unittest.main()
