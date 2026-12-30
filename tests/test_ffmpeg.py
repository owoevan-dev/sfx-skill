"""Finding FFmpeg without music-production (ffmpeg.py): --ffmpeg, the environment, music-production's configuration,
then the PATH's folders in their order; a named FFmpeg that is missing is an error, not a fall-through. A file put in the
working folder is not found unless the PATH names that folder."""
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

import helpers
from sfxlib import ffmpeg

MANAGERS = ffmpeg._managers


def program(folder, ending='.bat'):
    """A program called ffmpeg in `folder`: a batch file on Windows, an executable script elsewhere."""
    folder.mkdir(parents=True, exist_ok=True)
    if os.name == 'nt':
        path = folder / f'ffmpeg{ending}'
        path.write_text('@echo off\r\n', encoding='ascii')
    else:
        path = folder / 'ffmpeg'
        path.write_text('#!/bin/sh\n', encoding='ascii')
        path.chmod(0o755)
    return path


class Find(unittest.TestCase):
    def setUp(self):
        self.folder = helpers.scratch(f'ffmpeg_{self._testMethodName}')
        self.exe = self.folder / 'ffmpeg.exe'
        self.exe.write_bytes(b'stand-in')
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        os.environ.pop(ffmpeg.ENV, None)
        nowhere = mock.patch.object(ffmpeg, '_managers', lambda: [])
        nowhere.start()
        self.addCleanup(nowhere.stop)

    def tearDown(self):
        self.env.stop()

    def test_the_order_is_flag_environment_configuration_path(self):
        other = self.folder / 'other.exe'
        other.write_bytes(b'stand-in')
        config = {'ffmpeg': {'path': str(other)}}
        on_path = program(self.folder / 'tools')
        os.environ['PATH'] = str(on_path.parent)
        self.assertEqual(ffmpeg.find(self.exe, config), self.exe)
        os.environ[ffmpeg.ENV] = str(other)
        self.assertEqual(ffmpeg.find(None, None), other)
        del os.environ[ffmpeg.ENV]
        self.assertEqual(ffmpeg.find(None, config), other)
        self.assertEqual(ffmpeg.find(None, None), on_path)
        os.environ['PATH'] = str(self.folder / 'empty')
        self.assertIsNone(ffmpeg.find(None, None))

    def test_a_relative_path_stays_the_program_it_names(self):
        before = os.getcwd()
        os.chdir(self.folder)
        try:
            found = ffmpeg.find(os.path.join('.', 'ffmpeg.exe'))
        finally:
            os.chdir(before)
        self.assertTrue(found.is_absolute())
        self.assertEqual(found, self.exe.resolve())

    def test_a_named_ffmpeg_that_is_missing_is_an_error(self):
        with self.assertRaisesRegex(ffmpeg.FFmpegError, '--ffmpeg'):
            ffmpeg.find(self.folder / 'missing.exe')
        os.environ[ffmpeg.ENV] = str(self.folder / 'missing.exe')
        with self.assertRaisesRegex(ffmpeg.FFmpegError, ffmpeg.ENV):
            ffmpeg.find(None)


