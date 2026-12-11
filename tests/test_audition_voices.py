"""The audition page with voices (M5 of 0.5): a line's text revealed by each clip's timing table from the moment the audio clock starts it,
"previous, then this" revealing each version by its own table, an earlier clip with no table showing the line whole, and a bank's card
playing a typed line one syllable a letter. The page's own script runs against a stand-in DOM and audio clock (Node), stepped frame by frame."""
import json
import re
import shutil
import subprocess
import unittest

import helpers
from sfxlib import audition, project, render

HARNESS = r"""
// The page's script in a stand-in DOM with a stand-in audio clock: buttons are pressed, the clock moved, the animation frames run.
const fs = require('fs');
const vm = require('vm');
const html = fs.readFileSync(process.argv[2], 'utf8');
const scenario = JSON.parse(process.argv[3]);
let dataText = html.split('<script type="application/json" id="data">')[1].split('</script>')[0];
if (scenario.drop_before_tables) {                // as if the earlier render were from before 0.5: its clips have no table
  const data = JSON.parse(dataText);
  for (const s of data.sounds) for (const v of (s.before ? s.before.variants : [])) delete v.reveal;
  dataText = JSON.stringify(data);
}
const script = html.split('<script>')[1].split('</script>')[0];
const ids = {};
class El {
  constructor(tag) {
    this.tag = tag; this.children = []; this.attrs = {}; this.textContent = ''; this.value = '';
    this.listeners = {}; this.clientWidth = 300; this.clientHeight = 48;
    const set = new Set();
    this.classes = set;
    this.classList = { add: c => set.add(c), remove: c => set.delete(c), toggle: (c, on) => { if (on) set.add(c); else set.delete(c); } };
  }
  setAttribute(k, v) { this.attrs[k] = v; if (k === 'id') ids[v] = this; if (k === 'value') this.value = v; }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  getContext() { return { clearRect() { if (scenario.slow_draw && clock) clock.currentTime += 0.04; }, fillRect() {} }; }    // drawing takes time
  select() {}
}
for (const m of html.split('<script')[0].matchAll(/\sid="([^"]+)"/g)) {
  const e = new El('div');
  e.value = m[1] === 'master' ? '-6' : (m[1] === 'interval' ? '150' : '');
  ids[m[1]] = e;
}
ids['data'] = { textContent: dataText };
const started = [];
const stopped = [];
const timers = [];
let marked = 0;                                     // how many timers were set before the last button was pressed
let sources = 0;
const nodes = [];
const frames = [];
const lit = [];
class Param { constructor() { this.value = 1; } setValueAtTime() {} linearRampToValueAtTime() {} cancelScheduledValues() {} }
class Node { connect() {} disconnect() {} }
let clock = null;
class Clock {
  constructor() { this.currentTime = 0; this.state = 'running'; this.sampleRate = 48000; this.destination = new Node(); clock = this; }
  createGain() { const n = new Node(); n.gain = new Param(); return n; }
  createBiquadFilter() { const n = new Node(); n.frequency = new Param(); return n; }
  createBufferSource() {
    const n = new Node();
    n.id = sources++;
    n.start = when => { n.when = when; started.push({ id: n.id, when: when }); };
    n.stop = () => { n.stopped = true; stopped.push(n.id); };
    nodes.push(n);
    return n;
  }
  decodeAudioData(bytes) {
    const seconds = 0.5;                            // every clip half a second here: the reveal goes by its table, not by the buffer
    return Promise.resolve({ duration: seconds, numberOfChannels: 1, length: seconds * 48000, sampleRate: 48000, getChannelData: () => new Float32Array(16) });
  }
  resume() { return Promise.resolve(); }
}
const writes = [];
const context = { window: { localStorage: { getItem: () => null, setItem: (k, v) => writes.push(String(v)) }, devicePixelRatio: 1, addEventListener() {},
                            AudioContext: Clock },
                  navigator: { languages: ['en'] }, console, setTimeout: f => { timers.push(f); return timers.length; },
                  clearTimeout: k => { timers[k - 1] = null; },
                  atob: s => Buffer.from(s, 'base64').toString('binary'), getComputedStyle: () => ({ getPropertyValue: () => '#000' }),
                  requestAnimationFrame: f => frames.push(f),
                  document: { getElementById: id => ids[id] || null, createElement: t => new El(t), documentElement: {}, execCommand: () => true,
                              querySelectorAll: () => [] } };
vm.createContext(context);
vm.runInContext(script, context);
const plays = [];                                  // each play: the sound, the clip, and whether it is this version's clip
const realPlay = context.play;
context.play = (...args) => { const [s, n, , which] = args; plays.push({ id: s.id, n: n, current: context.clips(s, which) === s.variants }); return realPlay(...args); };
const DATA = JSON.parse(dataText);
const settle = async () => { for (let k = 0; k < 20; k++) await new Promise(r => setImmediate(r)); };
const box = id => ids['d-' + id];
const shown = id => [box(id).children[0].textContent, box(id).children[1].textContent];
const on = key => Boolean(ids[key] && ids[key].classes && ids[key].classes.has('on'));
// moves the clock from `from` to `to` a frame at a time (1/60 s), pressing each button whose moment has come, running each frame's
// callbacks, and keeps what the box shows
async function step(id, from, to, presses) {
  const seen = [];
  const due = (presses || []).slice();
  for (let now = from; now <= to + 1e-9; now += 1 / 60) {
    if (clock) clock.currentTime = now;
    for (const n of nodes) {                         // a source ends when its half second is over or it is stopped, by the audio clock
      if (n.when === undefined || n.over || !(n.stopped || now >= n.when + 0.5 - 1e-9)) continue;
      n.over = true;
      if (typeof n.onended === 'function') n.onended();
    }
    while (due.length && due[0].at <= now + 1e-9) {
      const press = due.shift();
      if (press.timers) {                            // the page's timers run, as a wall clock does while the audio clock is held up
        const upto = press.timers === 'old' ? marked : timers.length;      // 'old': only those set before the last button was pressed
        for (let k = 0; k < upto; k++) { const f = timers[k]; timers[k] = null; if (f) f(); }
        continue;
      }
      marked = timers.length;
      if (press.type) ids['type-' + press.type.id].value = press.type.text;
      ids[press.button].listeners['click'].forEach(f => f());
      await settle();
      if (clock) clock.currentTime = now;
    }
    frames.splice(0).forEach(f => f());
    seen.push([now, ...shown(id)]);
    lit.push([now, on('was-' + id), on('now-' + id)]);
  }
  return seen;
}
(async () => {
  const out = { before_press: {}, sounds: DATA.sounds.map(s => ({ id: s.id, line: s.line || null, bank: s.bank || null,
                                                                    reveal: s.variants.map(v => v.reveal || null),
                                                                    before: s.before ? s.before.variants.map(v => v.reveal || null) : null })) };
  for (const s of DATA.sounds) if (box(s.id)) out.before_press[s.id] = shown(s.id);
  if (scenario.press) {
    const id = scenario.press.id;
    ids[scenario.press.button].listeners['click'].forEach(f => f());
    for (const other of (scenario.press.together || [])) ids[other].listeners['click'].forEach(f => f());     // pressed before the files decode
    await settle();
    out.started = started.map(s => s.when);
    out.seen = await step(id, 0, scenario.press.until, scenario.press.then);
  }
  if (scenario.type) {
    const id = scenario.type.id;
    if (scenario.type.first) {                       // a button pressed before the line is typed (the previous version, say)
      ids[scenario.type.first].listeners['click'].forEach(f => f());
      await settle();
    }
    ids['type-' + id].value = scenario.type.text;
    clock && (clock.currentTime = 0);
    started.length = 0;
    ids['say-' + id].listeners['click'].forEach(f => f());
    if (scenario.type.edit) ids['type-' + id].value = scenario.type.edit;     // typed over while the files decode
    await settle();
    out.started = started.map(s => s.when);
    out.played = context.window.played || null;
    out.seen = await step(id, 0, scenario.type.until, scenario.type.then);
    if (scenario.type.edits) {                       // the feedback edited afterwards: the general box and the first card's note
      ids['general'].value = 'the set is fine';
      ids['general'].listeners['input'].forEach(f => f());
      const note = (function find(node) { if (node.tag === 'textarea') return node; for (const c of node.children || []) { const f = find(c); if (f) return f; } return null; })(ids['cards'].children[0]);
      note.value = 'a little quieter';
      note.listeners['input'].forEach(f => f());
    }
    if (scenario.type.then_language) {
      ids['lang'].value = scenario.type.then_language;
      ids['lang'].listeners['change'].forEach(f => f());
      out.after_language = { input: ids['type-' + id].value, box: shown(id) };
    }
  }
  out.sources = started.map(s => [s.id, s.when]);
  out.stopped = stopped;
  out.feedback = ids['feedback'].value;
  out.writes = writes;
  out.lit = lit;
  out.plays = plays;
  console.log(JSON.stringify(out));
})();
"""


