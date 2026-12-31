"""Two rounds of one project (rounds.py and the audition page with `previous`): what counts as changed, what the page holds and
plays, what it keeps of the listener's choice, and that the earlier render is only read."""
import contextlib
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import helpers

import sfx
from sfxlib import audition, project, record, render, rounds, wav

SFX = helpers.SCRIPTS / 'sfx.py'
TONE = {'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 440.0}
CLICK = {'source': {'type': 'noise', 'color': 'white'}, 'length': 0.01}
PAD = {'source': {'type': 'osc', 'wave': 'triangle'}, 'length': 0.4, 'pitch': 220.0, 'env': {'attack': 0.05, 'decay': 0.2}}
BED = {'source': {'type': 'noise', 'color': 'pink'}, 'length': 1.0}


def sound(name, *layers, **extra):
    return {'id': name, 'category': 'ui', 'layers': [dict(layer) for layer in layers], **extra}


def proj(*sounds, level=None, **extra):
    return project.validate({'schema': 'sound-effects/1', 'title': 'A round', 'variants': 1, 'sounds': list(sounds),
                             'level': {'target_lufs': -30.0} if level is None else level, **extra})


def pair(name, first, second, page=False):
    folder = helpers.scratch(f'rounds_{name}')
    render.render(first, folder / 'render_1', page=False)
    render.render(second, folder / 'render_2', page=page, previous=folder / 'render_1' if page else None)
    return folder


def states(folder):
    now = record.load(folder / 'render_2')
    return rounds.states(folder / 'render_2', now, rounds.load(folder / 'render_1', folder / 'render_2', [s['id'] for s in now['sounds']]))


def data_of(folder):
    text = (folder / 'audition.html').read_text(encoding='utf-8')
    return json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S).group(1))