class OnThePath(unittest.TestCase):
    """The working folder holds a planted ffmpeg; `tools` holds the one the user put on their PATH."""

    def setUp(self):
        base = helpers.scratch(f'ffmpeg_path_{self._testMethodName}')
        self.here = base / 'here'
        program(self.here)
        self.tools = program(base / 'tools')
        self.before = os.getcwd()
        os.chdir(self.here)
        self.env = mock.patch.dict(os.environ, {}, clear=False)
        self.env.start()
        for name in (ffmpeg.ENV, 'NoDefaultCurrentDirectoryInExePath'):
            os.environ.pop(name, None)
        nowhere = mock.patch.object(ffmpeg, '_managers', lambda: [])
        nowhere.start()
        self.addCleanup(nowhere.stop)

    def tearDown(self):
        self.env.stop()
        os.chdir(self.before)

    def found(self, *entries):
        os.environ['PATH'] = os.pathsep.join(str(e) for e in entries)
        return ffmpeg.find(None, None)

    def test_a_planted_file_in_the_working_folder_is_not_found(self):
        self.assertIsNone(self.found(self.here / 'nothing'))
        self.assertEqual(self.found(self.tools.parent), self.tools)
        os.environ['NoDefaultCurrentDirectoryInExePath'] = '1'
        self.assertIsNone(self.found(self.here / 'nothing'))

    def test_where_a_package_manager_puts_it_comes_after_the_path(self):
        """An app that was open while FFmpeg was installed, or that the desktop started, has a PATH without it."""
        installed = program(self.here.parent / 'managers')
        with mock.patch.object(ffmpeg, '_managers', lambda: [str(installed.parent)]):
            self.assertEqual(self.found(self.here / 'nothing'), installed)
            self.assertEqual(self.found(self.tools.parent), self.tools)

    def test_the_folders_of_package_managers_are_whole_paths(self):
        if os.name != 'nt':
            self.assertTrue(all(os.path.isabs(p) for p in MANAGERS()))
            return
        home = self.here.parent / 'someone [1]'                            # a folder's name is no pattern
        there = [home / 'Microsoft/WinGet/Links', home / 'Microsoft/WinGet/Packages/Gyan.FFmpeg_x/ffmpeg-9.0-full_build/bin', home / 'data/chocolatey/bin']
        for place in (*there, home / 'Microsoft/WinGet/Packages/Other_x/other-1.0/bin'):
            place.mkdir(parents=True)
        os.environ.update(LOCALAPPDATA=str(home), USERPROFILE='', ProgramData=str(home / 'data'))
        self.assertEqual([os.path.realpath(p) for p in MANAGERS()], [os.path.realpath(p) for p in there])

    def test_the_path_is_searched_in_its_order(self):
        self.assertEqual(self.found(self.tools.parent, '.'), self.tools)
        self.assertEqual(self.found('.', self.tools.parent), self.here / self.tools.name)
        self.assertEqual(self.found(self.here, self.tools.parent), self.here / self.tools.name)
        self.assertTrue(self.found('.').is_absolute())

    @unittest.skipIf(os.name != 'nt', 'quoted entries and PATHEXT are a Windows matter')
    def test_a_quoted_entry_and_an_empty_pathext(self):
        self.assertEqual(self.found(f'"{self.tools.parent}"'), self.tools)
        os.environ['PATHEXT'] = ''
        program(self.tools.parent, '.exe')
        self.assertEqual(self.found(self.tools.parent).suffix.lower(), '.exe')

    def test_an_empty_entry_and_an_unset_path_name_no_folder(self):
        self.assertEqual(self.found('', self.tools.parent), self.tools)
        self.assertIsNone(self.found(''))
        del os.environ['PATH']
        self.assertIsNone(ffmpeg.find(None, None))

    @unittest.skipIf(os.name != 'nt', 'endings are a Windows matter')
    def test_the_endings_come_in_the_order_of_pathext(self):
        program(self.tools.parent, '.exe')
        os.environ['PATHEXT'] = '.BAT;.EXE'
        self.assertEqual(self.found(self.tools.parent).suffix.lower(), '.bat')
        os.environ['PATHEXT'] = '.EXE;.BAT'
        self.assertEqual(self.found(self.tools.parent).suffix.lower(), '.exe')
        (self.tools.parent / 'ffmpeg').write_text('no program', encoding='ascii')
        self.assertEqual(self.found(self.tools.parent).suffix.lower(), '.exe')

    @unittest.skipIf(os.name == 'nt', 'every file may be run on Windows')
    def test_a_file_that_may_not_be_run_is_not_found(self):
        self.tools.chmod(0o644)
        self.assertIsNone(self.found(self.tools.parent))

    def test_doctor_does_not_run_a_planted_ffmpeg(self):
        planted = self.here / self.tools.name
        marker = self.here / 'planted_ran.txt'
        if os.name == 'nt':
            planted.write_text('@echo off\r\necho ran> "%~dp0planted_ran.txt"\r\n', encoding='ascii')
        else:
            planted.write_text('#!/bin/sh\necho ran > "$(dirname "$0")/planted_ran.txt"\n', encoding='ascii')
        env = dict(helpers.child_env(), PATH=os.pathsep.join(['', os.path.join(os.environ.get('SystemRoot', ''), 'System32')]), LOCALAPPDATA=str(self.here), ProgramData=str(self.here))
        env['USERPROFILE' if os.name == 'nt' else 'HOME'] = str(self.here)
        env.pop('NoDefaultCurrentDirectoryInExePath', None)
        env.pop(ffmpeg.ENV, None)
        proc = subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), 'doctor'], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', cwd=self.here, env=env, timeout=120)
        self.assertFalse(marker.exists(), proc.stdout + proc.stderr)
        self.assertNotIn(str(planted), proc.stdout)
        if os.name == 'nt' or not any((Path(place) / 'ffmpeg').exists() for place in MANAGERS()):                       # the system's own, elsewhere
            self.assertIn('FFmpeg: not found (needed only for FLAC, Ogg and MP3 exports and for recordings that are not WAV; pass', proc.stdout)         # to play one, too


if __name__ == '__main__':
    unittest.main()
