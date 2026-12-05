"""`sfx.py doctor`: what synthesis needs passes everywhere; FFmpeg and music-production are checked when named."""
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import helpers

SFX = helpers.SCRIPTS / 'sfx.py'
LOCAL = helpers.local()


def run(*args):
    return subprocess.run([sys.executable, str(SFX), *args], capture_output=True, text=True, encoding='utf-8',
                          errors='replace', env=helpers.child_env(), timeout=300)


class Doctor(unittest.TestCase):
    def test_without_music_production_synthesis_still_passes(self):
        proc = run('doctor', '--music-skill', '')
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('NumPy', proc.stdout)
        self.assertIn('synthesis: OK', proc.stdout)

    def test_a_music_production_it_cannot_find_is_said_with_how_to_name_it(self):
        home = helpers.scratch('doctor_empty_home')                     # no ~/.claude/skills here, as with a plugin install
        env = dict(helpers.child_env(), USERPROFILE=str(home), HOME=str(home))
        proc = subprocess.run([sys.executable, str(SFX), 'doctor'], capture_output=True, text=True, encoding='utf-8', errors='replace',
                              env=env, timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        line = next(l for l in proc.stdout.splitlines() if l.startswith('music-production:'))
        self.assertIn('not found', line)
        self.assertIn('--music-skill', line)

    def test_a_named_folder_that_is_not_music_production_fails(self):
        base = helpers.scratch('doctor_bad_skill')
        proc = run('doctor', '--music-skill', str(base))
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn('not a music-production folder', proc.stdout + proc.stderr)

    @unittest.skipIf(os.environ.get('SFX_QUICK') == '1' or not LOCAL.get('music_config'), 'needs music_config')
    def test_full_setup_passes(self):
        proc = run('doctor', '--config', LOCAL['music_config'], '--music-skill', LOCAL['music_skill'])
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        for line in ('FFmpeg: OK', 'music-production doctor: OK'):
            self.assertIn(line, proc.stdout)


class TheConfigurationFound(unittest.TestCase):
    """music-production's configuration where music-production takes it when --config is left out: the file MUSIC_SKILL_CONFIG names (0.5).
    Its FFmpeg is another program here (Python, which lists no encoders), to see which FFmpeg doctor settles on."""

    def setUp(self):
        self.base = helpers.scratch(f'doctor_found_{self._testMethodName}')
        self.config = self.base / 'config.json'
        self.config.write_text(json.dumps({'ffmpeg': {'path': sys.executable}}), encoding='utf-8')
        home = self.base / 'home'
        home.mkdir()
        self.env = dict(helpers.child_env(), USERPROFILE=str(home), HOME=str(home))           # no music-production found

    def doctor(self, *args, **env):
        return subprocess.run([sys.executable, str(SFX), 'doctor', *args], capture_output=True, text=True, encoding='utf-8', errors='replace',
                              env=dict(self.env, **env), timeout=300)

    def test_the_variable_names_it_a_given_one_wins_and_a_relative_one_is_refused(self):
        from sfxlib import mpbridge
        with mock.patch.dict(os.environ, {'MUSIC_SKILL_CONFIG': str(self.config)}):
            self.assertEqual(mpbridge.configuration(None), (self.config, 'MUSIC_SKILL_CONFIG'))
            self.assertEqual(mpbridge.configuration('mine.json'), (Path('mine.json'), '--config'))
        with mock.patch.dict(os.environ, {'MUSIC_SKILL_CONFIG': 'config.json'}), self.assertRaisesRegex(mpbridge.MusicSkillError, 'absolute path'):
            mpbridge.configuration(None)
        with mock.patch.dict(os.environ, {'MUSIC_SKILL_CONFIG': ''}):
            self.assertEqual(mpbridge.configuration(None), (None, None))
        with mock.patch.dict(os.environ, {'MUSIC_SKILL_CONFIG': '~/.music-skill/c.json'}):
            self.assertEqual(mpbridge.configuration(None)[0], Path.home() / '.music-skill' / 'c.json')
        with mock.patch.dict(os.environ, {'MUSIC_SKILL_CONFIG': '~'}):
            self.assertEqual(mpbridge.configuration(None)[0], Path.home())

    def test_doctor_says_which_it_used_and_takes_no_ffmpeg_from_one_it_found(self):
        found = self.doctor(MUSIC_SKILL_CONFIG=str(self.config))
        self.assertEqual(found.returncode, 0, found.stdout + found.stderr)
        self.assertIn(f'configuration: {self.config} (from MUSIC_SKILL_CONFIG)', found.stdout)
        ffmpeg_line = next(line for line in found.stdout.splitlines() if line.startswith('FFmpeg'))
        self.assertNotIn(sys.executable, ffmpeg_line)       # FFmpeg keeps its order: --ffmpeg, SFX_SKILL_FFMPEG, a configuration given with --config, the PATH
        given = self.doctor('--config', str(self.config))
        self.assertIn(f'configuration: {self.config} (from --config)', given.stdout)
        self.assertIn(sys.executable, next(line for line in given.stdout.splitlines() if line.startswith('FFmpeg')))
        none = self.doctor()
        self.assertEqual(none.returncode, 0, none.stdout + none.stderr)
        line = next(line for line in none.stdout.splitlines() if line.startswith('configuration:'))
        self.assertIn('none', line)
        self.assertIn('MUSIC_SKILL_CONFIG', line)
        for named, said in (('config.json', 'absolute path'), (str(self.base / 'gone.json'), 'not found')):
            refused = self.doctor(MUSIC_SKILL_CONFIG=named)
            self.assertEqual(refused.returncode, 1, refused.stdout)
            self.assertIn(said, refused.stdout)

    def test_render_takes_the_instruments_and_surge_from_it_and_not_its_ffmpeg(self):
        import contextlib
        import io
        import sfx
        from sfxlib import render
        project = self.base / 'project.json'
        project.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 't', 'sounds': [
            {'id': 'beep', 'category': 'ui', 'layers': [{'source': {'type': 'osc'}, 'pitch': 880, 'length': 0.1}]}]}), encoding='utf-8')
        seen = []

        def stop(proj, out, **given):
            seen.append(given)
            raise render.RenderError('stopped here')
        with mock.patch.object(render, 'render', stop), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            for named, env in ((None, str(self.config)), (str(self.config), '')):
                with mock.patch.dict(os.environ, {'MUSIC_SKILL_CONFIG': env, 'SFX_SKILL_FFMPEG': ''}):
                    args = sfx.build_parser().parse_args(['render', str(project), '--output', str(self.base / 'r'), *(['--config', named] if named else [])])
                    self.assertEqual(args.func(args), 1)
        self.assertEqual([('ffmpeg' in given['config'], given['ffmpeg'] == Path(sys.executable)) for given in seen], [(False, False), (True, True)])

    @unittest.skipIf(os.environ.get('SFX_QUICK') == '1' or not LOCAL.get('music_config'), 'needs music_config')
    def test_a_full_setup_named_by_the_variable_passes_its_own_doctor(self):
        proc = subprocess.run([sys.executable, str(SFX), 'doctor', '--music-skill', LOCAL['music_skill']], capture_output=True, text=True, encoding='utf-8',
                              errors='replace', env=dict(helpers.child_env(), MUSIC_SKILL_CONFIG=str(Path(LOCAL['music_config']).resolve())), timeout=300)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn('(from MUSIC_SKILL_CONFIG)', proc.stdout)
        self.assertIn('music-production doctor: OK', proc.stdout)


class TheLibrary(unittest.TestCase):
    def test_a_library_named_with_library_is_the_one_shown(self):
        from sfxlib import samples
        folder = helpers.scratch('doctor_library') / 'lib'
        folder.mkdir()
        (folder / samples.INDEX).write_text('{"schema": "%s", "packs": {}, "files": []}' % samples.SCHEMA, encoding='utf-8')
        proc = run('doctor', '--music-skill', '', '--library', str(folder))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn(f'sample library: {folder}: 0 packs', proc.stdout)


class AnFFmpegWithoutAnEncoder(unittest.TestCase):
    def test_it_is_no_failure_and_says_what_it_costs(self):
        import sfx
        line = sfx._ffmpeg_line('/opt/bin/ffmpeg', ['libvorbis'])
        self.assertIn('libvorbis', line)
        self.assertIn('no Ogg', line)
        self.assertIn('ffmpeg-full', line)

    def test_a_complete_one_is_ok(self):
        import sfx
        self.assertEqual(sfx._ffmpeg_line('/opt/bin/ffmpeg', []), 'FFmpeg: OK (/opt/bin/ffmpeg)')


if __name__ == '__main__':
    unittest.main()
