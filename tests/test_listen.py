"""`sfx.py listen`: a page to hear a folder of sounds on, with the sound of every file as it is and nothing else that lies in it, and what is marked on it as text."""
import base64
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import numpy as np

import helpers
import sfx
from sfxlib import folder, listen, page_text, samples, wav
from sfxlib.cli import quick
from test_clips import hiss
from test_folder import digest, steady, tone

RATE = 48000
NODE = shutil.which('node')
FFMPEG = helpers.ffmpeg_or_none()

# Runs the page's script against a small stand-in for the document and for Web Audio, then a scenario (an async function body), and prints what it returns.
HARNESS = r"""
const fs = require('fs');
const html = fs.readFileSync(process.argv[2], 'utf8');
const ids = {}, started = [], store = new Map(JSON.parse(process.argv[4] || '[]'));
let clock = 0;
class El {
  constructor(tag) { this.tagName = tag.toUpperCase(); this.children = []; this.attrs = {}; this.on = {}; this.textContent = ''; this.value = ''; this.className = '';
    const set = new Set(); this.classList = { add: c => set.add(c), remove: c => set.delete(c), toggle: (c, on) => { if (on) set.add(c); else set.delete(c); }, contains: c => set.has(c) }; }
  setAttribute(k, v) { this.attrs[k] = String(v); }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(t, f) { (this.on[t] = this.on[t] || []).push(f); }
  fire(t, e) { (this.on[t] || []).forEach(f => f(Object.assign({ target: this, preventDefault() {} }, e))); }
  select() {} focus() {} scrollIntoView() {}
}
for (const m of html.split('<script')[0].matchAll(/\sid="([^"]+)"/g)) ids[m[1]] = new El('div');
for (const m of html.matchAll(/<script type="[^"]+" id="([^"]+)">([^<]*)<\/script>/g)) { ids[m[1]] = new El('script'); ids[m[1]].textContent = m[2]; }
ids.volume.value = '-6';
const param = () => ({ value: 1, setValueAtTime() {}, linearRampToValueAtTime() {} });
class Context {
  constructor(o) { this.sampleRate = (o || {}).sampleRate; this.state = 'running'; this.destination = {}; }
  get currentTime() { return clock; }
  createGain() { return { gain: param(), connect() {}, disconnect() {} }; }
  decodeAudioData(b) { const x = Buffer.from(b); return x.length < 110 ? Promise.reject(new Error('no')) : Promise.resolve({ duration: Number(process.argv[5] || 1), size: x.length }); }
  createBufferSource() { const s = { connect() {}, start(w, from) { s.from = from; started.push(s); }, stop(w) { s.until = w; s.stopped = true; } }; return s; }
}
const doc = new El('document');
global.document = Object.assign(doc, { getElementById: id => ids[id] || null, createElement: t => new El(t), documentElement: {}, execCommand: () => true, activeElement: null });
global.window = { AudioContext: Context, localStorage: { getItem: k => (store.has(k) ? store.get(k) : null), setItem: (k, v) => store.set(k, v) } };
global.localStorage = global.window.localStorage;
global.atob = s => Buffer.from(s, 'base64').toString('binary');
const waits = [];
global.setTimeout = f => { waits.push(f); return waits.length; };
Object.defineProperty(globalThis, 'navigator', { value: { languages: ['en'] }, configurable: true, writable: true });
(0, eval)(html.split('<script>')[1].split('</script>')[0]);
const tick = async () => { for (let i = 0; i < 8; i++) await null; };
const rows = () => ids.list.children.filter(c => c.className.split(' ').includes('row'));
const part = (i, cls) => { const f = n => n.className.split(' ').includes(cls) ? n : n.children.map(f).find(Boolean); return f(rows()[i]); };
const click = async e => { e.fire('click'); await tick(); };
const key = async k => { document.fire('keydown', { key: k, target: new El('body') }); await tick(); };
const ends = async () => { const s = started[started.length - 1]; if (s.onended) s.onended(); while (waits.length) waits.shift()(); await tick(); };
(async () => { const out = await eval('(async () => {' + fs.readFileSync(process.argv[3], 'utf8') + '})()'); console.log(JSON.stringify(out)); })().catch(e => { console.error(e); process.exit(1); });
"""


def ogg(held, first=2):
    """A page of an Ogg stream: its first one says what the stream is."""
    return b'OggS\0' + bytes([first]) + bytes(20) + bytes([1, len(held)]) + held


VORBIS = ogg(b'\x01vorbis' + bytes(23)) + ogg(b'\x03vorbis' + bytes(8) + b'\1', first=0)              # with nothing written about it


