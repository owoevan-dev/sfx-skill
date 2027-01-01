"""A run that says it needs a tool (SFX_TEST_REQUIRE, as CI sets it) fails without it, so that the tests using the tool
cannot pass by being skipped. And no run fetches anything."""
import shutil
import subprocess
import sys
import unittest
import urllib.error
from pathlib import Path

import helpers
from sfxlib import fsd50k


class RequiredTools(unittest.TestCase):
    def test_every_required_tool_is_there(self):
        found = {'ffmpeg': helpers.ffmpeg_or_none, 'godot': helpers.godot_or_none, 'node': lambda: shutil.which('node')}
        for name in sorted(helpers.REQUIRED):
            self.assertIn(name, found, f'unknown tool {name}')
            self.assertTrue(found[name](), f'{name} is required for this run and was not found')


class ThisComputer(unittest.TestCase):
    def test_no_test_reaches_past_it(self):
        """What the program asks for elsewhere is refused by a proxy that is not there (helpers), in this process and in one that a test starts."""
        with self.assertRaises(urllib.error.URLError) as caught:
            fsd50k._urlopen('https://example.invalid/pack.zip', {})
        self.assertIsInstance(caught.exception.reason, ConnectionRefusedError)       # not for want of such a name
        code = "from sfxlib import fsd50k\ntry: fsd50k._urlopen('https://example.invalid/pack.zip', {})\nexcept OSError as error: print(type(error.reason).__name__)"
        run = subprocess.run([sys.executable, '-c', code], cwd=helpers.SCRIPTS, env=helpers.child_env(), capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual(run.stdout.strip(), 'ConnectionRefusedError', run.stderr)

    def test_a_command_that_fetches_nothing_brings_in_nothing_that_speaks_to_a_network(self):
        """They were a seventh of the second in which every command starts."""
        code = "import sys, sfx\nsfx.build_parser()\nprint(*sorted({'http.client', 'ssl', 'urllib.request'} & set(sys.modules)))"
        run = subprocess.run([sys.executable, '-c', code], cwd=helpers.SCRIPTS, env=helpers.child_env(), capture_output=True, text=True, encoding='utf-8', errors='replace')
        self.assertEqual((run.returncode, run.stdout.strip()), (0, ''), run.stderr)


class TheProjectCIRenders(unittest.TestCase):
    def test_it_raises_no_flag(self):
        """CI fails on any flag in this project, and only CI runs it, so a new flag could otherwise first fail there."""
        tool = Path(__file__).resolve().parents[1] / 'tools' / 'ci_render.py'
        run = subprocess.run([sys.executable, str(tool), str(helpers.scratch('ci_render') / 'render')], capture_output=True,
                             text=True, encoding='utf-8', errors='replace')
        self.assertEqual(run.returncode, 0, run.stdout + run.stderr)


if __name__ == '__main__':
    unittest.main()
