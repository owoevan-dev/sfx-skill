"""The page with an earlier round: which buffer each press plays, the loop that changes version at its spot, the flows, the votes.
Its script runs in Node on a stand-in for the browser's audio, whose clock and timers the test moves."""
import json
import shutil
import subprocess
import unittest

import helpers
from sfxlib import audition, render
from test_rounds import PAD, TONE, BED, proj, sound

HARNESS = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
const dataText = html.split('<script type="application/json" id="data">')[1].split('</script>')[0];
const script = html.split('<script>')[1].split('</script>')[0];
const DATA_ = JSON.parse(dataText);
const ids = {}, all = [], store = new Map(), timers = [], log = [], gains = [];
let timerIds = 0;
const tags = new Map();                       // each clip's own text -> its name, so that what plays can be told
const name = (which, s, v) => which + ':' + s.id + '/' + v.n;
for (const s of DATA_.sounds) {
  for (const v of s.variants) tags.set(v.audio, { tag: name('now', s, v), seconds: v.frames / 48000 });
  for (const v of (s.before ? s.before.variants : [])) tags.set(v.audio, { tag: name('before', s, v), seconds: v.frames / 48000 });
}
class El {
  constructor(tag) {
    this.tag = tag; this.children = []; this.attrs = {}; this.textContent = ''; this.value = ''; this.listeners = {};
    this.clientWidth = 300; this.clientHeight = 48; all.push(this);
    const set = new Set();
    this.classList = { add: c => set.add(c), remove: c => set.delete(c), toggle: (c, on) => { if (on === undefined ? !set.has(c) : on) set.add(c); else set.delete(c); }, has: c => set.has(c) };
  }
  setAttribute(k, v) { this.attrs[k] = v; if (k === 'id') ids[v] = this; if (k === 'value') this.value = v; }
  appendChild(c) { this.children.push(c); return c; }
  replaceChildren(...c) { this.children = c; }
  addEventListener(t, f) { (this.listeners[t] = this.listeners[t] || []).push(f); }
  getContext() { return { clearRect() {}, fillRect() {} }; }
  select() {}
  click() { (this.listeners.click || []).forEach(f => f()); }
}
for (const m of html.split('<script')[0].matchAll(/\sid="([^"]+)"/g)) { const e = new El('div'); e.attrs.id = m[1]; e.value = m[1] === 'master' ? '-6' : (m[1] === 'interval' ? '150' : ''); ids[m[1]] = e; }
ids['data'] = { textContent: dataText };
class Param { constructor(v) { this.value = v === undefined ? 1 : v; this.events = []; } setValueAtTime(v, t) { this.value = v; this.events.push(['set', v, t]); } linearRampToValueAtTime(v, t) { this.value = v; this.events.push(['ramp', v, t]); } cancelScheduledValues() {} }
class Node_ { connect(n) { return n; } disconnect() {} }
let now = 0;
class Context {
  constructor() { this.state = 'running'; this.sampleRate = 48000; this.destination = new Node_(); }
  get currentTime() { return now; }
  resume() { return Promise.resolve(); }
  createGain() { const g = new Node_(); g.gain = new Param(1); gains.push(g.gain); return g; }
  createBiquadFilter() { const f = new Node_(); f.frequency = new Param(0); return f; }
  createBufferSource() {
    const s = new Node_(); s.loop = false;
    s.start = (when, spot) => log.push({ what: 'start', tag: s.buffer.tag, at: Math.round(1000 * ((when || now) - 0)) / 1000, spot: Math.round(1000 * (spot || 0)) / 1000, loop: s.loop });
    s.stop = t => log.push({ what: 'stop', tag: s.buffer.tag, at: Math.round(1000 * (t === undefined ? now : t)) / 1000 });
    return s;
  }
  decodeAudioData(ab) { const b = tags.get(Buffer.from(new Uint8Array(ab)).toString('latin1')); return Promise.resolve({ tag: b.tag, duration: b.seconds, length: b.seconds * 48000, numberOfChannels: 1, getChannelData: () => new Float32Array(10) }); }
}
global.atob = s => s;                         // the clip's own text stands for its bytes
global.document = { getElementById: id => ids[id] || null, createElement: t => new El(t), documentElement: {}, execCommand: () => true, activeElement: null,
                    querySelectorAll: q => (q === '[data-quiet]' ? all.filter(e => e.attrs['data-quiet'] !== undefined && e.tag === 'div') : []) };