class Page(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory(prefix='sfx_listen_')
        self.addCleanup(held.cleanup)
        self.top = Path(held.name)
        self.sounds = self.top / 'game' / 'sounds'
        self.sounds.mkdir(parents=True)
        self.page = self.top / 'page.html'

    def there(self, name, x, **how):
        path = self.sounds / name
        path.parent.mkdir(parents=True, exist_ok=True)
        wav.write(path, x, **{'rate': RATE, 'bits': 16, **how})
        return path

    def listen(self, *paths, code=0, output=True):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            got = sfx.main(['listen', *[str(p) for p in paths or (self.sounds,)], *(['--output', str(self.page)] if output else [])])
        self.assertEqual(got, code, said.getvalue())
        return said.getvalue()

    def data(self, page=None):
        text = (page or self.page).read_text(encoding='utf-8')
        data = json.loads(re.search(r'<script type="application/json" id="data">(.*?)</script>', text, re.S)[1])
        return data, [base64.b64decode(b) for b in re.findall(r'<script type="text/plain" id="a\d+">([^<]*)</script>', text)]

    def play(self, scenario, seconds=1, kept=()):
        """What `scenario` returns, run on the page."""
        (self.top / 'harness.js').write_text(HARNESS, encoding='utf-8')
        (self.top / 'scenario.js').write_text(scenario, encoding='utf-8')
        r = subprocess.run([NODE, str(self.top / 'harness.js'), str(self.page), str(self.top / 'scenario.js'), json.dumps(list(kept)), str(seconds)],
                           capture_output=True, text=True, encoding='utf-8')
        self.assertEqual(r.returncode, 0, r.stderr[-2000:])
        return json.loads(r.stdout)


class Held(Page):
    def test_every_sound_of_the_folder_as_the_file_it_is(self):
        for name in ('coin_10.wav', 'coin_2.wav', 'ui/open.wav', '.hidden.wav'):
            self.there(name, tone(0.2 + len(name) / 100))
        before = {p: digest(p) for p in self.sounds.rglob('*') if p.is_file()}
        said = self.listen()
        data, blobs = self.data()
        self.assertEqual([s['name'] for s in data['sounds']], ['coin_2.wav', 'coin_10.wav', 'ui/open.wav'])
        self.assertEqual(blobs, [(self.sounds / s['name']).read_bytes() for s in data['sounds']])
        self.assertEqual({p: digest(p) for p in self.sounds.rglob('*') if p.is_file()}, before)
        self.assertIn(str(self.page), said)
        self.assertIn('3 sounds', said)

    def test_more_than_a_lone_byte_follows_a_sound_or_nothing(self):
        """WebKit on Ubuntu 24.04 gives no sound at all of a WAV that ends in one byte of padding, which is every second one of 24 bits in mono."""
        x = tone(0.2)[:8392]
        for name, frames, how in (('odd', 8391, {}), ('even', 8392, {}), ('odd_loop', 8391, {'loop': (0, 8391)})):
            self.there(f'{name}.wav', x[:frames], bits=24, **how)
        self.listen()
        data, blobs = self.data()
        for row, blob in zip(data['sounds'], blobs):
            with self.subTest(row['name']):
                file = self.sounds / row['name']
                at, ends = 12, None
                while at < len(blob):
                    long = int.from_bytes(blob[at + 4:at + 8], 'little')
                    ends = at + 8 + long if blob[at:at + 4] == b'data' else ends
                    at += 8 + long + long % 2
                self.assertEqual((at, int.from_bytes(blob[4:8], 'little') + 8), (len(blob), len(blob)))
                self.assertTrue(ends == len(blob) or len(blob) - ends >= 8, f'{len(blob) - ends} byte behind the sound')
                (self.top / 'back.wav').write_bytes(blob)
                np.testing.assert_array_equal(wav.read(self.top / 'back.wav')[0], wav.read(file)[0])
                self.assertEqual(wav.info(self.top / 'back.wav')['loops'], wav.info(file)['loops'])
                if row['name'] != 'odd.wav':
                    self.assertEqual(blob, file.read_bytes())

    def test_loops_and_what_each_was_made_from(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(sfx.main(['make', 'coin=retro.coin,base_hz=1200', 'rain=ambience.rain_light,seconds=2', '--into', str(self.sounds), '--target', 'godot']), 0)
        self.there('wind.wav', steady(3.0))
        self.there('marked.wav', tone(0.5), loop=(4800, 21600))
        self.there('barks.wav', steady(22.0) * np.linspace(1, 0.01, 22 * RATE)[:, None])        # long, and no loop: a recording as it came
        self.listen()
        rows = {s['name']: s for s in self.data()[0]['sounds']}
        self.assertEqual({n: s['loop'] for n, s in rows.items()}, {'barks.wav': False, 'coin.wav': False, 'marked.wav': True, 'rain.wav': True, 'wind.wav': True})
        self.assertEqual(rows['coin.wav']['made'], 'retro.coin,base_hz=1200')
        self.assertEqual(rows['wind.wav']['made'], '')
        self.assertEqual(rows['marked.wav']['round'], [0.1, 0.45])                 # it goes round where the file says
        self.assertEqual(rows['rain.wav']['round'], [0, 2])                       # not over the frame Godot's has after its end
        self.there('coin.wav', tone(0.3))                                         # changed by hand: what the record says of it is no longer so
        self.listen()
        self.assertEqual({s['name']: s for s in self.data()[0]['sounds']}['coin.wav']['made'], '')

    def test_nothing_of_this_computer_is_in_it(self):
        self.there('coin.wav', tone(0.2))
        self.listen()
        text = self.page.read_text(encoding='utf-8')
        self.assertNotIn(self.top.name, text)
        self.assertNotRegex(text, r'https?://(?!www\.w3\.org)')

    def test_a_name_cannot_break_out_of_it(self):
        self.there("a&b's.wav", tone(0.2))
        folder = self.top / "it's <b> & co" if os.name != 'nt' else self.top / "it's & co"
        self.sounds.rename(folder)
        self.listen(folder)
        text = self.page.read_text(encoding='utf-8')
        self.assertNotIn('<b>', text)
        self.assertEqual(self.data()[0]['title'], folder.name)
        with contextlib.redirect_stdout(io.StringIO()):
            sfx.main(['make', 'coin=retro.coin', '--into', str(self.top / 'other')])
        record = self.top / 'other.origin.json'
        rows = json.loads(record.read_text(encoding='utf-8'))
        rows['sounds']['coin.wav']['asked'] = 'x</script><b>'
        record.write_text(json.dumps(rows), encoding='utf-8')
        self.listen(self.top / 'other')
        self.assertNotIn('</script><b>', self.page.read_text(encoding='utf-8'))
        self.assertEqual(self.data()[0]['sounds'][0]['made'], 'x</script><b>')

    def test_files_and_folders_together(self):
        a, b = self.there('a.wav', tone(0.2)), self.there('b.wav', tone(0.3))
        self.there('more/c.wav', tone(0.2))
        self.listen(b, self.sounds / 'more')
        self.assertEqual([s['name'] for s in self.data()[0]['sounds']], ['b.wav', 'more/c.wav'])
        self.listen(self.sounds, a)                                                # named twice, there once
        self.assertEqual([s['name'] for s in self.data()[0]['sounds']], ['sounds/a.wav', 'sounds/b.wav', 'sounds/more/c.wav'])

    def test_two_folders_of_one_name_are_told_apart(self):
        """Before and after, or two games: a mark on the one was a mark on the other."""
        old, new = self.top / 'old/sounds', self.top / 'new/sounds'
        for where in (old, new):
            where.mkdir(parents=True)
            wav.write(where / 'coin.wav', tone(0.2), rate=RATE, bits=16)
        wav.write(new / 'jump.wav', tone(0.3), rate=RATE, bits=16)
        self.listen(old, new)
        self.assertEqual([s['name'] for s in self.data()[0]['sounds']], ['new/sounds/coin.wav', 'old/sounds/coin.wav', 'sounds/jump.wav'])
        self.assertNotIn(self.top.name, self.page.read_text(encoding='utf-8'))                        # no more of where they lie than tells them apart
        far = [self.top / 'one/x.wav', self.top / 'two/x.wav', self.top / 'other/one/x.wav', self.top / 'other/one/y.wav']
        for path in far:
            path.parent.mkdir(parents=True, exist_ok=True)
            wav.write(path, tone(0.2), rate=RATE, bits=16)
        self.listen(far[0], far[1], far[2].parent)                           # a file, another, and a folder that holds one of that name too
        names = [s['name'] for s in self.data()[0]['sounds']]
        self.assertEqual(names, ['one/y.wav', 'other/one/x.wav', f'{self.top.name}/one/x.wav', 'two/x.wav'])

    def test_a_file_named_like_a_part_of_the_page(self):
        for name in ('__SOUNDS__.wav', '__DATA__.wav', 'z.wav'):
            self.there(name, tone(0.2))
        self.listen()
        data, blobs = self.data()
        self.assertEqual([s['name'] for s in data['sounds']], ['__DATA__.wav', '__SOUNDS__.wav', 'z.wav'])
        self.assertEqual(len(blobs), 3)

    def test_a_broken_file_is_named_and_the_rest_are_there(self):
        self.there('good.wav', tone(0.2))
        (self.sounds / 'bad.wav').write_bytes(b'RIFF')
        said = self.listen()
        self.assertRegex(said, r'Left out.*bad\.wav')
        self.assertEqual([s['name'] for s in self.data()[0]['sounds']], ['good.wav'])
        (self.sounds / 'good.wav').write_bytes(b'')
        self.page.unlink()
        self.listen(code=1)
        self.assertFalse(self.page.exists())

    def test_without_ffmpeg_the_browser_reads_what_it_can(self):
        (self.sounds / 'a.ogg').write_bytes(VORBIS)
        (self.sounds / 'b.aiff').write_bytes(b'FORM' + bytes(200))
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, None)):
            said = self.listen()
        self.assertEqual([s['name'] for s in self.data()[0]['sounds']], ['a.ogg'])
        self.assertRegex(said, r'b\.aiff.*FFmpeg')

    @unittest.skipUnless(FFMPEG, 'needs FFmpeg')
    def test_what_no_browser_reads_goes_in_as_wav(self):
        for long in (0.3, 19.0):                                             # the long one is so large that nothing else of it is measured: it stayed as it was, and silent
            source = self.there('a.wav', tone(long))
            for name, *how in (('b.aiff',), ('c.wav', '-c:a', 'adpcm_ms')):
                subprocess.run([FFMPEG, '-v', 'error', '-y', '-i', str(source), *how, str(self.sounds / name)], check=True)
            source.unlink()
            self.listen()
            data, blobs = self.data()
            self.assertEqual([s['name'] for s in data['sounds']], ['b.aiff', 'c.wav'])
            for blob in blobs:
                read, info = wav.decode(blob)
                self.assertAlmostEqual(len(read) / info['rate'], long, delta=0.05)

    @unittest.skipUnless(FFMPEG, 'needs FFmpeg')
    def test_a_loud_sound_of_a_phone_goes_in(self):
        """A coder's waves reach over full scale where the sound was near it, and the file was left out for that."""
        t = np.arange(24000) / RATE
        source = self.there('a.wav', 0.999 * np.sign(np.sin(2 * np.pi * 1175 * t))[:, None])
        subprocess.run([FFMPEG, '-v', 'error', '-i', str(source), str(self.sounds / 'coin.m4a')], check=True)
        source.unlink()
        self.assertGreater(float(np.max(np.abs(samples.decode(self.sounds / 'coin.m4a', FFMPEG)[0]))), 1.02)
        self.listen()
        data, (blob,) = self.data()
        self.assertEqual(data['sounds'][0]['name'], 'coin.m4a')
        self.assertGreater(float(np.max(np.abs(wav.decode(blob)[0]))), 0.99)

    @unittest.skipUnless(FFMPEG, 'needs FFmpeg')
    def test_of_a_film_only_its_sound_goes_in(self):
        """A film was in the page whole, its pictures and where it was taken with it."""
        source, film = self.there('a.wav', tone(0.5)), self.sounds / 'camera.mp4'
        subprocess.run([FFMPEG, '-v', 'error', '-f', 'lavfi', '-i', 'testsrc=size=64x64:rate=5:duration=0.5', '-i', str(source), '-metadata', 'title=at home', '-shortest', str(film)], check=True)
        self.listen(film)
        data, (blob,) = self.data()
        self.assertEqual((data['sounds'][0]['name'], blob[:4]), ('camera.mp4', b'RIFF'))
        self.assertNotIn(b'at home', blob)
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, None)):
            self.assertRegex(self.listen(film, code=1), r'camera\.mp4.*FFmpeg')

    def test_a_file_goes_in_as_it_is_where_it_is_known_to_be_a_sound_alone(self):
        """An Ogg with a film in it, and a camera's movie called take.m4a, went in whole. What the first bytes do not show to be a sound and nothing else is read and goes in as a WAV of it."""
        sound, pictures = ogg(b'\x01vorbis' + bytes(23)), ogg(b'\x80theora' + bytes(35))
        kinds = {'a.ogg': (sound + ogg(b'\x03vorbis', first=0), True), 'b.ogg': (pictures + sound + ogg(b'\x81theora', first=0), False), 'c.ogg': (sound + pictures, False),
                 'd.opus': (ogg(b'OpusHead' + bytes(11)), True), 'spoken.ogg': (ogg(b'Speex   ' + bytes(72)), False), 'e.ogg': (b'OggS', False), 'f.mp3': (b'ID3\4' + bytes(60), True), 'g.mp3': (b'\xff\xfb\x90\x64' + bytes(60), True),
                 'h.flac': (b'fLaC' + bytes(60), True), 'i.m4a': (b'\0\0\0\x18ftypM4A ' + bytes(60), False), 'j.m4a': (b'\0\0\0\x08wide\0\0\0\x20mdat' + bytes(60), False),
                 'k.mp3': (b'\0\0\0\x18ftypisom' + bytes(60), False), 'l.ogg': (b'\x1aE\xdf\xa3' + bytes(60), False), 'm.mp3': (b'', False)}
        for name, (held, played) in kinds.items():
            (self.sounds / name).write_bytes(held)
            self.assertIs(listen._played(self.sounds / name), played, name)

    def test_what_a_file_holds_beside_its_sound_stays_out(self):
        """An MP3 and a FLAC with a cover picture were in the page whole, and a WAV with who recorded it where."""
        cover = b'\xff\xd8 a photo of home \xff\xd9'
        frames = {name: 3 * (bytes([0xff, 0xfb, 0x90, 0x64]) + name.encode() * 413) for name in ('a', 'b')}              # of 417 bytes each: 128 kbit/s at 44.1 kHz
        frames['c'] = bytes([0xff, 0xf3, 0x82, 0x64]) + b'c' * 205 + bytes([0xff, 0xf3, 0x80, 0x64]) + b'c' * 204          # 64 kbit/s at 22.05 kHz, the first a byte longer, as it says
        more = b'TAG+' + b'at home'.ljust(223)                                     # an older kind of notes, longer, that stands before the other
        tag = b'ID3\3\0\0' + bytes([0, 0, 1, 2]) + (b'APIC' + cover).ljust(130, b'\0')
        block = lambda kind, held, last=0: bytes([kind | last]) + len(held).to_bytes(3, 'big') + held
        flac = b'fLaC' + block(0, bytes(34)) + block(4, b'recorded at home') + block(6, cover)
        sound = self.there('d.wav', tone(0.2), loop=(0, 7200)).read_bytes()
        note = b'LIST' + (20).to_bytes(4, 'little') + b'INFOIART recorded by'.ljust(20)
        held = b'RIFF' + (len(sound) - 8 + len(note)).to_bytes(4, 'little') + sound[8:12] + note + sound[12:]
        summed = lambda page: page[:22] + listen._ogg_sum(page) + page[26:]
        opus, notes = ogg(b'OpusHead' + bytes(11)), lambda said: ogg(b'OpusTags\4\0\0\0made\2\0\0\0\6\0\0\0artist' + bytes([4 + len(said), 0, 0, 0]) + b'gps=' + said + b'\0\0', first=0)
        kinds = {'tagged.mp3': (tag + frames['a'] + b'TAG' + b'at home'.ljust(125), frames['a']), 'twice.mp3': (tag + tag + frames['b'], frames['b']), 'plain.mp3': (frames['b'], frames['b']), 'low.mp3': (frames['c'] + frames['c'], frames['c'] + frames['c']),
                 'long.mp3': (frames['a'] + more + b'TAG' + bytes(125), frames['a']), 'cut.mp3': (frames['a'][:-100], frames['a'][:-100]), 'more.mp3': (frames['a'] + more, frames['a']),
                 'match.mp3': (frames['a'] + b'Brava Software Inc.'.ljust(48), None), 'middle.mp3': (frames['a'] + b'recorded at home' + frames['b'], None),
                 'ape.mp3': (frames['a'] + cover + b'APETAGEX' + bytes(24), None), 'sung.mp3': (frames['a'] + b'LYRICSBEGIN at home 000020LYRICS200' + b'TAG' + bytes(125), None),
                 'late.mp3': (frames['a'] + tag + b'3DI' + bytes(7), None), **{f'{name}.flac': (b'fLaC' + block(0, bytes(34), 128) + b'sound' + after, None) for name, after in (
                     ('ape', cover + b'APETAGEX' + bytes(24)), ('sung', b'LYRICSBEGIN at home 000020LYRICS200' + b'TAG' + bytes(125)), ('late', tag + b'3DI' + bytes(7)))},
                 'cover.flac': (flac + block(3, bytes(18), 128) + b'sound', b'fLaC' + block(0, bytes(34)) + block(3, bytes(18), 128) + b'sound'),
                 'last.flac': (flac + block(1, bytes(9), 128) + b'sound', b'fLaC' + block(0, bytes(34), 128) + b'sound'), 'cut.flac': (flac, None), 'noted.wav': (held, sound),
                 'noted.ogg': (opus + notes(b'50.1 N') + ogg(b'sound', first=0), opus + summed(notes(bytes(6))) + ogg(b'sound', first=0)), 'cut.ogg': (opus + notes(b'50.1 N')[:-9], None),
                 'headless.ogg': (opus + ogg(b'sound', first=0), None), 'first.ogg': (opus, None), 'after.ogg': (opus + notes(b'50.1 N') + b'recorded at home', None)}
        for name, (whole, alone) in kinds.items():
            self.assertEqual(listen._sound_of(whole), alone, name)
        (self.sounds / 'd.wav').write_bytes(held)
        self.listen()
        data, (blob,) = self.data()
        self.assertEqual((blob, data['sounds'][0]['round']), (sound, [0, 0.15]))
        at = held.index(b'smpl')                                                   # what a sampler keeps for itself behind a file's loops
        long, own = int.from_bytes(held[at + 4:at + 8], 'little'), b'recorded at home'
        kept = held[:at + 4] + (long + len(own)).to_bytes(4, 'little') + held[at + 8:at + 40] + len(own).to_bytes(4, 'little') + held[at + 44:at + 8 + long] + own + held[at + 8 + long:]
        self.assertEqual(listen._sound_of(kept), sound)
        odd = held[:at] + b'smpl' + (4).to_bytes(4, 'little') + b'home' + held[at + 8 + long:]
        self.assertNotIn(b'home', listen._sound_of(odd))
        if FFMPEG:
            for name in ('g.ogg', 'h.opus'):                                      # notes longer than a page of it, and a player that reckons every page's sum anew
                (self.top / 'notes.txt').write_text(';FFMETADATA1\ncomment=' + 'at home ' * 20000 + '\nartist=somebody\n', encoding='utf-8')
                subprocess.run([FFMPEG, '-v', 'error', '-i', str(self.sounds / 'd.wav'), '-f', 'ffmetadata', '-i', str(self.top / 'notes.txt'), '-map_metadata', '1',
                                *(helpers.ogg_coder() if name == 'g.ogg' else []), str(self.sounds / name)], check=True)
                whole = (self.sounds / name).read_bytes()
                self.listen(self.sounds / name)
                _, (blob,) = self.data()
                self.assertTrue(b'at home' in whole and b'at home' not in blob and b'somebody' not in blob and len(blob) == len(whole), name)
                (self.top / name).write_bytes(blob)
                self.assertEqual(subprocess.run([FFMPEG, '-v', 'warning', '-xerror', '-i', str(self.top / name), '-f', 'null', '-'], capture_output=True, text=True).stderr, '')
                whole, alone = (samples.decode(p, FFMPEG)[0] for p in (self.sounds / name, self.top / name))
                self.assertTrue(np.array_equal(whole, alone), name)
            path = self.sounds / 'e.mp3'
            subprocess.run([FFMPEG, '-v', 'error', '-i', str(self.sounds / 'd.wav'), '-f', 'lavfi', '-i', 'color=red:size=32x32:duration=0.1', '-map', '0:a', '-map', '1:v', '-frames:v', '1', '-c:v', 'png',
                            '-disposition:v', 'attached_pic', '-metadata', 'comment=at home', str(path)], check=True)
            self.assertIn(b'PNG', path.read_bytes())
            self.listen(path)
            _, (blob,) = self.data()
            self.assertTrue(b'PNG' not in blob and b'at home' not in blob and blob[0] == 0xff)
            (self.top / 'heard.mp3').write_bytes(blob)
            whole, alone = (samples.decode(p, FFMPEG)[0] for p in (path, self.top / 'heard.mp3'))
            self.assertTrue(np.array_equal(whole, alone))

    def test_a_record_that_lost_a_sum_tells_of_no_file(self):
        """Of a file that is no WAV it passed for the sum that was missing too, so that anything under the name was what the record says."""
        sound, flac = self.there('d.wav', tone(0.2)).read_bytes(), b'fLaC\0\0\0\x22' + bytes(34)
        for data in (sound, flac, b''):
            self.assertFalse(folder.as_it_was(data, None))
            self.assertTrue(folder.as_it_was(data, hashlib.sha256(data).hexdigest()))
        self.assertFalse(folder.as_it_was(flac, hashlib.sha256(sound).hexdigest()))

    def test_a_long_loop_goes_round_too(self):
        """A loop of a minute has a frame more than that in Godot's file, and stood on the page as a sound that ends."""
        self.there('rain.wav', steady(61.0), loop=(0, 61 * RATE))
        self.there('song.wav', steady(61.0))
        self.listen()
        rows = {s['name']: s for s in self.data()[0]['sounds']}
        self.assertEqual({n: (s['loop'], s['round'], s['seconds']) for n, s in rows.items()}, {'rain.wav': (True, [0, 61], 61), 'song.wav': (False, None, 61)})

    def test_a_recording_as_it_lies_in_the_library_is_not_said_to_be_changed(self):
        library, pack = self.top / 'library', self.top / 'pack'
        pack.mkdir()
        wav.write(pack / 'creak.wav', tone(0.4), bits=16)
        samples.add(pack, library, licence='CC-BY-4.0', pack='creak', author='A. Recordist', page='https://example.invalid/p')
        listen.build([library / 'creak'], self.page)
        self.assertEqual(self.data()[0]['credits'], ['"creak" by A. Recordist (https://example.invalid/p), CC-BY-4.0, https://creativecommons.org/licenses/by/4.0/ (creak.wav)'])
        self.assertFalse(self.data()[0]['sounds'][0]['unsaid'])

    def test_what_nobody_has_said_the_maker_of_is_said(self):
        """An export's sounds, copied into a game without the list that credits their recordings, stood on a page that credited nobody and said nothing of it."""
        self.there('own.wav', tone(0.3))
        with contextlib.redirect_stdout(io.StringIO()):
            sfx.main(['make', 'coin=retro.coin', '--into', str(self.sounds)])
            sfx.main(['fit', f'door={self.there("raw/a.wav", tone(0.4))}', '--into', str(self.sounds)])
            sfx.main(['fit', f'step={self.there("raw/b.wav", tone(0.5))}', '--into', str(self.sounds), '--from', 'a friend'])
        self.listen()
        self.assertEqual({s['name']: s['unsaid'] for s in self.data()[0]['sounds']}, {'own.wav': True, 'coin.wav': False, 'door.wav': True, 'step.wav': False, 'raw/a.wav': True, 'raw/b.wav': True})

    def test_whom_to_credit_stands_on_it(self):
        with contextlib.redirect_stdout(io.StringIO()):
            sfx.main(['make', 'coin=retro.coin', '--into', str(self.sounds)])
        for number, name in enumerate(('knock', 'latch', 'own')):
            self.there(f'{name}.wav', tone(0.2 + number / 50))
        record = self.top / 'game/sounds.origin.json'
        kept = json.loads(record.read_text(encoding='utf-8'))
        by = {'licence': 'CC-BY-4.0', 'author': 'A. Recordist', 'page': 'https://example.invalid/p', 'clip': 'pack/knock'}
        kept['sounds'].update({'knock.wav': {'made': 'clip', 'sha256': digest(self.sounds / 'knock.wav'), **by}, 'own.wav': {'made': 'clip', 'sha256': digest(self.sounds / 'own.wav'), 'clip': 'x.wav'},
                               'latch.wav': {'made': 'clip', 'sha256': digest(self.sounds / 'latch.wav'), 'parts': [by, dict(by, author='B. Other <b>', clip='pack/latch')]}})
        record.write_text(json.dumps(kept), encoding='utf-8')
        self.listen()
        credits = self.data()[0]['credits']
        self.assertEqual(len(credits), 2)
        self.assertRegex(credits[0], r'A\. Recordist.*CC-BY-4\.0.*\(knock\.wav, latch\.wav\)$')
        self.assertRegex(credits[1], r'B\. Other <b>.*\(latch\.wav\)$')
        self.assertNotIn('<b>', self.page.read_text(encoding='utf-8'))

    def test_a_file_of_the_users_is_not_written_over_and_a_page_of_its_own_is(self):
        self.there('coin.wav', tone(0.2))
        self.page.write_text('mine', encoding='utf-8')
        self.assertIn('is there already', self.listen(code=1))
        self.assertEqual(self.page.read_text(encoding='utf-8'), 'mine')
        self.page.unlink()
        self.listen()
        self.there('jump.wav', tone(0.2))
        self.listen()
        self.assertEqual(len(self.data()[0]['sounds']), 2)

    def test_with_no_place_named_it_lies_outside_the_game(self):
        self.there('coin.wav', tone(0.2))
        with mock.patch.object(tempfile, 'tempdir', str(self.top / 'temp')):
            (self.top / 'temp').mkdir()
            said = self.listen(output=False)
            with mock.patch.object(quick.sys, 'platform', 'linux'):
                self.assertIn('--output PAGE.html', self.listen(output=False))
        pages = list((self.top / 'temp').rglob('*.html'))
        self.assertEqual(len(pages), 1)
        self.assertIn(str(pages[0]), said)
        self.assertEqual([p.name for p in self.sounds.iterdir()], ['coin.wav'])

    def test_too_much_for_a_page_is_said(self):
        self.there('coin.wav', tone(0.2))
        with mock.patch.object(listen, 'LARGEST', 1000):
            self.assertRegex(self.listen(code=1), 'MB')
        self.assertIn('from_nowhere: no such file or folder', self.listen(self.top / 'from_nowhere', code=1))
        (self.top / 'empty').mkdir()
        self.assertIn('no sounds', self.listen(self.top / 'empty', code=1))

    def test_every_language_says_everything(self):
        self.assertEqual(list(page_text.LISTEN), list(page_text.LANGUAGES))
        for code, words in page_text.LISTEN.items():
            self.assertEqual(list(words), list(page_text.LISTEN['en']), code)
            for word, text in words.items():
                self.assertEqual(sorted(re.findall(r'\{\w+\}', text)), sorted(re.findall(r'\{\w+\}', page_text.LISTEN['en'][word])), (code, word))