def voices_project(text, pitch=260, rate=6, wordless=False, called=False):
    said = {'type': 'voice', 'voice': 'mira', 'syllables': ['ma', 'ri', 'no']} if wordless else {'type': 'babble', 'voice': 'mira', 'text': text}
    if called:                                         # the line a creature's call, and the bank a line of text: what a sound was before
        return project.validate({
            'schema': 'sound-effects/1', 'title': 'voices page', 'seed': 6, 'variants': 1,
            'voices': {'mira': {'kind': 'human', 'size': 0.75, 'pitch': pitch, 'rate': rate}},
            'sounds': [{'id': 'line', 'category': 'voice', 'variants': 2, 'layers': [{'source': {'type': 'call', 'voice': 'mira', 'call': 'alert'}}]},
                       {'id': 'note', 'category': 'voice', 'layers': [{'source': {'type': 'blips', 'voice': 'mira', 'text': 'Back soon!'}}]},
                       {'id': 'mira_bank', 'category': 'voice', 'layers': [{'source': {'type': 'babble', 'voice': 'mira', 'text': 'Hi!'}}]}]})
    return project.validate({
        'schema': 'sound-effects/1', 'title': 'voices page', 'seed': 6, 'variants': 1,
        'voices': {'mira': {'kind': 'human', 'size': 0.75, 'pitch': pitch, 'rate': rate}},
        'sounds': [{'id': 'line', 'category': 'voice', 'variants': 2, 'vary': {'time_pct': 10}, 'layers': [{'source': said}]},
                   {'id': 'note', 'category': 'voice', 'layers': [{'source': {'type': 'blips', 'voice': 'mira', 'text': 'Back soon!'}}]},
                   {'id': 'mira_bank', 'category': 'voice', 'bank': {'voice': 'mira', 'count': 4}}]})


