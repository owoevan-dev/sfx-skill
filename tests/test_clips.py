"""Finished clips made ready for a game (clips.py): silence cut, takes apart, loops closed, and nothing else changed."""
import math
import re
import unittest
from unittest import mock

import numpy as np

import helpers  # noqa: F401
from sfxlib import clips, instruments, loudness

RATE = 48000


def seconds(s):
    return np.arange(int(round(s * RATE))) / RATE


def hit(length=0.4, hz=400.0, fall=0.05, level=0.8):
    """A struck tone: at its loudest at once, then dying away."""
    t = seconds(length)
    return level * np.sin(2 * np.pi * hz * t + 0.5) * np.exp(-t / fall)


def hiss(length, level_db, seed=1):
    return 10 ** (level_db / 20) * np.random.default_rng(seed).standard_normal(int(round(length * RATE)))


def silence(length):
    return np.zeros(int(round(length * RATE)))


def stack(*parts):
    return np.concatenate(parts)[:, None]


def rms_db(x):
    return 20 * math.log10(max(float(np.sqrt(np.mean(np.square(x)))), 1e-12))


class Cutting(unittest.TestCase):
    def test_silence_goes_and_the_attack_stays_as_it_was(self):
        x = stack(silence(0.3), hit(), silence(0.5))
        y, start, end = clips.trimmed(x)
        onset = int(0.3 * RATE)
        self.assertLessEqual(start, onset)
        self.assertLess(onset - start, 0.004 * RATE)                     # ready to play: under 4 ms before the sound
        self.assertLess(end, len(x) - 0.3 * RATE)
        np.testing.assert_array_equal(y[onset - start:onset - start + 4800], x[onset:onset + 4800])
        self.assertLess(abs(float(y[-1, 0])), 1e-4)

    def test_a_clip_that_starts_at_once_keeps_its_first_sample(self):
        x = stack(np.r_[0.9, np.zeros(200)], hit(level=0.2))             # a click on frame 0: a fade there would erase it
        y, start, _ = clips.trimmed(x)
        self.assertEqual(start, 0)
        np.testing.assert_array_equal(y[:4800], x[:4800])

    def test_hiss_round_the_sound_is_cut_too(self):
        for floor in (-45, -60):
            x = stack(silence(0.6), hit(fall=0.03), silence(0.8)) + hiss(1.8, floor)[:, None]
            y, start, end = clips.trimmed(x)
            self.assertLess(abs(start - 0.6 * RATE), 0.006 * RATE, floor)
            self.assertLess(end, 1.0 * RATE, floor)

    def test_a_slow_start_is_kept_from_where_it_can_be_heard(self):
        t = seconds(1.5)
        swell = 10 ** ((-70 + 70 * t / 1.5) / 20) * np.sin(2 * np.pi * 300 * t)
        x = stack(silence(0.4), swell, hit(level=1.0))
        y, start, _ = clips.trimmed(x)
        self.assertLess(rms_db(x[:start + 480]), -48)
        self.assertLess(start / RATE, 0.4 + 0.48)
        self.assertGreater(len(y) / RATE, 1.3)

    def test_a_sound_that_stops_at_once_is_followed_by_five_milliseconds(self):
        """Twenty of near silence at every end were cut again by the agents that were given them."""
        burst = 0.5 * np.sin(2 * np.pi * 500 * seconds(0.2))
        _, start, end = clips.trimmed(stack(silence(0.3), burst, silence(0.3)))
        self.assertLessEqual(start, 0.3 * RATE)
        self.assertTrue(4 <= (end / RATE - 0.5) * 1000 <= 10, end)

    def test_an_ending_is_followed_sixty_decibels_down(self):
        x = stack(silence(0.1), hit(length=2.0, fall=0.2), silence(0.5))
        _, _, end = clips.trimmed(x)
        self.assertAlmostEqual(end / RATE, 0.1 + 0.2 * math.log(1000), delta=0.05)

    def test_a_soft_steady_end_out_of_digital_silence_is_the_sounds_own(self):
        """A generated clip that ends in an even, soft breath: nothing of the kind is there before it, so it is no room and no microphone."""
        soft = hiss(0.15, -44) * np.minimum(1, np.arange(7200)[::-1] / 480)
        x = stack(silence(0.38), hit(0.45, fall=0.07), soft, silence(0.2))
        _, start, end = clips.trimmed(x)
        self.assertLess(abs(start - 0.38 * RATE), 0.004 * RATE)
        self.assertGreaterEqual(end, 0.97 * RATE)
        room = np.r_[silence(0.05), hiss(1.45, -44)]                     # a room goes on and on, also where the clip was cut right at the strike
        _, _, end = clips.trimmed(stack(silence(0.05), hit(0.45, fall=0.07), silence(1.0)) + room[:, None])
        self.assertLess(end, 0.6 * RATE)
        _, start, end = clips.trimmed(stack(silence(0.1), hit(0.45, fall=0.07), silence(0.15)) + hiss(0.7, -44)[:, None])    # and is there before the sound too
        self.assertLess(abs(start - 0.1 * RATE), 0.006 * RATE)
        self.assertLess(end, 0.6 * RATE)

    def test_a_very_quiet_recording_has_its_hiss_too(self):
        """At its own level it lies where the dither of other files does: 55 dB under a sound that is soft itself."""
        x = 0.012 * (stack(silence(0.5), hit(fall=0.05), silence(1.5)) + hiss(2.4, -52)[:, None])
        _, start, end = clips.trimmed(x)
        self.assertLess(abs(start - 0.5 * RATE), 0.006 * RATE)
        self.assertLess(end, 1.0 * RATE)

    def test_a_blip_long_after_the_sound_is_no_part_of_it(self):
        for level, kept in ((-52, False), (-30, True)):
            blip = 10 ** (level / 20) * np.sin(2 * np.pi * 3000 * seconds(0.002))
            _, _, end = clips.trimmed(stack(hit(fall=0.05), silence(1.0), blip, silence(0.5)))
            self.assertEqual(end > 1.3 * RATE, kept, level)

    def test_a_tail_that_was_cut_early_is_no_hiss(self):
        x = stack(silence(0.2), hit(length=0.7, fall=0.2))               # 30 dB down when the clip ends
        y, _, end = clips.trimmed(x)
        self.assertEqual(end, len(x))
        self.assertLess(abs(float(y[-1, 0])), 1e-3)                      # it would click where it was cut

    def test_a_part_cut_out_of_a_sound_does_not_click(self):
        x = np.sin(2 * np.pi * 200 * seconds(1.0) + 1.2)[:, None]
        y, start, _ = clips.trimmed(x, inside=True)
        self.assertEqual(start, 0)
        self.assertLess(abs(float(y[0, 0])), 1e-3)
        np.testing.assert_array_equal(y[200:4800], x[200:4800])

    def test_a_part_keeps_its_soft_end(self):
        """The gravel settling after a step went as hiss: the part that was asked for held nothing softer."""
        x = stack(hiss(1.0, -78), hit(0.1), hiss(0.7, -42), hiss(1.0, -78, seed=2))
        a, b = int(1.0 * RATE), int(1.75 * RATE)
        self.assertLess(a + clips.trimmed(x[a:b], inside=True)[2], 1.2 * RATE)
        self.assertGreater(a + clips.trimmed(x[a:b], inside=True, of=(clips.hiss(x),))[2], 1.74 * RATE)

    def test_silence_has_nothing_to_keep(self):
        """An empty file with 16-bit dither in it once came out as loud hiss."""
        for x in (np.zeros((4800, 1)), hiss(0.5, -92)[:, None]):
            with self.assertRaises(clips.ClipError):
                clips.trimmed(x)