class WhatChanged(unittest.TestCase):
    def test_the_same_render_twice_is_the_same(self):
        found, gone = states(pair('same', proj(sound('a', TONE), sound('b', PAD)), proj(sound('a', TONE), sound('b', PAD))))
        self.assertEqual({k: v['state'] for k, v in found.items()}, {'a': 'same', 'b': 'same'})
        self.assertEqual(gone, [])

    def test_an_edited_layer_changes_its_sound_alone(self):
        other = dict(PAD, pitch=330.0)
        found, _ = states(pair('edit', proj(sound('a', TONE), sound('b', PAD)), proj(sound('a', TONE), sound('b', other))))
        self.assertEqual(found['a'], {'state': 'same'})
        self.assertEqual((found['b']['state'], found['b']['design_same']), ('changed', False))

    def test_a_set_whose_level_moved_says_so(self):
        level = {'mode': 'match'}                    # the click sets the set's level: 3 dB off it brings the others up 3 dB
        burst = dict(CLICK, length=0.02)
        found, _ = states(pair('level', proj(sound('click', CLICK), sound('burst', burst), sound('pad', PAD), level=level),
                               proj(sound('click', CLICK, trim_db=-3.0), sound('burst', burst), sound('pad', PAD), level=level)))
        self.assertEqual({k: v['state'] for k, v in found.items()}, {'click': 'same', 'burst': 'level', 'pad': 'level'})
        self.assertAlmostEqual(found['pad']['gain_db'], 3.0, places=2)

    def test_a_trim_asked_for_is_a_change_even_where_it_is_a_pure_gain(self):
        level = {'mode': 'peak'}
        found, _ = states(pair('trim', proj(sound('a', TONE), level=level), proj(sound('a', TONE, trim_db=-6.0), level=level)))
        self.assertEqual(found['a']['state'], 'changed')

    def test_a_cue_whose_peaks_the_limiter_moved_is_changed_with_the_same_design(self):
        level = {'mode': 'match'}                    # 6 dB off the click: the burst now sets the level, its peaks limited
        burst = dict(CLICK, length=0.02)
        found, _ = states(pair('limited', proj(sound('click', CLICK), sound('burst', burst), sound('pad', PAD), level=level),
                               proj(sound('click', CLICK, trim_db=-6.0), sound('burst', burst), sound('pad', PAD), level=level)))
        self.assertEqual((found['burst']['state'], found['burst']['design_same']), ('changed', True))
        self.assertEqual((found['click']['state'], found['click']['design_same']), ('changed', False))
        self.assertEqual(found['pad']['state'], 'level')

    def test_new_and_missing_sounds_and_a_changed_use(self):
        first = proj(sound('a', TONE), sound('old', PAD))
        second = proj(sound('a', dict(TONE, length=1.0), use='loop', loop={'seconds': 1.0}), sound('added', PAD))
        found, gone = states(pair('new', first, second))
        self.assertEqual({k: v['state'] for k, v in found.items()}, {'a': 'new', 'added': 'new'})
        self.assertEqual(gone, ['old'])

    def test_another_number_of_variants_is_a_change(self):
        found, _ = states(pair('counts', proj(sound('a', TONE, variants=2)), proj(sound('a', TONE, variants=1))))
        self.assertEqual(found['a']['state'], 'changed')

    def test_a_line_whose_text_alone_changed_is_changed(self):
        """A line's case changed: babble says the same syllables, so the files are the same bytes, but its text and timing file are not: the
        line is changed, not the same (the same with its level moved, it is changed too)."""
        voices = {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 260, 'rate': 6}}
        said = lambda text, **extra: {'id': 'greeting', 'category': 'voice', 'layers': [{'source': {'type': 'babble', 'voice': 'mira', 'text': text}}], **extra}
        folder = pair('line_text', proj(said('Hello!'), voices=voices), proj(said('HELLO!'), voices=voices))
        first = record.load(folder / 'render_1')['sounds'][0]['variants'][0]['file']
        self.assertEqual((folder / 'render_1' / first).read_bytes(), (folder / 'render_2' / first).read_bytes())     # the premise
        found, _ = states(folder)
        self.assertEqual(found['greeting']['state'], 'changed')
        level = {'mode': 'match'}                    # the click sets the set's level: 3 dB off it moves the line by a gain
        found, _ = states(pair('line_text_level', proj(said('Hello!'), sound('click', CLICK), voices=voices, level=level),
                               proj(said('HELLO!'), sound('click', CLICK, trim_db=-3.0), voices=voices, level=level)))
        self.assertEqual(found['greeting']['state'], 'changed')
        found, _ = states(pair('line_level', proj(said('Hello!'), sound('click', CLICK), voices=voices, level=level),
                               proj(said('Hello!'), sound('click', CLICK, trim_db=-3.0), voices=voices, level=level)))
        self.assertEqual(found['greeting']['state'], 'level')                       # the same text moved by a gain is only its level

    def test_a_design_is_the_same_only_where_this_version_of_the_skill_says_so(self):
        folder = pair('version', proj(sound('a', TONE)), proj(sound('a', TONE)))
        master = folder / 'render_1' / 'master' / 'a_01.wav'
        frames, _ = wav.read(master)
        frames = np.array(frames)
        frames[100:200] *= 0.5                                         # other audio from one design, as a limiter leaves it
        wav.write(master, frames, bits=24, dither=False)
        self.assertEqual(states(folder)[0]['a'], {'state': 'changed', 'design_same': True})
        path = folder / 'render_1' / 'resolved.json'
        path.write_text(path.read_text(encoding='utf-8').replace('sound-effects ', 'sound-effects 0.1.0 then '), encoding='utf-8', newline='\n')
        self.assertEqual(states(folder)[0]['a'], {'state': 'changed', 'design_same': False})

    def test_a_loop_of_another_length_is_not_the_same_design(self):
        loop = lambda seconds: sound('a', dict(BED, length=2.0), use='loop', loop={'seconds': seconds})
        found, _ = states(pair('loop_length', proj(loop(1.0)), proj(loop(2.0))))
        self.assertEqual((found['a']['state'], found['a']['design_same']), ('changed', False))

    def test_a_very_quiet_sound_differs_by_its_dither_alone(self):
        rng = np.random.default_rng(2)
        quiet = rng.standard_normal((48000, 1)) * 2e-5                        # about -94 dBFS
        half = np.round(quiet * 2 ** 23) / 2 ** 23
        self.assertAlmostEqual(rounds.gain_between(half, half * 0.5 + rng.uniform(-1, 1, half.shape) / 2 ** 23), -6.02, delta=0.1)
        louder = rounds.gain_between(half, quiet * 40)                          # the dither of the quiet one, forty times up
        self.assertIsNotNone(louder)
        self.assertAlmostEqual(louder, 32.04, delta=0.1)

    def test_a_gain_is_found_only_where_it_is_one(self):
        import numpy as np
        rng = np.random.default_rng(1)
        a = rng.standard_normal((4800, 1)) * 0.1
        self.assertAlmostEqual(rounds.gain_between(a, a * 0.5), -6.0206, places=3)
        self.assertIsNone(rounds.gain_between(a, a * 0.5 + rng.standard_normal((4800, 1)) * 1e-3))
        self.assertIsNone(rounds.gain_between(a, a[:-1]))
        self.assertIsNone(rounds.gain_between(a, -a))
        self.assertIsNone(rounds.gain_between(a * 0, a))