const listeners = {};
global.window = { localStorage: { getItem: k => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, String(v)) }, devicePixelRatio: 1,
                  AudioContext: Context, addEventListener: (t, f) => (listeners[t] = listeners[t] || []).push(f) };
global.getComputedStyle = () => ({ getPropertyValue: () => '#000' });
global.setTimeout = (f, ms) => { timerIds += 1; timers.push([now + ms / 1000, f, timerIds]); return timerIds; };
global.clearTimeout = id => { const k = timers.findIndex(x => x[2] === id); if (k >= 0) timers.splice(k, 1); };
Object.defineProperty(globalThis, 'navigator', { value: { languages: ['en'] }, configurable: true, writable: true });
// what the page says back, for the next page open on the same storage
for (const [k, v] of JSON.parse(process.argv[4] || '[]')) store.set(k, v);
(0, eval)(script + '\n;globalThis.page_ = { version, STORE, AGAINST };');
const settle = () => new Promise(r => setImmediate(() => setImmediate(() => setImmediate(() => setImmediate(r)))));
const press = async id => { if (!ids[id]) throw new Error('no element ' + id); ids[id].click(); await settle(); };
const tick = t => { now = t; };
const runTimers = until => { tick(until); for (const [t, f, id] of timers.splice(0).sort((a, b) => a[0] - b[0])) { if (t <= until) f(); else timers.push([t, f, id]); } };
const drain = () => log.splice(0);
const hidden = e => { const up = all.find(p => p.children.includes(e)); return e.classList.has('hide') || (up !== undefined && hidden(up)); };
const button = (words, root) => all.find(e => e.tag === 'button' && e.textContent === words);
const random = list => { let i = 0; Math.random = () => list[i++ % list.length]; };
(async () => {
  const out = {};
  await eval('(async () => {' + process.argv[3] + '})()');
  console.log(JSON.stringify(out));
})().catch(e => { console.error(e.stack); process.exit(1); });
"""


def first():
    return proj(sound('tone', TONE, variants=2), sound('bed', BED, use='loop', loop={'seconds': 1.0}),
                sound('pad', PAD, variants=2), flows=[{'name': 'both', 'sounds': ['tone', 'pad'], 'gap': -0.2}])


def second():
    return proj(sound('tone', dict(TONE, pitch=550.0, length=0.1), variants=2), sound('bed', dict(BED, filter={'type': 'lowpass', 'cutoff': 900}), use='loop', loop={'seconds': 1.0}),
                sound('pad', PAD, variants=2), flows=[{'name': 'both', 'sounds': ['tone', 'pad'], 'gap': -0.2}])


@unittest.skipIf(shutil.which('node') is None, 'node is not installed')
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.folder = helpers.scratch('rounds_page')
        render.render(first(), cls.folder / 'render_1', page=False)
        render.render(second(), cls.folder / 'render_2', previous=cls.folder / 'render_1')
        (cls.folder / 'harness.js').write_text(HARNESS, encoding='utf-8')

    def run_page(self, steps, store=(), page=None):
        proc = subprocess.run(['node', str(self.folder / 'harness.js'), str(page or self.folder / 'render_2' / 'audition.html'), steps, json.dumps(list(store))],
                              capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_each_press_plays_the_version_its_card_is_on(self):
        out = self.run_page("""
          await press('now-tone'); out.now = drain().map(e => e.tag);
          await press('was-tone'); out.was = drain().map(e => e.tag);
          await press('b-tone-2'); out.number = drain().map(e => e.tag);
          await press('was-tone'); out.again = drain().map(e => e.tag);
          random([0.1, 0.9, 0.1, 0.9, 0.1, 0.9, 0.1, 0.9]); button('rapid x8').click(); await settle(); out.rapid = drain().map(e => e.tag);
          await press('now-tone'); drain();
          await press('v-tone-1'); out.new_number = drain().map(e => e.tag);
          out.version = page_.version.tone;
        """)
        self.assertEqual(out['now'], ['now:tone/1'])
        self.assertEqual(out['was'], ['before:tone/1'])
        self.assertEqual(out['number'], ['before:tone/2'])
        self.assertEqual(out['again'], ['before:tone/2'])                   # the number stays
        self.assertEqual(len(out['rapid']), 8)
        self.assertTrue(all(tag.startswith('before:tone/') for tag in out['rapid']), out['rapid'])
        self.assertEqual(out['new_number'], ['now:tone/1'])
        self.assertEqual(out['version'], 'now')

    def test_one_after_the_other_in_order_with_a_gap(self):
        out = self.run_page("""
          await press('v-tone-2'); drain();
          out.seconds = DATA_.sounds.find(s => s.id === 'tone').before.variants[1].frames / 48000;
          await press('both-tone');
          out.first = drain();
          out.lit = [ids['was-tone'].classList.has('on'), ids['now-tone'].classList.has('on')];
          runTimers(0.05 + out.seconds + 0.35 + 0.001);
          out.lit_then = [ids['was-tone'].classList.has('on'), ids['now-tone'].classList.has('on')];
          runTimers(2); out.after = [ids['was-tone'].classList.has('on'), ids['now-tone'].classList.has('on'), page_.version.tone];
        """)
        starts = {e['tag']: e['at'] for e in out['first']}
        self.assertEqual(starts['before:tone/2'], 0.05)
        self.assertAlmostEqual(starts['now:tone/2'], 0.05 + out['seconds'] + 0.35, delta=0.002)
        self.assertEqual(out['lit'], [True, False])
        self.assertEqual(out['lit_then'], [False, True])
        self.assertEqual(out['after'], [False, True, None])

    def test_another_choice_takes_back_what_is_still_to_come_of_one_after_the_other(self):
        out = self.run_page("""
          await press('both-tone'); drain();
          runTimers(0.1); await press('was-tone'); out.chosen = drain().map(e => [e.what, e.tag]);
          const lit = () => [ids['was-tone'].classList.has('on'), ids['now-tone'].classList.has('on')];
          const first = DATA_.sounds.find(s => s.id === 'tone').before.variants[0].frames / 48000;
          runTimers(0.05 + first + 0.35 + 0.001); out.then = lit();                 // when the second half would have come
          runTimers(5); out.lit = lit();
          await press('both-tone'); drain(); await press('both-tone'); out.again = drain().map(e => [e.what, e.tag]);
          runTimers(20); out.after = lit();
        """)
        self.assertEqual(out['chosen'], [['stop', 'now:tone/1'], ['start', 'before:tone/1']])
        self.assertEqual((out['then'], out['lit'], out['after']), ([True, False], [True, False], [True, False]))
        self.assertEqual(out['again'], [['stop', 'now:tone/1'], ['start', 'now:tone/1'], ['start', 'before:tone/1']])

    def test_a_loop_goes_over_at_its_spot_with_a_crossfade(self):
        out = self.run_page("""
          await press('was-bed'); out.start = drain();
          tick(0.4); await press('now-bed'); out.switch = drain();
          out.ramps = gains.map(g => g.events.slice()).filter(e => e.some(x => x[0] === 'ramp'));
          tick(1.7); await press('was-bed'); out.back = drain();
          await press('v-bed-1'); out.number = drain();
          await press('b-bed-1'); out.old_number = drain();                    // a number plays its own version, whatever the card is on
          out.stop_hidden = hidden(button('stop')); button('stop').click(); out.stopped = drain();
        """)
        self.assertEqual([(e['what'], e['tag']) for e in out['number']], [('stop', 'before:bed/1'), ('start', 'now:bed/1')])
        self.assertEqual([(e['what'], e['tag']) for e in out['old_number']], [('stop', 'now:bed/1'), ('start', 'before:bed/1')])
        self.assertFalse(out['stop_hidden'])                                                    # the previous version can be stopped too
        self.assertEqual([(e['what'], e['tag']) for e in out['stopped']], [('stop', 'before:bed/1')])
        self.assertEqual([(e['what'], e['tag'], e['spot'], e['loop']) for e in out['start']], [('start', 'before:bed/1', 0, True)])
        self.assertEqual([(e['what'], e['tag']) for e in out['switch']], [('stop', 'before:bed/1'), ('start', 'now:bed/1')])
        self.assertAlmostEqual(out['switch'][1]['spot'], 0.4, places=3)                        # from the spot it had reached
        self.assertAlmostEqual(out['switch'][0]['at'] - 0.4, 0.06, places=3)                   # the old one ends after its fade
        self.assertEqual([[e[0], e[1], round(e[2], 3)] for ramp in out['ramps'] for e in ramp],
                         [['set', 1, 0.4], ['ramp', 0, 0.43], ['set', 0, 0.4], ['ramp', 1, 0.43]])             # one goes down as the other comes up
        # 0.4 s in, then 1.3 s of the new one: 0.7 s round the loop of 1 s
        self.assertAlmostEqual(out['back'][1]['spot'], 0.7, places=3)

    def test_a_loop_of_another_length_is_gone_round(self):
        folder = helpers.scratch('rounds_page_loops')
        render.render(proj(sound('bed', dict(BED, length=2.0), use='loop', loop={'seconds': 2.0})), folder / 'render_1', page=False)
        render.render(proj(sound('bed', dict(BED, source={'type': 'noise', 'color': 'white'}), use='loop', loop={'seconds': 1.0})),
                      folder / 'render_2', previous=folder / 'render_1')
        out = self.run_page("""
          await press('was-bed'); drain(); tick(1.3); await press('now-bed'); out.switch = drain();
        """, page=folder / 'render_2' / 'audition.html')
        self.assertAlmostEqual(out['switch'][1]['spot'], 0.3, places=3)                        # 1.3 s round a loop of 1 s

    def test_the_numbers_are_those_of_the_version(self):
        folder = helpers.scratch('rounds_page_counts')
        render.render(proj(sound('tone', TONE, variants=4)), folder / 'render_1', page=False)
        render.render(proj(sound('tone', dict(TONE, pitch=550.0), variants=2)), folder / 'render_2', previous=folder / 'render_1')
        out = self.run_page("""
          out.ids = all.filter(e => e.tag === 'button' && /^[vb]-tone-/.test(e.attrs.id || '')).map(e => e.attrs.id);
          await press('was-tone'); drain(); await press('b-tone-4'); out.four = drain().map(e => e.tag);
          await press('now-tone'); out.back = drain().map(e => e.tag);       // variant 4 is not in this version: the first
        """, page=folder / 'render_2' / 'audition.html')
        self.assertEqual(sorted(out['ids']), ['b-tone-1', 'b-tone-2', 'b-tone-3', 'b-tone-4', 'v-tone-1', 'v-tone-2'])
        self.assertEqual(out['four'], ['before:tone/4'])
        self.assertEqual(out['back'], ['now:tone/1'])

    def test_a_flow_plays_each_card_on_its_version_and_none_before_the_one_it_follows(self):
        folder = helpers.scratch('rounds_page_flow')
        flows = [{'name': 'both', 'sounds': ['tone', 'pad'], 'gap': -0.2}]
        render.render(proj(sound('tone', dict(TONE, length=0.05)), sound('pad', PAD), flows=flows), folder / 'render_1', page=False)
        render.render(proj(sound('tone', dict(TONE, length=0.6, pitch=550.0)), sound('pad', PAD), flows=flows), folder / 'render_2', previous=folder / 'render_1')
        out = self.run_page("""
          await press('was-tone'); drain(); tick(0);
          button('flow: both').click(); await settle(); out.mixed = drain();
          await press('now-tone'); drain(); tick(0); button('flow: both').click(); await settle(); out.now = drain();
        """, page=folder / 'render_2' / 'audition.html')
        at = {e['tag'].split('/')[0]: e['at'] for e in out['mixed']}
        self.assertEqual(set(at), {'before:tone', 'now:pad'})
        self.assertGreaterEqual(at['now:pad'], at['before:tone'])                              # 0.2 s before the end of a tone of 0.05 s: not before its start
        self.assertEqual({e['tag'].split('/')[0] for e in out['now']}, {'now:tone', 'now:pad'})

    def test_the_feedback_says_which_two_renders_were_compared(self):
        from sfxlib import rounds
        out = self.run_page("""
          await press('against-tone-better'); await press('against-bed-worse'); await press('against-bed-worse');
          out.feedback = JSON.parse(ids['feedback'].value);
          out.saved = [...store.entries()];
        """)
        fb = out['feedback']
        now, then = rounds.identity(self.folder / 'render_2'), rounds.identity(self.folder / 'render_1')
        self.assertEqual((fb['render'], fb['render_id'], fb['previous_render'], fb['previous_id']), ('render_2', now, 'render_1', then))
        self.assertEqual(fb['sounds']['tone']['against_previous'], 'better')
        self.assertEqual(fb['sounds']['bed']['against_previous'], '')                           # pressed twice: off again
        self.assertNotIn('against_previous', fb['sounds']['pad'])                               # not changed, not asked
        back = self.run_page("out.feedback = JSON.parse(ids['feedback'].value); out.lit = ids['against-tone-better'].classList.has('on');", store=out['saved'])
        self.assertEqual(back['feedback']['sounds']['tone']['against_previous'], 'better')
        self.assertTrue(back['lit'])

    def test_a_vote_is_of_the_two_renders_it_was_cast_on(self):
        folder = helpers.scratch('rounds_page_votes')
        render.render(proj(sound('tone', TONE)), folder / 'a' / 'render_1', page=False)
        render.render(proj(sound('tone', dict(TONE, pitch=300.0))), folder / 'b' / 'render_1', page=False)
        for branch in ('a', 'b'):                                    # the two new renders are the same one, the earlier ones are not
            render.render(proj(sound('tone', dict(TONE, pitch=550.0))), folder / branch / 'now', previous=folder / branch / 'render_1')
        pages = {b: folder / b / 'now' / 'audition.html' for b in ('a', 'b')}
        saved = self.run_page("await press('against-tone-better'); out.saved = [...store.entries()];", page=pages['a'])['saved']
        same = self.run_page("out.v = JSON.parse(ids['feedback'].value).sounds.tone.against_previous;", store=saved, page=pages['a'])
        other = self.run_page("out.v = JSON.parse(ids['feedback'].value).sounds.tone.against_previous;", store=saved, page=pages['b'])
        self.assertEqual((same['v'], other['v']), ('better', ''))

    def test_another_window_sees_the_vote_and_keeps_its_own(self):
        out = self.run_page("""
          await press('against-tone-better');
          const other = value => store.set(page_.STORE, JSON.stringify({ sounds: { bed: { note: 'theirs', [page_.AGAINST]: value } } }));
          other('worse');                                                // another window's vote lands
          listeners.storage.forEach(f => f({ key: page_.STORE }));
          out.votes = JSON.parse(ids['feedback'].value).sounds;
          out.lit = ids['against-bed-worse'].classList.has('on');
          other('same');                                                 // and another, of which this window is not told
          await press('against-tone-better');                            // this window's own after that
          out.after = JSON.parse(ids['feedback'].value).sounds;
          out.saved = JSON.parse(store.get(page_.STORE)).sounds;
          out.field = page_.AGAINST;
        """)
        self.assertEqual((out['votes']['bed']['against_previous'], out['votes']['bed']['note'], out['lit']), ('worse', 'theirs', True))
        self.assertEqual((out['after']['bed']['against_previous'], out['saved']['bed'][out['field']]), ('same', 'same'))
        self.assertEqual((out['after']['tone']['against_previous'], out['after']['bed']['note']), ('better', 'theirs'))

    def test_a_vote_stays_beside_the_note_written_after_it(self):
        out = self.run_page("""
          await press('against-tone-worse');
          const note = all.filter(e => e.tag === 'textarea' && e.attrs.rows === '2')[0];
          note.value = 'softer'; note.listeners.input.forEach(f => f());
          out.tone = JSON.parse(ids['feedback'].value).sounds.tone; out.first = DATA_.sounds[0].id;
        """)
        self.assertEqual(out['first'], 'tone')
        self.assertEqual((out['tone']['against_previous'], out['tone']['note']), ('worse', 'softer'))

    def test_a_number_plays_its_own_version_and_the_others_are_hidden(self):
        folder = helpers.scratch('rounds_page_rows')
        render.render(proj(sound('tone', TONE, variants=4)), folder / 'render_1', page=False)
        render.render(proj(sound('tone', dict(TONE, pitch=550.0), variants=2)), folder / 'render_2', previous=folder / 'render_1')
        page = folder / 'render_2' / 'audition.html'
        out = self.run_page("""
          await press('b-tone-4'); out.old = drain().map(e => e.tag);          // a number of the version the card is not on still plays its own
          out.shown = [hidden(ids['v-tone-1']), hidden(ids['b-tone-1']), hidden(button('rapid x8'))];
          await press('was-tone'); out.switched = [hidden(ids['v-tone-1']), hidden(ids['b-tone-1']), hidden(button('rapid x8'))];
        """, page=page)
        self.assertEqual(out['old'], ['before:tone/4'])
        self.assertEqual((out['shown'], out['switched']), ([False, True, False], [True, False, False]))
        self.assertIn('.hide { display: none !important; }', page.read_text(encoding='utf-8'))       # it wins over `.card .row`

    def test_a_vote_a_full_storage_did_not_take_comes_after_what_is_saved(self):
        out = self.run_page("""
          await press('against-tone-better');
          window.localStorage.setItem = () => { throw new Error('QuotaExceededError'); };
          await press('against-tone-worse'); await press('against-bed-better');
          out.feedback = JSON.parse(ids['feedback'].value).sounds;
        """)
        self.assertEqual((out['feedback']['tone']['against_previous'], out['feedback']['bed']['against_previous']), ('worse', 'better'))

    def test_a_language_changed_while_the_clips_decode_leaves_the_card_right(self):
        out = self.run_page("""
          const waiting = ids['was-bed'];
          waiting.click();                                                      // its press waits for the clips
          ids['lang'].value = 'ja'; ids['lang'].listeners.change.forEach(f => f());
          for (let i = 0; i < 6; i++) await settle();
          out.lit = [ids['was-bed'].classList.has('on'), ids['now-bed'].classList.has('on')];
        """)
        self.assertEqual(out['lit'], [True, False])

    def test_a_language_changed_while_one_plays_after_the_other_leaves_the_card_right(self):
        out = self.run_page("""
          await press('was-tone'); drain();
          await press('both-tone');
          ids['lang'].value = 'ja'; ids['lang'].listeners.change.forEach(f => f());
          const lit = () => [ids['was-tone'].classList.has('on'), ids['now-tone'].classList.has('on')];
          const first = DATA_.sounds.find(s => s.id === 'tone').before.variants[0].frames / 48000;
          runTimers(0.05 + first + 0.35 + 0.001); out.then = lit();                // the second clip plays: this version
          runTimers(5); out.after = lit();                                         // over: the card is on the previous one, as it was
        """)
        self.assertEqual((out['then'], out['after']), ([False, True], [True, False]))

    def test_the_notes_of_one_render_are_not_shown_on_another_of_the_same_name(self):
        folder = helpers.scratch('rounds_page_notes')
        render.render(proj(sound('tone', TONE)), folder / 'old', page=False)
        for branch, pitch in (('a', 550.0), ('b', 660.0)):
            render.render(proj(sound('tone', dict(TONE, pitch=pitch))), folder / branch / 'now', previous=folder / 'old')
        saved = self.run_page("""
          const note = all.find(e => e.tag === 'textarea' && e.attrs.rows === '2');
          note.value = 'softer'; note.listeners.input.forEach(f => f()); out.saved = [...store.entries()];
        """, page=folder / 'a' / 'now' / 'audition.html')['saved']
        for branch, note in (('a', 'softer'), ('b', '')):
            out = self.run_page("out.n = JSON.parse(ids['feedback'].value).sounds.tone.note;", store=saved, page=folder / branch / 'now' / 'audition.html')
            self.assertEqual(out['n'], note, branch)

    def test_the_notes_stay_when_a_page_is_built_again_with_an_earlier_render(self):
        folder = helpers.scratch('rounds_page_again')
        render.render(proj(sound('tone', TONE)), folder / 'render_1')
        render.render(proj(sound('tone', dict(TONE, pitch=550.0))), folder / 'render_2')
        page = folder / 'render_2' / 'audition.html'
        saved = self.run_page("""
          const note = all.find(e => e.tag === 'textarea' && e.attrs.rows === '2');
          note.value = 'softer'; note.listeners.input.forEach(f => f()); out.saved = [...store.entries()];
        """, page=page)['saved']
        audition.build(folder / 'render_2', previous=folder / 'render_1')
        out = self.run_page("out.n = JSON.parse(ids['feedback'].value).sounds.tone;", store=saved, page=page)
        self.assertEqual(out['n'], {'verdict': '', 'gain_db': 0, 'note': 'softer', 'against_previous': ''})

    def test_the_box_leaves_only_what_changed(self):
        out = self.run_page("""
          const quiet = all.filter(e => e.attrs['data-quiet'] !== undefined);
          ids['onlychanged'].checked = true; ids['onlychanged'].listeners.change.forEach(f => f());
          out.on = quiet.map(e => e.classList.has('hide'));
          ids['onlychanged'].checked = false; ids['onlychanged'].listeners.change.forEach(f => f());
          out.off = quiet.map(e => e.classList.has('hide'));
          out.round = ids['rounds'].children[0].textContent;
        """)
        self.assertEqual((out['on'], out['off']), ([True], [False]))                           # the pad alone did not change
        self.assertIn('2 changed, 0 new here, 0 moved only in level, 1 the same', out['round'])

    def test_every_language_says_it(self):
        for code in ('zh-Hant', 'ja', 'ko', 'zh-Hans'):
            out = self.run_page(f"""
              ids['lang'].value = '{code}'; ids['lang'].listeners.change.forEach(f => f());
              out.now = ids['now-tone'].textContent; out.was = ids['was-tone'].textContent; out.round = ids['rounds'].children[0].textContent;
              await press('was-tone'); out.played = drain().map(e => e.tag);
            """)
            self.assertNotIn(out['now'], ('this version', ''), code)
            self.assertNotIn('{', out['round'], code)
            self.assertEqual(out['played'], ['before:tone/1'], code)

    def test_a_page_without_it_plays_and_says_nothing_of_rounds(self):
        render.render(second(), self.folder / 'render_3')
        out = self.run_page("""
          out.rounds = ids['rounds'].children.length;
          await press('v-tone-1'); out.played = drain().map(e => e.tag);
          out.feedback = JSON.parse(ids['feedback'].value);
        """, page=self.folder / 'render_3' / 'audition.html')
        self.assertEqual(out['rounds'], 0)
        self.assertEqual(out['played'], ['now:tone/1'])
        self.assertEqual(sorted(out['feedback']), ['general', 'made_by', 'project', 'render', 'sounds'])
        self.assertEqual(sorted(out['feedback']['sounds']['tone']), ['gain_db', 'note', 'verdict'])


if __name__ == '__main__':
    unittest.main()