@unittest.skipUnless(NODE, 'needs Node.js')
class Used(Page):
    def setUp(self):
        super().setUp()
        self.there('a.wav', tone(0.3))
        self.there('b.wav', steady(4.0))
        self.there('c.wav', hiss(0.35, -20)[:, None])

    def test_those_that_nobody_has_said_the_maker_of_are_named_in_the_pages_language(self):
        with contextlib.redirect_stdout(io.StringIO()):
            sfx.main(['make', 'coin=retro.coin', '--into', str(self.sounds)])
        self.listen()
        said = 'const said = () => [ids.unsaid.hidden, !!ids.unsaid.open, ids["t-unsaid"].textContent, ids.whose.textContent];'
        got = self.play(said + "const first = said(); ids.language.value = 'zh-Hant'; ids.language.fire('change'); return [first, said()];")
        self.assertEqual(got, [[False, True, words.format(count=3), 'a.wav, b.wav, c.wav'] for words in ('Not written down: who made {count} of these', page_text.LISTEN['zh-Hant']['unsaid'])])
        self.listen(self.sounds / 'coin.wav')
        self.assertEqual(self.play(said + 'return said();')[0], True)
        for n in range(6):
            self.there(f'more_{n}.wav', tone(0.2 + n / 50))
        self.listen()
        self.assertEqual(self.play(said + 'return said();'), [False, False, 'Not written down: who made 9 of these',                                   # a long list is there for a press, ...
                                                              'a.wav, b.wav, c.wav, more_0.wav, more_1.wav, more_2.wav, more_3.wav, more_4.wav, more_5.wav'])     # ... and holds each of them

    def test_a_press_plays_and_another_stops(self):
        self.listen()
        got = self.play("""
            await click(part(0, 'play')); const one = [started.length, started[0].buffer.size, !!started[0].loop, started[0].from];
            await click(part(1, 'play')); const two = [started.length, !!started[0].stopped, started[1].loop, started[1].from];
            await click(part(1, 'play')); return { one, two, three: [started.length, !!started[1].stopped] };""", seconds=4)
        self.assertEqual(got['one'], [1, (self.sounds / 'a.wav').stat().st_size, False, 0])
        self.assertEqual(got['two'], [2, True, True, 0])
        self.assertEqual(got['three'], [2, True])

    def test_all_of_them_in_a_row(self):
        """A loop crosses its join, a long sound is cut short, and the row ends by itself."""
        self.listen()
        got = self.play("""
            await click(ids.row); await ends(); const loop = [started[1].from, started[1].until, started[1].loopEnd]; await ends(); await ends();
            const played = started.length; await click(ids.row); return { played, loop, long: started[2].until, again: started.length, sizes: started.map(s => s.buffer.size) };""", seconds=4)
        self.assertEqual(got['played'], 3)                                        # and after it, it starts at the top again
        self.assertEqual(got['loop'], [2, 4, 4])                                  # from 2 s before its end to 2 s after its start
        self.assertIsNone(got.get('long'))
        self.assertEqual(got['again'], 4)
        self.assertEqual(got['sizes'], [(self.sounds / n).stat().st_size for n in ('a.wav', 'b.wav', 'c.wav', 'a.wav')])
        self.assertEqual(self.play("await click(ids.row); return started[0].until;", seconds=60), 10)

    def test_the_row_starts_at_the_top_and_goes_on_where_it_was_stopped(self):
        """After one had been heard by itself, "Play all" played those from there on."""
        self.listen()
        got = self.play("""
            const at = () => started[started.length - 1].buffer.size; const out = [];
            await click(part(1, 'play')); await ends(); await click(ids.row); out.push(at()); await ends(); out.push(at());
            await click(ids.row); await click(part(2, 'play')); await ends(); await click(ids.row); out.push(at()); await ends(); out.push(at()); await ends();
            await click(ids.row); out.push(at()); await ends(); await ends(); await click(ids.row); await click(ids.row); out.push(at()); return out;""")
        a, b, c = ((self.sounds / name).stat().st_size for name in ('a.wav', 'b.wav', 'c.wav'))
        self.assertEqual(got, [a, b, b, c, a, a])                                 # stopped on the last one, it has been all through

    def test_what_is_marked_is_what_was_heard(self):
        """X while the next one was still being read marked that one, which had not begun to play."""
        self.listen()
        got = self.play("""
            await key('x'); await click(ids.row); const s = started[started.length - 1]; s.onended(); while (waits.length) waits.shift()();
            document.fire('keydown', { key: 'x', target: new El('body') }); const early = ids.text.value; await tick(); await key('x'); return [early, ids.text.value];""")
        self.assertEqual([text.splitlines()[1:] for text in got], [['Not wanted: a.wav'], ['Not wanted: a.wav, b.wav']])

    def test_one_that_cannot_be_read_does_not_end_the_row(self):
        (self.sounds / 'a0.ogg').write_bytes(VORBIS)
        with mock.patch.object(quick, '_ffmpeg', return_value=(True, None)):
            self.listen()
        got = self.play("""
            await click(part(0, 'play')); while (waits.length) waits.shift()(); await tick(); const alone = started.length; const said = part(0, 'about').textContent;
            await click(ids.row); while (waits.length) waits.shift()(); await tick(); return { alone, said, after: started.length };""")
        self.assertEqual(got['alone'], 0)
        self.assertIn('cannot read', got['said'])
        self.assertEqual(got['after'], 1)

    def test_what_is_marked_is_text_to_paste(self):
        self.listen()
        got = self.play("""
            const first = ids.text.value; await click(part(0, 'yes')); await click(part(1, 'no')); part(1, 'note').value = 'too long'; part(1, 'note').fire('input');
            const marked = ids.text.value; await click(part(0, 'yes')); return { first, marked, unmarked: ids.text.value, kept: Array.from(store) };""")
        self.assertIn('Nothing marked', got['first'])
        self.assertEqual(got['marked'].splitlines(), ['Listened to sounds (3 sounds)', 'Wanted: a.wav', 'Not wanted: b.wav', 'b.wav: too long', listen.ASK])
        self.assertNotIn('Wanted: a', got['unmarked'].replace('Not wanted', ''))
        self.assertNotIn('star', got['first'] + got['unmarked'])                                          # with nothing wanted there is nothing to ask
        again = self.play("return [ids.text.value, part(1, 'note').value, part(1, 'no').attrs['aria-pressed']];", kept=got['kept'])     # opened again, it is as it was left
        self.assertEqual(again, [got['unmarked'], 'too long', 'true'])

    def test_whom_to_credit_and_what_the_person_had_said_can_be_read_on_it(self):
        self.listen()
        self.assertEqual(self.play("return [ids.credits.textContent, ids.said.textContent];"), ['', ''])
        by = {'a.wav': {'made': 'clip', 'clip': 'oak/creak', 'licence': 'CC-BY-4.0', 'author': 'Mei'}, 'b.wav': {'made': 'clip', 'clip': 'pan.wav', 'from': 'my own kitchen'}}
        rows = {name: dict(row, sha256=hashlib.sha256((self.sounds / name).read_bytes()).hexdigest()) for name, row in by.items()}
        (self.sounds.parent / 'sounds.origin.json').write_text(json.dumps({'made_by': 'sound-effects 0.6.0', 'sounds': rows}), encoding='utf-8')
        self.listen()
        credits, said = self.play("return [ids.credits.textContent, ids.said.textContent];")
        self.assertRegex(credits, r'^To be credited: .*by Mei, CC-BY-4\.0.*\(a\.wav\)$')
        self.assertEqual(said, 'Written down of them: "my own kitchen" (b.wav)')

    def test_a_name_with_a_comma_stays_one_name(self):
        for name in ('a.wav', 'b.wav', 'c.wav'):
            (self.sounds / name).rename(self.sounds / {'b.wav': 'b, c.wav'}.get(name, name))
        self.listen()
        got = self.play("for (const i of [0, 1, 2]) await click(part(i, 'yes')); part(1, 'note').value = 'fine'; part(1, 'note').fire('input'); return ids.text.value;")
        self.assertEqual(got.splitlines()[1:-1], ['Wanted: a.wav, "b, c.wav", c.wav', '"b, c.wav": fine'])

    def test_the_keys(self):
        """A hundred sounds are heard with the hands off the mouse: X marks the one that is heard, the arrows go on and back."""
        self.listen()
        got = self.play("""
            await click(ids.row); await key('x'); await key('ArrowDown'); await key('X'); await key('X'); await key('ArrowDown'); await key('ArrowUp'); await key('ArrowUp');
            const typed = new El('input'); document.fire('keydown', { key: 'x', target: typed }); document.fire('keydown', { key: 'x', ctrlKey: true, target: new El('body') });
            return { text: ids.text.value, sizes: started.map(s => s.buffer.size) };""")
        self.assertIn('Not wanted: a.wav', got['text'])
        self.assertNotIn('b.wav', got['text'])
        self.assertEqual(got['sizes'], [(self.sounds / n).stat().st_size for n in ('a.wav', 'b.wav', 'c.wav', 'b.wav', 'a.wav')])

    def test_the_language_can_be_changed(self):
        self.listen()
        got = self.play("ids.language.value = 'zh-Hant'; ids.language.fire('change'); return [ids.row.textContent, part(0, 'no').textContent, ids.text.value];")
        self.assertEqual(got[0], page_text.LISTEN['zh-Hant']['row'])
        self.assertEqual(got[1], page_text.LISTEN['zh-Hant']['no'])
        self.assertIn('Listened to', got[2])                                       # what the agent reads stays as it is
        self.assertEqual(self.play("return document.documentElement.lang;"), 'en')


if __name__ == '__main__':
    unittest.main()
