"""A page to hear a folder of sounds on, for the person whose game it is: made when they ask for one, never by itself.

One HTML file that needs no server and no network, with each sound in it as it is in its file where that is a WAV, MP3, Ogg or FLAC, but without the pictures and
notes that such a file may hold beside its sound, since the page may be passed on (anything else, a phone's or a film's, goes in as a WAV of what is to be heard in
it), with whom to credit where a recording's licence asks for that, and of which of them nobody has said who made them. Each plays on its own; all of them play in a row, a loop across its join and a long sound
for its first LONG_S seconds; each can be marked as wanted or not and given a note, and what was marked stands at the bottom as text to paste back to the agent. The
marks stay in the browser's local storage where it allows that.
Nothing is rendered, levelled or judged here."""
import base64
import hashlib
import html
import json
import os
import re
import zlib
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

from . import folder as places
from . import licences, page_text, samples, wav

OGG_SOUND = (b'\x01vorbis', b'OpusHead')                # how a stream of sound that browsers play begins in an Ogg
OGG_NOTES = (b'\x03vorbis', b'OpusTags')                # and what is written about it, in its second packet
MIRRORED = bytes(int(f'{byte:08b}'[::-1], 2) for byte in range(256))
MP3_KBITS = ((32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320), (8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160))        # a frame's: from 32 kHz on, and under it
MP3_RATES = {3: (44100, 48000, 32000), 2: (22050, 24000, 16000), 0: (11025, 12000, 8000)}
WRITTEN_AFTER = (b'LYRICS200', b'LYRICSEND')           # how two old kinds of notes end that stand after a sound
LARGEST = 100_000_000              # bytes of sound in one page: with more it does not open well
LONG_S, JOIN_S = 10, 2             # in a row: how much of a long sound is heard, and how much of a loop on each side of its join
MARK = '<meta name="generator" content="sound-effects listen">'

TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
__MARK__
<title>__TITLE__</title>
<style>
:root { --bg: #f7f6f2; --card: #fff; --ink: #1d1d1f; --muted: #6b6b70; --line: #dddcd6; --accent: #2f6f5e; --on: #e3efe9; --no: #a33b2a; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #17181a; --card: #222326; --ink: #ececee; --muted: #a0a0a8; --line: #36373b; --accent: #7cc4ad; --on: #1f3530; --no: #f0917f; }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink); font: 15px/1.45 system-ui, -apple-system, "Segoe UI", "Noto Sans CJK TC", sans-serif; }
main, header, footer { max-width: 900px; margin: 0 auto; padding: 12px 16px; }
h1 { font-size: 20px; margin: 8px 0 4px; overflow-wrap: anywhere; }
p, details { margin: 4px 0; color: var(--muted); overflow-wrap: anywhere; }
.bar { position: sticky; top: 0; z-index: 1; background: var(--bg); border-bottom: 1px solid var(--line); }
.bar > div { max-width: 900px; margin: 0 auto; padding: 10px 16px; display: flex; flex-wrap: wrap; gap: 10px 16px; align-items: center; }
button, select, input, textarea { font: inherit; color: inherit; background: var(--card); border: 1px solid var(--line); border-radius: 8px; padding: 6px 10px; }
button { cursor: pointer; }
button:focus-visible, input:focus-visible, select:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
#row { background: var(--accent); border-color: var(--accent); color: var(--bg); font-weight: 600; }
#volume { padding: 0; vertical-align: middle; }
ul { list-style: none; margin: 0; padding: 0; }
.group { margin: 18px 0 6px; font-weight: 600; overflow-wrap: anywhere; }
.row { display: grid; grid-template-columns: minmax(0, 5fr) minmax(0, 6fr) auto auto minmax(0, 4fr); gap: 6px 8px; align-items: center; background: var(--card);
       border: 1px solid var(--line); border-radius: 10px; padding: 8px; margin: 6px 0; }
@media (max-width: 700px) { .row { grid-template-columns: 1fr auto auto; } .play, .side, .note { grid-column: 1 / -1; } .row .yes { grid-column: 2; } }
.row.now { border-color: var(--accent); background: var(--on); }
.play { text-align: left; font-weight: 600; overflow-wrap: anywhere; border: 0; background: none; }
.side { font-size: 13px; }
.about { color: var(--muted); overflow-wrap: anywhere; }
.join { padding: 2px 8px; margin-left: 6px; }
.note { min-width: 0; width: 100%; }
.yes[aria-pressed="true"] { border-color: var(--accent); color: var(--accent); font-weight: 600; }
.no[aria-pressed="true"] { border-color: var(--no); color: var(--no); font-weight: 600; }
#text { width: 100%; resize: vertical; }
</style>
</head>
<body>
<header><h1 id="title"></h1><p id="intro"></p><p id="how"></p></header>
<div class="bar"><div>
  <button id="row" type="button"></button>
  <label><span id="t-volume"></span> <input id="volume" type="range" min="-40" max="0" step="1" value="-6"></label>
  <button id="copy" type="button"></button> <span id="copied" role="status"></span>
  <label><span id="t-language"></span> <select id="language"></select></label>
</div></div>
<main><ul id="list"></ul><p id="credits"></p><p id="said"></p><details id="unsaid"><summary id="t-unsaid"></summary><p id="whose"></p></details></main>
<footer><p id="t-marked"></p><textarea id="text" rows="5" readonly aria-labelledby="t-marked"></textarea></footer>
<script type="application/json" id="data">__DATA__</script>
__SOUNDS__
<script>
'use strict';
const at = id => document.getElementById(id);
const DATA = JSON.parse(at('data').textContent);
const PAGE = 'sound-effects/listen/' + DATA.id;
const LONG_S = DATA.long_s, JOIN_S = DATA.join_s, BETWEEN_MS = 700, HELD = 20;
const UNSAID = DATA.sounds.filter(s => s.unsaid).map(s => s.name);

// ---- words
function pick() {
  const asked = navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language || 'en'];
  for (const tag of asked) {
    const code = String(tag).toLowerCase();
    if (/^zh-(tw|hk|mo|hant)/.test(code)) return 'zh-Hant';
    const known = code.startsWith('zh') ? 'zh-Hans' : code.slice(0, 2);
    if (DATA.text[known]) return known;
  }
  return 'en';
}
let words = DATA.text[pick()];
const say = (key, values) => Object.entries(values || {}).reduce((text, [name, value]) => text.split('{' + name + '}').join(value), words[key]);

