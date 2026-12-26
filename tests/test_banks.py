"""A bank of syllables (a sound's `bank`): a voice's dialect, one syllable a variant, each a beat long; levelled alike in both modes; listed
by the export with its pace and pauses; and played in Godot by the guide's own script, one syllable a letter."""
import json
import re
import shutil
import subprocess
import unittest

import numpy as np

import helpers
from helpers import godot_or_none
from sfxlib import babble, export, loudness, project, render, variants, voice, wav

RATE = 48000
VOICES = {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 290, 'rate': 7}}


def proj(sounds, voices=None, **extra):
    return project.validate(dict({'schema': 'sound-effects/1', 'title': 'banks', 'seed': 4, 'variants': 4,
                                  'voices': voices if voices is not None else VOICES, 'sounds': sounds}, **extra))


def bank(sid='mira_bank', **spec):
    return {'id': sid, 'category': 'voice', 'bank': dict({'voice': 'mira'}, **spec)}


def problems(*a, **k):
    try:
        proj(*a, **k)
    except project.ProjectError as error:
        return '\n'.join(error.errors)
    return ''


class WhatABankHolds(unittest.TestCase):
    def test_its_dialects_syllables_one_a_variant_each_a_beat_long(self):
        p = proj([bank(count=12)])
        sound = p['sounds'][0]
        syllables = babble.dialect_syllables(None, 'default')
        self.assertEqual(sound['variants'], 12)
        moved = voice.settings(VOICES['mira'])
        for v in range(12):
            layer = variants.spec_for(sound, p['seed'], v)[0]['layers'][0]
            self.assertEqual([i['syllable'] for i in layer['source']['items']], [syllables[v]])
            self.assertAlmostEqual(layer['length'], 1 / moved['rate'] + voice.RELEASE_S, places=5)
            self.assertLessEqual(abs(layer['source']['items'][0]['note']), moved['range'] / 4 + 1e-9)
        self.assertEqual(proj([bank()])['sounds'][0]['variants'], len(syllables))          # all of them unless given
        tiny = proj([bank(count=10)], dialects={'two': {'syllables': 4}}, voices={'mira': {'dialect': 'two'}})['sounds'][0]
        said = [variants.spec_for(tiny, 4, v)[0]['layers'][0]['source']['items'][0]['syllable'] for v in range(10)]
        self.assertEqual(said[:4] * 2 + said[:2], said)                                       # round again past the dialect's end

    def test_a_bank_in_the_default_dialect_holds_twelve_and_a_larger_one_repeats_them(self):
        """The default dialect holds 12 syllables, so a bank with no count has 12 variants; one asking for 24 goes round them twice, each
        syllable two variants apart by 12 (so Godot's randomizer, avoiding the variant just played, may still repeat a syllable)."""
        plain = proj([bank()], voices={'mira': {}})['sounds'][0]
        self.assertEqual(plain['variants'], 12)
        big = proj([bank(count=24)], voices={'mira': {}})['sounds'][0]
        self.assertEqual(big['variants'], 24)
        said = [variants.spec_for(big, 4, v)[0]['layers'][0]['source']['items'][0]['syllable'] for v in range(24)]
        self.assertEqual(said[:12] * 2, said)
        self.assertEqual(said[:12], babble.dialect_syllables(None, 'default'))
        folder = helpers.scratch('bank_twenty_four')
        render.render(proj([bank(count=24)], voices={'mira': {}}), folder / 'r', page=False)
        manifest = export.export(folder / 'r', folder / 'godot', target='godot')
        self.assertEqual(manifest['sounds'][0]['bank']['syllables'], said)
        tres = (folder / 'godot' / 'sfx' / 'mira_bank.tres').read_text(encoding='utf-8')
        self.assertIn('streams_count = 24', tres)
        paths = {rid: path for path, rid in re.findall(r'\[ext_resource type="AudioStreamWAV" path="([^"]+)" id="([^"]+)"\]', tres)}
        slots = {int(k): paths.get(rid) for k, rid in re.findall(r'^stream_(\d+)/stream = ExtResource\("([^"]+)"\)$', tres, re.M)}
        self.assertEqual(slots, {k: f'res://sfx/mira_bank_{k + 1:02d}.wav' for k in range(24)})     # every slot holds its own file
        for k in range(24):
            self.assertTrue((folder / 'godot' / 'sfx' / f'mira_bank_{k + 1:02d}.wav').is_file(), k)

    def test_an_emotion_moves_the_bank_and_sets_its_trim(self):
        happy = proj([bank(emotion='happy', count=3)])['sounds'][0]
        self.assertGreater(happy['bank']['settings']['pitch'], voice.settings(VOICES['mira'])['pitch'])
        self.assertEqual(happy['trim_db'], babble.EMOTIONS['happy']['trim_db'])
        self.assertEqual(proj([dict(bank(emotion='happy', count=3), trim_db=-2)])['sounds'][0]['trim_db'], -2)

    def test_its_record_names_its_pace_and_its_emotions_pauses(self):
        folder = helpers.scratch('bank_record')
        render.render(proj([bank(count=2, emotion='sad')]), folder / 'r', page=False)
        record = json.loads((folder / 'r' / 'resolved.json').read_text(encoding='utf-8'))['sounds'][0]['bank']
        moved = babble.with_emotion(voice.settings(VOICES['mira']), 'sad')
        self.assertAlmostEqual(record['rate'], moved['rate'], places=3)
        self.assertAlmostEqual(record['pitch_hz'], moved['pitch'], places=1)
        factor = babble.EMOTIONS['sad']['pause']
        for name, length in (('space', babble.GAP), ('pause', babble.PAUSE * factor), ('end', babble.END * factor)):
            self.assertAlmostEqual(record['pauses_s'][name], length / moved['rate'], places=3, msg=name)

    def test_what_a_bank_may_be(self):
        self.assertIn('at most 64', problems([bank(count=65)]).replace('1 to 64', 'at most 64'))
        self.assertIn("'zork' is not a voice", problems([bank(voice='zork')]))
        self.assertIn('emotion', problems([bank(emotion='bored')]))
        self.assertIn('give bank.count', problems([dict(bank(), variants=3)]))
        looped = problems([dict(bank(), use='loop', loop={'seconds': 4})])
        self.assertIn('a bank is short syllables', looped)
        self.assertNotIn('layers[0]', looped)                                       # no path the project does not hold
        self.assertIn("give one of 'recipe'", problems([dict(bank(), layers=[])]))
        self.assertIn('size', problems([bank(size=2)]))
        self.assertIn('wisper', problems([bank()], voices={'mira': {'kind': 'wisper'}}))      # the voice's own check, not a crash
        self.assertIn('size', problems([bank()], voices={'mira': {'kind': 'critter', 'size': 0}}))
        self.assertEqual(problems([dict(bank(count=8), vary={'pitch_cents': 50})]), '')
        listed = problems([bank()], voices={'mira': {'dialect': 'two'}}, dialects={'two': {'syllables': ['ma', 'ta']}})
        self.assertIn('dialects.two.syllables', listed)                         # a voice layer's list where the dialect takes a count: said, no crash
        for wrong in ({'consonants': 5}, {'vowels': 5}, {'consonants': [1, 2]}, {'consonants': []}, {'vowels': ''}):
            self.assertIn('dialects.two', problems([bank()], voices={'mira': {'dialect': 'two'}}, dialects={'two': wrong}))