class AnotherRate(unittest.TestCase):
    def test_a_tone_stays_where_it_was(self):
        for rate, n, to in ((44100, 37012, RATE), (22050, 20001, RATE), (96000, 50009, RATE), (RATE, 40001, 44100), (47999, 30000, RATE), (8000, 50, RATE)):
            x = 0.4 * np.sin(2 * np.pi * 1000 * np.arange(n) / rate)[:, None] * np.array([1.0, -0.5])
            y = clips.rated(x, rate, to)
            self.assertEqual(y.shape, (round(n * to / rate), 2))
            true = 0.4 * np.sin(2 * np.pi * 1000 * np.arange(len(y)) / to)[:, None] * np.array([1.0, -0.5])
            inner = slice(len(y) // 5, len(y) - len(y) // 5)
            self.assertLess(np.max(np.abs(y[inner] - true[inner])), 2e-3 if n > 1000 else 0.1, rate)
        self.assertIs(clips.rated(x, RATE, RATE), x)
        late = np.concatenate([np.zeros(147 * 100), np.ones(147 * 100)])[:, None]              # its loud end does not ring into its start
        self.assertLess(np.max(np.abs(clips.rated(late, 44100, RATE)[:500])), 1e-3)


class CutOff(unittest.TestCase):
    def test_a_sound_cut_while_it_sounds_fades_out(self):
        t = np.arange(RATE) / RATE
        steady = 0.3 * np.sin(2 * np.pi * 220 * t)[:, None]
        y, seconds = clips.eased(clips.trimmed(steady[:RATE // 2])[0])
        self.assertAlmostEqual(seconds, 0.1, delta=0.001)
        self.assertLess(np.abs(y[-240:]).max(), 0.01)
        self.assertAlmostEqual(np.abs(y[-2640:-2160]).max(), 0.15, delta=0.03)                    # half way through it, half as high
        np.testing.assert_array_equal(y[:RATE // 2 - 5000], steady[:RATE // 2 - 5000])
        self.assertAlmostEqual(clips.eased(clips.trimmed(steady)[0])[1], 0.15, delta=0.001)
        rung = steady * np.exp(-t / 0.1)[:, None]                                                    # 43 dB down at half a second
        self.assertEqual(clips.eased(clips.trimmed(rung[:RATE // 2])[0])[1], 0)
        short = steady[:2400]
        self.assertEqual(clips.eased(short)[1], 0)


class Tuned(unittest.TestCase):
    def pitch(self, x):
        return float(np.argmax(np.abs(np.fft.rfft(x[:, 0] * np.hanning(len(x)), 1 << 18)))) * RATE / (1 << 18)

    def test_a_clip_is_played_lower_and_longer(self):
        x = 0.3 * np.sin(2 * np.pi * 440 * np.arange(RATE // 2) / RATE)[:, None]
        for semitones, hz in ((-12, 220), (7, 659.26), (0.5, 452.89)):
            y = clips.tuned(x, semitones)
            self.assertAlmostEqual(len(y) / len(x), 440 / hz, delta=0.0002)
            self.assertAlmostEqual(self.pitch(y), hz, delta=0.5)

    def test_what_would_fold_back_is_cut(self):
        x = 0.3 * np.sin(2 * np.pi * 15000 * np.arange(RATE // 2) / RATE)[:, None]
        self.assertLess(np.abs(clips.tuned(x, 12)[2000:-2000]).max(), 0.01)

    def test_a_loop_stays_one(self):
        x = 0.3 * np.cos(2 * np.pi * 100 * np.arange(RATE) / RATE)[:, None]
        y = clips.tuned(x, -12, loop=True)
        self.assertEqual(len(y), 2 * RATE)
        np.testing.assert_allclose(y[:, 0], 0.3 * np.cos(2 * np.pi * 50 * np.arange(2 * RATE) / RATE), atol=1e-6)            # to its very ends


class Takes(unittest.TestCase):
    def test_a_quieter_take_is_a_take(self):
        x = stack(silence(0.2), hit(level=0.8), silence(0.4), hit(level=0.064), silence(0.4), hit(level=0.64), silence(0.2))
        parts, _ = clips.takes(x)
        self.assertEqual(len(parts), 3)
        for (a, b), at in zip(parts, (0.2, 1.0, 1.8)):
            self.assertLessEqual(a, at * RATE)
            self.assertGreaterEqual(b, (at + 0.32) * RATE)                 # each goes on until it has died away itself, the soft one too

    def test_one_take_of_a_walk_is_one_step(self):
        """Five steps on a noisy road: two of them were found, but asked for one, all five came as one sound."""
        walk = hiss(3.5, -28)
        for a in np.arange(0.3, 3.2, 0.65):
            walk[int(a * RATE):][:14400] += hit(0.3, fall=0.04)
        (a, b), = clips.takes(walk[:, None], 1)[0]
        self.assertLess(b - a, 0.7 * RATE)                                   # up to the next one, for the road never falls silent
        self.assertEqual(len(clips.held(walk[a:b, None])), 1)
        self.assertEqual(clips.takes(walk[:, None], 1)[1], '1 of its 5 sounds, of the usual length and level')
        alone = stack(silence(0.3), hit(0.5, fall=0.2), silence(0.4))
        (a, b), = clips.takes(alone, 1)[0]
        self.assertGreater(b - a, 0.49 * RATE)

    def test_a_noise_after_a_take_is_no_part_of_its_end(self):
        ring = hit(1.2) + hit(1.2, hz=700, level=0.004, fall=1.0)          # a room that rings on, and something is put down in it
        ring[int(0.6 * RATE):][:4800] += hit(0.1, hz=900, level=0.008, fall=0.02)
        parts, _ = clips.takes(stack(silence(0.2), ring, hit(0.4), silence(0.2)))
        self.assertEqual(len(parts), 2)
        self.assertTrue(0.7 * RATE < parts[0][1] < 0.82 * RATE, parts)
        self.assertLess(abs(parts[1][0] - 1.4 * RATE), 0.02 * RATE)

    def test_one_sound_is_one_take(self):
        parts, _ = clips.takes(stack(silence(0.2), hit(), silence(0.2)))
        self.assertEqual(len(parts), 1)

    def test_as_many_as_asked_for_cuts_at_the_longest_silences(self):
        knock = [hit(0.12, fall=0.02), silence(0.28), hit(0.12, fall=0.02), silence(1.2)]
        x = stack(silence(0.1), *knock, *knock, *knock)                   # three times two knocks
        parts, said = clips.takes(x, 3)
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(b - a > 0.45 * RATE for a, b in parts), parts)
        self.assertEqual(len(clips.takes(x)[0]), 6)

    def test_steps_with_a_rest_among_them_come_one_by_one(self):
        """Three steps asked for, out of forty-six: one came as 7.4 s of them, one as 8.6 s, and the third was the last step of all."""
        walk = [p for i in range(12) for p in (hit(0.12, fall=0.02), silence(0.4 + 0.01 * (i % 4)))]
        for count, x in ((3, stack(silence(0.2), *walk[:10], silence(0.8), *walk[:12], silence(0.9), hit(0.12, fall=0.02), silence(0.2))), (2, stack(silence(0.2), *walk, silence(0.8), *walk))):
            parts, said = clips.takes(x, count)
            self.assertLess(max(b - a for a, b in parts), 0.3 * RATE, count)
            self.assertIn(f'{count} of its', said)

    def test_a_few_quick_knocks_are_counted_one_by_one(self):
        """Four knocks 0.22 s apart, whose rings fill the pauses, were said to be two in the search, though strikes=4 cut four out."""
        x = stack(silence(0.1), *[hit(0.22, 700, 0.06, 0.3)] * 4, silence(0.3))
        each, apart, strikes = clips.counted(x)
        self.assertEqual((apart, len(strikes), len(clips.takes(x, 4, single=True)[0])), (1, 4, 4))
        self.assertLess(len(each), 4)
        steps = stack(*[hit(0.2, 700, 0.03), hit(0.2, 500, 0.03), silence(0.6)] * 3)              # but a heel and its toe are one step
        self.assertEqual((clips.counted(steps)[1:]), (3, []))

    def test_a_run_of_strikes_is_said_and_its_strikes_can_be_had(self):
        """Three footsteps were asked for, and three runs of them came, of seven, nine and ten steps, without a word. A sound cannot tell a run from a laugh, which
        belongs together, so whoever asks has to say which it is."""
        run = [hit(0.12, fall=0.02), silence(0.2)] * 8
        x = stack(silence(0.2), *run, silence(0.5), *run, silence(0.5), *run)
        for count in (1, 3):
            parts, said = clips.takes(x, count)
            self.assertTrue(all(b - a > 2 * RATE for a, b in parts), parts)
            self.assertIn(f"{'it' if count == 1 else 'each'} holds 8 strikes: strikes={count} cuts {'a single one' if count == 1 else 'single ones'} out", said)
            parts, said = clips.takes(x, count, single=True)
            self.assertEqual((len(parts), said), (count, f'{count} of its 24 strikes, of the usual length and level'))
            self.assertTrue(all(b - a < 0.4 * RATE for a, b in parts), parts)
        mixed = stack(silence(0.2), *run, silence(0.5), *run[:9], silence(0.5), *run, *run[:2])
        self.assertIn('each holds 8 to 9 strikes', clips.takes(stack(silence(0.2), *run, silence(0.5), *run, *run[:2], silence(0.5), *run), 3)[1])
        self.assertEqual(clips.takes(x)[1], 'each holds 8 strikes: strikes=4 cuts single ones out')                       # and where no number was asked for
        self.assertIn('2 of them hold 8 to 9 strikes', clips.takes(mixed, 3)[1])
        self.assertEqual((clips.counted(x)[1], len(clips.counted(x)[2])), (3, 24))
        knocks = [hit(0.12, fall=0.02), silence(0.2)] * 3
        twice = stack(silence(0.2), *knocks, silence(0.5), *knocks)
        self.assertEqual((clips.takes(twice, 2)[1], clips.counted(twice)[1:]), ('', (2, [])))
        with self.assertRaisesRegex(clips.ClipError, '30 strikes asked for'):
            clips.takes(x, 30, single=True)

    def test_a_strike_is_a_heel_and_its_toe(self):
        step = np.concatenate([hit(0.1, fall=0.015), silence(0.02), hit(0.1, hz=250, level=0.5, fall=0.015), silence(0.03)])      # 0.12 s apart
        x = stack(silence(0.1), *[step] * 9, silence(0.5), *[step] * 9, silence(0.1))
        parts, _ = clips.takes(x, 4, single=True)
        self.assertEqual(len(clips.counted(x)[2]), 18)
        self.assertTrue(all(0.18 * RATE < b - a < 0.3 * RATE for a, b in parts), parts)

    def test_strikes_are_never_put_together_again(self):
        """Two knocks, a long rest, and two more: as takes they are the two pairs, as strikes two knocks."""
        knock = hit(0.12, fall=0.02)
        x = stack(silence(0.1), knock, silence(0.4), knock, silence(1.5), knock, silence(0.4), knock, silence(0.1))
        with self.assertRaisesRegex(clips.ClipError, '^9 strikes asked for, and 4 found$'):
            clips.takes(x, 9, single=True)
        self.assertEqual(clips.takes(x, 3, single=True)[1], '3 of its 4 strikes, of the usual length and level')
        for single, longest, shortest in ((False, 0.8, 0.5), (True, 0.3, 0.1)):
            for a, b in clips.takes(x, 2, single)[0]:
                self.assertTrue(shortest * RATE < b - a < longest * RATE, (single, a, b))

    def test_what_begins_at_the_very_end_is_no_sound(self):
        """Three recordings of the library end in the moment something strikes: asked for takes, they came to a line about an empty array."""
        x = stack(silence(0.1), hit(0.3, fall=0.03), silence(0.4), hit(0.3, fall=0.03), silence(0.4))
        late = {'onset': len(x) / RATE - 0.0001, 'end': len(x) / RATE}
        with mock.patch.object(clips.denoise, 'events', side_effect=lambda x, rate, found=clips.denoise.events: [*found(x, rate), dict(found(x, rate)[-1], **late)]):
            self.assertEqual((len(clips.takes(x, 2)[0]), len(clips.held(x))), (2, 2))

    def test_some_of_many_are_the_usual_ones(self):
        levels = [0.5, 0.5, 0.05, 0.5, 0.95, 0.5, 0.5]
        x = stack(silence(0.1), *[p for v in levels for p in (hit(0.2, fall=0.03, level=v), silence(0.4))])
        parts, said = clips.takes(x, 3)
        self.assertEqual(len(parts), 3)
        self.assertTrue(all(0.4 < float(np.max(np.abs(x[a:b]))) < 0.6 for a, b in parts))
        self.assertIn('7', said)

    def test_what_fell_after_a_strike_is_known_by_its_level_and_a_strike_left_out_is_said(self):
        """A chop of wood cut into four gave two files of what bounced after the axe, 16 and 29 dB under it in the recording, made as loud as the axe without a
        word; and where two were asked for, the axe was in neither."""
        def of(*levels):
            return stack(silence(0.1), *[p for v in levels for p in (hit(0.2, fall=0.03, level=v), silence(0.3))])
        x = of(0.8, 0.04, 0.6, 0.05)
        parts, said = clips.takes(x, 4)
        self.assertEqual(([round(v) for v in clips.softer(x, parts)], said), ([0, 26, 2, 24], ''))
        self.assertEqual(clips.takes(of(0.06, 0.8, 0.07, 0.05), 2)[1], '2 of its 4 sounds, of the usual length and level; its loudest, 21 dB over these at 0.60 s, is not among them')
        self.assertEqual(clips.takes(of(0.4, 0.2, 0.2, 0.15), 2)[1], '2 of its 4 sounds, of the usual length and level')

    def test_of_many_the_single_ones_of_the_usual_length_are_chosen(self):
        """A dog's double bark, 0.84 s of it, and slivers of 0.01 s were among the four taken from a recording."""
        one, sliver = hit(0.35), hit(0.02, fall=0.003)
        two = one + np.concatenate([silence(0.2), hit(0.15, hz=500, level=0.6)])
        order = [two, one, 0.8 * one, sliver, 0.9 * one, two, one, 0.1 * one, np.concatenate([one, one])]
        at, x = [], [silence(0.3)]
        for part in order:
            at.append(sum(map(len, x)) / RATE)
            x += [part, silence(0.4)]
        parts, said = clips.takes(stack(*x), 4)
        self.assertEqual([min(range(len(at)), key=lambda i: abs(at[i] - a / RATE)) for a, _ in parts], [1, 2, 4, 6])
        self.assertIn('4 of its 9 sounds, of the usual length', said)

    def test_a_run_gives_single_steps_and_a_walk_whole_ones(self):
        """Strikes under 0.3 s apart were one take: of a run, every take held two steps, and pressing a key took in the next."""
        run = np.concatenate([p for i in range(12) for p in (hit(0.1, fall=0.02), silence(0.12 + 0.01 * (i % 3)))])
        parts, _ = clips.takes((run + hiss(len(run) / RATE, -36))[:, None], 4)
        self.assertLess(max(b - a for a, b in parts), 0.26 * RATE)
        uneven = np.concatenate([p for i in range(16) for p in (hit(0.1, fall=0.02), silence(0.07 + 0.02 * (i * 7 % 8)))])        # pauses of every length: of one kind
        self.assertEqual(len(clips.held((uneven + hiss(len(uneven) / RATE, -36))[:, None])), 16)
        walk = np.concatenate([p for i in range(8) for p in (hit(0.1, fall=0.02), silence(0.04), hit(0.08, hz=300, fall=0.015, level=0.4), silence(0.3 + 0.01 * (i % 3)))])
        x = (walk + hiss(len(walk) / RATE, -36))[:, None]
        self.assertEqual(len(clips.takes(x, 8)[0]), 8)
        self.assertEqual(len(clips.held(x)), 8)

    def test_strikes_with_no_silence_between_them_are_one_sound_until_a_number_is_asked_for(self):
        """A folder of four clips given `takes` came as 48 files: 35 of them were pieces of the rain."""
        rain = hiss(6.0, -34)
        for i, at in enumerate(np.cumsum(np.random.default_rng(3).uniform(0.12, 0.34, 22))):
            drop = hit(0.05, hz=700 + 90 * (i % 7), fall=0.008, level=0.25 + 0.05 * (i % 4))
            rain[int(at * RATE):][:len(drop)] += drop[:len(rain) - int(at * RATE)]
        x = rain[:, None]
        self.assertGreater(len(clips.held(x)), 8)
        self.assertEqual(len(clips.takes(x)[0]), 1)
        self.assertEqual(len(clips.takes(x, 4)[0]), 4)

    def test_where_one_rings_until_the_next_there_is_no_silence_to_cut_at(self):
        """Of knocks at a door, three times three, the fourth take was the last 0.1 s: what lay before it, 51 ms, was the third longest silence."""
        knocks = np.concatenate([hit(0.35, fall=0.12), hit(0.35, fall=0.12), hit(0.35, fall=0.05)])
        x = stack(silence(0.2), knocks, silence(2.0), knocks, silence(2.0), hit(0.35, fall=0.12), hit(0.35, fall=0.083), hit(0.1))
        self.assertEqual(clips.takes(x, 3)[1], '')
        parts, said = clips.takes(x, 4)
        self.assertIn('of the usual length', said)
        self.assertGreater(min(b - a for a, b in parts), 0.2 * RATE)
        two = [hit(0.35, fall=0.12), hit(0.35, fall=0.083)]                # and pairs, 50 ms apart
        self.assertIn('3 of its 6 sounds', clips.takes(stack(silence(0.2), *two, *two, *two), 3)[1])

    def test_the_seventh_of_quick_steps(self):
        """By silence they are one sound, and there was no seventh of it to have."""
        steps = np.concatenate([p for _ in range(9) for p in (hit(0.12, fall=0.02), silence(0.2))])
        x = stack(silence(0.3), hit(1.0, fall=0.2), silence(0.4), steps)
        self.assertEqual(len(clips.takes(x)[0]), 2)
        parts = [clips.nth(x, n)[0] for n in range(1, 11)]
        self.assertEqual({clips.nth(x, n)[1] for n in (1, 7)}, {10})
        for n, under in ((1, 0), (7, 0), (11, 20), (17, 20)):                     # and how far it is under the loudest
            self.assertAlmostEqual(clips.nth(np.concatenate([x, 0.1 * x]), n)[2], under, delta=1.5)
        self.assertEqual(len(parts), 10)
        self.assertAlmostEqual(parts[6][0] / RATE, 1.7 + 5 * 0.32, delta=0.02)
        self.assertEqual([len(clips.held(x)), clips.held(np.zeros((RATE, 1)))], [10, []])

    def test_steps_in_a_noise_that_never_stops_are_found_by_their_strikes(self):
        x = stack(silence(0.3), *[p for _ in range(5) for p in (hit(0.15, hz=120, fall=0.02), silence(0.4))]) + hiss(3.05, -38)[:, None]
        parts, _ = clips.takes(x, 3)
        self.assertEqual(len(parts), 3)
        for a, b in parts:
            self.assertLess(min(abs(a / RATE - (0.3 + 0.55 * i)) for i in range(5)), 0.03)

    def test_a_noise_between_takes_is_no_take_however_many_are_asked_for(self):
        """Coughs in a room: asked for four, it once gave four rustles 50 dB under them."""
        rustle = hiss(0.03, -50)
        gap = [silence(0.05), rustle, silence(0.1)]
        x = stack(silence(0.1), *[p for v in (0.5, 0.4, 0.5) for p in (hit(0.3, fall=0.03, level=v), *gap, *gap)])
        self.assertEqual(len(clips.takes(x, 3)[0]), 3)
        self.assertTrue(all(float(np.max(np.abs(x[a:b]))) > 0.3 for a, b in clips.takes(x, 3)[0]))
        with self.assertRaises(clips.ClipError):
            clips.takes(x, 5)

    def test_too_few_are_said(self):
        with self.assertRaises(clips.ClipError) as caught:
            clips.takes(stack(hit(), silence(0.5), hit()), 5)
        self.assertIn('2', str(caught.exception))


class Loops(unittest.TestCase):
    def test_a_tick_that_begins_with_a_softer_one_is_one_tick(self):
        """A clock ticked four times, a second apart, its first tick with a softer click just before it: that one was taken for a tick of its own, no beat was found in
        the five, and the loop, which came round 0.65 s after its last tick, was called joined."""
        for soft in (0.08, 0.2):
            x = silence(3.66).copy()
            for at, level in ((0.141, soft), (0.171, 0.5), (1.177, 0.4), (2.162, 0.5), (3.185, 0.4)):
                x[int(at * RATE):][:2400] += hit(0.05, hz=1800, level=level, fall=0.006)
            x = x.reshape(-1, 1) + hiss(3.66, -70).reshape(-1, 1)[:len(x)]
            self.assertFalse(clips.in_step(x), soft)
            self.assertTrue(clips.in_step(np.concatenate([x, hiss(0.36, -70).reshape(-1, 1)])), soft)              # whole seconds round

    def join_db(self, y):
        """The 40 ms round the join against the usual 40 ms."""
        w = int(0.04 * RATE)
        usual = np.median([rms_db(y[i:i + w]) for i in range(0, len(y) - w, w)])
        return rms_db(np.roll(y, w // 2, axis=0)[:w]) - usual

    def test_a_bed_is_closed_without_a_step_or_a_dip(self):
        x = np.convolve(hiss(6.0, -20), np.ones(5) / 5, mode='same')
        fade = np.minimum(1, np.minimum(seconds(6.0) / 0.4, seconds(6.0)[::-1] / 0.4))       # generators fade their clips in and out
        y, _, _ = clips.closed((x * fade)[:, None])
        self.assertLess(abs(self.join_db(y)), 1.5)
        self.assertLessEqual(float(abs(y[0, 0] - y[-1, 0])), float(np.max(np.abs(np.diff(y[:, 0])))))
        self.assertGreater(len(y) / RATE, 3.5)                                                   # hiss is alike nowhere: as long as it can be

    def test_a_hum_meets_itself_in_phase(self):
        t = seconds(5.013)
        for hz in (61.7, 83.1, 97.3, 110.9):
            x = 0.3 * np.sin(2 * np.pi * hz * t) + 0.2 * np.sin(2 * np.pi * 2 * hz * t + 1) + hiss(5.013, -50)
            y, _, _ = clips.closed(x[:, None])
            self.assertLess(abs(self.join_db(y)), 0.7, hz)
            spread = [rms_db(y[i:i + 4800]) for i in range(0, len(y) - 4800, 2400)]
            self.assertLess(max(spread) - min(spread), 1.0, hz)
            turns = len(y) / RATE * hz                                                           # as good as whole ones, not nearly
            self.assertLess(abs(turns - round(turns)), 0.02, hz)

    def test_what_swells_goes_on_in_step(self):
        """A siren, a ringing phone, breath: nothing strikes in them. The end came up to a tenth of a second beside where it was the same as the start, and for as long as the one fades into
        the other there were two of them."""
        def swells(long, lead, every, noise=-42, each=0.4):
            x, t = silence(long) if noise is None else hiss(long, noise), seconds(each)
            for a in np.arange(lead, long, every):
                part = x[int(round(a * RATE)):][:len(t)]
                part += (0.5 * np.sin(2 * np.pi * 300 * t) * np.sin(np.pi * t / each) ** 2)[:len(part)]
            self.assertIsNone(clips.from_strike_to_strike(x[:, None]))
            return clips.closed(x[:, None])[0]
        for many, *how in ((2, 4.4, 0.1, 1.0), (1, 2.0, 0.1, 0.95), (1, 2.4, 0.1, 0.95), (1, 4.0, 0.0, 1.3), (3, 12.0, 0.1, 2.6), (4, 12.9, 0.1, 2.6), (4, 12.9, 0.1, 2.6, None), (5, 6.0, 0.1, 0.75),
                           (2, 15.0, 0.1, 4.5005), (4, 3.0, 0.1, 0.5)):
            self.assertAlmostEqual(len(swells(*how)) / RATE, many * how[2], delta=0.002, msg=how)

    def test_what_swells_and_joins_as_it_is_comes_round_in_step(self):
        """A phone that was cut off between two rings is silent at both its ends: it was called a loop that joined already, and one of its pauses was half as long as the others."""
        def rings(long, lead, every, each=0.4, noise=-42, turns=(1,)):
            x, t = hiss(long, noise), seconds(each)
            for n, a in enumerate(np.arange(lead, long, every)):
                part = x[int(round(a * RATE)):][:len(t)]
                part += (0.5 * turns[n % len(turns)] * np.sin(2 * np.pi * 300 * t) * np.sin(np.pi * t / each) ** 2)[:len(part)]
            return x[:, None]
        for long, *how in ((2.4, 0.1, 0.95), (5.36, 0.05, 0.5, 0.3), (16.2, 0.3, 1.0), (13.3, 0.1, 3.0, 1.2)):
            x = rings(long, *how)
            self.assertTrue(clips.joins(x) and clips.in_step(x), long)
            y, _, _ = clips.put_in_step(x)
            rounds = len(y) / RATE / how[1]
            self.assertLess(abs(rounds - round(rounds)), 0.01, long)
            self.assertGreater(len(y), len(x) // 3)
        x = rings(9.75, 0.2, 1.42, 0.9)                                          # long rings and short pauses are alike by half wherever they lie: the first came an eighth of a round early
        self.assertTrue(clips.joins(x) and clips.in_step(x))
        self.assertAlmostEqual(len(clips.put_in_step(x)[0]) / RATE / 1.42, 5, delta=0.02)
        self.assertIsNone(clips.put_in_step(rings(3.5, 0.05, 0.5, 0.35, turns=(1, 0.7))))                # by turns loud and a little softer: each comes when it is to come, whichever it is
        for long, *how in ((2.85, 0.1, 0.95), (16.0, 0.3, 1.0), (12.0, 0.1, 3.0, 1.2)):                   # those that keep time as they are,
            self.assertIsNone(clips.put_in_step(rings(long, *how)), long)
        rest = [np.concatenate([rings(11.4, 0.1, 0.95), hiss(long, -42)[:, None]]) for long in (0.9, 1.7, 3.5)]        # that rest before they come again,
        rest += [y[::-1].copy() for y in rest]                                                               # or before the first of them,
        rain = np.convolve(hiss(6.0, -20), np.ones(5) / 5, mode='same')[:, None]                             # that have no time, and two that come when they come
        two = np.concatenate([rings(1.3, 0.1, 5.0), rings(1.6, 0.35, 5.0)])
        for x in (*rest, rain, two):
            self.assertIsNone(clips.put_in_step(x))
        for trembles in (0.08, 0.3, 0.6):                                                                    # a gong dies away, however it trembles: it does not come again
            self.assertIsNone(clips.put_in_step((hit(6.0, 200, 2.0) * (1 + trembles * np.cos(2 * np.pi * 3 * seconds(6.0))))[:, None]))
        x = rings(2.4, 0.1, 0.95)
        with mock.patch.object(clips, 'closed', return_value=(x, (0, len(x)), '')):                          # and what is made of it has to be the better one
            self.assertIsNone(clips.put_in_step(x))

    def test_one_wave_of_a_tone_goes_round(self):
        """A loop of a few milliseconds, one wave for a synthesizer to play over and over."""
        for frames in (48, 100, 218, 240, 700):
            x = np.sin(2 * np.pi * np.arange(frames) / frames)[:, None]
            self.assertIsNone(clips.put_in_step(x), frames)

    def test_a_soft_strike_that_rings_on_is_no_tick(self):
        """Two strikes, the second 10 dB softer and still ringing: it was held against the loud one, passed for a tick, and what went round was the time from one to the other."""
        x = silence(2.0)
        for at, level, fall in ((0.2, 0.6, 0.02), (1.1, 0.19, 0.2)):
            x[int(at * RATE):][:int(0.8 * RATE)] += hit(0.8, 700, fall, level)
        self.assertIsNone(clips.from_strike_to_strike((x + hiss(2.0, -75))[:, None]))
        x[int(1.1 * RATE):] = 0
        x[int(1.1 * RATE):][:int(0.8 * RATE)] += hit(0.8, 700, 0.02, 0.19)
        self.assertIsNotNone(clips.from_strike_to_strike((x + hiss(2.0, -75))[:, None]))

    def test_a_short_clip_that_ticks_goes_on_in_step(self):
        """Five ticks: a sixth of the clip was too little room for a tick to find a tick. And half of it loud, half silent, it has no usual level."""
        for every, lead, tail in ((0.25, 0.05, 0.02), (0.5, 0.05, 0.02), (0.75, 0.0, 0.1), (0.6, 0.0, 0.48)):
            x = silence(lead + 4 * every + 0.12 + tail)
            for i in range(5):
                at = int(round((lead + i * every) * RATE))
                x[at:at + 5760] += hit(0.12, 900, 0.02)
            y, _, _ = clips.closed((x + hiss(len(x) / RATE, -70)[:len(x)])[:, None])
            loud = np.flatnonzero(np.abs(np.concatenate([y, y])[:, 0]) > 0.3)
            gaps = np.diff(loud[np.r_[True, np.diff(loud) > 4800]]) / RATE
            self.assertLess(np.max(np.abs(gaps - every)), 0.004, every)
        t = seconds(0.5)
        y, _, _ = clips.closed(np.tile(np.r_[0.8 * np.sin(2 * np.pi * 400 * t) * np.exp(-t / 0.05), np.zeros(9600)], 5)[:, None])
        self.assertAlmostEqual(len(y) / RATE, 2.8, delta=0.001)
        x = silence(1.44) + hiss(1.44, -60)
        for i in range(5):                                                                       # a third of a second of it was taken for its bed
            x[int(round(i * 0.31 * RATE)):][:9600] += hit(0.2, 520, 0.03)
        y, used, _ = clips.closed(x[:, None])
        self.assertAlmostEqual(len(y) / RATE, 1.24, delta=0.004)                                  # its first tick is there from the first sample on: where it began is not to be seen
        self.assertEqual(len(y), used[1] - used[0])
        x = np.concatenate([hiss(3.0, -60), hiss(9.0, -60)])
        for i in range(5):                                                                       # a slow one: the only beats that fit lie more than a second and a half back
            x[int(round((0.1 + i * 2.6) * RATE)):][:5760] += hit(0.12, 900, 0.02)
        y, _, _ = clips.closed(x[:, None], whole=True)
        self.assertAlmostEqual(len(y) / RATE, 10.4, delta=0.001)
        for every in (1.01, 1.255):                                                              # with silence between, and one place that fits: at the very start of those looked at, and further on
            x = silence(3.0)
            for i in range(3):
                x[int(round((0.02 + i * every) * RATE)):][:5760] += hit(0.12, 900, 0.02)
            y, _, _ = clips.closed(x[:, None], whole=True)
            self.assertAlmostEqual(len(y) / RATE, 2 * every, delta=0.001)

    def test_what_ticks_goes_on_in_step(self):
        """A clock whose end was laid over its start as near as may be ticked twice at the join, or late."""
        for every in (0.37, 0.83, 1.21):
            x = hiss(9.3, -60)
            for i, at in enumerate(np.arange(0.2, 9.1, every)):
                tick = hit(0.12, hz=1700 if i % 2 else 1500, fall=0.02)
                x[int(at * RATE):][:len(tick)] += tick[:len(x) - int(at * RATE)]
            y, _, _ = clips.closed(x[:, None])
            twice = np.square(np.concatenate([y, y])[:, 0])
            level = 10 * np.log10(np.maximum(twice[:len(twice) // 240 * 240].reshape(-1, 240).mean(axis=1), 1e-12))
            starts = [i * 0.005 for i in range(1, len(level)) if level[i] > level.max() - 12 and (level[max(0, i - 20):i] < level.max() - 14).all()]
            apart = np.diff(starts)
            self.assertLess(float(np.max(np.abs(apart - every))), 0.012, (every, np.round(apart, 3)))

    def rounds(self, y, near=6):
        """The seconds from each tick to the next as a loop goes round three times: a tick is what comes `near` dB to the loudest after 50 ms of nothing like it."""
        level = 10 * np.log10(np.maximum(np.square(np.concatenate([y, y, y])[:, 0])[:3 * len(y) // 48 * 48].reshape(-1, 48).mean(axis=1), 1e-12))
        on = np.flatnonzero(level > level.max() - near)
        return np.diff(on[np.r_[True, np.diff(on) > 50]]) / 1000

    def test_a_clock_keeps_its_time_round_the_join(self):
        """Published clocks ticked early or late once a round, or twice at the join: one that ticks just twice, one whose tock is much the softer, one that goes a little
        unevenly and has a second click now and then."""
        y, used, said = clips.closed(np.concatenate([self.ticks(1.21, (0.03,)), self.ticks(1.21, (0.03,))])[:int(1.35 * RATE)])
        self.assertAlmostEqual(len(y) / RATE, 1.21, delta=0.002)
        self.assertIn('1 beat of 1.21 s', said)
        two = silence(1.215) + hiss(1.215, -72)
        two[int(0.03 * RATE):][:5760] += hit(0.12, 1600, 0.02)
        two[int(1.003 * RATE):][:5760] += hit(0.12, 1500, 0.02, level=0.2)
        y, _, _ = clips.closed(two[:, None])
        self.assertAlmostEqual(len(y) / RATE, 0.973, delta=0.002)
        y, _, _ = clips.closed(self.ticks(3.1, (0.1, 1.1, 2.1)) + hiss(3.1, -50, seed=4)[:, None])
        self.assertAlmostEqual(len(y) / RATE, 3.0, delta=0.002)                                    # the clip ends where its next tick would come
        rng = np.random.default_rng(3)
        at = 0.008 + np.arange(20) + rng.uniform(-0.02, 0.02, 20)
        clock = self.ticks(19.98, at)
        for a in at[[3, 5, 11]]:
            clock[int((a + 0.082) * RATE):][:2400, 0] += hit(0.05, 1200, 0.006, level=0.1)
        gaps = self.rounds(clips.closed(clock)[0])
        self.assertLess(np.max(np.abs(gaps - 1)), 0.045, np.round(gaps, 3))
        self.assertGreater(len(gaps), 50)
        early = self.ticks(9.4, 0.2 + np.arange(9))                                                 # the tick it starts on has a softer one 30 ms before it, the last has none
        early[int(0.17 * RATE):][:1200, 0] += hit(0.025, 1500, 0.004, level=0.12)
        gaps = self.rounds(clips.closed(early)[0])
        self.assertLess(np.max(np.abs(gaps - 1)), 0.004, np.round(gaps, 3))

    def test_what_beats_and_rests_keeps_its_rest_and_every_beat(self):
        """Seventeen beeps and two seconds of nothing: the nothing was faded into the first three beeps."""
        beeps = self.ticks(12.4, 0.05 + 0.64 * np.arange(17))
        y, _, said = clips.closed(beeps)
        self.assertEqual(len(self.rounds(y)), 3 * 17 - 1)
        self.assertLess(np.max(np.abs(np.sort(self.rounds(y))[:-2] - 0.64)), 0.004)
        self.assertGreater(len(y) / RATE, 12.3)
        self.assertIn('rest', said)
        bed = np.convolve(hiss(12.0, -14), np.ones(5) / 5, mode='same')                          # three knocks in heavy rain are no beat of it
        for a in (2.5, 4.0, 5.5):
            bed[int(a * RATE):][:5760] += hit(0.12, 300, 0.03)
        y, _, said = clips.closed(bed[:, None])
        self.assertGreater(len(y) / RATE, 9)
        self.assertIn('faded into its start', said)

    def test_a_beep_that_is_there_from_the_first_moment_counts(self):
        t = seconds(5.0)
        beeps = 0.3 * np.sin(2 * np.pi * 1500 * t) * (t % 1.0 < 0.5) + hiss(5.0, -70)
        beeps[-4800:] += hiss(0.1, -40)                                                             # so that it does not join as it is
        y, _, said = clips.closed(beeps[:, None])
        self.assertAlmostEqual(len(y) / RATE, 4.0, delta=0.002)
        self.assertLess(np.max(np.abs(self.rounds(y) - 1)), 0.003, said)

    def test_ticks_that_were_faded_in_and_out_are_left_out(self):
        clock = self.ticks(9.9, 0.3 + np.arange(10))
        slope = np.minimum(1, np.minimum(seconds(9.9), seconds(9.9)[::-1]) / 2.5)
        gaps = self.rounds(clips.closed(clock * slope[:, None])[0], near=5)                         # all as loud as the loudest but for so much
        self.assertLess(np.max(np.abs(gaps - 1)), 0.004, np.round(gaps, 3))
        self.assertGreaterEqual(len(gaps), 3 * 4 - 1)
        self.assertGreater(len(clips.closed(clock * slope[:, None], whole=True)[0]) / RATE, 8.9)      # unless it is to be kept as it is

    def test_what_changes_from_end_to_end_does_not_join(self):
        """No step and no gap where it goes round, but another loudness, or another colour, than a moment before."""
        t = np.arange(4 * RATE) / RATE
        rush = np.convolve(hiss(4.0, -20), np.ones(6) / 6, mode='same')
        self.assertTrue(clips.joins(rush[:, None]))
        self.assertFalse(clips.joins((rush * 10 ** (2 * (t / 4 - 1) / 20))[:, None]))
        thin = np.convolve(hiss(4.0, -20, seed=3), np.ones(2) / 2, mode='same')
        thin *= np.sqrt(np.mean(rush ** 2) / np.mean(thin ** 2))
        self.assertFalse(clips.joins((rush * np.sqrt(t / 4) + thin * np.sqrt(1 - t / 4))[:, None]))

    def test_two_barks_come_when_they_come(self):
        """Two ticks have a beat, and round the join it has to be kept. Two barks, laughs or doors have their own time, and going round one of them would only lose the other."""
        for fall, beats in ((0.02, True), (0.15, False)):
            x = silence(1.6) + hiss(1.6, -72)
            for a in (0.2, 0.9):
                x[int(a * RATE):][:28800] += hit(0.6, 500, fall)
            self.assertTrue(clips.joins(x[:, None]))
            self.assertEqual((clips.in_step(x[:, None]), clips.from_strike_to_strike(x[:, None]) is None), (not beats, not beats), fall)

    def test_a_loop_is_no_shorter_than_it_has_to_be(self):
        y, _, _ = clips.closed(np.convolve(hiss(9.0, -20), np.ones(5) / 5, mode='same')[:, None])
        self.assertGreater(len(y) / RATE, 9.0 - clips.CROSSFADE_S - 0.35)

    def test_what_a_generator_faded_is_no_part_of_the_loop(self):
        x = np.convolve(hiss(3.6, -20), np.ones(5) / 5, mode='same')
        slope = np.minimum(1, np.minimum(seconds(3.6), seconds(3.6)[::-1]) / 1.2)            # it never stands at one level for longer than its middle third
        y, _, _ = clips.closed((x * slope)[:, None])
        levels = [rms_db(np.roll(y, -i, axis=0)[:4800]) for i in range(0, len(y), 2400)]
        self.assertLess(max(levels) - min(levels), 4.5)

    def test_a_clip_that_joins_already_is_left_as_it_is(self):
        t = np.arange(2 * RATE) / RATE
        ring = 0.4 * np.sin(2 * np.pi * 110 * t) * (1 + 0.5 * np.sin(2 * np.pi * 2 * t))      # two beats a second, whole periods
        self.assertTrue(clips.joins(ring[:, None]))
        self.assertFalse(clips.joins(ring[:-3000, None]))
        self.assertFalse(clips.joins((ring * np.linspace(1, 0.05, len(ring)))[:, None]))

    def test_a_clip_faded_in_and_out_does_not_join_already(self):
        """Its two ends are alike, both silent, and nothing in it is quieter than they are: a fire of 16 s went into a game with a gap of three seconds."""
        bed = np.convolve(hiss(8.0, -20), np.ones(5) / 5, mode='same')
        for long in (0.1, 0.4, 2.0):
            slope = np.minimum(1, np.minimum(seconds(8.0), seconds(8.0)[::-1]) / long)
            self.assertFalse(clips.joins((bed * slope)[:, None]), long)

    def test_a_long_dip_and_a_very_short_one_are_gaps(self):
        bed = np.convolve(hiss(6.0, -20), np.ones(5) / 5, mode='same')
        dips = 10 ** (-1.5 * np.clip(1 - seconds(6.0) / 0.6, 0, 1))      # half a second down to 30 dB under the rest, and never silent
        self.assertTrue(clips.gap((bed * dips * dips[::-1])[:, None]))
        hole = bed.copy()
        hole[-144:] = 0                                                  # 3 ms of nothing at its end
        self.assertTrue(clips.gap(hole[:, None]))
        self.assertFalse(clips.gap(bed[:, None]))

    def test_a_swell_and_beeps_with_rests_join_already(self):
        """What is soft at the join and goes round so by design: one swell to a round, and rests between the beeps like the one at the end."""
        t = seconds(6.0)
        swell = hiss(6.0, -24) * 10 ** (-10 * np.cos(2 * np.pi * t / 6.0) / 20)
        beeps = 0.3 * np.sin(2 * np.pi * 500 * t) * np.interp(t % 0.5, (0, 0.01, 0.29, 0.3), (0, 1, 1, 0))
        self.assertTrue(clips.joins(swell[:, None]))
        self.assertTrue(clips.joins(beeps[:, None]))

    def ticks(self, long, at, hz=1600):
        x = silence(long) + hiss(long, -72)
        for a in at:
            part = x[int(round(a * RATE)):][:5760]
            part += hit(0.12, hz, 0.02)[:len(part)]
        return x[:, None]

    def test_ends_that_are_alike_may_still_be_out_of_step(self):
        """A clock cut out where it happened to be, silent at both its ends: it was taken for a loop as it was, and ticked half a second early each time round."""
        clock = self.ticks(5.5, np.arange(0.25, 5.5, 1.0))
        self.assertTrue(clips.joins(clock))
        self.assertFalse(clips.in_step(clock))
        self.assertFalse(clips.in_step(self.ticks(5.4, np.arange(0.7, 5.4, 1.0))))                                         # late, by less than half a beat
        self.assertFalse(clips.in_step(self.ticks(1.5, (0.2, 1.2))))                                                       # two are a beat where they stand alone
        soft = self.ticks(5.5, np.arange(0.25, 5.5, 1.0))                                                                 # and a soft second click here and there is no part of it
        for a in (1.45, 3.31):
            soft[int(a * RATE):][:2400, 0] += hit(0.05, 1200, 0.006, level=0.1)
        self.assertFalse(clips.in_step(soft))
        self.assertFalse(clips.in_step(self.ticks(4.6, np.sort(np.r_[np.arange(0.1, 4.5, 1.0), np.arange(0.35, 4.5, 1.0)]))))    # two strikes to a beat
        for name, x in {'whole beats': self.ticks(5.0, np.arange(0.25, 5.0, 1.0)), 'two to a beat': self.ticks(4.0, np.sort(np.r_[np.arange(0.1, 4.0, 1.0), np.arange(0.35, 4.0, 1.0)])),
                        'three and a rest': self.ticks(1.9, (0.1, 0.4, 0.7)), 'no beat in it': self.ticks(5.0, (0.2, 0.9, 2.6, 3.1, 4.4)), 'two and a rest': self.ticks(1.5, (0.2, 0.6)), 'two of them': self.ticks(1.6, (0.2, 1.0)), 'slower than any beat': self.ticks(17.0, (0.5, 5.5, 10.5)),
                        'steps, as people walk': self.ticks(5.05, 0.2 + np.arange(5) + np.array([0, 0.04, -0.03, 0.03, 0])), 'no strike at all': hiss(4.0, -20)[:, None]}.items():
            self.assertTrue(clips.in_step(x), name)

    def test_the_two_ends_of_a_clock_are_no_rest(self):
        """Cut out 0.8 s before a tick and 0.8 s after another, it came round 1.6 s after its last one: that was taken for a rest of its own, and left."""
        pairs = np.sort(np.r_[0.7 + np.arange(3), 0.95 + np.arange(3)])
        for name, x in {'0.8 and 0.8': self.ticks(4.6, 0.8 + np.arange(4)), '0.6 and 0.95': self.ticks(4.55, 0.6 + np.arange(4)), 'nearly two beats': self.ticks(4.9, 0.95 + np.arange(4)),
                        'three ticks': self.ticks(3.5, 0.72 + np.arange(3)), 'two strikes to a beat': self.ticks(3.65, pairs)}.items():
            with self.subTest(name):
                self.assertTrue(clips.joins(x))
                self.assertFalse(clips.in_step(x))
                for made in (clips.put_in_step(x), clips.closed(x), clips.closed(x, whole=True)):
                    self.assertIn('goes round from strike to strike', made[2])
                    self.assertLess(abs(len(made[0]) / RATE - round(len(made[0]) / RATE)), 0.012)
                    self.assertEqual(clips.at_its_join(made[0]), '')
        for name, x, over in (('a tick is missing at its end', self.ticks(4.3, 0.2 + np.arange(3)), 2.3), ('and at its start', self.ticks(4.3, 1.9 + np.arange(3)), 2.3), ('though less than two beats pass', self.ticks(3.75, 0.1 + np.arange(3)), 1.75),
                              ('a bar whose first beat is silent', self.ticks(5.0, 1.0 + np.arange(4)), 2),
                              ('beeps and a pause', self.ticks(1.9, (0.1, 0.4, 0.7)), 1.3), ('two of them, that may be all there is', self.ticks(2.6, (0.8, 1.8)), 1.6)):
            with self.subTest(name):
                self.assertTrue(clips.in_step(x))
                self.assertIsNone(clips.put_in_step(x))
                y, _, said = clips.closed(x)
                what, beat, there = re.fullmatch(r'(.*)its beat is (\d\.\d\d) s, and (\d\.\d\d) s over its join', said).groups()
                self.assertEqual((what, float(beat)), ('goes round with the rest it has: ', 0.3 if over == 1.3 else 1.0))
                self.assertAlmostEqual(float(there), over - (len(x) - len(y)) / RATE, delta=0.015)                           # less what its end was faded over
                self.assertRegex(clips.at_its_join(x), rf'^its beat is {beat} s, and {over:.2f}'[:-1] + r'\d s over its join$')
        for x in (self.ticks(5.0, 0.25 + np.arange(5)), self.ticks(5.0, (0.2, 0.9, 2.6, 3.1, 4.4)), hiss(4.0, -20)[:, None]):                       # in time, no beat, no strike
            self.assertEqual(clips.at_its_join(x), '')

    def test_a_beep_that_sounds_from_the_first_moment_on_is_one_of_them(self):
        """It has no beginning to be found by, so the clip was silent for a beat, and what is missing at its other end was taken for the rest of a rest."""
        def beeps(long):
            t = seconds(long)
            return (0.4 * np.sin(2 * np.pi * 700 * t) * np.interp(t % 1, (0, 0.004, 0.296, 0.3), (0, 1, 1, 0)) + hiss(long, -74))[:, None]
        for long, steady in ((4.6, False), (5.0, True)):
            x = beeps(long)
            self.assertGreater(clips.denoise.events(x, RATE)[0]['onset'], 0.9)
            self.assertEqual((clips.in_step(x), clips.at_its_join(x) == ''), (steady, steady))
            y, _, _ = clips.closed(x)
            self.assertLess(abs(len(y) / RATE - round(len(y) / RATE)), 0.012)

    def test_strikes_in_a_bed_that_come_late_over_the_join_are_said(self):
        x = self.ticks(8.3, 0.2 + np.arange(4)) + hiss(8.3, -22)[:, None]                            # the clock stops, and the rain goes on
        y, _, said = clips.closed(x)
        self.assertRegex(said, r'faded into its start.*; its beat is 1\.00 s, and [2-9]\.\d\d s over its join$')
        self.assertNotIn('its beat', clips.closed(np.convolve(hiss(9.0, -20), np.ones(5) / 5, mode='same')[:, None])[2])

    def test_what_a_loop_leaves_out_is_told(self):
        slope = np.minimum(1, np.minimum(seconds(8.0) / 1.0, seconds(8.0)[::-1] / 1.5))
        bed = np.convolve(hiss(8.0, -20), np.ones(5) / 5, mode='same')
        _, (start, end), said = clips.closed((bed * slope)[:, None])
        self.assertTrue(0.3 < start / RATE < 1.0 and 6.5 < end / RATE < 7.7, (start / RATE, end / RATE))
        self.assertIn('softer ends left out', said)
        _, part, said = clips.closed(bed[:, None])
        self.assertEqual(part, (0, len(bed)))
        self.assertNotIn('left out', said)

    def test_a_loop_is_carried_round_from_rate_to_rate(self):
        """120 Hz, a cosine: its period starts at its highest. Read as if silence lay round it, the join came out ten times as steep as the wave."""
        n = 2 * RATE
        wave = 0.5 * np.cos(2 * np.pi * 120 * np.arange(n) / RATE)[:, None]
        for rate in (22050, 44100, 32000):
            m = 2 * rate
            y = clips.carried_round(wave, m)
            np.testing.assert_allclose(y[:, 0], 0.5 * np.cos(2 * np.pi * 120 * np.arange(m) / rate), atol=1e-9)
        straight = instruments.resample(wave, RATE, 22050)
        self.assertGreater(float(abs(straight[0, 0] - straight[-1, 0])), 0.05)

    def test_a_clip_too_short_to_close_is_said(self):
        with self.assertRaises(clips.ClipError):
            clips.closed(hit(0.05)[:, None])


class Lasting(unittest.TestCase):
    """A sound made shorter or longer keeps its pitch and its strike, and what stands apart in it comes as much sooner or later."""

    def test_a_strike_after_a_soft_beginning_is_as_sharp_as_it_was(self):
        """A door's latch lies 40 dB under its slam: only the first of them was kept as it was, and the slam came up over 30 ms."""
        latch = 0.002 * np.sin(2 * np.pi * 200 * seconds(0.3))
        x = stack(latch, hit())
        for k in (0.5, 0.7, 1.5):
            y = clips.lasting(x, int(k * len(x)))[:, 0]
            first = int(np.argmax(np.abs(y) > 0.3))
            self.assertAlmostEqual(first / RATE, k * 0.3, delta=0.006)
            self.assertLess(np.abs(y[:first - 96]).max(), 0.01)
            self.assertGreater(np.abs(y[:first - 1920]).max(), 0.001)                              # the latch is there

    def test_a_slam_just_after_the_first_touch_is_as_sharp_as_it_was(self):
        """With only its first 10 ms kept, half of the recordings with a strike lost 5 dB of its rise."""
        x = stack(hiss(0.025, -32, 1), hit())
        for k in (0.5, 0.7, 1.5):
            y = np.abs(clips.lasting(x, int(k * len(x)))[:, 0])
            first = int(np.argmax(y > 0.3))
            self.assertAlmostEqual(first / RATE, 0.025, delta=0.001)
            self.assertLess(y[:first - 48].max(), 0.13)

    def test_a_note_that_stops_at_once_does_not_click(self):
        """Its quick end was smeared over where the file ends, and up to -3 dB of it stopped dead there."""
        x = 0.3 * np.sign(np.sin(2 * np.pi * 440 * seconds(0.08)))
        x[-240:] *= np.linspace(1, 0, 240)
        for k in (0.5, 0.7, 1.3, 1.8):
            y = np.abs(clips.lasting(x[:, None], int(k * len(x))))[:, 0]
            self.assertLess(y[-1], 1e-6)
            self.assertLess(y[-48:].max(), 0.01)
            self.assertGreater(y[-960:-480].max(), 0.15)                                          # ... and goes on until then

    def test_it_lasts_as_long_as_asked_at_its_own_pitch(self):
        x = stack(hit(0.5, hz=700, fall=0.2))
        for frames in (9600, 14400, 36000):
            y = clips.lasting(x, frames)
            self.assertEqual(y.shape, (frames, 1))
            heard = np.abs(np.fft.rfft(y[:, 0] * np.hanning(frames), 1 << 17))
            self.assertAlmostEqual(float(np.argmax(heard)) * RATE / (1 << 17), 700, delta=7)
            np.testing.assert_array_equal(y[:400], x[:400])
            self.assertGreater(rms_db(y[-frames // 5:]), rms_db(x[-len(x) // 5:]) - 3)          # all of it is there, its end too

    def test_what_stands_apart_comes_sooner_and_nothing_smears_into_the_silence(self):
        x = stack(hit(0.2, hz=500, fall=0.02), silence(0.1), hit(0.2, hz=900, fall=0.02))
        for k in (0.5, 1.5):
            y = clips.lasting(x, int(k * len(x)))[:, 0]
            second = int(k * 0.3 * RATE)
            self.assertLess(rms_db(y[second - 2400:second - 300]), rms_db(y[second:second + 960]) - 30)
            self.assertGreater(rms_db(y[second:second + 960]), rms_db(x[14400:15360]) - 3.5)           # it dies away twice as fast

    def test_what_is_out_of_reach_is_said_with_what_is_not(self):
        x = stack(hit(0.5))
        for frames in (4800, 5 * RATE):
            with self.assertRaisesRegex(clips.ClipError, r'0\.15 to 2\.00 s'):
                clips.lasting(x, frames)
        self.assertEqual(len(clips.lasting(stack(hit(0.02)), 300)), 300)


class Sides(unittest.TestCase):
    def test_two_sides_become_one(self):
        x = np.stack([hit(), hit()], axis=1)
        y, said = clips.one_side(x)
        np.testing.assert_allclose(y[:, 0], x[:, 0])
        self.assertEqual(said, '')

    def test_sides_that_cancel_leave_the_stronger(self):
        x = np.stack([0.9 * hit(), -hit()], axis=1)
        y, said = clips.one_side(x)
        np.testing.assert_array_equal(y[:, 0], x[:, 1])
        self.assertIn('right', said)

    def test_an_offset_is_taken_out(self):
        x = stack(silence(0.2), hit(), silence(0.4)) + 0.02
        y, offset = clips.centred(x)
        self.assertAlmostEqual(offset, 0.02, delta=0.002)
        self.assertLess(float(np.max(np.abs(y[:RATE // 6]))), 1e-9)                                # silence is silent again
        same, none = clips.centred(stack(hit(), silence(0.1)))
        self.assertEqual(none, 0.0)
        self.assertEqual(clips.centred(np.zeros((0, 1)))[1], 0.0)

    def test_a_finished_cut_with_none_is_left_as_it_is(self):
        x = stack(hit())
        self.assertIs(clips.levelled(x), x)
        self.assertEqual(len(clips.levelled(np.zeros((0, 2)))), 0)


class Level(unittest.TestCase):
    def test_a_clip_comes_to_the_level_or_as_near_as_its_peaks_allow(self):
        from sfxlib import render
        tone = 0.1 * np.sin(2 * np.pi * 500 * seconds(0.5))[:, None]
        y, got, off = render.to_level(tone, -20.0)
        self.assertAlmostEqual(loudness.brief(y), -20.0, delta=0.05)
        self.assertAlmostEqual(got, -20.0, delta=0.05)
        self.assertEqual(off, 0.0)
        spike = np.r_[np.zeros(100), 1.0, np.zeros(4000)][:, None]
        y, got, off = render.to_level(spike, -14.0)
        self.assertLess(got, -20.0)
        self.assertLessEqual(loudness.true_peak_db(y), -1.0 + 0.1)
        self.assertAlmostEqual(loudness.brief(y), got, delta=0.05)


if __name__ == '__main__':
    unittest.main()