class Refusals(unittest.TestCase):
    def setUp(self):
        self.folder = helpers.scratch(f'rounds_{self._testMethodName}')
        self.first = proj(sound('a', TONE))
        render.render(self.first, self.folder / 'render_1', page=False)

    def refused(self, words, previous=None, **kw):
        with self.assertRaisesRegex(rounds.RoundError, words):
            rounds.load(previous or self.folder / 'render_1', **{'this': self.folder / 'render_2', 'ids': ['a'], **kw})

    def test_what_is_not_a_render_and_the_render_itself(self):
        self.refused('not a render folder', self.folder / 'nowhere')
        (self.folder / 'empty').mkdir()
        self.refused('not a render folder', self.folder / 'empty')
        self.refused('the render itself', this=self.folder / 'render_1')
        self.refused('the render itself', this=self.folder / 'x' / '..' / 'render_1')
        self.refused('the render itself', this=self.folder / 'render_1' / 'revision')               # a folder inside it would write into it

    def test_a_render_of_some_sounds_is_refused_on_either_side(self):
        self.refused('leave out --sound', partial=True)
        render.render(self.first, self.folder / 'partial', page=False, partial=True)
        self.assertTrue(json.loads((self.folder / 'partial' / 'resolved.json').read_text(encoding='utf-8'))['partial'])
        self.refused('rendered with --sound', self.folder / 'partial')

    def test_a_full_render_says_nothing_of_it(self):
        self.assertNotIn('partial', json.loads((self.folder / 'render_1' / 'resolved.json').read_text(encoding='utf-8')))

    def test_a_render_with_nothing_in_common_is_refused_before_anything_is_written(self):
        render.render(proj(sound('z', PAD)), self.folder / 'other', page=False)
        self.refused('no sound in common', self.folder / 'other', ids=['a'])
        with self.assertRaisesRegex(rounds.RoundError, 'no sound in common'):
            render.render(proj(sound('z', PAD)), self.folder / 'render_2', previous=self.folder / 'render_1')
        self.assertFalse((self.folder / 'render_2').exists())

    def test_the_page_of_a_render_of_some_sounds_is_refused(self):
        render.render(self.first, self.folder / 'partial', page=False, partial=True)
        with self.assertRaisesRegex(rounds.RoundError, 'leave out --sound'):
            audition.build(self.folder / 'partial', previous=self.folder / 'render_1')

    def test_the_page_of_a_render_with_nothing_in_common_is_refused(self):
        render.render(proj(sound('z', PAD)), self.folder / 'other', page=False)
        with self.assertRaisesRegex(rounds.RoundError, 'no sound in common'):
            audition.build(self.folder / 'other', previous=self.folder / 'render_1')
        self.assertFalse((self.folder / 'other' / 'audition.html').exists())

    def test_a_link_among_the_masters(self):
        render.render(self.first, self.folder / 'render_2', page=False)
        real = record.is_link
        with mock.patch.object(record, 'is_link', lambda path: real(path) or Path(path).name.startswith('a_01')):
            with self.assertRaisesRegex(rounds.RoundError, 'link'):
                states(self.folder)

    def test_a_record_that_was_changed(self):
        path = self.folder / 'render_1' / 'resolved.json'
        data = json.loads(path.read_text(encoding='utf-8'))
        data['sounds'][0]['variants'][0]['file'] = '../elsewhere.wav'
        path.write_text(json.dumps(data), encoding='utf-8')
        self.refused('not a master file')