// ---- marks: {file: {mark: 'yes' | 'no' | '', note: '...'}}
let marks = {};
try { marks = JSON.parse(window.localStorage.getItem(PAGE)) || {}; } catch (e) { /* storage may be unavailable */ }
const markOf = i => marks[DATA.sounds[i].name] || { mark: '', note: '' };
function change(i, what) {
  marks[DATA.sounds[i].name] = Object.assign({}, markOf(i), what);
  try { window.localStorage.setItem(PAGE, JSON.stringify(marks)); } catch (e) { /* they stay in this window */ }
  dress(i);
  tell();
}
const mark = (i, what) => change(i, { mark: markOf(i).mark === what ? '' : what });
function tell() {                                       // in English in every language: it is for the agent
  const written = name => /[,:"]/.test(name) ? JSON.stringify(name) : name;
  const named = what => DATA.sounds.filter((s, i) => markOf(i).mark === what).map(s => written(s.name)).join(', ');
  const lines = ['Listened to ' + DATA.title + ' (' + DATA.sounds.length + ' sounds)'];
  if (named('yes')) lines.push('Wanted: ' + named('yes'));
  if (named('no')) lines.push('Not wanted: ' + named('no'));
  DATA.sounds.forEach((s, i) => { const note = markOf(i).note.trim(); if (note) lines.push(written(s.name) + ': ' + note); });
  if (named('yes') && DATA.ask) lines.push(DATA.ask);
  at('text').value = lines.concat(lines.length === 1 ? ['Nothing marked'] : []).join('\n');
}

// ---- sound
let ctx = null, out = null, source = null, now = -1, inRow = false;
let heard = -1, left = 0;                               // the last one that began to sound; where the row goes on when it was stopped on its way
let turn = 0;                                           // whatever is asked for ends what was asked for before it
const decoded = new Map();                              // the last few only: a folder may hold music
const volume = () => { if (out) out.gain.value = Math.pow(10, Number(at('volume').value) / 20); };
function ready() {
  if (!ctx) {
    const Context = window.AudioContext || window.webkitAudioContext;      // at the files' own rate: resampled as a clip, a loop would step at its join
    try { ctx = new Context({ sampleRate: DATA.rate }); } catch (e) { ctx = new Context(); }
    out = ctx.createGain();
    out.connect(ctx.destination);
    volume();
  }
  if (ctx.state === 'suspended') ctx.resume().catch(() => {});
}
function bytes(i) {
  const held = atob(at('a' + i).textContent), b = new Uint8Array(held.length);
  for (let k = 0; k < held.length; k++) b[k] = held.charCodeAt(k);
  return b.buffer;
}
function sound(i) {
  if (!decoded.has(i)) {
    decoded.set(i, ctx.decodeAudioData(bytes(i)));
    if (decoded.size > HELD) decoded.delete(decoded.keys().next().value);
  }
  return decoded.get(i);
}
function hush() {
  turn++;
  if (source) { source.onended = null; source.stop(); source = null; }
}
function stop() { hush(); inRow = false; light(-1); }
function later(f) { const mine = turn; setTimeout(() => { if (mine === turn) f(); }, BETWEEN_MS); }
function step(by) {
  const i = now + by;
  if (i < 0 || i >= DATA.sounds.length) stop(); else play(i);
}
const over = () => { source = null; if (inRow) later(() => step(1)); else light(-1); };
async function play(i, fromJoin) {
  hush();
  const mine = turn;
  now = i;
  if (inRow) left = i < DATA.sounds.length - 1 ? i : 0;
  light(i);
  let buffer = null;
  try { ready(); buffer = await sound(i); } catch (e) { rows[i].bad = true; dress(i); }
  if (mine !== turn) return;
  if (!buffer) { over(); return; }
  const s = DATA.sounds[i], gain = ctx.createGain();
  source = ctx.createBufferSource();
  source.buffer = buffer;
  source.connect(gain);
  gain.connect(out);
  let from = 0, lasts = 0;
  if (s.loop) {
    const [a, b] = s.round || [0, buffer.duration];
    source.loop = true;
    source.loopStart = a;
    source.loopEnd = b;
    if (inRow || fromJoin) from = Math.max(a, b - JOIN_S);
    if (inRow) lasts = b - from + JOIN_S;
  } else if (inRow && buffer.duration > LONG_S) lasts = LONG_S;
  source.onended = () => { if (mine === turn) over(); };
  const t = ctx.currentTime;
  source.start(t, from);
  heard = i;
  if (lasts) {
    gain.gain.setValueAtTime(1, t + lasts - 0.05);
    gain.gain.linearRampToValueAtTime(0, t + lasts);
    source.stop(t + lasts);
  }
}
function press(i, fromJoin) {
  if (source && now === i && !inRow && !fromJoin) { stop(); return; }
  inRow = false;
  play(i, fromJoin);
}
function pressRow() {
  if (inRow) { stop(); return; }
  inRow = true;
  play(left);
}

// ---- the list
function make(tag, cls, parent) {
  const e = document.createElement(tag);
  e.className = cls;
  parent.appendChild(e);
  if (tag === 'button') e.setAttribute('type', 'button');
  return e;
}
let group = '';
const rows = DATA.sounds.map((s, i) => {
  const cut = s.name.lastIndexOf('/') + 1;
  if (s.name.slice(0, cut) !== group) {
    group = s.name.slice(0, cut);
    make('li', 'group', at('list')).textContent = group || '/';
  }
  const li = make('li', 'row', at('list'));
  const play = make('button', 'play', li), side = make('span', 'side', li);
  const r = { li: li, play: play, about: make('span', 'about', side), join: s.loop ? make('button', 'join', side) : null,
              yes: make('button', 'yes', li), no: make('button', 'no', li), note: make('input', 'note', li), bad: false };
  r.play.addEventListener('click', () => press(i));
  if (r.join) r.join.addEventListener('click', () => press(i, true));
  r.yes.addEventListener('click', () => mark(i, 'yes'));
  r.no.addEventListener('click', () => mark(i, 'no'));
  r.note.addEventListener('input', () => change(i, { note: r.note.value }));
  r.note.value = markOf(i).note;
  return r;
});
function dress(i) {
  const s = DATA.sounds[i], r = rows[i], m = markOf(i);
  r.about.textContent = [s.seconds === null ? '' : s.seconds.toFixed(2) + ' s', s.loop ? say('loop') : '', s.made, r.bad ? say('bad') : ''].filter(Boolean).join(' \u00b7 ');
  if (r.join) r.join.textContent = say('join');
  r.yes.textContent = say('yes');
  r.no.textContent = say('no');
  r.yes.setAttribute('aria-pressed', m.mark === 'yes');
  r.no.setAttribute('aria-pressed', m.mark === 'no');
  r.note.setAttribute('placeholder', say('note'));
  r.note.setAttribute('aria-label', s.name + ': ' + say('note'));
}
function light(i) {                                      // the one that is heard; with -1 the last one stays the one the keys go on from
  rows.forEach((r, k) => {
    r.li.classList.toggle('now', k === i);
    r.play.textContent = (k === i ? '\u25a0 ' : '\u25b6 ') + DATA.sounds[k].name.slice(DATA.sounds[k].name.lastIndexOf('/') + 1);
  });
  at('row').textContent = say(inRow ? 'stop' : 'row');
  if (i >= 0 && inRow) rows[i].li.scrollIntoView({ block: 'nearest' });
}
function speak() {
  document.documentElement.lang = Object.keys(DATA.text).find(code => DATA.text[code] === words);
  at('title').textContent = DATA.title;
  at('intro').textContent = say('intro');
  at('how').textContent = say('how', { long: LONG_S });
  at('t-volume').textContent = say('volume');
  at('t-language').textContent = say('language');
  at('t-marked').textContent = say('marked');
  at('copy').textContent = say('copy');
  at('copied').textContent = '';
  at('t-unsaid').textContent = say('unsaid', { count: UNSAID.length });
  rows.forEach((r, i) => dress(i));
  light(inRow || source ? now : -1);
}

// ---- the bar and the keys
for (const code in DATA.text) {
  const option = make('option', '', at('language'));
  option.value = code;
  option.textContent = DATA.text[code].name;
}
at('language').addEventListener('change', () => { words = DATA.text[at('language').value]; speak(); });
at('row').addEventListener('click', pressRow);
at('volume').addEventListener('input', volume);
at('copy').addEventListener('click', async () => {
  let done = false;
  at('text').select();
  try { await navigator.clipboard.writeText(at('text').value); done = true; } catch (e) { done = document.execCommand('copy'); }
  at('copied').textContent = say(done ? 'copied' : 'copy_by_hand');
});
document.addEventListener('keydown', e => {
  const tag = e.target.tagName;
  if (e.ctrlKey || e.metaKey || e.altKey || tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') step(e.key === 'ArrowDown' ? 1 : -1);
  else if ((e.key === 'x' || e.key === 'X') && heard >= 0) mark(heard, 'no');       // not one that is still being read
  else if (e.key === ' ' && tag !== 'BUTTON') pressRow();
  else return;
  e.preventDefault();
});
at('said').textContent = DATA.said.length ? 'Written down of them: ' + DATA.said.join('; ') : '';
at('credits').textContent = DATA.credits.length ? 'To be credited: ' + DATA.credits.join('; ') : '';       // in English, as the licences are
at('whose').textContent = UNSAID.join(', ');             // all of them: a long list waits for a press
at('unsaid').hidden = !UNSAID.length;
at('unsaid').open = UNSAID.length <= 8;
speak();
at('language').value = document.documentElement.lang;
tell();
</script>
</body>
</html>
"""


# Below what the person marked, which they paste to the agent: it need not have read of the library to remember it.
ASK = 'For the agent: once these are in the game, ask once, for all of them together, whether to star them for the next games (samples --star FILE ...); after a no, not again in this game'


class ListenError(ValueError):
    """No page can be made; the text says why."""


def _in_order(name):
    """coin_2 before coin_10."""
    return [int(part) if i % 2 else part.casefold() for i, part in enumerate(re.split(r'(\d+)', name))]


def _files(paths):
    """[(file, its name on the page)] of folders and files, each once; one that has a name of its own already is (file, name) in `paths` too. Two that would have one name, as the sounds before and
    after a change have, are told apart by as much more of where they lie as that takes: the page may be passed on."""
    out = {}
    for path in paths:
        path, name = path if isinstance(path, tuple) else (Path(path), None)
        if name:
            out.setdefault(path.resolve(), (path, name))
        elif path.is_dir():
            top = '' if len(paths) == 1 else f'{Path(os.path.abspath(path)).name}/'
            for p in places.sounds_in(path):
                out.setdefault(p.resolve(), (p, top + p.relative_to(path).as_posix()))
        elif path.is_file():
            out.setdefault(path.resolve(), (path, path.name))
        else:
            raise ListenError(f'{path}: no such file or folder')
    files = list(out.values())
    while max((held := Counter(name for _, name in files)).values(), default=0) > 1:
        files = [(p, '/'.join(Path(os.path.abspath(p)).parts[-name.count('/') - 2:]) if held[name] > 1 else name) for p, name in files]
    return sorted(files, key=lambda f: (f[1].count('/') > 0, _in_order(f[1])))


def _alone(head):
    """Whether a file that starts so is one that browsers play and a sound with nothing else in it: an MP3, a FLAC, or an Ogg whose streams, each with a first page
    of its own, are all of sound."""
    if head.startswith((b'ID3', b'fLaC')) or len(head) > 1 and head[0] == 0xFF and head[1] >= 0xE0:
        return True
    at = 0
    while head[at:at + 4] == b'OggS' and len(head) > at + 27 and head[at + 5] & 2:
        lengths = head[at + 27:at + 27 + head[at + 26]]
        at += 27 + len(lengths)
        if not head[at:].startswith(OGG_SOUND):
            return False
        at += sum(lengths)
    return at > 0


def _ogg_sum(page):
    """What a page of an Ogg says of itself, by which a player notices one that was damaged: the sum that a zip has, but begun at 0 and with every byte the other way round."""
    got = zlib.crc32(page.translate(MIRRORED), 0xFFFFFFFF) ^ 0xFFFFFFFF
    return int(f'{got:032b}'[::-1], 2).to_bytes(4, 'little')


def _blank(notes):
    """A packet of an Ogg that holds what is written about its sound, as long as it was, with nothing left in it but the names of the entries and which program wrote
    it. None where it is none."""
    number = lambda at: int.from_bytes(notes[at:at + 4].ljust(4, b'\xff'), 'little')
    start = next((len(kind) for kind in OGG_NOTES if notes.startswith(kind)), len(notes))
    at = start + 4 + number(start)
    left, at, out = number(at), at + 4, bytearray(notes)
    while left and at < len(notes):
        end, name = at + 4 + number(at), notes[at + 4:].partition(b'=')[0]
        first = min(at + 5 + len(name), end)
        out[first:end], at, left = bytes(end - first), end, left - 1
    end = at + (notes[:1] == b'\x03')                           # a Vorbis packet has one more byte that counts
    return bytes(out[:end].ljust(len(notes), b'\0')) if not left and len(out) == len(notes) >= end else None


def _ogg_alone(data):
    """An Ogg whose notes are blanked where they stand, so that it plays as it did. None where they are not found."""
    out, streams, changed, at = bytearray(data), {}, [], 0
    while data[at:at + 4] == b'OggS' and at + 27 < len(data):
        first, which = at + 27 + data[at + 26], data[at + 14:at + 18]
        over, places = (0, []) if data[at + 5] & 2 else streams.get(which, (2, []))              # how many packets of the stream are over, and where its second lies
        for long in data[at + 27:first]:
            if over == 1:
                places.append((at, first, first + long))
            first += long
            over += long < 255
            if over == 2 and places:
                notes = _blank(b''.join(data[a:b] for _, a, b in places))
                if notes is None:
                    return None
                for page, a, b in places:
                    out[a:b], notes = notes[:b - a], notes[b - a:]
                    changed.append(page)
                places = []
        streams[which], at = (over, places), first
    if at < len(data) or min((over for over, _ in streams.values()), default=0) < 2:
        return None
    for page in set(changed):
        first = page + 27 + out[page + 26]
        out[page + 22:page + 26] = bytes(4)
        out[page + 22:page + 26] = _ogg_sum(out[page:first + sum(out[page + 27:first])])
    return bytes(out)


def _mp3_alone(data):
    """Whether an MP3 is one frame of sound after another up to its end, each of which says how long it is."""
    at = 0
    while at < len(data):
        head = int.from_bytes(data[at:at + 4], 'big')
        version, kbit, rate = head >> 19 & 3, head >> 12 & 15, head >> 10 & 3
        if len(data) < at + 4 or head >> 21 != 0x7FF or version == 1 or head >> 17 & 3 != 1 or kbit in (0, 15) or rate == 3:
            return False
        at += (144000 if version == 3 else 72000) * MP3_KBITS[version != 3][kbit - 1] // MP3_RATES[version][rate] + (head >> 9 & 1)
    return at > 0


def _wav_alone(data):
    """A WAV's sound for the page. Where one byte of padding would end it, an empty chunk follows: GStreamer 1.24.10 to 1.24.12, with which WebKit
    reads on Ubuntu 24.04, gives no sound at all of such a file."""
    data = wav.bare(data)
    at, long = 12, 0
    while at < len(data):
        long = int.from_bytes(data[at + 4:at + 8], 'little')
        at += 8 + long + long % 2
    return data[:4] + len(data).to_bytes(4, 'little') + data[8:] + b'JUNK' + bytes(4) if long % 2 else data


def _sound_of(data):
    """The bytes of such a file without what it holds beside its sound: a cover picture, who recorded it where. None where that cannot be told from it."""
    while data[:3] == b'ID3' and len(data) >= 10:              # an MP3's, before its sound
        long = sum(byte << 7 * k for k, byte in enumerate(reversed(data[6:10])))
        data = data[10 + long + 10 * (data[5] >> 4 & 1):].lstrip(b'\0')
    if data[:4] == b'RIFF':
        return _wav_alone(data)
    data = data[:-128] if data[-128:-125] == b'TAG' else data              # after it, and before that a longer one
    data = data[:-227] if data[-227:-223] == b'TAG+' else data
    if data[-32:-24] == b'APETAGEX' or data[-10:-7] == b'3DI' or data.endswith(WRITTEN_AFTER):
        return None
    if data[:4] == b'fLaC':
        at, kept, last = 4, [], False
        while not last and at + 4 <= len(data):
            last, long = data[at] >= 128, int.from_bytes(data[at + 1:at + 4], 'big')
            kept += [data[at:at + 4 + long]] if data[at] % 128 in (0, 3) else []          # how it is coded, and where in it a moment lies
            at += 4 + long
        return b'fLaC' + b''.join(bytes([block[0] % 128 + 128 * (block is kept[-1])]) + block[1:] for block in kept) + data[at:] if last and kept else None
    return _ogg_alone(data) if data[:4] == b'OggS' else data if _mp3_alone(data) else None


def _played(path):
    """Whether browsers play a file and there is nothing else in it. One that is something else, a film say, whatever it is called, goes in as a WAV of what is to be heard in it."""
    if path.suffix.lower() != '.wav':
        with open(path, 'rb') as f:
            return _alone(f.read(65536))
    try:
        return bool(wav.info(path))
    except ValueError:                                         # compressed, or cut short
        return False


def _row(path, name, ffmpeg, read):
    """(what the page says of a file, its bytes, [(a credit that it asks for, its name there)], [(what the person had said of it, its name)]); ValueError when it holds no sound."""
    data = path.read_bytes()
    sound = _sound_of(data) if _played(path) else None
    played = sound is not None
    try:
        said = places.answer(path, lambda: data, read, read.setdefault('libraries', {})) or {}
    except samples.SampleError as error:
        said = read.setdefault('unread', {}).setdefault(path, str(error)) and {}
    lies, kept, made, same = said.get('lies'), said.get('row') or {}, said.get('list') or {}, not said.get('changed')
    owed = [dict(lies, unchanged=not (kept or made))] if lies and lies['conditions'] else said.get('owed', [])              # one that was cut before it was kept is not as they made it
    out = {'name': name, 'seconds': None, 'rate': None, 'loop': bool(kept.get('loop') or made.get('loop')), 'round': None, 'made': kept.get('asked', '') + (f", in a room of {kept['room'][0]:g} s" if kept.get('room') and kept['room'][0] else '') if same else '',
           'unsaid': bool(said['unsaid']) if kept and (same or owed) else not (lies or made and same)}        # what the person said was said of the sound before
    theirs = name + ' [changed since that was written down]' * (not same)
    owed, words = [(licences.credit(rec), theirs) for rec in owed], [(f'"{clip}: {text}"' if clip else f'"{text}"', theirs) for clip, text in said.get('words', ())]
    try:
        found = places.heard(path, ffmpeg)
        if not played:
            x, rate = samples.decode(path, ffmpeg)
            sound = wav.encode(np.clip(x, -1, 1), rate=rate, bits=16, seed=0)              # a coder's waves reach over full scale, where a player cuts them off
    except (samples.SampleError, ValueError) as error:
        if ffmpeg is not None or not played or path.suffix.lower() == '.wav':
            raise ValueError(str(error)) from None
        return out, sound, owed, words                            # without FFmpeg the browser finds out
    if found is None and not (played and path.suffix.lower() == '.wav'):                  # music: it is there to be heard, and nothing here has to know its level
        return out, sound, owed, words
    if found is None:                                      # but a WAV says without being measured whether it goes round
        head = wav.info(path)
        found = {'seconds': head['frames'] / head['rate'], 'rate': head['rate'], 'loops': head['loops'], 'round': any(b - a > head['frames'] / 2 for a, b in head['loops'])}
    out.update(seconds=round(found['seconds'], 3), rate=found['rate'], loop=out['loop'] or not (kept or made) and found['round'])
    if out['loop'] and found['loops'] and played:
        a, b = max(found['loops'], key=lambda r: r[1] - r[0])
        head = wav.info(path)
        width = head['channels'] * head['bits'] // 8
        first, last = (data[head['offset'] + i * width:][:width] for i in (a, b - 1))
        out['round'] = [a / found['rate'], (b - (first == last)) / found['rate']]              # one for Godot plays its first frame again after its end
    return out, sound, owed, words


def build(paths, output=None, ffmpeg=None, ask=ASK, since=()):
    """(the page's path, how many sounds it holds, [(file, why it was left out)]). Without `output` it lies in the computer's temporary folder. `ask`: what the text that the person copies ends with
    when they want some of them. `since`: what the person put right in the library at hand (`samples.put_right_in`), which the record of a game may not have yet."""
    files = _files(paths)
    if not files:
        raise ListenError(f"{', '.join(map(str, paths))}: no sounds there")

    def not_too_much(size):
        if size > LARGEST:
            raise ListenError(f'{len(files)} sounds of {size / 1e6:.0f} MB, and one page holds {LARGEST / 1e6:.0f} MB: name a folder inside it, or fewer files')
    not_too_much(sum(path.stat().st_size for path, _ in files if _played(path)))
    read, left = {'since': since}, []

    def one(file):
        try:
            return _row(*file, ffmpeg, read)
        except (ValueError, OSError) as error:
            left.append((file[1], str(error).removeprefix(f'{file[0].name}: ')))
            return None
    with ThreadPoolExecutor(max_workers=4) as pool:
        held = [row for row in pool.map(one, files) if row]
    if not held:
        raise ListenError('none of them can be read: ' + '; '.join(f'{name}: {why}' for name, why in sorted(left)))
    not_too_much(sum(len(data) for _, data, *_ in held))
    title = f'{len(held)} sounds' if len(paths) > 1 else paths[0][1] if isinstance(paths[0], tuple) else Path(os.path.abspath(paths[0])).name
    rows, credits, said = [row for row, *_ in held], {}, {}
    for _, _, owed, words in held:
        for found, among in ((owed, credits), (words, said)):
            for text, name in dict.fromkeys(found):
                among.setdefault(text, []).append(name)
    rates = [row['rate'] for row in rows if row['loop'] and row['rate']] or [row['rate'] for row in rows if row['rate']] or [48000]
    key = hashlib.sha256(b''.join(hashlib.sha256(row['name'].encode('utf-8') + b'\0' + data).digest() for row, data, *_ in held)).hexdigest()[:16]
    text = {code: {**{k: page_text.TEXT[code][k] for k in ('name', 'language', 'volume', 'loop', 'join', 'stop', 'copied', 'copy_by_hand')}, **page_text.LISTEN[code]}
            for code in page_text.LANGUAGES}
    about = {'title': title, 'id': key, 'ask': ask, 'rate': max(sorted(set(rates)), key=rates.count), 'long_s': LONG_S, 'join_s': JOIN_S, 'sounds': rows, 'text': text,
             **{key: [f"{text} ({', '.join(names)})" for text, names in among.items()] for key, among in (('credits', credits), ('said', said))}}
    # "<" is written as its JSON escape so that no text inside the data can close the script element
    parts = {'MARK': MARK, 'TITLE': html.escape(title), 'DATA': json.dumps(about, ensure_ascii=False).replace('<', chr(92) + 'u003c'),
             'SOUNDS': '\n'.join(f'<script type="text/plain" id="a{i}">{base64.b64encode(data).decode("ascii")}</script>' for i, (_, data, *_) in enumerate(held))}
    page = re.sub('__(MARK|TITLE|DATA|SOUNDS)__', lambda m: parts[m[1]], TEMPLATE)               # at once: a file may be called __SOUNDS__
    path = Path(output) if output else places.own_folder() / f'listen_{key}.html'
    if path.is_dir() or path.exists() and MARK.encode('ascii') not in path.read_bytes()[:1000]:
        raise ListenError(f'{path} is there already and is no page of this command: name another file')
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding='utf-8', newline='\n')
    return path, len(held), sorted(left) + [(record.name, f'{why}; whom it credits is not on the page') for record, why in read.get('unread', {}).items()]
