"""One room for what a command puts into a game: --room of `make` and `fit`."""
import json
import time
import unittest
from unittest import mock

import numpy as np

import helpers  # noqa: F401
from sfxlib import fx, wav
from test_clips import RATE, hiss, hit, silence, stack
from test_folder import digest
from test_quick import InAGame


def fits(y, x):
    """How far (dB) y is from being x at some level, where both are heard."""
    n = min(len(x), len(y))
    x, y = x[:n], y[:n]
    left = y - x * (np.sum(x * y) / np.sum(x * x))
    return 10 * np.log10(np.sum(left ** 2) / np.sum(y ** 2))


def dies_in(x, after):
    """The time in which a sound falls 60 dB, by what is left of its power from `after` (s) on."""
    left = np.cumsum(np.mean(x[int(after * RATE):] ** 2, axis=1)[::-1])[::-1]
    db = 10 * np.log10(left / left[0])
    a, b = int(np.argmax(db < -5)), int(np.argmax(db < -25))
    return 60 / 20 * (b - a) / RATE


class Laid(unittest.TestCase):
    def test_it_is_the_room_that_designs_have(self):
        """Heard once and laid on each sound, where a design works it out anew for every one."""
        x = np.random.default_rng(3).standard_normal((RATE // 3, 2)) * np.exp(-np.arange(RATE // 3) / RATE / 0.05)[:, None]
        for seconds, mix in ((0.3, 0.2), (1.4, 0.5)):
            lay = fx.one_room(seconds, mix)
            for loop in (False, True):
                for sides in (1, 2):
                    y, own = lay(x[:, :sides], loop), fx.room(x[:, :sides], fx.room_size(seconds), seconds, mix, loop)
                    with self.subTest(seconds=seconds, loop=loop, sides=sides):
                        self.assertEqual(y.shape, own.shape)
                        self.assertLess(np.max(np.abs(y - own)), 1e-4 * np.max(np.abs(own)))
        for seconds in (0.3, 0.8, 2.0):
            self.assertAlmostEqual(dies_in(fx.one_room(seconds, 1.0)(hit(0.05, 500, 0.01)[:, None]), 0.1), seconds, delta=0.12 * seconds)
        self.assertLess(fx.room_size(0.1), fx.room_size(0.6))
        self.assertEqual((fx.room_size(0.6), fx.room_size(0.001), fx.room_size(99)), (1.0, 0.2, 3.0))


class Room(InAGame):
    def setUp(self):
        super().setUp()
        self.knock = self.clip('knock.wav', stack(silence(0.1), hit(0.3, 500, 0.03, 0.5), silence(0.2)))
        self.tap = self.clip('tap.wav', stack(silence(0.05), hit(0.2, 900, 0.02, 0.3), silence(0.2)))

    def read(self, name, into=None):
        x, info = wav.read((into or self.sounds) / name)
        self.assertEqual(info['rate'], RATE)
        return np.asarray(x, float)

    def test_all_that_a_command_puts_there_lie_in_one_room(self):
        dry = self.top / 'dry'
        told = self.fit(f'knock={self.knock}', f'tap={self.tap}', '--room', '0.8')
        self.assertIn('In one room, which dies away in 0.8 s (mix 0.4)', told)
        self.assertNotIn('of the sounds there', self.make('coin=retro.coin', '--room', '0.8'))
        self.assertNotIn('room', self.fit(f'knock={self.knock}', f'tap={self.tap}', into=dry) + self.make('coin=retro.coin', into=dry))
        for name in ('knock.wav', 'tap.wav', 'coin.wav'):
            with self.subTest(name):
                x, y = self.read(name, dry), self.read(name)
                self.assertLess(fits(y, fx.one_room(0.8, 0.4)(x)), -45)
                self.assertAlmostEqual(self.loud(name), self.loud(name, dry), delta=0.15)
        self.assertEqual([self.row(name)['room'] for name in ('knock.wav', 'coin.wav')], [[0.8, 0.4]] * 2)
        self.assertNotIn('room', json.loads((self.top / 'dry.origin.json').read_text(encoding='utf-8'))['sounds']['knock.wav'])

    def test_it_ends_where_it_has_died_away(self):
        self.fit(f'knock={self.knock}', '--room', '0.5,0.3')
        x = self.read('knock.wav')
        self.assertEqual(self.row('knock.wav')['room'], [0.5, 0.3])
        level = 10 * np.log10(np.convolve(np.mean(x ** 2, axis=1), np.ones(192) / 192, 'valid') + 1e-12)
        self.assertLess(level[-960:].max(), level.max() - 54)
        self.assertGreater(level[-3 * 960:-2 * 960].max(), level.max() - 62)
        self.assertLess(np.sqrt(np.mean(x[-96:] ** 2)), 0.5 * np.sqrt(np.mean(x[-1500:-1000] ** 2)))         # and not at a stroke

    def test_a_length_that_was_asked_for_is_kept(self):
        """The room is heard within it, and fades out with it."""
        steps = self.clip('steps.wav', stack(silence(0.1), *[hit(0.25, 400 + 60 * i, 0.03) if i % 2 == 0 else silence(0.6) for i in range(7)]))
        self.fit(f'step={steps},takes=3,each=0.1-0.4', f'knock={self.knock},seconds=0.35', '--room', '1.5')
        self.make('coin=retro.coin,seconds=0.3', '--room', '1.5')
        self.fit(f'long={self.knock},seconds=x1.5', '--room', '1.5')
        self.fit(f'long={self.knock},seconds=x1.5', into=self.top / 'dry')
        for name, seconds in (('step_1.wav', 0.4), ('step_3.wav', 0.4), ('knock.wav', 0.35), ('coin.wav', 0.3), ('long.wav', len(self.read('long.wav', self.top / 'dry')) / RATE)):
            x = self.read(name)
            self.assertAlmostEqual(len(x) / RATE, seconds, delta=0.002, msg=name)
            self.assertLess(np.max(np.abs(x[-48:])), 0.003, name)
            self.assertGreater(np.max(np.abs(x[int(0.7 * len(x)):int(0.8 * len(x))])), 0.0005, name)

    def test_it_is_no_shorter_than_it_was(self):
        """The silence that a clip was to keep stays, and so does a length that was asked for."""
        self.fit(f'kept={self.knock},keep', f'long={self.knock},seconds=0.6', '--room', '0.2,0.02')
        self.assertGreaterEqual(len(self.read('kept.wav')), 0.6 * RATE)
        self.assertEqual(len(self.read('long.wav')), 0.6 * RATE)

    def test_a_loop_keeps_its_length_and_goes_round(self):
        n = 2 * RATE
        hum = self.clip('hum.wav', 0.2 * np.sin(2 * np.pi * 110 * np.arange(n) / RATE)[:, None] + hiss(2.0, -40, 4)[:n, None])
        dry = self.top / 'dry'
        self.fit(f'hum={hum},loop', into=dry)
        told = self.fit(f'hum={hum},loop', '--room', '1.2')
        x, y = self.read('hum.wav', dry), self.read('hum.wav')
        self.assertEqual(len(x), len(y))
        self.assertNotIn('its end does not meet', told)
        self.assertLess(fits(y, fx.one_room(1.2, 0.4)(x, True)), -45)

    def test_it_is_laid_on_in_the_channels_of_the_file(self):
        self.there('other.wav', np.repeat(hit(0.3)[:, None], 2, axis=1))
        self.fit(f'knock={self.knock}', '--room', '0.8')
        x = self.read('knock.wav')
        tail = x[int(0.4 * RATE):]
        self.assertEqual(x.shape[1], 2)
        self.assertLess(abs(np.corrcoef(tail[:, 0], tail[:, 1])[0, 1]), 0.5)                          # its two sides hear the room each from its own place

    def test_a_recipes_own_room_gives_way_and_its_echo_stays(self):
        """Two rooms one in the other are none."""
        dry = self.top / 'dry'
        self.make('glitter=magic.sparkle', 'word=ui.success', into=dry)
        self.make('glitter=magic.sparkle', 'word=ui.success', '--room', '0.2,0.05')
        self.assertLess(len(self.read('glitter.wav')), len(self.read('glitter.wav', dry)) - 0.1 * RATE)
        self.assertLess(fits(self.read('word.wav'), fx.one_room(0.2, 0.05)(self.read('word.wav', dry))), -40)

    def test_made_anew_it_stays_in_its_room(self):
        self.make('coin=retro.coin', 'coins=retro.coin,variants=2', '--room', '0.8')
        self.make('coin,base_hz=x1.1', 'coins_2,base_hz=x1.1')
        self.assertEqual([self.row(name)['room'] for name in ('coin.wav', 'coins_2.wav')], [[0.8, 0.4]] * 2)
        self.assertGreater(len(self.read('coin.wav')), 0.7 * RATE)
        self.make('coin', '--room', '1.5,0.2')
        self.assertEqual(self.row('coin.wav')['room'], [1.5, 0.2])
        other = self.top / 'other'
        self.make('coin=retro.coin', '--room', '1.5,0.2', into=other)
        self.make('coin,base_hz=x1', '--room', '0')                                                    # dry again
        self.assertLess(len(self.read('coin.wav')), len(self.read('coin.wav', other)) - 0.3 * RATE)

    def test_a_sound_of_the_folder_goes_into_the_room_where_it_stands(self):
        self.fit(f'knock={self.knock}', f'tap={self.tap}')
        self.make('coin=retro.coin')
        self.fit('knock', 'coin', '--room', '0.8')
        self.assertEqual([self.row(name).get('room') for name in ('knock.wav', 'coin.wav', 'tap.wav')], [[0.8, 0.4], [0.8, 0.4], None])
        before = {name: digest(self.sounds / name) for name in self.written()}
        knock = self.read('knock.wav')
        told = self.fit('knock', '--room', '0.8')                                                      # it lies there already
        self.assertEqual(told, 'In that room already, and left as it is: knock\n')
        told = self.fit('knock', 'coin', f'k2={self.knock}', '--room', '0.8')
        self.assertIn('left as it is: knock\n', told)
        self.assertIn('1 was there already, the same', told)
        self.assertEqual({name: digest(self.sounds / name) for name in before}, before)
        self.fit('knock,gain_db=-3', '--room', '0.8')                                                  # its level is changed, and no room laid on it
        self.assertEqual((self.row('knock.wav')['room'], self.row('knock.wav')['gain_db']), ([0.8, 0.4], -3))
        self.assertLess(fits(self.read('knock.wav'), knock), -45)
        for asked in ('0', '1.2'):
            told = self.fit('knock', 'tap', '--room', asked, code=1)
            self.assertEqual('In no room, and left as it is: tap' in told, asked == '0')
            self.assertRegex(told, r'knock\.wav: it lies in a room already \(--room 0\.8\), which cannot be taken out of it: name what it was made of instead, with --replace \(knock\.wav\)')
        self.assertEqual({name: digest(self.sounds / name) for name in before if name not in ('knock.wav', 'tap.wav')}, {name: v for name, v in before.items() if name not in ('knock.wav', 'tap.wav')})

    def test_what_else_is_asked_of_one_that_lies_in_that_room_is_done(self):
        """'fit tap --room 0.8 --level -30 --replace' left the tap as it was, for it lay in that room already."""
        soft = self.top / 'soft'
        self.fit(f'knock={self.knock}', '--level', '-26', into=soft)
        self.fit(f'tap={self.tap}', f'knock={self.knock}', '--room', '0.8')
        first, long = self.row('tap.wav'), len(self.read('tap.wav'))
        for more, key, now in ((('--level', '-30', '--replace'), 'level', -30.0), (('--like', soft, '--replace'), 'level', -26.0), (('--from', 'by Maya', '--replace'), 'from', 'by Maya')):
            told = self.fit('tap', '--room', '0.8', *more)
            self.assertNotIn('left as it is', told, more)
            self.assertEqual((self.row('tap.wav')[key], self.row('tap.wav')['room'], len(self.read('tap.wav'))), (now, first['room'], long), more)           # and no second room is laid on it
            if key == 'level':                                                                         # and the file is so loud, whatever the record says
                self.assertAlmostEqual(self.loud('tap.wav'), now, delta=0.1)
        self.assertIn('tap.flac would stand beside it: keep its format', self.fit('tap', '--room', '0.8', '--format', 'flac', code=1))

    def test_what_was_kept_in_a_room_is_not_laid_in_another(self):
        library, second = self.top / 'library', self.top / 'second' / 'sounds'
        self.fit(f'knock={self.knock}', '--from', 'recorded by the user')
        self.make('glitter=magic.sparkle')
        self.fit('knock', '--room', '0.8')
        self.make('coin=retro.coin', '--room', '0.8')
        self.run_it('samples', '--library', library, '--add', self.sounds, '--pack', 'mine', '--licence', 'own')
        lib = ('--library', library)
        told = self.run_it('fit', 'k=mine/knock', 't=' + str(self.tap), '--room', '1.2', '--into', second, *lib, code=1)
        self.assertIn('mine/knock: it lies in a room already', told)
        self.assertEqual(sorted(p.name for p in second.iterdir()), ['t.wav'])
        self.run_it('fit', 'k=mine/knock', '--into', second, *lib)
        self.run_it('make', 'c=mine/coin,base_hz=x1.2', '--into', second, *lib)
        self.run_it('fit', 'g=mine/glitter', 'c2=mine/coin', '--room', '0.8', '--into', second, *lib)              # a recipe's own room is no other: it is made anew in this one
        rows = json.loads((second.parent / 'sounds.origin.json').read_text(encoding='utf-8'))['sounds']
        self.assertEqual({name: row.get('room') for name, row in rows.items()}, {'t.wav': [1.2, 0.4], 'k.wav': [0.8, 0.4], 'c.wav': [0.8, 0.4], 'g.wav': [0.8, 0.4], 'c2.wav': [0.8, 0.4]})
        self.assertEqual(rows['g.wav']['made'], 'recipe')

    def test_of_a_folder_of_candidates_those_that_can_go_in(self):
        """One of them that has a room already keeps the others back no more than a broken one would."""
        choice = self.top / 'choice'
        self.fit(f'knock={self.knock}', f'tap={self.tap}', into=choice)
        self.make('glitter=magic.sparkle', 'coin=retro.coin', into=choice)
        self.fit(f'thud={self.knock},semitones=-3', '--room', '1.5', into=choice)
        told = self.fit(choice, '--room', '0.8', code=1)
        self.assertEqual(self.written(), ['coin.wav', 'knock.wav', 'tap.wav'])
        self.assertIn('Left out, 2 of 5 clips: ', told)
        self.assertRegex(told, r'glitter\.wav: it lies in a room already \(magic\.sparkle has one of its own\), which cannot be taken out of it: make NAME=\S+/choice/glitter\.wav makes it anew in this one')
        self.assertRegex(told, r'thud\.wav: it lies in a room already \(--room 1\.5\), .* \(knock\.wav,semitones=-3\)')
        self.make(f'glitter={(choice / "glitter.wav").as_posix()}', '--room', '0.8')
        self.assertEqual(self.row('glitter.wav')['room'], [0.8, 0.4])
        self.make('coin,base_hz=x1.2')                                                                 # it came as a clip, and its room is known all the same
        self.assertEqual((self.row('coin.wav')['made'], self.row('coin.wav')['room']), ('recipe', [0.8, 0.4]))

    def test_a_recipes_sound_without_any_room_stays_without(self):
        dry = self.top / 'dry'
        self.make('glitter=magic.sparkle', into=dry)
        self.make('glitter=magic.sparkle', '--room', '0')
        self.assertLess(len(self.read('glitter.wav')), len(self.read('glitter.wav', dry)) - 0.1 * RATE)
        before = digest(self.sounds / 'glitter.wav')
        self.make('glitter,gain_db=0')
        self.assertEqual((digest(self.sounds / 'glitter.wav'), self.row('glitter.wav')['room']), (before, [0.0, 0.0]))
        self.fit('glitter', '--room', '0.8')
        self.assertEqual((self.row('glitter.wav')['made'], self.row('glitter.wav')['room']), ('recipe', [0.8, 0.4]))
        self.make('coin=retro.coin', '--room', '0')
        self.assertNotIn('room', self.row('coin.wav'))                                                 # it never had one

    def test_a_record_that_somebody_edited_is_not_reckoned_with(self):
        self.fit(f'knock={self.knock}', '--room', '0.8')
        path = self.top / 'game/sounds.origin.json'
        whole = path.read_text(encoding='utf-8')
        for room in ('0.8', '"0.8"', '[0.8]', '[0.8, "x"]', '[0.8, 0.4, 1]'):
            changed = json.loads(whole)
            changed['sounds']['knock.wav']['room'] = json.loads(room)
            path.write_text(json.dumps(changed), encoding='utf-8')
            self.assertIn("knock.wav: its 'room'", self.fit(f'tap={self.tap}', code=1), room)

    def test_the_page_says_it(self):
        self.fit(f'knock={self.knock}', '--room', '0.8')
        self.make('glitter=magic.sparkle', '--room', '0')
        self.run_it('listen', self.sounds, '--output', self.top / 'page.html')
        page = (self.top / 'page.html').read_text(encoding='utf-8')
        self.assertIn('knock.wav, in a room of 0.8 s', page)
        self.assertNotIn('in a room of 0 s', page)

    def test_dry_ones_beside_those_in_a_room_are_told(self):
        self.fit(f'knock={self.knock}', f'tap={self.tap}', '--room', '0.8')
        told = self.make('coin=retro.coin')
        self.assertRegex(told, r'2 of the sounds there lie in one room, and this one does not: what belongs to that place goes there with --room 0\.8\n')
        self.assertNotIn('of the sounds there lie', self.make('coin=retro.coin', '--room', '0'))
        told = self.make('coin,base_hz=x1.1', 'k3=retro.jump')
        self.assertIn('2 of the sounds there lie in one room, and these do not: ', told)
        self.fit(f'k4={self.tap}', '--room', '0.8')
        told = self.run_it('fit', 'k4,gain_db=-2', f'k5={self.tap}', '--into', self.sounds)                 # one of the two lies there, and so do two more
        self.assertIn('2 of the sounds there lie in one room, and 1 of these does not: ', told)
        (self.sounds / 'k4.wav').rename(self.top / 'gone.wav')
        told = self.fit(f'k2={self.knock}', '--room', '1.2')
        self.assertRegex(told, r'2 of the sounds there lie in another room \(--room 0\.8\)')
        self.assertNotIn('of the sounds there lie', self.make('coin=retro.coin', into=self.top / 'other'))

    def test_dry_ones_beside_those_without_a_room_are_not(self):
        self.make('glitter=magic.sparkle', '--room', '0')
        self.assertNotIn('of the sounds there', self.fit(f'knock={self.knock}'))

    def test_joined_clips_are_one_sound_in_the_room(self):
        self.fit(f'both={self.knock}+{self.tap},at=0.2', '--room', '0.8')
        self.assertEqual(self.row('both.wav')['room'], [0.8, 0.4])
        dry = self.top / 'dry'
        self.fit(f'both={self.knock}+{self.tap},at=0.2', into=dry)
        self.assertLess(fits(self.read('both.wav'), fx.one_room(0.8, 0.4)(self.read('both.wav', dry))), -45)
        wet = self.sounds / 'both.wav'
        self.assertIn('both.wav: it lies in a room already', self.fit(f'more={wet}+{self.tap}', '--room', '1.2', code=1))
        self.fit(f'more={wet}+{wet},at=1', '--room', '0.8')                                             # both lie there: nothing is laid on them
        self.assertEqual(self.row('more.wav')['room'], [0.8, 0.4])
        x = self.read('more.wav')
        self.assertLess(fits(x[:RATE], self.read('both.wav')[:RATE]), -40)
        told = self.fit(f'half={wet}+{self.tap},at=1', '--room', '0.8', code=1)
        self.assertIn('both.wav: it lies in that room already, and what it is joined to does not: name what it was made of instead', told)
        self.fit(f'half={wet}+{self.tap},at=1')
        self.assertEqual(self.row('half.wav')['room'], [0.8, 0.4])                                     # half of it does, and no other can be laid on that
        self.make('glitter=magic.sparkle', '--room', '0')
        self.fit(f'dry={self.sounds / "glitter.wav"}+{self.tap},at=1', '--room', '0')

    def test_a_room_that_is_none_is_refused(self):
        for room in ('9', '0.01', 'hall', '0.8,2', '0.8,0', '0.8,0.2,1', '-1', ''):
            with self.subTest(room):
                told = self.fit(f'knock={self.knock}', '--room=' + room, code=1)
                self.assertIn('Nothing was written', told)
                self.assertRegex(told, r'--room .*0\.1 to 4 s')
        self.assertFalse(self.sounds.exists())

    def test_it_is_worked_out_once_for_all(self):
        room = fx.room

        def slow(*args):                                       # so that all who ask for it do so before one has it
            time.sleep(0.05)
            return room(*args)
        for command in (('fit', f'knock={self.knock}', f'tap={self.tap}', f'k2={self.knock}'), ('make', 'coin=retro.coin', 'zap=scifi.zap', 'hover=ui.hover')):
            with mock.patch.object(fx, 'room', side_effect=slow) as asked:
                fx.one_room.cache_clear()
                getattr(self, command[0])(*command[1:], '--room', '0.7')
            self.assertEqual(asked.call_count, 1, command)


if __name__ == '__main__':
    unittest.main()