class LevelledAlike(unittest.TestCase):
    def test_within_one_lu_in_both_modes(self):
        """A bank's final masters lie within 1 LU of each other (brief loudness), in match mode and in peak mode."""
        folder = helpers.scratch('bank_levels')
        others = [{'id': 'tick', 'category': 'ui', 'layers': [{'source': {'type': 'osc', 'wave': 'sine'}, 'length': 0.1, 'pitch': 880}]}]
        for mode in ('match', 'peak'):
            p = proj([bank(count=16)] + others, level={'mode': mode})
            render.render(p, folder / mode, page=False)
            resolved = json.loads((folder / mode / 'resolved.json').read_text(encoding='utf-8'))
            levels = [loudness.brief(wav.read(folder / mode / v['file'])[0]) for v in resolved['sounds'][0]['variants']]
            self.assertLess(max(levels) - min(levels), 1.0, (mode, levels))


class InAGame(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = helpers.scratch('bank_export')
        line = {'id': 'greeting', 'category': 'voice', 'layers': [{'source': {'type': 'babble', 'voice': 'mira', 'text': 'Hello, cafe\u0301 \u4f60\u597d!'}}]}
        render.render(proj([bank(count=12), line]), cls.folder / 'r', page=False)
        cls.manifest = export.export(cls.folder / 'r', cls.folder / 'godot', target='godot')
        plain = proj([bank('plain_bank', voice='plain')], voices={'plain': {}})              # a neutral bank of a voice given only its name
        render.render(plain, cls.folder / 'plain', page=False)
        cls.plain = export.export(cls.folder / 'plain', cls.folder / 'plain_godot', target='godot')['sounds'][0]['bank']

    def test_the_export_names_its_pace_and_pauses(self):
        entry = self.manifest['sounds'][0]
        moved = voice.settings(VOICES['mira'])
        self.assertEqual(entry['bank']['count'], 12)
        self.assertEqual(entry['bank']['syllables'], babble.dialect_syllables(None, 'default')[:12])
        self.assertAlmostEqual(entry['bank']['rate'], moved['rate'])
        self.assertAlmostEqual(entry['bank']['pauses_s']['end'], babble.END / moved['rate'], places=3)
        self.assertEqual(entry['engine'].get('tres') or 'sfx/mira_bank.tres', 'sfx/mira_bank.tres')
        self.assertTrue((self.folder / 'godot' / 'sfx' / 'mira_bank.tres').is_file())

    def test_a_bank_of_one_syllable_gets_its_randomizer_too(self):
        folder = helpers.scratch('bank_one')
        render.render(proj([bank('solo', count=1)]), folder / 'r', page=False)
        manifest = export.export(folder / 'r', folder / 'godot', target='godot')
        self.assertTrue((folder / 'godot' / 'sfx' / 'solo.tres').is_file(), manifest['sounds'][0]['engine'])

    @unittest.skipUnless(godot_or_none(), 'no Godot (SFX_TEST_GODOT, or work/godot/bin)')
    def test_godot_plays_it_one_syllable_a_letter_with_the_guides_script(self):
        """The guide's GDScript, as written in references/voices.md: a player as the guide makes it holds what a neutral bank of a voice given
        only its name exports; given its bank's own pace and pauses from the manifest, the randomizer holds every syllable, and a line of two
        letters starts two syllables a beat of the bank's rate apart, a space and a comma waiting the manifest's time."""
        guide = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md').read_text(encoding='utf-8')
        script = next(s for s in re.findall(r'```gdscript\n(.*?)```', guide, re.S) if 'syllable_played' in s)
        proj_dir = self.folder / 'godot_project'
        shutil.copytree(self.folder / 'godot' / 'sfx', proj_dir / 'sfx')
        (proj_dir / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="bank test"\n', encoding='utf-8')
        (proj_dir / 'bank_speaker.gd').write_text(script, encoding='utf-8')
        rate = self.manifest['sounds'][0]['bank']['rate']
        pauses = self.manifest['sounds'][0]['bank']['pauses_s']
        (proj_dir / 'check.gd').write_text(
            'extends SceneTree\n\nvar times := []\n\nfunc _initialize() -> void:\n'
            '\tvar fresh = load("res://bank_speaker.gd").new()\n'                     # as the guide makes it, before a game sets it
            '\tprint("DEFAULTS ", fresh.rate, " ", fresh.pauses["space"], " ", fresh.pauses["pause"], " ", fresh.pauses["end"])\n'
            '\tfresh._player.free()\n\tfresh.free()\n'
            '\tvar speaker = load("res://bank_speaker.gd").new()\n'
            '\tspeaker.bank = load("res://sfx/mira_bank.tres")\n'
            f'\tspeaker.rate = {rate}\n'
            f'\tspeaker.pauses = {{"space": {pauses["space"]}, "pause": {pauses["pause"]}, "end": {pauses["end"]}}}\n'
            '\tspeaker.syllable_played.connect(func(i): times.append(Time.get_ticks_usec()))\n'
            '\troot.add_child(speaker)\n'
            '\tprint("BANK ", speaker.bank.streams_count)\n'
            '\tfor k in 30:\n\t\tawait process_frame\n'               # a few frames first: the first ones are long, and a timer counts them
            '\tawait speaker.say("ab")\n'                               # and a line first, as a game has said one before: its first timers too
            '\ttimes.clear()\n'
            '\tawait speaker.say("\u201cHi\u201d\\r\\nGo\uff12")\n'
            '\tprint("PLAYED ", times.size(), " ", (times[1] - times[0]) / 1000000.0, " ", (times[2] - times[1]) / 1000000.0, " ", '
            '(times[3] - times[2]) / 1000000.0, " ", (times[4] - times[3]) / 1000000.0)\n'
            '\ttimes.clear()\n'
            '\tawait speaker.say("_")\n'
            '\tprint("UNDERSCORE ", times.size())\n'
            '\ttimes.clear()\n'
            '\tawait speaker.say("e\\u0301\\u0e01\\u0e48")\n'                 # an accent and a Thai tone mark combine with their letters
            '\tprint("MARKS ", times.size())\n'
            '\ttimes.clear()\n'
            '\tawait speaker.say("1\\u00a0k")\n'                                 # a no-break space waits as a space
            '\tprint("NBSP ", times.size(), " ", (times[1] - times[0]) / 1000000.0)\n'
            '\ttimes.clear()\n'
            '\tawait speaker.say("a\\u060cb")\n'                                 # an Arabic comma waits as a comma
            '\tprint("ARABIC ", times.size(), " ", (times[1] - times[0]) / 1000000.0)\n'
            '\ttimes.clear()\n'
            '\tspeaker.say.call("HELLO")\n'                                     # a line under way, not awaited, when the next comes
            '\tawait create_timer(0.2).timeout\n'
            '\tvar before := times.size()\n'
            '\tawait speaker.say("OK")\n'
            '\tawait create_timer(1.0).timeout\n'
            '\tprint("ADVANCE ", before, " ", times.size())\n'
            '\tspeaker.say.call("HELLO")\n'
            '\tawait create_timer(0.03).timeout\n'
            '\tawait speaker.say("")\n'                                         # an empty line, the next, during a syllable
            '\tprint("EMPTY ", speaker._player.playing)\n'
            '\tquit()\n', encoding='utf-8')
        godot = str(godot_or_none())
        helpers.godot_import(godot, proj_dir)
        beat, space = 1 / rate, 1 / rate + pauses['space']
        waits = [('PLAYED', 1, beat, 0.02), ('PLAYED', 2, space, 0.03), ('PLAYED', 3, beat, 0.02), ('PLAYED', 4, beat, 0.02),
                 ('NBSP', 1, space, 0.03), ('ARABIC', 1, beat + pauses['pause'], 0.03)]        # a Windows line break waits as one space
        for _ in range(3):                             # a run on time, of three: a busy machine holds a frame back while the clock runs on
            result = subprocess.run([godot, '--headless', '--path', str(proj_dir), '--script', 'res://check.gd'], capture_output=True, text=True,
                                    timeout=300, env=helpers.child_env())
            lines = {l.split()[0]: l.split()[1:] for l in result.stdout.splitlines()
                     if l.startswith(('DEFAULTS', 'BANK', 'PLAYED', 'UNDERSCORE', 'MARKS', 'NBSP', 'ARABIC', 'ADVANCE', 'EMPTY'))}
            if all(line in lines and abs(float(lines[line][k]) - wait) <= within for line, k, wait, within in waits):
                break
        fresh = [float(x) for x in lines.get('DEFAULTS', [])]
        want = [self.plain['rate']] + [self.plain['pauses_s'][k] for k in ('space', 'pause', 'end')]
        self.assertEqual(len(fresh), 4, result.stdout + result.stderr)
        for got, wanted in zip(fresh, want):
            self.assertAlmostEqual(got, wanted, places=6, msg=(fresh, want))
        self.assertEqual(lines.get('BANK'), ['12'], result.stdout + result.stderr)
        self.assertEqual(lines['PLAYED'][0], '5', result.stdout + result.stderr)              # H, i, G, o and a full-width 2; the marks silent
        self.assertEqual(lines['UNDERSCORE'], ['0'], result.stdout)                                # an underscore is no letter
        self.assertEqual(lines['MARKS'], ['2'], result.stdout)
        self.assertEqual(lines['NBSP'][0], '2', result.stdout)
        self.assertEqual(lines['ARABIC'][0], '2', result.stdout)
        for line, k, wait, within in waits:
            self.assertAlmostEqual(float(lines[line][k]), wait, delta=within, msg=(line, k))
        before, after = map(int, lines['ADVANCE'])
        self.assertTrue(0 < before < 5, lines['ADVANCE'])
        self.assertEqual(after, before + 2, lines['ADVANCE'])                                  # the rest of HELLO is not said over OK
        self.assertEqual(lines['EMPTY'], ['false'], result.stdout)                             # the syllable under way stops too

    @unittest.skipUnless(godot_or_none(), 'no Godot (SFX_TEST_GODOT, or work/godot/bin)')
    def test_godot_reveals_a_timed_line_with_the_guides_script(self):
        """The guide's node for a timed line, as written in references/voices.md: at each frame the label shows what the timing file says up to
        the furthest the playback has come (within 50 ms), never fewer characters than the frame before, and the whole line once the file has
        ended. Between two mixes the position can step back a little; here it goes back to the start, and the label keeps what it showed."""
        guide = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md').read_text(encoding='utf-8')
        script = next(s for s in re.findall(r'```gdscript\n(.*?)```', guide, re.S) if 'timing' in s and 'syllable_played' not in s)
        proj_dir = self.folder / 'godot_line'
        shutil.copytree(self.folder / 'godot' / 'sfx', proj_dir / 'sfx')
        (proj_dir / 'project.godot').write_text('config_version=5\n\n[application]\n\nconfig/name="line test"\n', encoding='utf-8')
        (proj_dir / 'timed_line.gd').write_text(script, encoding='utf-8')
        (proj_dir / 'check.gd').write_text(
            'extends SceneTree\n\nfunc _initialize() -> void:\n'
            '\tvar node = load("res://timed_line.gd").new()\n'
            '\tvar player := AudioStreamPlayer.new()\n'
            '\tplayer.stream = load("res://sfx/greeting_01.wav")\n'
            '\tvar label := Label.new()\n'
            '\troot.add_child(player)\n\troot.add_child(label)\n'
            '\tnode.player = player\n\tnode.label = label\n'
            '\tnode.timing = "res://sfx/greeting_01.wav.timing.json"\n'
            '\troot.add_child(node)\n'
            '\tfor k in 30:\n\t\tawait process_frame\n'
            '\tnode.say()\n'
            '\tfor k in 2000:\n'
            '\t\tawait process_frame\n'
            '\t\tprint("AT ", player.get_playback_position() + AudioServer.get_time_since_last_mix(), " ", label.visible_characters, " ", player.playing)\n'
            '\t\tif not player.playing and k > 5:\n\t\t\tbreak\n'
            '\tawait process_frame\n'
            '\tprint("END ", label.visible_characters, " ", label.get_total_character_count(), " ", label.text.length())\n'
            '\tnode.say()\n'
            '\tprint("AGAIN ", label.visible_characters)\n'
            '\tfor k in 2000:\n'
            '\t\tawait process_frame\n'
            '\t\tif label.visible_characters >= 3:\n\t\t\tbreak\n'
            '\tvar reached: int = label.visible_characters\n'
            '\tplayer.seek(0.0)\n'
            '\tnode._process(0.0)\n'
            '\tprint("BACK ", reached, " ", label.visible_characters, " ", player.playing, " ", player.get_playback_position())\n'
            '\tquit()\n', encoding='utf-8')
        godot = str(godot_or_none())
        helpers.godot_import(godot, proj_dir)
        result = subprocess.run([godot, '--headless', '--path', str(proj_dir), '--script', 'res://check.gd'], capture_output=True, text=True,
                                timeout=300, env=helpers.child_env())
        table = json.loads((self.folder / 'godot' / 'sfx' / 'greeting_01.wav.timing.json').read_text(encoding='utf-8'))['graphemes']

        def shown(seconds):
            count = 0
            for g in table:
                if g['start'] > seconds * 48000:
                    break
                count = g['cp'][1]
            return count
        samples = [l.split()[1:] for l in result.stdout.splitlines() if l.startswith('AT ')]
        playing = [(float(at), int(n)) for at, n, on in samples if on == 'true']
        self.assertGreater(len(playing), 20, result.stdout[-2000:] + result.stderr[-2000:])
        # the label was set at a moment between the last frame's reading and this one's; the position (playback and time since the last mix) can
        # step back by a mix when the audio thread is held up (a loaded machine), so a few frames may stray, never by more than 0.3 s
        furthest, strays = 0.0, []
        for at, n in playing:
            low, furthest = furthest, max(furthest, at)
            if not shown(low - 0.05) <= n <= shown(furthest + 0.05):
                strays.append((low, furthest, n))
                self.assertTrue(shown(low - 0.3) <= n <= shown(furthest + 0.3), (low, furthest, n, shown(at)))
        self.assertEqual([n for _, n in playing], sorted(n for _, n in playing))                 # no character is taken back
        self.assertLessEqual(len(strays), max(2, len(playing) // 20), strays)
        self.assertTrue(any(0 < n < len(table) for _, n in playing))
        end = next(l.split()[1:] for l in result.stdout.splitlines() if l.startswith('END '))
        self.assertEqual(end[0], '-1')                                  # the whole line once the file has ended
        self.assertIn('AGAIN 0\n', result.stdout)                       # the next line begins with nothing shown
        reached, after, on, at = next(l.split()[1:] for l in result.stdout.splitlines() if l.startswith('BACK '))
        self.assertGreaterEqual(int(reached), 3)
        self.assertEqual(on, 'true')
        self.assertLess(shown(float(at)), int(reached), 'the position went back')
        self.assertEqual(after, reached)

    @unittest.skipUnless(shutil.which('node'), 'no Node')
    def test_the_guides_javascript_plays_letters_and_digits_only(self):
        guide = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md').read_text(encoding='utf-8')
        code = re.search(r'```js\n(.*?)```', guide, re.S).group(1)
        runner = self.folder / 'say.mjs'
        runner.write_text(code + '''
const started = [], delays = [];
globalThis.setTimeout = (done, ms) => { delays.push(Math.round(ms)); done(); return 0; };       // each wait the player asks for
const context = { destination: {}, createBufferSource: () => ({ connect() {}, start() { started.push(delays.length); } }) };
const shown = [];
await say(context, [{}, {}, {}], 50, { space: 0.01, pause: 0.02, end: 0.03 }, '\u201cHi\u201d\\r\\nGo \uff142. e\\u0301\u00bd\\u00a0k', s => shown.push(s));
console.log(JSON.stringify({ played: started.length, last: shown[shown.length - 1], delays: delays }));
''', encoding='utf-8')
        result = subprocess.run(['node', str(runner)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), {'played': 8, 'last': '\u201cHi\u201d\r\nGo \uff142. e\u0301\u00bd\u00a0k',
                                                     'delays': [20, 20, 10, 20, 20, 10, 20, 20, 30, 10, 20, 10, 20]})
        # one space for a Windows line break; an accent and a fraction say nothing; a no-break space waits as a space

    def test_the_guides_csharp_walks_code_points_as_godot_counts(self):
        """The C# is not run here (no .NET): it must keep to what the guide says of all three players, walking code points as Godot's
        visible_characters counts them, a carriage return silent, letters and decimal digits sounding."""
        guide = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md').read_text(encoding='utf-8')
        code = re.search(r'```csharp\n(.*?)```', guide, re.S).group(1)
        for needed in ('text.EnumerateRunes()', 'Rune.IsLetterOrDigit(r)', 'Rune.IsWhiteSpace(r)', 'c == "\\r" ? 0',
                       'int mine = ++_line;', 'if (mine != _line) return;', '_player.Stop();'):    # a new line stops the one being said
            self.assertIn(needed, code)
        self.assertNotIn('text[i]', code)

    def test_the_guides_gdscript_keeps_to_godot_4_0(self):
        """The guide's GDScript says Godot 4.0 and later: it calls nothing Godot added since, such as String's is_valid_unicode_identifier and
        is_valid_ascii_identifier (4.4), which a Godot 4.3 refuses to parse, so that the node is never made. (The Godot tests run the code on
        the Godot SFX_TEST_GODOT names: here 4.0, 4.3 and 4.7.)"""
        guide = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md').read_text(encoding='utf-8')
        scripts = re.findall(r'```gdscript\n(.*?)```', guide, re.S)
        self.assertEqual(len(scripts), 2)
        for script in scripts:
            for later in ('is_valid_unicode_identifier', 'is_valid_ascii_identifier'):
                self.assertNotIn(later, script)
        self.assertIn('Godot 4.0 and later', guide)

    @unittest.skipUnless(shutil.which('node'), 'no Node')
    def test_every_player_waits_at_the_same_marks(self):
        """The page's player and the guide's three wait at one set of marks: the commas and the sentence ends of Latin, Chinese and Japanese,
        Arabic and Urdu, and Devanagari writing; and the JavaScript, run, waits at the Arabic ones."""
        guide = (helpers.REPO / 'skills' / 'sound-effects' / 'references' / 'voices.md').read_text(encoding='utf-8')
        page = (helpers.SCRIPTS / 'sfxlib' / 'audition.py').read_text(encoding='utf-8')
        gdscript = next(s for s in re.findall(r'```gdscript\n(.*?)```', guide, re.S) if 'syllable_played' in s)
        csharp = re.search(r'```csharp\n(.*?)```', guide, re.S).group(1)
        js = re.search(r'```js\n(.*?)```', guide, re.S).group(1)
        unescape = lambda s: re.sub(r'\\u([0-9a-fA-F]{4})', lambda m: chr(int(m.group(1), 16)), s)
        found = {'page': [re.search(r"const BANK_PAUSE = '([^']*)'", page).group(1), re.search(r"const BANK_END = '([^']*)'", page).group(1)],
                 'gdscript': re.findall(r'elif c in "([^"]*)":', gdscript),
                 'csharp': re.findall(r'"([^"]+)"\.Contains\(c\)', csharp),
                 'js': re.findall(r"if \('([^']*)'\.includes\(c\)\)", js)}
        marks = [',;:、，\u060c\u061b\uff1b\uff1a\uff64', '.!?…。！？\u061f\u06d4\u0964\u0965\uff61\uff0e']
        for player, sets in found.items():
            self.assertEqual([unescape(s) for s in sets], marks, player)
        runner = self.folder / 'say_arabic.mjs'
        runner.write_text(js + '''
const delays = [];
globalThis.setTimeout = (done, ms) => { delays.push(Math.round(ms)); done(); return 0; };
const context = { destination: {}, createBufferSource: () => ({ connect() {}, start() {} }) };
await say(context, [{}, {}], 50, { space: 0.01, pause: 0.02, end: 0.03 }, 'a\\u060cb\\u061fc', () => {});
console.log(JSON.stringify(delays));
''', encoding='utf-8')
        result = subprocess.run(['node', str(runner)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [20, 20, 20, 30, 20])
        advance = self.folder / 'say_advance.mjs'                  # a new line said while the last is under way stops the last
        advance.write_text(js + '''
const queue = [], sources = [];
globalThis.setTimeout = (done) => { queue.push(done); return 0; };
const context = { destination: {}, createBufferSource: () => {
  const source = { stops: 0, onended: null, connect() {}, start() { sources.push(source); }, stop() { source.stops++; } };
  return source;
} };
const turn = () => new Promise((r) => setImmediate(r));
let shown = '';
const first = say(context, [{}, {}], 50, { space: 0.01, pause: 0.02, end: 0.03 }, 'HELLO', (s) => { shown = s; });
queue.shift()(); await turn();
if (sources[0].onended) sources[0].onended();                   // HELLO's H is over by itself, its E still sounding
const second = say(context, [{}, {}], 50, { space: 0.01, pause: 0.02, end: 0.03 }, 'OK', (s) => { shown = s; });
while (queue.length) { queue.shift()(); await turn(); }
await first; await second;
const third = say(context, [{}, {}], 50, { space: 0.01, pause: 0.02, end: 0.03 }, 'HI', (s) => { shown = s; });
await turn();
const fourth = say(context, [{}, {}], 50, { space: 0.01, pause: 0.02, end: 0.03 }, '', (s) => { shown = s; });
while (queue.length) { queue.shift()(); await turn(); }
await third; await fourth;
console.log(JSON.stringify({ shown: shown, stops: sources.map((source) => source.stops) }));
''', encoding='utf-8')
        result = subprocess.run(['node', str(advance)], capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(result.returncode, 0, result.stderr)
        out = json.loads(result.stdout)
        # HELLO's H, over before OK began, and its E; OK's two, both still sounding as HI begins; HI's H. The empty line empties the text.
        self.assertEqual((out['shown'], out['stops']), ('', [0, 1, 1, 1, 1]))


if __name__ == '__main__':
    unittest.main()
