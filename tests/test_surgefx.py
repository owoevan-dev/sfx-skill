"""Surge XT effects on a layer (surgefx.py): what a layer may say, the key of its take, the take recorded once and replayed, the level and the channels.
The host here is a stand-in that copies, shifts or spoils the audio it is given, so that what the skill does around it is tested; the real host is in
test_music_production_contract.py."""
import json
import math
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import helpers
import test_samples
from sfxlib import instruments, project, render, samples, surge, surgefx, synth, variants, voice, wav
from test_surge import FakeSurge, copied, sha

RATE = 48000
FAKE_FX_HOST = r'''
import array, json, math, os, sys, time
job = json.load(open(sys.argv[1], encoding="utf-8"))
log = os.environ.get("SFX_FAKE_FX_LOG")
if log:
    with open(log, "a", encoding="utf-8") as f:
        f.write(json.dumps(job) + "\n")
mode = os.environ.get("SFX_FAKE_FX_MODE", "copy")
x = array.array("f")
with open(job["input"], "rb") as f:
    x.frombytes(f.read())
n = len(x) // 2
L, R = x[0::2], x[1::2]
out = []
if mode == "fail":
    sys.stderr.write("the fake effects stopped\n")
    sys.exit(3)
if mode == "nothing":
    sys.exit(0)
if mode == "slow":
    time.sleep(0.4)
for i in range(n):
    l, r = L[i], R[i]
    if mode == "loud":
        l, r = 5 * l, 5 * r
    elif mode == "cancel":
        r = -l
    elif mode == "silent":
        l = r = 0.0
    elif mode == "late":
        l, r = (L[i - 2400], R[i - 2400]) if i >= 2400 else (0.0, 0.0)
    elif mode == "echo":                        # nothing but an echo 0.6 s later
        l, r = (L[i - 28800], R[i - 28800]) if i >= 28800 else (0.0, 0.0)
    elif mode == "ring":
        l = r = 0.5 * math.sin(2 * math.pi * 220 * i / 48000)
    elif mode == "wide":                        # an echo on each side at its own time: the mean of the sides is lower than either
        l = L[i - 4800] if i >= 4800 else 0.0
        r = R[i - 9600] if i >= 9600 else 0.0
    elif mode == "faint" and i >= 4800:         # the layer, and an echo 50 dB under it 0.1 s later
        l, r = l + 0.003 * L[i - 4800], r + 0.003 * R[i - 4800]
    elif mode == "half" and i >= 0:
        l, r = 0.5 * l, 0.5 * r
    out.append(l); out.append(r)
if mode == "nan":
    out[10] = float("nan")
if mode == "short":
    out = out[:-2]
raw = array.array("f", out).tobytes()
open(job["output"], "wb").write(raw)
report = []
for fx in job["chain"]:
    shown = {}
    for key, want in fx["params"].items():
        shown[key] = want if not isinstance(want, dict) else ("%g %s" % (want["value"], want["unit"]))
    if mode == "misnumber":
        shown = {k: ("0 %" if k == "output_mix" else v) for k, v in shown.items()}
    if mode == "unread":
        shown = {k: ("off" if k == "output_mix" else v) for k, v in shown.items()}
    if mode == "default":
        shown = {k: ("261.63 Hz" if k == "carrier_frequency" else v) for k, v in shown.items()}
    if mode == "misname":
        shown = {k: ("Wave 2" if k == "carrier_shape" else v) for k, v in shown.items()}
    if mode == "unreported":
        shown.pop(sorted(shown)[0])
    report.append({"type": "Vocoder" if mode == "mistype" else fx["type"], "shown": shown})
if mode == "miscount":
    report = report[:-1]
open(job["report"], "w", encoding="utf-8").write(json.dumps(report))
'''
TABLE = {'types': {
    'ring_modulator': {'surge': 'Ring Modulator', 'raw': 0.43, 'repeat': 'exact', 'preroll_s': 4.0, 'params': {
        'carrier_frequency': {'plugin': 'carrier_frequency', 'unit': 'Hz', 'min': 8.18, 'max': 12543.86, 'steps': 1001, 'default': 261.63},
        'output_mix': {'plugin': 'output_mix', 'unit': '%', 'min': 0.0, 'max': 100.0, 'steps': 1001, 'default': 100.0},
        'shape': {'plugin': 'carrier_shape', 'values': ['Wave 1', 'Wave 2'], 'default': 'Wave 1'}}},
    'reverb_2': {'surge': 'Reverb 2', 'raw': 0.36, 'repeat': 'exact', 'params': {
        'reverb_decay_time': {'plugin': 'reverb_decay_time', 'unit': 's', 'min': 0.0, 'max': 64.0, 'steps': 1001, 'default': 1.68}}},
    'tape': {'surge': 'Tape', 'raw': 0.79, 'repeat': 'rounding', 'varies_when': [{'param': 'degrade_depth', 'above': 0}], 'params': {
        'degrade_depth': {'plugin': 'degrade_depth', 'unit': '%', 'min': 0.0, 'max': 100.0, 'steps': 1001, 'default': 0.0}}},
    'nimbus': {'surge': 'Nimbus', 'raw': 0.75, 'repeat': 'exact', 'params': {
        'grain_density': {'plugin': 'grain_density', 'unit': '%', 'min': -100.0, 'max': 100.0, 'default': 0.0, 'shown_by_mode': {'Granularizer': True}}}},
    'airwindows': {'surge': 'Airwindows', 'raw': 0.46, 'algorithms': {}},
}}


class FakeFx(FakeSurge):
    """FakeSurge with the effects of 0.11: a host, a table, a plugin."""

    def __init__(self, base):
        super().__init__(base)
        (self.skill / 'scripts' / 'surgefx_host.py').write_text(FAKE_FX_HOST, encoding='utf-8')
        (self.skill / 'references' / 'surge-fx.json').write_text(json.dumps(TABLE), encoding='utf-8')
        bundle = self.base / 'Surge XT Effects.vst3' / 'Contents'
        bundle.mkdir(parents=True)
        binary = bundle / 'Surge XT Effects.vst3'
        binary.write_bytes(b'effects plugin')
        self.config['surge_fx'] = {'path': str(self.base / 'Surge XT Effects.vst3'), 'binary': str(binary), 'sha256': sha(b'effects plugin'), 'version': '1.3.4'}
        self.fx_log = self.base / 'fx_jobs.log'

    def fx_jobs(self):
        return [json.loads(line) for line in self.fx_log.read_text(encoding='utf-8').splitlines()] if self.fx_log.exists() else []

    def fx_env(self, mode='copy'):
        return mock.patch.dict(os.environ, {'SFX_FAKE_FX_LOG': str(self.fx_log), 'SFX_FAKE_FX_MODE': mode,
                                           'SFX_FAKE_SURGE_LOG': str(self.log), 'SFX_FAKE_SURGE_MODE': ''})


def effects(*types, tail=None, **params):
    spec = {'effects': [{'type': t, **({'params': params} if params and i == 0 else {})} for i, t in enumerate(types or ('ring_modulator',))]}
    return dict(spec, **({'tail': tail} if tail is not None else {}))