class CommandLine(unittest.TestCase):
    def setUp(self):
        self.folder = helpers.scratch(f'rounds_cli_{self._testMethodName}')
        self.project = self.folder / 'project.json'
        self.write(TONE)
        self.run_sfx('render', self.project, '--output', self.folder / 'render_1')

    def write(self, layer):
        self.project.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'A round', 'variants': 1, 'level': {'target_lufs': -30.0},
                                            'sounds': [sound('a', layer), sound('b', PAD)]}), encoding='utf-8')

    def run_sfx(self, *args):
        return subprocess.run([sys.executable, str(SFX), *map(str, args)], capture_output=True, text=True, encoding='utf-8', errors='replace',
                              env=helpers.child_env(), timeout=300)

    def rendered(self, *extra):
        self.write(dict(TONE, pitch=550.0))
        return self.run_sfx('render', self.project, '--output', self.folder / 'render_2', '--previous', self.folder / 'render_1', *extra)

    def test_the_page_holds_the_changed_sounds_of_both_renders(self):
        notes = self.folder / 'notes.json'
        notes.write_text(json.dumps({'sounds': {'a': {'said': 'too low </script>', 'changed': 'a fifth up'}, 'b': {}}}), encoding='utf-8')
        before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((self.folder / 'render_1').rglob('*')) if p.is_file()}
        proc = self.rendered('--round', notes)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        data = data_of(self.folder / 'render_2')
        self.assertEqual([s['id'] for s in data['sounds']], ['a', 'b'])          # the changed one first
        a, b = data['sounds']
        self.assertEqual((a['state'], a['said'], a['changed'], b['state']), ('changed', 'too low </script>', 'a fifth up', 'same'))
        self.assertEqual([v['n'] for v in a['before']['variants']], [1])
        self.assertNotEqual(a['before']['variants'][0]['audio'], a['variants'][0]['audio'])
        self.assertNotIn('before', b)
        self.assertEqual((data['before']['render'], data['before']['id'], data['id']),
                         ('render_1', rounds.identity(self.folder / 'render_1'), rounds.identity(self.folder / 'render_2')))
        after = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((self.folder / 'render_1').rglob('*')) if p.is_file()}
        self.assertEqual(before, after)                                # the earlier render is only read
        listed = json.loads((self.folder / 'render_2' / 'files.json').read_text(encoding='utf-8'))
        self.assertTrue(render.as_listed(self.folder / 'render_2', 'audition.html'), listed)

    def test_a_render_named_by_a_dot_has_its_folders_name(self):
        self.rendered()
        proc = subprocess.run([sys.executable, str(SFX), 'audition', str(self.folder / 'render_2'), '--previous', '.'], cwd=self.folder / 'render_1', capture_output=True, text=True,
                              encoding='utf-8', errors='replace', env=helpers.child_env(), timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data_of(self.folder / 'render_2')['before']['render'], 'render_1')
        proc = subprocess.run([sys.executable, str(SFX), 'audition', '.', '--previous', '../render_1'], cwd=self.folder / 'render_2', capture_output=True, text=True,
                              encoding='utf-8', errors='replace', env=helpers.child_env(), timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data_of(self.folder / 'render_2')['render'], 'render_2')

    def test_the_changed_sounds_come_first_whatever_their_place(self):
        folder = helpers.scratch('rounds_order')
        sounds = lambda pitch: [sound('b', PAD), sound('c', PAD), sound('a', dict(TONE, pitch=pitch))]
        render.render(proj(*sounds(440.0)), folder / 'render_1', page=False)
        render.render(proj(*sounds(550.0)), folder / 'render_2', previous=folder / 'render_1')
        self.assertEqual([s['id'] for s in data_of(folder / 'render_2')['sounds']], ['a', 'b', 'c'])

    def test_the_page_without_it_is_as_before(self):
        data = data_of(self.folder / 'render_1')
        self.assertNotIn('before', data)
        self.assertNotIn('state', data['sounds'][0])

    def test_the_options_that_do_not_fit(self):
        for extra, words in ((('--no-page',), 'leave out --no-page'), (('--sound', 'a'), 'leave out --sound'),
                             (('--round', self.folder / 'none.json'), 'none.json')):
            proc = self.rendered(*extra)
            self.assertEqual(proc.returncode, 1, extra)
            self.assertIn(words, proc.stdout + proc.stderr)
            self.assertFalse((self.folder / 'render_2').exists(), extra)                 # refused before anything is written
        proc = self.run_sfx('render', self.project, '--output', self.folder / 'render_2', '--round', self.folder / 'none.json')
        self.assertEqual(proc.returncode, 1)
        self.assertIn('--round goes with --previous', proc.stdout)

    def test_a_project_and_notes_saved_with_a_byte_order_mark_are_read(self):
        """As Windows PowerShell's Set-Content -Encoding utf8 saves them."""
        notes = self.folder / 'notes.json'
        notes.write_text(json.dumps({'sounds': {'a': {'said': 'too low', 'changed': 'a fifth up'}}}), encoding='utf-8-sig')
        self.write(dict(TONE, pitch=550.0))
        self.project.write_text(self.project.read_text(encoding='utf-8'), encoding='utf-8-sig')
        def done(*args):
            with contextlib.redirect_stdout(io.StringIO()) as out:
                self.assertEqual(sfx.main([str(a) for a in args]), 0, out.getvalue())
        done('render', self.project, '--output', self.folder / 'render_2', '--previous', self.folder / 'render_1', '--round', notes)
        self.assertEqual(data_of(self.folder / 'render_2')['sounds'][0]['said'], 'too low')
        sketch = self.folder / 'sketch.json'
        sketch.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'A sketch', 'sounds': [{'id': 'c', 'category': 'ui', 'recipe': 'ui.hover'}]}), encoding='utf-8-sig')
        done('expand', sketch, '--output', self.folder / 'layers.json')
        self.assertIn('layers', json.loads((self.folder / 'layers.json').read_text(encoding='utf-8'))['sounds'][0])

    def test_notes_that_are_not_notes(self):
        bad = self.folder / 'bad.json'
        for text in ('[]', '{"sounds": {"a": "words"}}', '{"sounds": {"a": {"said": 3}}}', '{"sounds": {"a": {"said": "' + 'x' * 2001 + '"}}}', 'no json'):
            bad.write_text(text, encoding='utf-8')
            proc = self.rendered('--round', bad)
            self.assertEqual(proc.returncode, 1, text[:40])
            self.assertFalse((self.folder / 'render_2').exists())

    def test_audition_takes_it_for_a_render_that_is_there(self):
        self.write(dict(TONE, pitch=550.0))
        self.run_sfx('render', self.project, '--output', self.folder / 'render_2', '--no-page')
        proc = self.run_sfx('audition', self.folder / 'render_2', '--previous', self.folder / 'render_1')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertEqual(data_of(self.folder / 'render_2')['before']['render'], 'render_1')
        proc = self.run_sfx('audition', self.folder / 'render_2', '--previous', self.folder / 'render_2')
        self.assertEqual(proc.returncode, 1)
        self.assertIn('the render itself', proc.stdout)

    def test_an_export_takes_the_current_render_alone_and_clean_leaves_the_page(self):
        self.rendered()
        proc = self.run_sfx('export', self.folder / 'render_2', '--target', 'generic', '--output', self.folder / 'export')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        manifest = json.loads((self.folder / 'export' / 'manifest.json').read_text(encoding='utf-8'))
        self.assertEqual(sorted({Path(f['path']).stem for s in manifest['sounds'] for f in s['files']}), ['a_01', 'b_01'])
        self.assertNotIn('render_1', (self.folder / 'export' / 'manifest.json').read_text(encoding='utf-8'))
        page = (self.folder / 'render_2' / 'audition.html').read_bytes()
        proc = self.run_sfx('clean', self.folder, '--keep', self.folder / 'render_2', '--trash')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertFalse((self.folder / 'render_1').exists(), proc.stdout)                            # the earlier render went into the trash, whole
        self.assertTrue(list((self.folder / '.sfx-trash').rglob('render_1')), proc.stdout)
        self.assertEqual((self.folder / 'render_2' / 'audition.html').read_bytes(), page)