@unittest.skipUnless(shutil.which('node'), 'no Node')
class ThePageWithVoices(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = helpers.scratch('audition_voices')
        render.render(voices_project('Hello there, traveller!'), cls.folder / 'one', page=False)
        render.render(voices_project('Hello again, traveller?', pitch=300, rate=7), cls.folder / 'two', page=False)
        render.render(voices_project('', wordless=True), cls.folder / 'three', page=False)
        cls.page = audition.build(cls.folder / 'one')
        cls.page_two = audition.build(cls.folder / 'two', previous=cls.folder / 'one')
        cls.page_three = audition.build(cls.folder / 'three', previous=cls.folder / 'one')
        render.render(voices_project('', called=True), cls.folder / 'four', page=False)
        render.render(voices_project('Hello there, traveller!'), cls.folder / 'five', page=False)
        cls.page_five = audition.build(cls.folder / 'five', previous=cls.folder / 'four')
        cls.script = cls.folder / 'harness.js'
        cls.script.write_text(HARNESS, encoding='utf-8')

    def run_page(self, page, scenario):
        result = subprocess.run(['node', str(self.script), str(page), json.dumps(scenario)], capture_output=True, text=True, encoding='utf-8',
                                timeout=120)
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)

    @staticmethod
    def expected(table, frame):
        k = 0
        while k < len(table) and table[k][1] <= frame + 1e-6:                  # a character is due on its frame, in floating point too
            k += 1
        return ''.join(g[0] for g in table[:k]), ''.join(g[0] for g in table[k:])

    def test_a_character_is_due_on_its_frame_in_floating_point_too(self):
        """The clock's seconds times 48,000 can come to a hair under a whole frame (0.04 s is 1919.999... frames): the character due there
        shows then, not a display refresh later."""
        page = (helpers.SCRIPTS / 'sfxlib' / 'audition.py').read_text(encoding='utf-8')
        count = re.search(r'function revealCount\(table, frame\) \{.*?\n\}', page, re.S).group(0)
        result = subprocess.run(['node', '-e', count + '\nconsole.log(revealCount([["a", 0, 960], ["b", 1920, 2880]], (0.36 - 0.32) * 48000));'],
                                capture_output=True, text=True, timeout=60)
        self.assertEqual(result.stdout.strip(), '2', result.stderr)

    def test_a_line_shows_whole_and_a_clip_reveals_it_by_its_table(self):
        page = self.run_page(self.page, {'press': {'id': 'line', 'button': 'v-line-2', 'until': 3.0}})
        sound = next(s for s in page['sounds'] if s['id'] == 'line')
        self.assertEqual(page['before_press']['line'], ['Hello there, traveller!', ''])
        table = sound['reveal'][1]
        self.assertEqual(''.join(g[0] for g in table), 'Hello there, traveller!')
        self.assertEqual(page['started'], [0])
        for now, said, unsaid in page['seen']:                     # at every frame, what the table says up to that moment
            self.assertEqual([said, unsaid], list(self.expected(table, now * 48000)), now)
        self.assertEqual(page['seen'][-1][1:], ['Hello there, traveller!', ''])
        self.assertTrue(any(0 < len(said) < len(table) for _, said, _ in page['seen']))

    def test_blips_reveal_by_their_own_table(self):
        page = self.run_page(self.page, {'press': {'id': 'note', 'button': 'v-note-1', 'until': 1.5}})
        table = next(s for s in page['sounds'] if s['id'] == 'note')['reveal'][0]
        for now, said, unsaid in page['seen']:
            self.assertEqual([said, unsaid], list(self.expected(table, now * 48000)), now)

    def test_previous_then_this_reveals_each_version_by_its_own_table(self):
        page = self.run_page(self.page_two, {'press': {'id': 'line', 'button': 'both-line', 'until': 6.0}})
        sound = next(s for s in page['sounds'] if s['id'] == 'line')
        old, new = sound['before'][0], sound['reveal'][0]
        first, second = sorted(page['started'])
        for now, said, unsaid in page['seen']:
            if now < first:
                continue
            table, at = (old, first) if now < second else (new, second)
            self.assertEqual([said, unsaid], list(self.expected(table, (now - at) * 48000)), now)
        self.assertEqual(page['seen'][-1][1], 'Hello again, traveller?')

    def test_an_earlier_clip_with_no_table_shows_the_line_whole(self):
        page = self.run_page(self.page_two, {'drop_before_tables': True, 'press': {'id': 'line', 'button': 'was-line', 'until': 1.0}})
        for now, said, unsaid in page['seen']:
            self.assertEqual([said, unsaid], ['Hello again, traveller?', ''], now)

    def test_a_clip_with_no_table_pressed_during_a_reveal_shows_the_line_whole(self):
        """This version's clip is revealing its line when the earlier one, which has no table, is pressed: from then on the line shows whole,
        not what the first clip's reveal would show next."""
        page = self.run_page(self.page_two, {'drop_before_tables': True,
                                             'press': {'id': 'line', 'button': 'now-line', 'until': 2.0, 'then': [{'button': 'was-line', 'at': 0.4}]}})
        early = [said for now, said, _ in page['seen'] if now < 0.39]
        self.assertTrue(any(0 < len(s) < len('Hello again, traveller?') for s in early), early)
        for now, said, unsaid in page['seen']:
            if now >= 0.4:
                self.assertEqual([said, unsaid], ['Hello again, traveller?', ''], now)

    def test_a_typed_line_plays_a_syllable_a_letter_with_its_pauses(self):
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'ab, \u201cc\u00bd\u201d.', 'until': 2.0}})
        bank = next(s for s in page['sounds'] if s['id'] == 'mira_bank')['bank']
        rate, pauses = bank['rate'], bank['pauses_s']
        t0 = page['started'][0]
        self.assertEqual(len(page['started']), 3)                  # a, b and c; the comma, the space, the marks, the fraction, the stop silent
        want = [t0, t0 + 1 / rate, t0 + 2 / rate + pauses['pause'] + pauses['space']]
        for got, at in zip(page['started'], want):
            self.assertAlmostEqual(got, at, places=9)
        self.assertEqual(page['seen'][-1][1:], ['ab, \u201cc\u00bd\u201d.', ''])
        self.assertEqual(page['before_press']['mira_bank'], ['', ''])

    def test_a_press_of_the_previous_version_takes_back_the_reveal_of_this_one(self):
        """"previous, then this" is interrupted by a press of the previous version before this one starts: this version's audio is taken
        back, and so is its reveal, which would otherwise put this version's words over the previous one's."""
        page = self.run_page(self.page_two, {'press': {'id': 'line', 'button': 'both-line', 'until': 3.0, 'then': [{'button': 'was-line', 'at': 0.3}]}})
        for now, said, unsaid in page['seen']:
            if now >= 0.3:
                self.assertEqual(said + unsaid, 'Hello there, traveller!', now)

    def test_a_line_that_became_wordless_still_shows_the_previous_version_saying_it(self):
        """The line was babble and is now syllables with no text: its card keeps its box, so "previous, then this" reveals the previous
        version's line by its table, and this version, which says no line, empties the box as it starts."""
        page = self.run_page(self.page_three, {'press': {'id': 'line', 'button': 'both-line', 'until': 3.0}})
        sound = next(s for s in page['sounds'] if s['id'] == 'line')
        self.assertIsNone(sound['line'])
        self.assertEqual(page['before_press'].get('line'), ['', ''])
        old = sound['before'][0]
        first, second = sorted(page['started'])
        for now, said, unsaid in page['seen']:
            if first <= now < second - 1e-9:
                self.assertEqual([said, unsaid], list(self.expected(old, (now - first) * 48000)), now)
            elif now >= second:
                self.assertEqual([said, unsaid], ['', ''], now)
        self.assertTrue(any(said for now, said, _ in page['seen'] if now < second))

    def test_an_earlier_version_that_said_no_line_shows_none(self):
        """The line was a creature's call, rendered by this version, which keeps a table for every line it renders: the call's clip has none
        because it said no line, so it shows none (a render from before 0.5, with no tables at all, shows the line whole)."""
        page = self.run_page(self.page_five, {'press': {'id': 'line', 'button': 'was-line', 'until': 1.0}})
        self.assertEqual(page['before_press']['line'], ['Hello there, traveller!', ''])
        for now, said, unsaid in page['seen']:
            self.assertEqual([said, unsaid], ['', ''], now)
        for made, times in (('sound-effects 0.4.0', False), ('sound-effects 0.5.0', True), ('sound-effects 0.10.2', True), (None, False)):
            self.assertEqual(audition._times_lines({'made_by': made} if made else {}), times, made)     # 0.4.0's clips show the line whole

    def test_a_line_typed_on_a_previous_version_that_was_no_bank_plays_this_bank(self):
        """The bank was a line of text: with the previous version chosen, a typed line is said by this version's bank, a syllable a letter,
        not by the old line's whole clip."""
        page = self.run_page(self.page_five, {'type': {'id': 'mira_bank', 'first': 'was-mira_bank', 'text': 'ABC', 'until': 1.5}})
        typed = [p for p in page['plays'] if p['id'] == 'mira_bank'][1:]          # the first is the previous version's own clip, as pressed
        self.assertEqual(len(typed), 3, page['plays'])
        self.assertTrue(all(p['current'] for p in typed), typed)
        self.assertEqual(page['seen'][-1][1:], ['ABC', ''])                       # revealed by its own table, which its syllables leave alone

    def test_a_bank_that_was_a_line_does_not_keep_the_lines_words(self):
        """The bank was the line 'Hi!': "previous, then this" reveals it, and the bank's own syllable, which says no line, empties the box."""
        page = self.run_page(self.page_five, {'press': {'id': 'mira_bank', 'button': 'both-mira_bank', 'until': 2.5}})
        first, second = sorted(page['started'])
        self.assertTrue(any(said == 'Hi!' for now, said, _ in page['seen'] if now < second), page['seen'][:40])
        for now, said, unsaid in page['seen']:
            if now >= second:
                self.assertEqual([said, unsaid], ['', ''], now)

    def test_a_typed_line_pauses_at_halfwidth_japanese_marks(self):
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'a\uff64b\uff61c', 'until': 3.0}})
        bank = next(s for s in page['sounds'] if s['id'] == 'mira_bank')['bank']
        rate, pause, end = bank['rate'], bank['pauses_s']['pause'], bank['pauses_s']['end']
        t0 = page['started'][0]
        for got, at in zip(page['started'], [t0, t0 + 1 / rate + pause, t0 + 2 / rate + pause + end]):
            self.assertAlmostEqual(got, at, places=9)

    def test_a_typed_line_pauses_at_arabic_and_devanagari_marks_too(self):
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'a\u060cb\u061fc\u0964d', 'until': 3.0}})
        bank = next(s for s in page['sounds'] if s['id'] == 'mira_bank')['bank']
        rate, pause, end = bank['rate'], bank['pauses_s']['pause'], bank['pauses_s']['end']
        t0 = page['started'][0]
        self.assertEqual(len(page['started']), 4)                  # a, b, c and d; the Arabic comma and question mark and the danda wait
        for got, at in zip(page['started'], [t0, t0 + 1 / rate + pause, t0 + 2 / rate + pause + end, t0 + 3 / rate + pause + 2 * end]):
            self.assertAlmostEqual(got, at, places=9)

    def test_a_line_typed_on_the_previous_version_goes_at_its_pace(self):
        page = self.run_page(self.page_two, {'type': {'id': 'mira_bank', 'first': 'was-mira_bank', 'text': 'ab', 'until': 1.0}})
        sound = next(s for s in page['sounds'] if s['id'] == 'mira_bank')
        a, b = page['started']
        self.assertAlmostEqual(b - a, 1 / 6.0, places=6)                     # the earlier render's voice spoke 6 syllables a second, this one 7

    def test_a_reveal_starts_when_its_clip_does_however_long_the_drawing(self):
        page = self.run_page(self.page, {'slow_draw': True, 'press': {'id': 'line', 'button': 'v-line-1', 'until': 2.0}})
        table = next(s for s in page['sounds'] if s['id'] == 'line')['reveal'][0]
        at = page['started'][0]
        for now, said, unsaid in page['seen']:
            self.assertEqual([said, unsaid], list(self.expected(table, (now - at) * 48000)), now)

    def test_the_line_said_is_the_one_typed_when_the_button_was_pressed(self):
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'Hello', 'edit': 'Goodbye', 'until': 2.0}})
        self.assertEqual(len(page['started']), 5)
        self.assertEqual(page['seen'][-1][1:], ['Hello', ''])

    def test_a_language_change_keeps_the_typed_line_and_what_was_said(self):
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'ab, c.', 'until': 2.0, 'then_language': 'ja'}})
        self.assertEqual(page['after_language'], {'input': 'ab, c.', 'box': ['ab, c.', '']})

    def test_this_version_pressed_while_the_files_decode_stops_the_whole_comparison(self):
        """"previous, then this" and then "this version", both pressed before the files decode: the chosen clip plays alone, and the
        comparison's previous clip, due a moment later, neither plays over it nor puts its words in the box."""
        page = self.run_page(self.page_two, {'press': {'id': 'line', 'button': 'both-line', 'together': ['now-line'], 'until': 2.5}})
        table = next(s for s in page['sounds'] if s['id'] == 'line')['reveal'][0]
        chosen = min(when for _, when in page['sources'] if when is not None and when < 0.04)
        for now, said, unsaid in page['seen']:
            self.assertEqual([said, unsaid], list(self.expected(table, (now - chosen) * 48000)), now)
        due = [k for k, when in page['sources'] if when > 0.04]
        self.assertTrue(due and all(k in page['stopped'] for k in due), (page['sources'], page['stopped']))

    def test_a_version_pressed_after_the_comparisons_timers_still_takes_its_clip_back(self):
        """An interruption holds the audio clock while the page's timers run on: the comparison's later clip is still taken back (and its
        words with it) when the previous version is pressed."""
        page = self.run_page(self.page_two, {'press': {'id': 'line', 'button': 'both-line', 'until': 3.0,
                                                       'then': [{'timers': True, 'at': 0.2}, {'button': 'was-line', 'at': 0.3}]}})
        for now, said, unsaid in page['seen']:
            if now >= 0.3:
                self.assertEqual(said + unsaid, 'Hello there, traveller!', now)

    def test_a_new_reading_stops_what_is_left_of_the_last(self):
        """A line typed on the previous version is being said when this version is chosen and another line typed: the syllables still due
        from the first are stopped, not played over the second."""
        page = self.run_page(self.page_two, {'type': {'id': 'mira_bank', 'first': 'was-mira_bank', 'text': 'abcdefgh', 'until': 2.0,
                                                      'then': [{'button': 'now-mira_bank', 'at': 0.3},
                                                               {'button': 'say-mira_bank', 'at': 0.35, 'type': {'id': 'mira_bank', 'text': 'xy'}}]}})
        first = page['sources'][:8]                       # the eight syllables of the first reading, in the order they were scheduled
        late = [k for k, when in first if when > 0.3]
        self.assertTrue(late and all(k in page['stopped'] for k in late), (first, page['stopped']))
        self.assertEqual(page['seen'][-1][1:], ['xy', ''])

    def test_a_version_chosen_during_a_reading_stops_it_and_takes_back_its_words(self):
        """The syllables still due are stopped, and what the box had shown of the line goes with them: no voice says the rest, so the box
        does not keep half of it."""
        page = self.run_page(self.page_two, {'type': {'id': 'mira_bank', 'first': 'was-mira_bank', 'text': 'abcdefgh', 'until': 2.0,
                                                      'then': [{'button': 'now-mira_bank', 'at': 0.3}]}})
        late = [k for k, when in page['sources'][:8] if when > 0.3]
        self.assertTrue(late and all(k in page['stopped'] for k in late), (page['sources'], page['stopped']))
        self.assertTrue(any(0 < len(said) < 8 for now, said, _ in page['seen'] if now < 0.29), page['seen'])
        for now, said, unsaid in page['seen']:
            if now >= 0.3:
                self.assertEqual([said, unsaid], ['', ''], now)

    def test_a_version_chosen_after_a_reading_has_ended_leaves_its_line(self):
        page = self.run_page(self.page_two, {'type': {'id': 'mira_bank', 'text': 'ab', 'until': 1.5,
                                                      'then': [{'button': 'was-mira_bank', 'at': 1.0}]}})
        for now, said, unsaid in page['seen']:
            if now >= 0.5:
                self.assertEqual([said, unsaid], ['ab', ''], now)

    def test_an_empty_line_said_leaves_the_box_empty(self):
        """The box shows the line being said: an empty one said after another leaves it empty, not showing the last."""
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'ab', 'until': 2.0,
                                                  'then': [{'button': 'say-mira_bank', 'at': 1.0, 'type': {'id': 'mira_bank', 'text': ''}}]}})
        self.assertEqual([s[1:] for s in page['seen'] if 0.5 < s[0] < 0.99][0], ['ab', ''])
        for now, said, unsaid in page['seen']:
            if now >= 1.0:
                self.assertEqual([said, unsaid], ['', ''], now)

    def test_a_line_said_again_on_the_same_version_stops_the_first(self):
        """"say it" pressed twice with no version chosen between: the first reading's syllables still due are stopped, and from the second
        press the box shows the new line from its start, none of it said until its first syllable."""
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'abcdefgh', 'until': 2.0,
                                                  'then': [{'button': 'say-mira_bank', 'at': 0.3, 'type': {'id': 'mira_bank', 'text': 'xy'}}]}})
        late = [k for k, when in page['sources'][:8] if when > 0.3]
        self.assertTrue(late and all(k in page['stopped'] for k in late), (page['sources'], page['stopped']))
        start = page['sources'][8][1]                     # the second reading's first syllable
        between = [s[1:] for s in page['seen'] if 0.3 <= s[0] < start - 1e-9]
        self.assertTrue(between and all(b == ['', 'xy'] for b in between), (start, between))
        self.assertEqual(page['seen'][-1][1:], ['xy', ''])

    def test_previous_then_this_pressed_again_after_it_ends_is_not_relit_by_the_first(self):
        """"previous, then this" has ended by the audio clock when it is pressed again, and the first comparison's timers, late as a busy
        page's can be, run during the second: the previous version stays lit while its clip plays."""
        page = self.run_page(self.page_two, {'press': {'id': 'line', 'button': 'both-line', 'until': 2.0,
                                                       'then': [{'button': 'both-line', 'at': 1.5}, {'timers': 'old', 'at': 1.6}]}})
        first_two = [k for k, _ in page['sources'][:2]]
        self.assertFalse([k for k in first_two if k in page['stopped']], page['stopped'])     # it ended by itself, not taken back
        replay = sorted(when for _, when in page['sources'][2:4])
        lit = [(now, was, this) for now, was, this in page['lit'] if 1.5 <= now < replay[0] + 0.5 - 1e-9]
        self.assertTrue(lit and all([was, this] == [True, False] for _, was, this in lit), lit)

    def test_the_typed_line_and_the_reveal_stay_out_of_the_feedback(self):
        """What is kept and what the feedback says are the same whatever line was typed and said: the line is in neither, in any form
        (its words, its letters one by one, its table)."""
        page = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': 'Secret plans, kept.', 'until': 4.0, 'edits': True}})
        none = self.run_page(self.page, {'type': {'id': 'mira_bank', 'text': '', 'until': 4.0, 'edits': True}})
        self.assertEqual(len(page['started']), 15)                          # it was said: a syllable a letter
        self.assertTrue(page['writes'])
        self.assertEqual(page['writes'], none['writes'])
        self.assertEqual(page['feedback'], none['feedback'])
        text = self.page.read_text(encoding='utf-8')
        self.assertIn("'type_line'", (helpers.SCRIPTS / 'sfxlib' / 'page_text.py').read_text(encoding='utf-8'))
        script = text.split('<script>')[1].split('</script>')[0]
        feedback = script[script.index('function showFeedback()'):script.index('// Music to hear')]
        self.assertNotIn('type-', feedback)
        self.assertNotIn('reveal', feedback)


if __name__ == '__main__':
    unittest.main()