def tone(**extra):
    return dict({'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 440.0, 'env': {'attack': 0.005, 'decay': 0.15}, 'surge_fx': effects(tail=0.1)}, **extra)


def proj(*layers, variants_count=1, channels=1, sounds=None, **sound):
    return project.validate({'schema': 'sound-effects/1', 'title': 'fx test', 'seed': 7, 'level': {'mode': 'peak'}, 'sounds': sounds or [
        dict({'id': 'zap', 'category': 'scifi', 'variants': variants_count, 'channels': channels, 'layers': [dict(layer) for layer in layers]}, **sound)]})


class Schema(unittest.TestCase):
    def test_what_is_accepted(self):
        proj(tone(surge_fx=effects(*['ring_modulator'] * 4, tail=0, carrier_frequency=180, output_mix=50.5, shape='Wave 2')))
        proj(tone(surge_fx={'effects': [{'type': 'ring_modulator'}]}))

    def test_what_is_refused(self):
        bad = [{}, {'effects': []}, {'effects': 'ring_modulator'}, effects(*['ring_modulator'] * 5), {'effects': [{}]}, effects('Ring'), effects('no-such'), effects('airwindows'),
               effects(tail=-1), effects(tail=10.5), {'effects': [{'type': 'ring_modulator', 'params': []}]}, {'effects': [{'type': 'ring_modulator', 'params': {'Bad': 1}}]},
               {'effects': [{'type': 'ring_modulator', 'params': {'a': True}}]}, {'effects': [{'type': 'ring_modulator', 'params': {'a': None}}]},
               {'effects': [{'type': 'ring_modulator', 'wet': 1}]}, dict(effects(), more=1)]
        for spec in bad:
            with self.assertRaises(project.ProjectError, msg=str(spec)):
                proj(tone(surge_fx=spec))
        with self.assertRaisesRegex(project.ProjectError, 'Airwindows'):
            proj(tone(surge_fx=effects('airwindows')))

    def test_a_layer_and_its_tail_are_at_most_thirty_seconds_and_a_loop_takes_none(self):
        with self.assertRaisesRegex(project.ProjectError, 'at most 30 s'):
            proj(tone(length=25.0, surge_fx=effects(tail=10)))
        proj(tone(length=28.0))                       # a layer of 28 s without effects is as valid as before
        with self.assertRaisesRegex(project.ProjectError, 'no Surge effects'):
            proj(tone(length=1.0), use='loop', loop={'seconds': 1.0})


class Key(unittest.TestCase):
    """The key of a take: what it changes with and what it does not."""

    def key(self, layer=None, channels=1, seed=5, place=0, feeds=None):
        base = {'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 440.0, 'surge_fx': effects(tail=0.1)}
        return surgefx.key_of(dict(base, **(layer or {})), channels, seed, place, feeds or {})

    def test_what_shapes_the_sound_changes_it(self):
        here = self.key()
        for change in ({'source': {'type': 'osc', 'wave': 'saw'}}, {'length': 0.3}, {'pitch': 441.0}, {'env': {'attack': 0.1}}, {'filter': {'type': 'lowpass', 'cutoff': 900}},
                       {'drive': 0.5}, {'vibrato': {'rate_hz': 5}}, {'tremolo': {'rate_hz': 5, 'depth': 0.5}}, {'spread': 0.5},
                       {'surge_fx': effects(tail=0.2)}, {'surge_fx': effects('reverb_2', tail=0.1)}, {'surge_fx': effects('ring_modulator', 'reverb_2', tail=0.1)},
                       {'surge_fx': effects(tail=0.1, carrier_frequency=180)}):
            self.assertNotEqual(self.key(change), here, change)
        self.assertNotEqual(self.key(channels=2), here)
        self.assertNotEqual(self.key(feeds={'recording': 'another'}), self.key(feeds={'recording': 'one'}))

    def test_the_order_of_effects_counts_and_the_order_of_settings_does_not(self):
        a = {'surge_fx': {'effects': [{'type': 'ring_modulator'}, {'type': 'reverb_2'}]}}
        b = {'surge_fx': {'effects': [{'type': 'reverb_2'}, {'type': 'ring_modulator'}]}}
        self.assertNotEqual(self.key(a), self.key(b))
        self.assertEqual(self.key({'surge_fx': {'effects': [{'type': 'ring_modulator', 'params': {'output_mix': 5, 'carrier_frequency': 9}}]}}),
                         self.key({'surge_fx': {'effects': [{'type': 'ring_modulator', 'params': {'carrier_frequency': 9, 'output_mix': 5}}]}}))

    def test_the_place_and_the_level_of_a_layer_are_not_in_it(self):
        here = self.key()
        for same in ({'start': 0.3}, {'pan': -1.0}, {'gain_db': -12.0}, {'bed': True}, {'surge_fx': {'effects': [{'type': 'ring_modulator'}], 'tail': 0.1}}):
            self.assertEqual(self.key(same), here, same)

    def test_numbers_in_two_spellings_are_one(self):
        self.assertEqual(self.key({'length': 1}), self.key({'length': 1.0}))
        self.assertEqual(self.key({'surge_fx': effects(tail=1)}), self.key({'surge_fx': effects(tail=1.0)}))
        self.assertEqual(self.key({'source': {'type': 'osc', 'wave': 'sine', 'cents': 0}}), self.key())     # the resolver writes a 0 into later variants
        self.assertNotEqual(self.key({'source': {'type': 'osc', 'wave': 'sine', 'cents': 5}}), self.key())

    def test_rounding_noise_in_what_feeds_a_layer_is_not_a_change(self):
        plays = lambda at, length=0.2: {'instrument': {'bank_sha256': 'x', 'notes': [[at, 60, length, 100]], 'tail_s': 3.0}}
        here = self.key(feeds=plays(0.3))
        self.assertEqual(self.key(feeds=plays(0.1 + 0.2)), here)
        self.assertEqual(self.key(feeds=plays(0.3, 0.1 + 0.1)), here)
        for other in (plays(0.31), plays(0.3, 0.21), {'instrument': dict(plays(0.3)['instrument'], bank_sha256='y')}):
            self.assertNotEqual(self.key(feeds=other), here, other)

    def test_the_seed_and_the_place_count_where_a_source_uses_them(self):
        noise = {'source': {'type': 'noise', 'color': 'white'}, 'pitch': None}
        layer = {k: v for k, v in noise.items() if v is not None}
        self.assertNotEqual(self.key(layer, seed=1), self.key(layer, seed=2))
        self.assertNotEqual(self.key(layer, place=1), self.key(layer, place=2))
        self.assertEqual(self.key(seed=1, place=1), self.key(seed=2, place=2))
        chip = {'source': {'type': 'chip', 'wave': 'noise'}, 'pitch': 2000.0}
        self.assertNotEqual(self.key(chip, seed=1), self.key(chip, seed=2))

    def test_a_surge_layer_is_known_by_its_take_and_its_cents(self):
        a = {'source': {'type': 'surge', 'patch': 'factory/fx/plain', 'notes': [[0, 60, 0.1, 100], [0, 64, 0.1, 100]], 'tail': 0.1, 'slot': 'x'}}
        b = {'source': {'type': 'surge', 'patch': 'factory/fx/plain', 'notes': [[0, 64, 0.1, 100], [0, 60, 0.1, 100]], 'tail': 0.1, 'slot': 'x'}}
        self.assertEqual(self.key(a, feeds={'take': 't'}), self.key(b, feeds={'take': 't'}))              # a chord written in another order
        self.assertNotEqual(self.key(a, feeds={'take': 't'}), self.key(a, feeds={'take': 'u'}))           # and one recorded again
        moved = dict(a, source=dict(a['source'], cents=50))
        self.assertNotEqual(self.key(a, feeds={'take': 't'}), self.key(moved, feeds={'take': 't'}))

    def test_the_key_says_when_the_sound_depends_on_the_seed(self):
        """Every kind of source rendered with another seed and another place: the sound changes only where the key says so."""
        cases = {'osc': ({'type': 'osc', 'wave': 'sine'}, 440.0), 'triangle': ({'type': 'osc', 'wave': 'triangle'}, 440.0), 'fm': ({'type': 'fm', 'ratio': 2.0}, 440.0),
                 'noise': ({'type': 'noise', 'color': 'white'}, None), 'pulse': ({'type': 'chip', 'wave': 'pulse'}, 440.0), 'chip noise': ({'type': 'chip', 'wave': 'noise'}, 2000.0),
                 'chip triangle': ({'type': 'chip', 'wave': 'triangle'}, 440.0), 'modal': ({'type': 'modal', 'material': 'wood'}, 440.0),
                 'modal detuned': ({'type': 'modal', 'material': 'wood', 'detune_cents': 20.0}, 440.0), 'drops': ({'type': 'drops'}, None), 'wind': ({'type': 'wind'}, None),
                 'blips': ({'type': 'blips', 'voice': 'mira', 'text': 'hi', 'settings': voice.settings({})}, None),
                 'call': ({'type': 'call', 'voice': 'zib', 'call': 'hurt', 'settings': voice.settings({'kind': 'critter'})}, None)}
        library = test_samples_library()
        for name, (src, pitch) in cases.items():
            layer = {'source': src, 'length': 0.2, **({'pitch': pitch} if pitch else {})}
            sound = lambda seed, place: synth.layer_signal(layer, seed, place)
            changes = not (np.array_equal(sound(11, 0), sound(12, 0)) and np.array_equal(sound(11, 0), sound(11, 4)))
            self.assertEqual(surgefx.uses_seed(layer), changes, name)
        for stretch in ({'factor': 2.0, 'method': 'smear'}, {'factor': 2.0, 'method': 'phase-locked'}):
            layer = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000', 'time_stretch': stretch}, 'length': 0.2}
            sound = lambda seed, place: synth.layer_signal(layer, seed, place, samples=library)
            changes = not (np.array_equal(sound(11, 0), sound(12, 0)) and np.array_equal(sound(11, 0), sound(11, 4)))
            self.assertEqual(surgefx.uses_seed(layer), changes, stretch['method'])
            self.assertEqual(surgefx.uses_seed(layer), stretch['method'] == 'smear')


def test_samples_library():
    folder = helpers.scratch('surgefx_samples')
    samples.add(test_samples.as_folder(folder / 'test-sounds', test_samples.pack_members()), folder / 'library', licence='CC0-1.0')
    return samples.Library(folder / 'library')


class Takes(unittest.TestCase):
    def setUp(self):
        self.base = helpers.scratch(f'surgefx_{self._testMethodName}')
        self.fake = FakeFx(self.base)
        self.game = self.base / 'game'
        self.game.mkdir()
        self.takes = self.game / surge.FOLDER

    def render(self, data, name, record=True, config=True, mode='copy', skill=True, **kw):
        with self.fake.fx_env(mode):
            return render.render(data, self.game / name, config=self.fake.config if config else None, page=False, takes=self.takes, record_takes=record,
                                 music_skill=self.fake.skill if skill else None, **kw)

    def masters(self, name):
        return {p.name: p.read_bytes() for p in sorted((self.game / name / 'master').glob('*.wav'))}

    def audio(self, name, sound='zap_01'):
        x, _ = wav.read(self.game / name / 'master' / f'{sound}.wav')
        return np.asarray(x, dtype=np.float64)

    def test_a_take_is_recorded_once_when_asked_and_replayed_with_no_surge(self):
        report = self.render(proj(tone()), 'one')
        self.assertEqual((report['surge_fx']['recorded'], report['surge_fx']['played']), (1, 1))
        again = self.render(proj(tone()), 'two', record=False, config=False, skill=False)
        self.assertEqual(again['surge_fx']['recorded'], 0)
        self.assertEqual(self.masters('one'), self.masters('two'))
        self.assertEqual(len(self.fake.fx_jobs()), 1)

    def test_a_project_without_its_take_stops_before_it_makes_a_folder(self):
        with self.assertRaisesRegex(render.RenderError, 'ring_modulator.*--record-takes'):
            self.render(proj(tone()), 'one', record=False)
        self.assertFalse((self.game / 'one').exists())

    def test_a_missing_take_says_its_effects_were_not_checked(self):
        """A render that only plays takes never reads the table, so an effect misnamed looks like a take not yet recorded: the message says so."""
        with self.assertRaises(render.RenderError) as caught:
            self.render(proj(tone(surge_fx=effects(carrier=180))), 'one', record=False)
        said = str(caught.exception)
        for words in ('no recorded take', 'names and values were not checked', 'sfx.py validate', '--record-takes'):
            self.assertIn(words, said)

    def test_nothing_is_recorded_unasked_whatever_was_checked_before(self):
        fx = surgefx.Effects(self.takes, self.fake.config, self.fake.skill, record=False, work=self.game / 'w')
        with self.fake.fx_env(), self.assertRaisesRegex(surge.SurgeError, '--record-takes'):
            fx.apply(tone(), np.ones(9600), 1, 0, 'f' * 64)
        self.assertEqual(self.fake.fx_jobs(), [])

    def test_moved_elsewhere_with_nothing_of_music_production_it_renders_the_same(self):
        self.render(proj(tone(), variants_count=2), 'one')
        elsewhere = self.base / 'elsewhere'
        elsewhere.mkdir()
        import shutil
        shutil.copytree(self.takes, elsewhere / surge.FOLDER)
        with mock.patch.object(surge.mpbridge, 'find_music_skill', side_effect=AssertionError('nothing looks for music-production')):
            render.render(proj(tone(), variants_count=2), elsewhere / 'one', page=False, takes=elsewhere / surge.FOLDER)
        self.assertEqual({p.name: p.read_bytes() for p in sorted((elsewhere / 'one' / 'master').glob('*.wav'))}, self.masters('one'))

    def test_what_the_host_is_given(self):
        self.render(proj(tone(surge_fx=effects(tail=0.1, carrier_frequency=180))), 'one')
        job = self.fake.fx_jobs()[0]
        self.assertEqual(sorted(job), ['chain', 'input', 'output', 'plugin', 'pylib', 'rate', 'report'])
        self.assertEqual(job['rate'], RATE)
        self.assertEqual(job['chain'], [{'type': 'Ring Modulator', 'type_raw': 0.43, 'preroll_s': 4.0, 'params': {
            'carrier_frequency': {'unit': 'Hz', 'value': 180.0}, 'output_mix': {'unit': '%', 'value': 100.0}, 'carrier_shape': 'Wave 1'}}])
        self.assertTrue(Path(job['plugin']).name.startswith('Surge XT Effects'))

    def test_the_layers_gain_and_place_are_not_in_the_take(self):
        self.render(proj(tone()), 'one')
        self.render(proj(dict(tone(), gain_db=-12.0, pan=0.0, start=0.1)), 'two', record=False)
        self.assertEqual(len(self.fake.fx_jobs()), 1)

    def test_a_layer_lowered_is_that_much_lower(self):
        plain = {'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.4, 'pitch': 300.0, 'env': {'attack': 0.005, 'decay': 0.3}}
        seen = []
        for gain in (0.0, -12.0):
            layer = tone(surge_fx=effects(tail=0.0), gain_db=gain)
            players = surge.Players(None, None, surgefx.Effects(self.takes, self.fake.config, self.fake.skill, record=True, work=self.game / 'w'))
            players.fx.context = ('zap', 0)
            with self.fake.fx_env('half'):
                wet = synth.layer_signal(layer, 1, 0, 1, instruments=players)
            mixed = synth.render_sound({'layers': [layer, plain]}, 1, 1, instruments=players)
            seen.append((float(np.max(np.abs(wet))), wet, mixed))
        self.assertAlmostEqual(20 * math.log10(seen[0][0] / seen[1][0]), 12.0, places=2)
        # against a second layer of its own level, the lowered one is 12 dB lower in the sum
        a, b = seen[0][2][:, 0], seen[1][2][:, 0]
        rest = synth.render_sound({'layers': [plain]}, 1, 1)[:, 0]
        n = min(len(a), len(b), len(rest))
        self.assertAlmostEqual(20 * math.log10(np.sqrt(np.mean((a[:n] - rest[:n]) ** 2)) / np.sqrt(np.mean((b[:n] - rest[:n]) ** 2))), 12.0, places=1)

    def test_a_host_that_copies_gives_the_dry_sound_for_every_source_channel_and_pan(self):
        library = helpers.scratch('surgefx_copy_library')
        samples.add(test_samples.as_folder(library / 'test-sounds', test_samples.pack_members()), library / 'library', licence='CC0-1.0')
        cases = {'tone': {}, 'panned': {'pan': 0.6}, 'noise': {'source': {'type': 'noise', 'color': 'white'}}, 'spread': {'source': {'type': 'noise', 'color': 'white'}, 'spread': 1.0},
                 'chip': {'source': {'type': 'chip', 'wave': 'pulse'}}, 'sample': {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}},
                 'mono sample': {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'footstep_wood_1'}}, 'surge': {'source': copied()['source']}}
        for channels in (1, 2):                                # a dB under the ceiling: at it, the last digit decides whether the limiter takes a hundredth of a dB off one of the two
            for name, change in cases.items():
                layer = dict(tone(surge_fx=effects(tail=0.0)), **change)
                if layer['source']['type'] == 'noise' or layer['source']['type'] == 'sample' or layer['source']['type'] == 'surge':
                    layer.pop('pitch')
                dry = {k: v for k, v in layer.items() if k != 'surge_fx'}
                beside = {'source': {'type': 'osc', 'wave': 'triangle'}, 'length': 0.2, 'pitch': 150.0, 'gain_db': -6.0}        # its own level: the set's level step hides none of the wet one's
                wet_run = self.render(proj(layer, beside, channels=channels, trim_db=-1.0), f'wet_{name}_{channels}'.replace(' ', '_'), samples=library / 'library')
                self.render(proj(dry, beside, channels=channels, trim_db=-1.0), f'dry_{name}_{channels}'.replace(' ', '_'), samples=library / 'library')
                a, b = self.audio(f'wet_{name}_{channels}'.replace(' ', '_')), self.audio(f'dry_{name}_{channels}'.replace(' ', '_'))
                n = min(len(a), len(b))
                self.assertLess(20 * math.log10(max(float(np.max(np.abs(a[:n] - b[:n]))), 1e-12)), -100.0, (name, channels))
                self.assertEqual(wet_run['surge_fx']['played'], 1)

    def test_a_distortion_over_full_scale_survives(self):
        self.render(proj(tone(surge_fx=effects(tail=0.0))), 'one', mode='loud')
        a, b = self.audio('one'), None
        self.assertGreater(float(np.max(np.abs(a))), 0.5)                      # the set's level step put it under the ceiling
        receipt = next(json.loads(p.read_text(encoding='utf-8')) for p in self.takes.glob('*.json') if 'surge-fx' in p.read_text(encoding='utf-8'))
        self.assertGreater(receipt['scale'], 1.0)                              # what it took to keep 5 times the layer
        layer = tone(surge_fx=effects(tail=0.0))
        dry = synth.layer_signal({k: v for k, v in layer.items() if k != 'surge_fx'}, 1, 0)
        players = surge.Players(None, None, surgefx.Effects(self.takes, self.fake.config, self.fake.skill, record=True, work=self.game / 'w'))
        players.fx.context = ('zap', 0)
        with self.fake.fx_env('loud'):
            wet = synth.layer_signal(layer, 1, 0, 1, instruments=players)
        self.assertLess(float(np.max(np.abs(wet - 5 * dry))), 1e-4 * float(np.max(np.abs(wet))))             # nothing of it is clipped

    def test_the_mean_of_the_sides_keeps_its_own_level_in_a_mono_sound(self):
        # a wet-only echo on each side at its own time: each side peaks where the other is quiet, so the mean peaks at half of either
        layer = tone(length=0.02, surge_fx=effects(tail=0.3))
        dry = float(np.max(np.abs(synth.layer_signal({k: v for k, v in layer.items() if k != 'surge_fx'}, 1, 0))))
        players = surge.Players(None, None, surgefx.Effects(self.takes, self.fake.config, self.fake.skill, record=True, work=self.game / 'w'))
        with self.fake.fx_env('wide'):
            wet = synth.layer_signal(layer, 1, 0, 1, instruments=players)
        self.assertAlmostEqual(float(np.max(np.abs(wet))), dry / 2, delta=dry * 0.02)

    def test_a_later_dry_layer_at_another_peak_changes_nothing(self):
        layer = tone(surge_fx=effects(tail=0.0))
        self.render(proj(layer), 'one')
        real = synth.osc.wave
        with mock.patch.object(synth.osc, 'wave', lambda *a, **k: 0.5 * real(*a, **k)):
            self.render(proj(layer), 'two', record=False)
        self.assertEqual(self.masters('one'), self.masters('two'))

    def test_predelay_and_a_tail_past_the_layer_are_kept(self):
        self.render(proj(tone(length=0.1, surge_fx=effects(tail=0.2))), 'one', mode='late')
        wet = self.audio('one')[:, 0]
        onset = int(np.nonzero(np.abs(wet) > 0.05 * np.max(np.abs(wet)))[0][0])
        self.assertGreater(onset, 2300)
        self.assertGreater(len(wet), int(0.1 * RATE) + 1800)                    # and it ends where the late layer does, not where the layer would have

    def test_a_tail_that_is_cut_off_is_faded_and_named(self):
        report = self.render(proj(tone(surge_fx=effects(tail=0.1))), 'one', mode='ring')
        self.assertTrue(any('still sounds where its tail' in line for line in report['surge_fx']['named']), report)
        receipt = next(json.loads(p.read_text(encoding='utf-8')) for p in self.takes.glob('*.json') if 'surge-fx' in p.read_text(encoding='utf-8'))
        x, _ = wav.read(self.takes / receipt['wav'])
        self.assertAlmostEqual(float(abs(x[-1, 0])), 0.0, places=4)
        self.assertGreater(receipt['frames'], int(0.2 * RATE))

    def test_a_take_ends_after_its_last_audible_frame(self):
        self.render(proj(tone(length=0.2, surge_fx=effects(tail=2.0))), 'one')
        receipt = next(json.loads(p.read_text(encoding='utf-8')) for p in self.takes.glob('*.json') if 'surge-fx' in p.read_text(encoding='utf-8'))
        self.assertLessEqual(receipt['frames'], int(0.2 * RATE))

    def test_a_take_is_never_shorter_than_its_layer(self):
        layer = tone(length=0.4, env=[[0, 1.0], [0.06, 1.0], [0.0601, 0.0]], surge_fx=effects(tail=0.0))
        dry = {k: v for k, v in layer.items() if k != 'surge_fx'}
        self.render(proj(layer, chain={'fade': {'out': 0.06}}), 'wet')
        self.render(proj(dry, chain={'fade': {'out': 0.06}}), 'dry')
        a, b = self.audio('wet'), self.audio('dry')
        at = int(0.04 * RATE)
        self.assertAlmostEqual(float(abs(a[at, 0])) / max(float(np.max(np.abs(a))), 1e-9), float(abs(b[at, 0])) / max(float(np.max(np.abs(b))), 1e-9), delta=0.02)

    def test_a_variant_whose_length_and_tail_pass_thirty_seconds_is_refused_before_anything_is_recorded(self):
        layer = tone(length=19.9, surge_fx=effects(tail=9.9))
        with self.assertRaisesRegex(project.ProjectError, 'up to 39.75 s with its variants: at most 30 s go through effects'):
            proj(layer, variants_count=8, vary={'time_pct': 50})
        checked = proj(layer, variants_count=8, vary={'time_pct': 1})
        checked['sounds'][0]['vary']['time_pct'] = 50.0          # the render's own check, for a project changed after validation
        with self.assertRaisesRegex(render.RenderError, 'at most 30 s'):
            self.render(checked, 'one')
        self.assertEqual(self.fake.fx_jobs(), [])
        self.assertFalse((self.game / 'one').exists())

    def test_the_recording_counts_a_job_in_frames_as_validation_does(self):
        """29.3333 s and a tail of 0.6667 s are 1,440,000 frames, 30 s to the frame: validation lets them through, and so does the recording's
        own check; a frame more is refused by both."""
        fits, over = tone(length=29.3333, surge_fx=effects(tail=0.6667)), tone(length=29.3334, surge_fx=effects(tail=0.6667))
        proj(fits)
        with self.assertRaisesRegex(project.ProjectError, 'go through effects'):
            proj(over)
        with self.fake.fx_env():
            fx = surgefx.Effects(self.takes, self.fake.config, self.fake.skill, record=True)
            fx.check(fits, None)
            with self.assertRaisesRegex(surgefx.SurgeError, 'at most 30 s'):
                fx.check(over, None)

    def test_a_short_tail_that_is_silent_is_not_faded(self):
        report = self.render(proj(tone(length=0.02, env=1.0, surge_fx=effects(tail=0.001))), 'one')
        self.assertEqual(report['surge_fx']['named'], [])

    def test_a_layer_cut_with_no_tail_is_faded_and_named(self):
        report = self.render(proj(tone(length=0.2, env=1.0, surge_fx=effects(tail=0.0))), 'late', mode='late')                    # 50 ms late, so it is cut mid-wave
        self.assertTrue(any('still sounds' in line for line in report['surge_fx']['named']), report)
        receipt = next(json.loads(p.read_text(encoding='utf-8')) for p in self.takes.glob('*.json') if 'surge-fx' in p.read_text(encoding='utf-8'))
        x, _ = wav.read(self.takes / receipt['wav'])
        self.assertAlmostEqual(float(abs(x[-1, 0])), 0.0, places=4)
        report = self.render(proj(tone(length=0.21, env=1.0, surge_fx=effects(tail=0.0))), 'copy')                                 # its own end is closed already
        self.assertEqual(report['surge_fx']['named'], [])

    def test_a_tail_shorter_than_the_fade_leaves_the_layer_as_it_is(self):
        report = self.render(proj(tone(length=0.02, env=1.0, surge_fx=effects(tail=0.001))), 'one', mode='ring')
        self.assertTrue(any('still sounds' in line for line in report['surge_fx']['named']))
        receipt = next(json.loads(p.read_text(encoding='utf-8')) for p in self.takes.glob('*.json') if 'surge-fx' in p.read_text(encoding='utf-8'))
        x, _ = wav.read(self.takes / receipt['wav'])
        want = np.sin(2 * np.pi * 220 * np.arange(960) / RATE)
        self.assertLess(float(np.max(np.abs(x[:960, 0] / np.max(np.abs(x)) - want))), 0.001)                      # the fade is in the tail alone

    def test_a_sound_that_only_starts_as_its_tail_ends_is_refused(self):
        layer = tone(length=0.02, source={'type': 'osc', 'wave': 'sine', 'phase': 90}, env=1.0, surge_fx=effects(tail=0.03002))
        with self.assertRaisesRegex(render.RenderError, 'longer `tail`'):
            self.render(proj(layer), 'one', mode='late')

    def test_a_silent_result_and_a_cancelled_mono_are_refused(self):
        for mode, words in (('silent', 'left the layer silent'), ('cancel', 'cancel in the middle')):
            with self.assertRaisesRegex(render.RenderError, words):
                self.render(proj(tone()), f'x_{mode}', mode=mode)
            self.assertEqual([p.suffix for p in self.takes.iterdir() if p.suffix in ('.json', '.wav')], [])
        self.render(proj(tone(), channels=2), 'stereo', mode='cancel')           # a wet pair with L = -R is a stereo sound like any other

    def test_what_was_named_when_a_take_was_recorded_is_named_whenever_it_plays(self):
        first = self.render(proj(tone(surge_fx=effects(tail=0.1))), 'one', mode='ring')
        again = self.render(proj(tone(surge_fx=effects(tail=0.1))), 'two', record=False, config=False, skill=False)
        self.assertEqual(len(first['surge_fx']['named']), 1)
        self.assertEqual(first['surge_fx']['named'], again['surge_fx']['named'])

    def test_a_recording_a_little_short_of_its_layer_is_no_short_recording_for_its_tail(self):
        samples.add(test_samples.as_folder(self.base / 'test-sounds', test_samples.pack_members()), self.base / 'library', licence='CC0-1.0')
        layer = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.302, 'env': [[0, 1], [0.302, 1]]}       # 2 ms longer than the recording
        for tail, mode in ((0.4, 'late'), (1.4, 'faint')):                                             # its effects ring on, as loud as it or far under it
            self.render(proj(dict(layer, surge_fx=effects(tail=tail))), f'wet_{mode}', mode=mode, samples=self.base / 'library')
            check = json.loads((self.game / f'wet_{mode}' / 'check.json').read_text(encoding='utf-8'))
            self.assertNotIn('short_recording', [f['kind'] for f in check['flags']], mode)
        long = dict(layer, length=0.5, env=[[0, 1], [0.5, 1]], surge_fx=effects(tail=0.4))
        for tail, (name, mode, words) in enumerate((('short', 'copy', 'runs out after 0.30 s'), ('short_late', 'late', 'runs out after 0.35 s'), ('short_ring', 'ring', None), ('short_echo', 'echo', None))):
            self.render(proj(dict(long, surge_fx=effects(tail=0.4 + 0.1 * tail))), name, mode=mode, samples=self.base / 'library')          # the tail: a take each
            flags = [f['message'] for f in json.loads((self.game / name / 'check.json').read_text(encoding='utf-8'))['flags'] if f['kind'] == 'short_recording']
            self.assertEqual(len(flags), 1 if words else 0, name)                                           # an effect that rings on leaves no hole
            if words:
                self.assertIn('lasts 0.50 s', flags[0])
                self.assertIn(words, flags[0])

    def test_a_silent_layer_is_refused(self):
        with self.assertRaisesRegex(render.RenderError, 'layer is silent'):
            self.render(proj(tone(env=[[0, 0], [0.2, 0]]), {'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 300.0}), 'one')
        self.assertEqual(self.fake.fx_jobs(), [])

    def test_a_mono_fold_that_loses_level_is_named(self):
        report = self.render(proj(tone(length=0.02, surge_fx=effects(tail=0.3))), 'one', mode='wide')
        self.assertTrue(any('loses' in line and 'mono' in line for line in report['surge_fx']['named']), report['surge_fx'])

    def test_a_host_that_spoils_the_audio_or_the_report_keeps_no_take(self):
        for mode, words in (('fail', 'failed'), ('nothing', 'left no audio'), ('short', 'another length'), ('nan', 'not finite'), ('misnumber', 'shows output_mix'), ('misname', 'shows shape'), ('unread', 'shows output_mix'),
                            ('unreported', 'did not report'), ('mistype', 'another effect'), ('miscount', 'another chain')):
            with self.assertRaisesRegex(render.RenderError, words, msg=mode):
                self.render(proj(tone()), f'r_{mode}', mode=mode)
            kept = [p for p in self.takes.iterdir() if p.suffix in ('.json', '.wav')] if self.takes.is_dir() else []
            self.assertEqual(kept, [], mode)
        with self.assertRaisesRegex(render.RenderError, 'shows carrier_frequency'):           # 80 Hz off, on a control that spans 12.5 kHz
            self.render(proj(tone(surge_fx=effects(tail=0.0, carrier_frequency=180))), 'r_default', mode='default')
        work = list((self.game / 'r_fail').rglob('fx_*'))
        self.assertTrue(all(p.read_bytes() == b'' for p in work), work)           # what the host was given is emptied

    def test_a_host_that_takes_too_long_is_stopped(self):
        with mock.patch.object(surgefx, 'TIMEOUT_S', 0.05):
            with self.assertRaisesRegex(render.RenderError, 'did not finish'):
                self.render(proj(tone()), 'one', mode='slow')

    def test_controls_the_table_does_not_have_are_refused_with_what_it_has(self):
        for params, words in (({'cutoff': 1}, 'no control'), ({'carrier_frequency': 99999}, '8.18 to'), ({'output_mix': 'all'}, '0 to 100'), ({'shape': 'Wave 9'}, 'one of Wave 1'),
                              ({'carrier_frequency': True}, 'takes a number')):
            with self.assertRaisesRegex((render.RenderError, project.ProjectError), words, msg=str(params)):
                self.render(proj(tone(surge_fx=effects(tail=0.0, **params))), f'bad_{len(words)}_{sorted(params)[0]}')
        with self.assertRaisesRegex(render.RenderError, "no effect 'chorus'"):
            self.render(proj(tone(surge_fx=effects('chorus'))), 'no_chorus')

    def test_a_take_that_changed_or_is_missing_or_foreign_is_refused(self):
        self.render(proj(tone()), 'one')
        receipt = next(p for p in self.takes.glob('*.json') if 'surge-fx' in p.read_text(encoding='utf-8'))
        data = json.loads(receipt.read_text(encoding='utf-8'))
        wave = self.takes / data['wav']
        original = wave.read_bytes()
        wave.write_bytes(original[:2000] + bytes(b ^ 1 for b in original[2000:2200]) + original[2200:])
        with self.assertRaisesRegex(render.RenderError, 'has changed'):
            self.render(proj(tone()), 'changed', record=False)
        wave.write_bytes(original)
        for change in ({'schema': 'sfx-surge-take/1'}, {'key': 'f' * 64}, {'wav': '../one.wav'}, {'scale': 'loud'}):
            receipt.write_text(json.dumps({**data, **change}), encoding='utf-8')
            with self.assertRaisesRegex(render.RenderError, 'not an effect take', msg=str(change)):
                self.render(proj(tone()), f'foreign_{sorted(change)[0]}', record=False)
        receipt.write_text(json.dumps(data), encoding='utf-8')
        real = surge.is_link
        with mock.patch.object(surge, 'is_link', lambda path: Path(path) == receipt or real(path)):
            with self.assertRaisesRegex(render.RenderError, 'link'):
                self.render(proj(tone()), 'linked', record=False)
        os.rename(wave, self.base / 'moved.wav')
        with self.assertRaisesRegex(render.RenderError, 'missing from surge_takes'):
            self.render(proj(tone()), 'missing', record=False)

    def test_the_receipt_says_what_was_played_and_holds_no_path(self):
        self.render(proj(tone(surge_fx=effects(tail=0.1, carrier_frequency=180))), 'one')
        receipt = next(p for p in self.takes.glob('*.json') if 'surge-fx' in p.read_text(encoding='utf-8'))
        data = json.loads(receipt.read_text(encoding='utf-8'))
        self.assertEqual(data['effects'], [{'type': 'ring_modulator', 'params': {'carrier_frequency': 180, 'output_mix': 100.0, 'shape': 'Wave 1'}}])
        self.assertEqual((data['channels'], data['tail']), (1, 0.1))
        self.assertEqual(data['made_with']['music_production'], '9.9.9')
        text = receipt.read_text(encoding='utf-8')
        self.assertNotIn(str(self.base).replace('\\', '\\\\'), text)
        self.assertNotIn(str(self.base).replace('\\', '/'), text)

    def test_the_record_says_which_layers_use_each_take(self):
        data = proj(tone(), dict(tone(), pan=0.5, gain_db=-3.0), tone(surge_fx=effects('reverb_2')), variants_count=2)
        self.render(data, 'one')
        resolved = json.loads((self.game / 'one' / 'resolved.json').read_text(encoding='utf-8'))
        rows = {row['effects'][0]['type']: row['used_by'] for row in resolved['surge_fx_takes']}
        self.assertEqual(rows['ring_modulator'], [{'sound': 'zap', 'variant': v, 'layer': n} for v in (1, 2) for n in (1, 2)])
        self.assertEqual(rows['reverb_2'], [{'sound': 'zap', 'variant': v, 'layer': 3} for v in (1, 2)])
        self.assertEqual(len(self.fake.fx_jobs()), 2)                               # one run each, however many layers use it

    def test_an_instruments_take_is_known_by_its_bank_and_notes_not_by_the_fluidsynth_that_played_it(self):
        source = {'type': 'instrument', 'notes': [[0, 60, 0.2, 100]]}
        feeds = []
        for build, bank in (('a', 'x'), ('b', 'x'), ('a', 'y')):
            banks = mock.Mock()
            banks.identity.return_value = {'bank': 'default', 'bank_sha256': bank, 'fluidsynth_sha256': build, 'notes': [[0.0, 60, 0.2, 100]]}
            feeds.append(surge.Players(banks, None).feeds(source, None))
        self.assertEqual(feeds[0], feeds[1])                                   # recorded with one FluidSynth, played where there is another
        self.assertNotEqual(feeds[0], feeds[2])

    def test_an_instruments_take_is_found_again_when_its_times_were_worked_out(self):
        """0.1 + 0.2 is 0.30000000000000004: the same MIDI file, so the same sound and the same take."""
        for name in ('bank.sf2', 'fluidsynth'):
            (self.base / name).write_bytes(b'')
        self.fake.config.update(soundfont={'path': str(self.base / 'bank.sf2'), 'license': 'CC0-1.0', 'sha256': sha(b'')},
                                fluidsynth={'path': str(self.base / 'fluidsynth'), 'sha256': sha(b'')})
        layer = lambda at: {'source': {'type': 'instrument', 'notes': [[at, 60, 0.2, 100]]}, 'length': 0.7, 'surge_fx': effects(tail=0.0)}
        played = np.repeat(0.5 * np.sin(2 * np.pi * 262 * np.arange(RATE) / RATE)[:, None], 2, axis=1)
        with mock.patch.object(instruments.Provider, 'render', return_value=played):
            self.render(proj(layer(0.3)), 'one')
            again = self.render(proj(layer(0.1 + 0.2)), 'two', record=False)
        self.assertEqual((again['surge_fx']['recorded'], len(self.fake.fx_jobs())), (0, 1))
        self.assertEqual(self.masters('one'), self.masters('two'))

    def test_another_recording_of_the_same_name_is_another_take(self):
        layer = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.2, 'surge_fx': effects(tail=0.0)}
        for name, hz in (('a', 600), ('b', 400)):
            members = dict(test_samples.pack_members(), **{'Audio/woodKnock_light_000.wav': test_samples.wav_bytes(test_samples.tone(hz, 0.3))})
            samples.add(test_samples.as_folder(self.base / name / 'test-sounds', members), self.base / name / 'library', licence='CC0-1.0')
        self.render(proj(layer), 'one', samples=self.base / 'a' / 'library')
        with self.assertRaisesRegex(render.RenderError, 'no recorded take'):
            self.render(proj(layer), 'two', record=False, samples=self.base / 'b' / 'library')

    def test_a_sample_layers_take_carries_its_credit(self):
        library = helpers.scratch('surgefx_credit')
        samples.add(test_samples.as_folder(library / 'test-sounds', test_samples.pack_members(licence_text=test_samples.BY_TEXT)), library / 'library', licence='CC-BY-4.0',
                    author='A. Recordist', page='https://example.invalid/p')
        layer = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.2, 'surge_fx': effects(tail=0.0)}
        self.render(proj(layer), 'one', samples=library / 'library')
        receipt = next(json.loads(p.read_text(encoding='utf-8')) for p in self.takes.glob('*.json'))
        self.assertEqual((receipt['credit']['author'], receipt['credit']['conditions'], receipt['credit']['licence']), ('A. Recordist', ['attribution'], 'CC-BY-4.0'))

    def test_a_sample_layer_needs_its_library_and_an_instrument_its_configuration(self):
        layer = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.2, 'surge_fx': effects(tail=0.0)}
        with self.assertRaisesRegex(render.RenderError, '--samples'):
            self.render(proj(layer), 'one')
        instrument = {'source': {'type': 'instrument', 'notes': [[0, 60, 0.2, 100]]}, 'length': 0.4, 'surge_fx': effects(tail=0.0)}
        with self.assertRaisesRegex(render.RenderError, 'configuration'):
            self.render(proj(instrument), 'two', config=False, record=True)

    def test_a_surge_layer_is_recorded_dry_first_and_its_effect_after_it(self):
        layer = dict(copied(), surge_fx=effects(tail=0.1))
        report = self.render(proj(layer), 'one')
        self.assertEqual((report['surge_takes']['recorded'], report['surge_fx']['recorded']), (1, 1))
        self.assertEqual((len(self.fake.jobs()), len(self.fake.fx_jobs())), (1, 1))
        again = self.render(proj(layer), 'two', record=False, config=False, skill=False)
        self.assertEqual((again['surge_takes']['recorded'], again['surge_fx']['recorded']), (0, 0))
        self.assertEqual(self.masters('one'), self.masters('two'))

    def test_only_the_missing_effect_take_is_recorded(self):
        plain = copied()
        self.render(proj(plain), 'dry')
        report = self.render(proj(dict(plain, surge_fx=effects(tail=0.1))), 'one')
        self.assertEqual((report['surge_takes']['recorded'], report['surge_fx']['recorded']), (0, 1))
        self.assertEqual(len(self.fake.jobs()), 1)
        before = {p.name: p.read_bytes() for p in self.takes.iterdir()}
        self.render(proj(plain), 'dry_again', record=False)                        # a project with its takes keeps them byte for byte
        self.assertEqual({p.name: p.read_bytes() for p in self.takes.iterdir()}, before)

    def test_a_dry_take_recorded_again_asks_for_the_effect_again(self):
        layer = dict(copied(), surge_fx=effects(tail=0.1))
        self.render(proj(layer), 'one')
        for path in list(self.takes.iterdir()):                                    # the dry take moved out and recorded again: other audio under the same performance
            if path.name.endswith('.json') and 'sfx-surge-take' in path.read_text(encoding='utf-8'):
                os.rename(path, self.base / path.name)
        report = self.render(proj(layer), 'two')
        self.assertEqual((report['surge_takes']['recorded'], report['surge_fx']['recorded']), (1, 1))

    def test_two_renders_do_not_record_the_same_take_twice(self):
        import threading
        results = []
        def go(name):
            results.append(self.render(proj(tone()), name, mode='slow')['surge_fx']['recorded'])
        threads = [threading.Thread(target=go, args=(f'r{i}',)) for i in range(3)]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        self.assertEqual((len(self.fake.fx_jobs()), sorted(results)), (1, [0, 0, 1]))

    def test_the_takes_of_music_production_that_lacks_effects_are_said(self):
        config = {k: v for k, v in self.fake.config.items() if k != 'surge_fx'}
        with self.fake.fx_env(), self.assertRaisesRegex(render.RenderError, 'music-skill 0.11 or later'):
            render.render(proj(tone()), self.game / 'old', config=config, page=False, takes=self.takes, record_takes=True, music_skill=self.fake.skill)
        with self.fake.fx_env(), self.assertRaisesRegex(render.RenderError, 'no scripts/surgefx_host.py'):
            (self.fake.skill / 'scripts' / 'surgefx_host.py').rename(self.base / 'aside.py')
            self.render(proj(tone()), 'old2')

    def test_a_project_without_effects_records_nothing_of_them(self):
        report = render.render(proj({k: v for k, v in tone().items() if k != 'surge_fx'}), self.game / 'plain', page=False)
        resolved = json.loads((self.game / 'plain' / 'resolved.json').read_text(encoding='utf-8'))
        self.assertNotIn('surge_fx', report)
        self.assertNotIn('surge_fx_takes', resolved)

    def test_the_layer_alone_says_where_its_take_lives(self):
        with self.assertRaisesRegex(ValueError, 'render it with sfx.py render'):
            synth.layer_signal(tone(), 1, 0)


class TheCommand(unittest.TestCase):
    def setUp(self):
        self.base = helpers.scratch(f'fx_cli_{self._testMethodName}')
        self.fake = FakeFx(self.base / 'fake')

    def cli(self, *args):
        return subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), *args, '--music-skill', str(self.fake.skill)], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', env=helpers.child_env(), timeout=120)

    def test_it_lists_every_effect_a_layer_can_have(self):
        done = self.cli('surge', '--effects')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for word in ('ring_modulator', 'reverb_2', 'nimbus', 'tape', 'carrier_frequency', '"surge_fx"', '--record-takes'):
            self.assertIn(word, done.stdout)
        self.assertNotIn('airwindows', done.stdout)
        self.assertEqual(sorted(json.loads(self.cli('surge', '--effects', '--json').stdout)), ['nimbus', 'reverb_2', 'ring_modulator', 'tape'])

    def test_one_effect_in_full(self):
        done = self.cli('surge', '--effects', 'ring_modulator')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('carrier_frequency: 8.18 to 12543.86 Hz (default 261.63)', done.stdout)
        self.assertIn('output_mix: 0 to 100 % (default 100)', done.stdout)
        self.assertIn('shape: one of Wave 1, Wave 2 (default Wave 1)', done.stdout)
        self.assertIn('degrade_depth above 0', self.cli('surge', '--effects', 'tape').stdout)
        self.assertEqual(list(json.loads(self.cli('surge', '--effects', 'tape', '--json').stdout)), ['tape'])

    def test_an_effect_there_is_not(self):
        done = self.cli('surge', '--effects', 'airwindows')
        self.assertEqual(done.returncode, 1)
        self.assertIn('nimbus, reverb_2, ring_modulator, tape', done.stdout)

    def test_a_music_production_without_them(self):
        (self.fake.skill / 'references' / 'surge-fx.json').rename(self.base / 'aside.json')
        done = self.cli('surge', '--effects')
        self.assertEqual(done.returncode, 1)
        self.assertIn('music-skill 0.11 or later', done.stdout)

    def written(self, fx, name='project.json'):
        path = self.base / name
        path.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'fx test', 'seed': 7, 'level': {'mode': 'peak'}, 'sounds': [
            {'id': 'beep', 'category': 'ui', 'layers': [{'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 440.0}]},
            {'id': 'zap', 'category': 'scifi', 'layers': [{'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 440.0},
                                                          dict(tone(), surge_fx=fx)]}]}), encoding='utf-8')
        return path

    def test_validate_checks_the_effects_against_the_table(self):
        """What a recording would refuse is found before a render: an effect there is not, a control it has not, a value out of its limits (0.4.0 said OK
        to each, and the render then said only that the take was missing)."""
        second = {'effects': [{'type': 'ring_modulator'}, {'type': 'reverb_2', 'params': {'reverb_decay_time': 100}}]}
        for fx, said in ((effects('ring_mod'), "sounds[1].layers[1].surge_fx: effect 1: there is no effect 'ring_mod'"),
                         (effects(carrier=180), "effect 1 (ring_modulator) has no control 'carrier' (it has carrier_frequency, output_mix, shape)"),
                         (effects(carrier_frequency=20000), 'effect 1 (ring_modulator): carrier_frequency is 8.18 to 12543.86 Hz, not 20000'),
                         (effects(shape='Wave 3'), 'shape is one of Wave 1, Wave 2'),
                         (second, 'effect 2 (reverb_2): reverb_decay_time is 0 to 64 s, not 100')):
            done = self.cli('validate', str(self.written(fx)))
            self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
            self.assertIn(said, done.stdout)
            self.assertNotIn('OK', done.stdout)
        both = {'effects': [{'type': 'ring_mod'}, {'type': 'reverb_2', 'params': {'reverb_decay_time': 100}}]}
        done = self.cli('validate', str(self.written(both)))
        self.assertIn('2 problem(s)', done.stdout)
        done = self.cli('validate', str(self.written(effects(carrier_frequency=180, shape='Wave 2'))))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertTrue(done.stdout.startswith('OK: fx test'), done.stdout)
        self.assertNotIn('not checked', done.stdout)

    def test_validate_says_when_it_could_not_check_them(self):
        home = self.base / 'home'
        home.mkdir()
        path = self.written(effects('ring_mod'))
        done = subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), 'validate', str(path)], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=dict(helpers.child_env(), HOME=str(home), USERPROFILE=str(home)), timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("the effects of 1 layer (zap) were not checked against Surge XT Effects' table: music-production was not found", done.stdout)
        (self.fake.skill / 'references' / 'surge-fx.json').rename(self.base / 'aside.json')
        done = self.cli('validate', str(path))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('were not checked', done.stdout)
        self.assertIn('music-skill 0.11 or later', done.stdout)
        plain = self.base / 'plain.json'
        plain.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'plain', 'seed': 1, 'sounds': [
            {'id': 'beep', 'category': 'ui', 'layers': [{'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 440.0}]}]}), encoding='utf-8')
        self.assertNotIn('not checked', self.cli('validate', str(plain)).stdout)

    def test_a_tail_written_to_another_precision_is_the_same_take(self):
        """A tail of 1/3 s and of 0.33333 s are the same 16,000 frames and the same take, so a receipt of the one counts for the other."""
        takes = self.base / 'takes'
        takes.mkdir()
        fx = [{'type': 'ring_modulator', 'params': {'carrier_frequency': 180}}]
        receipt = {'schema': surgefx.SCHEMA, 'channels': 1, 'tail': 1 / 3, 'effects': [{'type': 'ring_modulator', 'params': {'carrier_frequency': 180.0}}]}
        (takes / f"{'c' * 64}.json").write_text(json.dumps(receipt), encoding='utf-8')
        self.assertTrue(surgefx.recorded(fx, takes, 1, 0.33333))
        self.assertFalse(surgefx.recorded(fx, takes, 1, 0.34))

    def test_validate_lets_through_effects_a_kept_take_was_recorded_with(self):
        """A project and its takes moved to a machine whose table names a control otherwise: a layer whose own takes are kept (each variant's, by
        the key a render looks for) renders from them, so validate lets it through and says a new take would be refused; a layer changed since
        (its pitch, its effects, its channels, its tail) has no take of its own, and validate names what its recording would refuse."""
        from sfxlib import dsp
        path = self.written(effects(carrier_frequency=180))
        takes = self.base / surge.FOLDER
        takes.mkdir()
        data = project.load(path)
        zap = data['sounds'][1]
        for v in range(zap['variants']):
            layer = variants.spec_for(zap, data['seed'], v)[0]['layers'][1]
            key = surgefx.key_of(layer, zap['channels'], dsp.seed_for(data['seed'], zap['id'], v), 1, {})
            (takes / f'{key}.json').write_text(json.dumps({'schema': surgefx.SCHEMA, 'key': key}), encoding='utf-8')
        table = json.loads((self.fake.skill / 'references' / 'surge-fx.json').read_text(encoding='utf-8'))
        spec = table['types']['ring_modulator']['params']
        spec['carrier_hz'] = spec.pop('carrier_frequency')                      # another music-production's table
        (self.fake.skill / 'references' / 'surge-fx.json').write_text(json.dumps(table), encoding='utf-8')
        done = self.cli('validate', str(path))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('sounds[1].layers[1].surge_fx plays from its kept takes', done.stdout)        # and says what a new take would meet
        self.assertIn("has no control 'carrier_frequency'", done.stdout)
        raw = json.loads(path.read_text(encoding='utf-8'))
        for layer_change, sound_change in (({'pitch': 500.0}, {}), ({'surge_fx': effects(carrier_frequency=200)}, {}),
                                           ({'surge_fx': effects(carrier_frequency=180, tail=0.5)}, {}), ({}, {'channels': 2})):
            zap_raw = dict(raw['sounds'][1], layers=[raw['sounds'][1]['layers'][0], dict(raw['sounds'][1]['layers'][1], **layer_change)], **sound_change)
            other = self.base / 'changed.json'
            other.write_text(json.dumps(dict(raw, sounds=[raw['sounds'][0], zap_raw])), encoding='utf-8')
            done = self.cli('validate', str(other))                     # its takes are not these: a new one is recorded, and refused
            self.assertEqual(done.returncode, 1, (layer_change, sound_change, done.stdout + done.stderr))
            self.assertIn("has no control 'carrier_frequency'", done.stdout)

    def test_doctor_says_whether_effects_can_be_recorded(self):
        from sfxlib import surgefx
        config = dict(self.fake.config)
        self.assertEqual(surgefx.status(config, self.fake.skill), 'OK (4 types)')
        self.assertIn('give --config', surgefx.status(None, self.fake.skill))
        self.assertIn('not found', surgefx.status(config, None))
        old = {k: v for k, v in config.items() if k != 'surge_fx'}
        self.assertIn('music-skill 0.11 or later', surgefx.status(old, self.fake.skill))
        Path(config['surge_fx']['binary']).write_bytes(b'another plugin')
        self.assertIn('missing or changed', surgefx.status(config, self.fake.skill))
        self.assertIn('Surge XT effects: ', self.cli('doctor').stdout)


if __name__ == '__main__':
    unittest.main()