class Credits(unittest.TestCase):
    def test_the_conditions_of_the_earlier_clips_are_on_the_page(self):
        import test_samples
        from sfxlib import samples
        folder = helpers.scratch('rounds_credits')
        samples.add(test_samples.as_folder(folder / 'test-sounds', test_samples.pack_members(licence_text=test_samples.BY_TEXT)), folder / 'library',
                    licence='CC-BY-4.0', author='A. Recordist', page='https://example.invalid/pack')
        sampled = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.2}
        plain = {'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.2, 'pitch': 440.0}
        first = proj(sound('a', sampled), sound('b', PAD))
        second = proj(sound('a', plain), sound('b', PAD))
        render.render(first, folder / 'render_1', samples=folder / 'library', page=False)
        render.render(second, folder / 'render_2', page=True, previous=folder / 'render_1')
        data = data_of(folder / 'render_2')
        self.assertEqual(data['recordings'], [])
        self.assertIn('A. Recordist', data['before']['recordings_note'])

    def test_a_finished_file_that_was_changed_by_hand_is_named_whichever_version_it_is_of(self):
        folder, since = helpers.scratch('rounds_changed'), 'Changed since they were rendered, so what is written down of them (how they were made, whom to credit) may not hold: '
        render.render(proj(sound('a', TONE), sound('b', PAD), sound('c', TONE)), folder / 'render_1', page=False)
        render.render(proj(sound('a', dict(TONE, pitch=550.0)), sound('b', PAD)), folder / 'render_2', previous=folder / 'render_1')
        (folder / 'render_1/master/c_01.wav').write_bytes((folder / 'render_1/master/b_01.wav').read_bytes())                    # of a sound that is gone: the page plays nothing of it
        audition.build(folder / 'render_2', previous=folder / 'render_1')
        data = data_of(folder / 'render_2')
        self.assertEqual((data['recordings_note'], data['before']['recordings_note']), ('', ''))
        for n in (1, 2):                                                                                        # none of the two has a recording in it, as far as anybody wrote down
            wav.write(folder / f'render_{n}/master/a_01.wav', 0.5 * wav.read(folder / f'render_{n}/master/a_01.wav')[0], bits=24)
            audition.build(folder / 'render_2', previous=folder / 'render_1')
            data = data_of(folder / 'render_2')
            self.assertEqual((data['recordings_note'], data['before']['recordings_note']), (f'{since}a_01.wav.' * (n == 2), f'{since}a_01.wav.'))

    def test_a_recording_none_of_the_earlier_clips_use_is_not_named(self):
        import test_samples
        from sfxlib import samples
        folder = helpers.scratch('rounds_credits_gone')
        samples.add(test_samples.as_folder(folder / 'test-sounds', test_samples.pack_members(licence_text=test_samples.BY_TEXT)), folder / 'library',
                    licence='CC-BY-4.0', author='A. Recordist', page='https://example.invalid/pack')
        sampled = {'source': {'type': 'sample', 'library': 'test-sounds', 'file': 'woodKnock_light_000'}, 'length': 0.2}
        render.render(proj(sound('a', TONE), sound('b', sampled)), folder / 'render_1', samples=folder / 'library', page=False)
        render.render(proj(sound('a', dict(TONE, pitch=550.0))), folder / 'render_2', previous=folder / 'render_1')          # the sound that used it is gone
        data = data_of(folder / 'render_2')
        self.assertEqual((data['before']['gone'], data['before']['recordings_note']), (['b'], ''))
        self.assertNotIn('Recordist', (folder / 'render_2' / 'audition.html').read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
