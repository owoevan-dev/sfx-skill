"""Recordings of the release fetched one at a time, from a small server on this computer that answers ranges as the release's does, and that
drops, refuses, redirects or lies when a test tells it to."""
import contextlib
import email.message
import functools
import hashlib
import http.server
import io
import json
import os
import re
import shlex
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

import helpers
import make_fsd50k_packs as maker
import test_catalogue as listed
import test_fsd50k as data
import test_samples as ts
from sfxlib import catalogue, fetch, fsd50k, project, samples
from test_import_safety import link_dir


def setUpModule():
    """The packs made here are stand-ins, and this version accepts only the published index."""
    global _published
    _published = mock.patch.object(fsd50k, 'RELEASE_INDEX_SHA256', '')
    _published.start()


def tearDownModule():
    _published.stop()


class Server:
    """The files of `folder` on 127.0.0.1. Each request takes the next step of `script`: 'ok' (also once the script has run out), 'whole' (the
    whole file, status 200), 'more' (more bytes than asked for), 'other' (another start), 'wrong' (a byte changed), ('cut', n) (the connection
    drops after n bytes), ('slow', n) (n bytes, then one now and then for eight seconds), ('status', code), ('to', url)."""

    def __init__(self, folder):
        self.folder, self.script, self.asked = Path(folder), [], []
        outer = self

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                with contextlib.suppress(OSError):                       # the client may hang up at any time
                    outer.answer(self, outer.script.pop(0) if outer.script else 'ok')
        self.server = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.server.daemon_threads = True
        self.url = f'http://127.0.0.1:{self.server.server_address[1]}'
        threading.Thread(target=functools.partial(self.server.serve_forever, poll_interval=0.02), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()

    def answer(self, handler, step):
        first, last = map(int, re.fullmatch(r'bytes=(\d+)-(\d+)', handler.headers['Range']).groups())
        name = handler.path.rpartition('/')[2]
        self.asked.append((name, first, last))
        step, value = step if isinstance(step, tuple) else (step, None)
        if step in ('status', 'to'):
            handler.send_response(value if step == 'status' else 302)
            if step == 'to':
                handler.send_header('Location', value)
            handler.send_header('Content-Length', '0')
            handler.end_headers()
            return
        blob = (self.folder / name).read_bytes()
        body = blob if step == 'whole' else blob[first:last + 1 + (500 if step == 'more' else 0)]
        if step == 'wrong':
            body = body[:40] + bytes([body[40] ^ 255]) + body[41:]
        handler.send_response(200 if step == 'whole' else 206)
        if step != 'whole':
            handler.send_header('Content-Range', f'bytes {first + (step == "other")}-{last}/{len(blob)}')
        handler.send_header('Content-Length', str(len(body)))
        handler.end_headers()
        if step in ('cut', 'slow'):
            handler.wfile.write(body[:value])
            for byte in body[value:value + 160] if step == 'slow' else b'':
                handler.wfile.write(bytes([byte]))
                time.sleep(0.05)
            handler.close_connection = True
            return
        handler.wfile.write(body)


class Case(unittest.TestCase):
    """A release of twelve recordings (fsd50k-eval/100 to 105, fsd50k-dev/200 to 205) in parts of 80 kB, its list, a server that holds it, and
    the place of a library that is not there yet."""

    @classmethod
    def setUpClass(cls):
        cls.base = helpers.scratch(f'fetch_{cls.__name__}')
        cls.release, cls.list = listed.stand_in(cls.base, part_bytes=80_000)

    def setUp(self):
        self.server = Server(self.release)
        self.addCleanup(self.server.close)
        self.library = self.base / self._testMethodName / 'library'
        self.library.parent.mkdir()
        here = self.library.parent / 'list'
        here.mkdir()
        for p in self.list.iterdir():
            text = p.read_text(encoding='utf-8')
            (here / p.name).write_bytes((text.replace(listed.URL, self.server.url) if p.name == catalogue.RELEASE else text).encode('utf-8'))
        patch = listed.reading(here)
        patch.start()
        self.addCleanup(patch.stop)
        self.rows = {f"{r['library']}/{r['file']}": r for r in catalogue.load()['files']}
        self.waits, self.said = [], []

    def bring(self, *names, **how):
        return fetch.fetch(names, how.pop('library', self.library), sleep=self.waits.append, log=self.said.append, **how)

    def stops(self, words, *names, error=fetch.FetchError, **how):
        with self.assertRaisesRegex(error, words) as caught:
            self.bring(*names, **how)
        return str(caught.exception)

    def place(self, name):
        """What the server is asked for when `name` is fetched in one piece."""
        part, start, size, _ = self.rows[name]['at']
        return catalogue.load()['parts'][part]['name'], start, start + size - 1

    def index(self):
        return samples.load_index(self.library)

    def held(self):
        return [f"{r['library']}/{r['file']}" for r in self.index()['files']]

    def whole(self, *names, left=()):
        """The library holds exactly `names`, each the release's own bytes, and nothing half written but `left`, what cut writes left there. A fetch's lock may stand beside them."""
        self.assertEqual(self.held(), sorted(names))
        for name in names:
            self.assertEqual(hashlib.sha256((self.library / f'{name}.wav').read_bytes()).hexdigest(), self.rows[name]['sha256'], name)
        self.assertEqual({p.relative_to(self.library).as_posix() for p in self.library.rglob('*') if p.is_file()} - {fetch.LOCK},
                         {f'{name}.wav' for name in names} | {samples.INDEX, '.lock', '.gdignore', *left})

    def nothing_kept(self):
        """No recording and no index; a fetch that asked the server has made the folder, with its lock in it."""
        self.assertLessEqual({p.name for p in self.library.rglob('*')} if self.library.exists() else set(), {fetch.LOCK, '.gdignore'})


class Bringing(Case):
    def test_it_brings_the_recordings_named_and_asks_for_no_other_byte(self):
        got = self.bring('fsd50k-eval/103', 'fsd50k-dev/201', 'fsd50k-eval/103')
        self.assertEqual(self.server.asked, [self.place('fsd50k-eval/103'), self.place('fsd50k-dev/201')])
        self.whole('fsd50k-dev/201', 'fsd50k-eval/103')
        self.assertEqual((got['fetched'], got['here']), (['fsd50k-eval/103', 'fsd50k-dev/201'], []))
        self.assertEqual(got['bytes'], sum(self.rows[n]['at'][2] for n in got['fetched']))

    def test_how_many_how_large_and_from_where_are_said_before_the_first_byte(self):
        asked = []
        fetch.fetch(['fsd50k-eval/103', 'fsd50k-dev/201'], self.library, log=lambda m: asked.append((len(self.server.asked), m)))
        before = ' '.join(m for n, m in asked if n == 0)
        size = catalogue.size_text(sum(self.rows[n]['at'][2] for n in ('fsd50k-eval/103', 'fsd50k-dev/201')))
        for words in ('2 recordings', size, self.server.url, str(self.library)):
            self.assertIn(words, before)

    def test_its_library_is_one_a_whole_import_fills_later(self):
        self.bring('fsd50k-eval/103', 'fsd50k-dev/201')
        packs = self.index()['packs']
        self.assertEqual({k: (p['status'], p['files'], p['passing']) for k, p in packs.items()},
                         {'fsd50k-eval': (fsd50k.PACK_STATUS, 1, 1), 'fsd50k-dev': (fsd50k.PACK_STATUS, 1, 1)})
        got = fsd50k.add_packs(self.release, self.library, log=lambda m: None)
        self.assertEqual((got['files'], got['added']), (12, 10))
        other = self.library.parent / 'at_once'
        fsd50k.add_packs(self.release, other, log=lambda m: None)
        self.assertEqual(self.index(), samples.load_index(other))
        self.whole(*self.rows)

    def test_the_persons_star_and_words_outlive_every_way_a_recording_comes_again(self):
        self.bring('fsd50k-eval/103', 'fsd50k-dev/201')
        index = self.index()
        marks = {'starred': True, 'own_tags': ['cellar']}
        for row in index['files']:
            row.update(marks)
        samples._write_index(self.library, index)
        kept = lambda: {f"{f['library']}/{f['file']}": {k: f.get(k) for k in marks} for f in self.index()['files'] if f.get('starred')}
        want = {'fsd50k-eval/103': marks, 'fsd50k-dev/201': marks}
        (self.library / 'fsd50k-eval' / '103.wav').rename(self.library.parent / 'away.wav')
        self.bring('fsd50k-eval/103')
        self.assertEqual(kept(), want)
        fsd50k.add_packs(self.release, self.library, log=lambda m: None)
        self.assertEqual(kept(), want)

    def test_the_persons_star_outlives_the_whole_set_from_the_dataset(self):
        raw = helpers.scratch('fetch_marks_dataset')
        data.dataset(raw, data.three_clips())
        library = raw / 'library'
        fsd50k.add(raw, library, 'eval', check_md5=False, log=lambda m: None)
        index = samples.load_index(library)
        index['packs']['fsd50k-eval']['status'] = fsd50k.PACK_STATUS              # as if a few of them had been fetched
        index['files'][0].update(starred=True, own_tags=['cellar'])
        samples._write_index(library, index)
        fsd50k.add(raw, library, 'eval', check_md5=False, log=lambda m: None)
        rows = samples.load_index(library)['files']
        self.assertEqual([(f.get('starred'), f.get('own_tags')) for f in rows], [(True, ['cellar'])] + [(None, None)] * (len(rows) - 1))

    def test_what_is_fetched_can_be_starred_at_once(self):
        starred = lambda: [f['file'] for f in self.index()['files'] if f.get('starred')]
        code, said = told('--library', self.library, '--fetch', 'fsd50k-eval/103', 'fsd50k-eval/104', '--star', 'fsd50k-eval/104')
        self.assertEqual((code, starred()), (0, ['104']), said)
        told('--library', self.library, '--fetch', 'fsd50k-dev/201', '--star')
        self.assertEqual(starred(), ['201', '104'])

    def test_one_that_is_taken_out_is_fetched_again(self):
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-dev/201')
        code, said = told('--library', self.library, '--drop', 'fsd50k-dev/201', 'fsd50k-eval/104')
        self.assertEqual((code, {name: pack['files'] for name, pack in self.index()['packs'].items()}), (0, {'fsd50k-eval': 1}), said)
        self.assertRegex(said, '--fetch fsd50k-dev/201$')
        self.bring('fsd50k-dev/201', 'fsd50k-eval/104')
        self.whole('fsd50k-dev/201', 'fsd50k-eval/103', 'fsd50k-eval/104', left=[f'.sfx-trash/{name}' for name in ('.gdignore', 'index.json', 'fsd50k-dev/201.wav', 'fsd50k-eval/104.wav')])

    def test_the_whole_set_from_the_dataset_can_still_follow(self):
        self.bring('fsd50k-eval/103')
        raw = self.library.parent / 'raw'
        raw.mkdir()
        data.dataset(raw, data.three_clips())
        got = fsd50k.add(raw, self.library, 'eval', check_md5=False, log=lambda m: None)
        self.assertNotIn('already', got['status'])
        self.assertGreater(got['files'], 0)
        self.assertGreater(len(self.held()), got['files'] - 1)

    def test_a_pack_that_came_from_the_dataset_keeps_that_status(self):
        fsd50k.add_packs(self.release, self.library, log=lambda m: None)
        index = self.index()
        index['packs']['fsd50k-eval']['status'] = 'verified'
        samples._write_index(self.library, index)
        (self.library / 'fsd50k-eval' / '103.wav').rename(self.library.parent / 'away.wav')
        self.bring('fsd50k-eval/103')
        self.assertEqual(self.index()['packs']['fsd50k-eval']['status'], 'verified')
        self.assertEqual(self.index()['packs']['fsd50k-eval']['files'], 6)
        self.whole(*self.rows)

    def test_the_place_in_the_release_is_not_written_into_a_library(self):
        self.bring('fsd50k-eval/103')
        want = next(r for r in fsd50k.read_pack_index(self.release)['files'] if r['path'] == 'fsd50k-eval/103.wav')
        self.assertEqual(self.index()['files'], [want])

    def test_what_is_here_is_not_asked_for_again(self):
        self.bring('fsd50k-eval/103')
        got = self.bring('fsd50k-eval/103', 'fsd50k-eval/104')
        self.assertEqual([a[1] for a in self.server.asked], [self.place('fsd50k-eval/103')[1], self.place('fsd50k-eval/104')[1]])
        self.assertEqual((got['fetched'], got['here']), (['fsd50k-eval/104'], ['fsd50k-eval/103']))
        self.assertEqual(self.bring('fsd50k-eval/103')['bytes'], 0)
        self.assertEqual(len(self.server.asked), 2)

    def test_one_whose_file_is_gone_is_fetched_again(self):
        self.bring('fsd50k-eval/103')
        (self.library / 'fsd50k-eval' / '103.wav').rename(self.library.parent / 'away.wav')
        self.assertEqual(self.bring('fsd50k-eval/103')['fetched'], ['fsd50k-eval/103'])
        self.whole('fsd50k-eval/103')

    def test_one_that_was_changed_is_left_as_it_is_and_said(self):
        self.bring('fsd50k-eval/103')
        path = self.library / 'fsd50k-eval' / '103.wav'
        path.write_bytes(b'edited')
        self.stops(r'103\.wav is not the recording the release holds.*--library', 'fsd50k-eval/103', 'fsd50k-eval/104', error=samples.SampleError)
        self.assertEqual((path.read_bytes(), len(self.server.asked)), (b'edited', 1))

    def test_a_link_in_its_place_is_not_taken_for_it(self):
        self.bring('fsd50k-eval/103')
        path, elsewhere = self.library / 'fsd50k-eval' / '103.wav', self.library.parent / 'elsewhere.wav'
        path.rename(elsewhere)
        with mock.patch.object(fetch, 'is_link', lambda p, real=fetch.is_link: Path(p) == path or real(p)):      # as a symbolic link to the same bytes is one
            path.write_bytes(elsewhere.read_bytes())
            self.stops('103.wav is a link', 'fsd50k-eval/103', error=samples.SampleError)
        self.assertEqual(len(self.server.asked), 1)

    def test_two_at_once_ask_for_a_recording_once(self):
        """A command that runs into an agent's time limit is given again while the first is still at it: the second waits, finds what the first brought, and what is fetched stays
        what the person said yes to."""
        names, begun, met, go, got = ('fsd50k-eval/103', 'fsd50k-dev/201'), threading.Event(), threading.Event(), threading.Event(), {}

        def first(message):
            begun.set()
            go.wait(60)

        def second(message):
            self.said.append(message)
            met.set()

        def one(key, log):
            try:
                got[key] = fetch.fetch(names, self.library, log=log)
            except Exception as error:                   # a failure in a thread would otherwise pass unseen
                got[key] = error
        threads = [threading.Thread(target=one, args=pair) for pair in (('first', first), ('second', second))]
        threads[0].start()
        self.assertTrue(begun.wait(60))
        threads[1].start()
        waits = met.wait(30)
        go.set()                                         # whatever came of it: neither is left waiting
        for t in threads:
            t.join(60)
        self.assertTrue(waits)
        self.assertEqual((got['first']['fetched'], got['second']['fetched'], got['second']['here']), (list(names), [], list(names)))
        self.assertEqual(self.server.asked, [self.place(name) for name in names])
        self.assertIn(f'another command is fetching into {self.library}', self.said[0])
        self.whole(*sorted(names))

    def test_two_at_once_keep_both(self):
        errors = []

        def one(name):
            try:
                fetch.fetch([name], self.library, log=lambda m: None)
            except Exception as error:                   # a failure in a thread would otherwise pass unseen
                errors.append(error)
        threads = [threading.Thread(target=one, args=(name,)) for name in self.rows]
        for t in threads:
            t.start()
        for t in threads:
            t.join(60)
        self.assertEqual(errors, [])
        self.whole(*self.rows)


class Names(Case):
    def test_a_name_the_release_does_not_hold_stops_it_before_anything_is_asked(self):
        why = self.stops('fsd50k-eval/999', 'fsd50k-eval/103', 'fsd50k-eval/999', 'mine/door', 'fsd50k-eval/201', '104', error=samples.SampleError)
        for words in ("'fsd50k-eval/999'", "'mine/door'", 'did you mean fsd50k-dev/201', 'did you mean fsd50k-eval/104'):
            self.assertIn(words, why)
        self.assertEqual(self.server.asked, [])
        self.nothing_kept()

    def test_a_withdrawn_recording_is_refused(self):
        with mock.patch.object(fsd50k, 'withdrawn', lambda library, file: (library, file) == ('fsd50k-eval', '103')):
            self.stops('fsd50k-eval/103 has been withdrawn.*another', 'fsd50k-eval/103', error=samples.SampleError)
        self.assertEqual(self.server.asked, [])


class Lines(Case):
    """What the connection does."""

    def test_one_that_drops_goes_on_from_the_bytes_already_here(self):
        name, first, last = self.place('fsd50k-eval/103')
        self.server.script = [('cut', 1000), ('cut', 500)]
        self.bring('fsd50k-eval/103')
        self.assertEqual(self.server.asked, [(name, first, last), (name, first + 1000, last), (name, first + 1500, last)])
        self.assertEqual(self.waits, [2, 4])
        self.whole('fsd50k-eval/103')

    def test_it_gives_up_after_three_and_leaves_nothing(self):
        self.server.script = [('status', 503)] * 5
        self.stops('503', 'fsd50k-eval/103')
        self.assertEqual((len(self.server.asked), self.waits), (3, [2, 4]))
        self.nothing_kept()

    def test_what_arrived_before_a_stop_is_kept_and_the_same_command_goes_on(self):
        self.server.script = ['ok'] + [('cut', 0)] * 3
        why = self.stops('1 of 3', 'fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-dev/200')
        self.assertIn('the same command', why)
        self.whole('fsd50k-eval/103')
        self.server.asked.clear()
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-dev/200')
        self.assertEqual(len(self.server.asked), 2)
        self.whole('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-dev/200')

    def test_an_answer_that_will_not_change_is_not_asked_for_again(self):
        for code, words in ((404, 'update the skill'), (410, 'update the skill'), (416, 'update the skill'), (403, 'later'), (429, 'later'), (400, '400')):
            with self.subTest(code):
                self.server.script = [('status', code)]
                self.stops(words, 'fsd50k-eval/103')
                self.assertEqual(self.server.script, [])
        self.assertEqual((len(self.server.asked), self.waits), (6, []))
        self.nothing_kept()

    def test_a_whole_file_in_place_of_the_part_asked_for_is_not_read(self):
        self.server.script = ['whole']
        self.stops('200', 'fsd50k-eval/103')
        self.assertEqual(len(self.server.asked), 1)
        self.nothing_kept()

        class Answer(io.BytesIO):
            status, headers = 200, {'Content-Range': 'bytes {1}-{2}/9'.format(*self.place('fsd50k-eval/103'))}

            def read1(self, *args):
                raise AssertionError('the body was read')
            read = read1
        self.stops('200', 'fsd50k-eval/103', opener=lambda url, headers: Answer(b'x'))

    def test_another_part_more_bytes_or_other_bytes_are_refused_at_once(self):
        for step in ('other', 'more', 'wrong'):
            with self.subTest(step):
                self.server.asked.clear()
                self.server.script = [step]
                self.stops('', 'fsd50k-eval/103')
                self.assertEqual((len(self.server.asked), self.waits), (1, []))
                self.nothing_kept()

    def test_a_sound_recording_that_is_another_one_is_refused(self):
        with mock.patch.dict(self.rows['fsd50k-eval/103'], sha256='0' * 64):
            self.stops('SHA-256', 'fsd50k-eval/103')
        self.assertEqual(len(self.server.asked), 1)
        self.nothing_kept()

    def test_an_answer_that_only_trickles_is_given_up(self):
        self.server.script = [('slow', 100)]
        began = time.monotonic()
        with mock.patch.multiple(fetch, PATIENCE_S=0.3, SLOWEST=10 ** 9):
            self.stops('slow', 'fsd50k-eval/103')
        self.assertLess(time.monotonic() - began, 6)
        self.nothing_kept()

    def test_a_redirect_is_followed_with_the_same_range(self):
        name, first, last = self.place('fsd50k-eval/103')
        self.server.script = [('to', f'{self.server.url}/elsewhere/{name}')]
        self.bring('fsd50k-eval/103')
        self.assertEqual(self.server.asked, [(name, first, last)] * 2)
        self.whole('fsd50k-eval/103')

    def test_a_redirect_may_not_leave_https(self):
        elsewhere = self.server.url

        class Secure(urllib.request.HTTPSHandler):
            def https_open(self, request):
                answer = urllib.request.addinfourl(io.BytesIO(b''), email.message.Message(), request.full_url, 302)
                answer.headers['Location'] = f'{elsewhere}/fsd50k-cc0-01.zip'
                answer.msg = 'Found'
                return answer
        build = urllib.request.build_opener
        with mock.patch.object(urllib.request, 'build_opener', lambda *handlers: build(Secure, *handlers)):
            for opened in (functools.partial(fsd50k._urlopen, 'https://example.invalid/fsd50k-cc0-01.zip', {'Range': 'bytes=0-9'}),
                           lambda: self.bring('fsd50k-eval/103')):
                with mock.patch.dict(catalogue._read(str(catalogue.FOLDER)), url='https://example.invalid'), self.assertRaisesRegex(Exception, 'https'):
                    opened()
        self.assertEqual((self.server.asked, self.waits), ([], []))
        self.nothing_kept()

    def test_no_network_is_told_apart_from_a_server_that_fails(self):
        def closed(url, headers):
            raise urllib.error.URLError(OSError('Tunnel connection failed: 403 Forbidden'))
        why = self.stops('Tunnel connection failed', 'fsd50k-eval/103', error=fetch.Unreachable, opener=closed)
        self.assertIn('cannot be reached', why)
        self.assertEqual(self.waits, [2, 4])
        self.server.script = [('status', 503)] * 3
        with self.assertRaises(fetch.FetchError) as caught:
            self.bring('fsd50k-eval/103')
        self.assertNotIsInstance(caught.exception, fetch.Unreachable)

    def test_a_certificate_that_cannot_be_checked_says_what_helps(self):
        import ssl

        def unchecked(url, headers):
            raise urllib.error.URLError(ssl.SSLCertVerificationError(1, 'unable to get local issuer certificate'))
        self.stops('Install Certificates', 'fsd50k-eval/103', opener=unchecked)
        self.assertEqual(self.waits, [])


class Halfway(Case):
    """A write that is cut, and what the next run makes of what it left."""

    def full_disk(self):
        """Files of the library that take half of what is written and then fail."""
        real = open

        class Half:
            def __init__(self, f):
                self.f = f

            def __enter__(self):
                return self

            def __exit__(self, *args):
                self.f.close()

            def __getattr__(self, name):
                return getattr(self.f, name)

            def write(self, blob):
                self.f.write(blob[:len(blob) // 2])
                raise OSError(28, 'No space left on device')

        def opened(path, mode='r', *args, **how):
            f = real(path, mode, *args, **how)
            return Half(f) if '.wav' in str(path) and mode != 'rb' and mode != 'r' else f
        return mock.patch.object(samples, 'open', opened, create=True)

    def test_a_full_disk_leaves_no_half_recording(self):
        with self.full_disk():
            self.stops('No space left.*--library', 'fsd50k-eval/103')
        self.assertFalse((self.library / 'fsd50k-eval' / '103.wav').exists())
        self.bring('fsd50k-eval/103')
        self.whole('fsd50k-eval/103', left=['fsd50k-eval/.103.wav.part'])

    def test_what_a_cut_write_left_is_not_written_into(self):
        """It may be a second name of another file (a hard link), which writing into it would change."""
        victim = self.library.parent / 'victim.wav'
        victim.write_bytes(b'the only copy')
        self.bring('fsd50k-eval/104')
        left = self.library / 'fsd50k-eval' / '.103.wav.part'
        os.link(victim, left)
        self.bring('fsd50k-eval/103')
        self.assertEqual((victim.read_bytes(), left.read_bytes()), (b'the only copy', b'the only copy'))                       # nor taken away
        self.whole('fsd50k-eval/103', 'fsd50k-eval/104', left=['fsd50k-eval/.103.wav.part'])

    def test_a_whole_file_the_index_lacks_is_taken_in(self):
        with mock.patch.object(samples, '_write_index', side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.bring('fsd50k-eval/103')
        self.assertTrue((self.library / 'fsd50k-eval' / '103.wav').is_file())
        got = self.bring('fsd50k-eval/103')
        self.assertEqual((len(self.server.asked), got['here'], got['bytes']), (1, ['fsd50k-eval/103'], 0))
        self.whole('fsd50k-eval/103')

    def test_the_whole_import_goes_on_after_a_full_disk(self):
        with self.full_disk(), self.assertRaises(OSError):
            fsd50k.add_packs(self.release, self.library, log=lambda m: None)
        left = [p.relative_to(self.library).as_posix() for p in self.library.rglob('.*.part')]
        fsd50k.add_packs(self.release, self.library, log=lambda m: None)
        self.whole(*self.rows, left=left)

    def test_the_datasets_import_goes_on_after_a_full_disk(self):
        raw = self.library.parent / 'raw'
        raw.mkdir()
        data.dataset(raw, data.three_clips())
        with self.full_disk(), self.assertRaises(OSError):
            fsd50k.add(raw, self.library, 'eval', check_md5=False, log=lambda m: None)
        self.assertGreater(fsd50k.add(raw, self.library, 'eval', check_md5=False, log=lambda m: None)['files'], 0)


class Links(Case):
    def test_the_library_itself_may_lie_behind_a_link(self):
        real = self.library.parent / 'other_drive'
        real.mkdir()
        link_dir(self.library, real)
        self.bring('fsd50k-eval/103')
        self.assertTrue((real / 'fsd50k-eval' / '103.wav').is_file())

    def test_a_packs_folder_that_is_a_link_is_not_written_into(self):
        for where in ('outside', 'library/inside'):
            with self.subTest(where):
                target = self.library.parent / where
                target.mkdir(parents=True)
                link = self.library / ('fsd50k-eval' if where == 'outside' else 'fsd50k-dev')
                self.library.mkdir(exist_ok=True)
                link_dir(link, target)
                self.stops('is a link', f"{link.name}/{'103' if where == 'outside' else '203'}", error=samples.SampleError)
                self.assertEqual((list(target.iterdir()), self.server.asked), ([], []))                 # and nothing was asked for

    def link_file(self, link, target):
        """A link to a file; True when it is one. An account that may not make one (Windows) has the check for links told of it instead."""
        try:
            os.symlink(target, link)
            return True
        except OSError:
            for module in (samples, fetch):
                patch = mock.patch.object(module, 'is_link', lambda path, real=module.is_link: Path(path) == link or real(path))
                patch.start()
                self.addCleanup(patch.stop)

    def test_a_link_to_a_file_is_not_written_through(self):
        victim = self.library.parent / 'victim'
        (self.library / 'fsd50k-eval').mkdir(parents=True)
        self.link_file(self.library / 'fsd50k-eval' / '.104.wav.part', victim)
        self.bring('fsd50k-eval/104')
        self.assertEqual(self.held(), ['fsd50k-eval/104'])
        if self.link_file(self.library / 'fsd50k-eval' / '103.wav', victim):                    # it leads to nothing yet
            self.stops('is a link', 'fsd50k-eval/103', error=samples.SampleError)
        self.assertFalse(victim.exists())

    def test_a_lock_that_is_a_link_is_not_opened(self):
        victim = self.library.parent / 'victim'
        self.library.mkdir()
        self.link_file(self.library / '.lock', victim)
        self.stops('is a link', 'fsd50k-eval/103', error=samples.SampleError)
        with self.assertRaisesRegex(samples.SampleError, 'is a link'):
            fsd50k.add_packs(self.release, self.library, log=lambda m: None)
        self.assertFalse(victim.exists())


def layered(sound, *sources, **more):
    return dict({'id': sound, 'layers': [{'source': dict({'type': 'sample'}, **s), 'length': 0.3} for s in sources]}, **more)


class Set(Case):
    """A project of three sounds, two of them on recordings."""

    def setUp(self):
        super().setUp()
        self.project = {'schema': 'sound-effects/1', 'title': 'A set', 'seed': 7, 'sounds': [
            layered('door', {'library': 'fsd50k-eval', 'file': '103'}, {'library': 'fsd50k-eval', 'file': '104'}, category='foley'),
            layered('step', {'library': 'fsd50k-eval', 'file': ['105', {'file': '201', 'library': 'fsd50k-dev', 'offset': 0.02}, '100']},
                    category='foley', variants=2),
            {'id': 'coin', 'category': 'retro', 'recipe': 'retro.coin'}]}

    def valid(self, only=None):
        proj = project.validate(self.project)
        return dict(proj, sounds=[s for s in proj['sounds'] if only is None or s['id'] in only])


class OfAProject(Set):
    """Which recordings a project's render plays: the same answer for the message of a render and for the fetch."""

    def test_it_is_what_the_variants_play_and_no_other_take(self):
        self.assertEqual(sorted(fetch.played(self.valid())), [('fsd50k-dev', '201'), ('fsd50k-eval', '103'), ('fsd50k-eval', '104'), ('fsd50k-eval', '105')])
        self.assertEqual(sorted(fetch.played(self.valid(['step']))), [('fsd50k-dev', '201'), ('fsd50k-eval', '105')])

    def test_what_is_lacking_is_what_a_render_cannot_read(self):
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105')
        self.project['sounds'][0]['layers'][0]['source'].update(library='mine', file='door')
        library = samples.Library(self.library)
        rows, others = fetch.lacking(self.valid(), library)
        self.assertEqual(([fetch.name_of(r) for r in rows], others), (['fsd50k-dev/201'], [('mine', 'door')]))
        (self.library / 'fsd50k-eval' / '104.wav').rename(self.library.parent / 'away.wav')
        self.assertEqual([fetch.name_of(r) for r in fetch.lacking(self.valid(), library)[0]], ['fsd50k-eval/104', 'fsd50k-dev/201'])
        with listed.reading(self.library.parent / 'none'):                            # a copy of the skill without its list
            self.assertEqual(fetch.lacking(self.valid(['door']), library), ([], [('mine', 'door'), ('fsd50k-eval', '104')]))
        self.assertEqual(len(fetch.lacking(self.valid(), None)[0]), 3)

    def test_the_command_fetches_what_the_project_plays(self):
        path = self.library.parent / 'project.json'
        path.write_text(json.dumps(self.project), encoding='utf-8')
        code, out = told('--library', self.library, '--fetch-project', path, '--sound', 'step')
        self.assertEqual(code, 0, out)
        self.whole('fsd50k-dev/201', 'fsd50k-eval/105')
        code, out = told('--library', self.library, '--fetch-project', path)
        self.assertEqual(code, 0, out)
        self.assertIn('2 recordings', out)
        self.whole('fsd50k-dev/201', 'fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105')
        code, out = told('--library', self.library, '--fetch-project', path)
        self.assertEqual((code, len(self.server.asked)), (0, 4), out)
        self.assertIn('nothing to fetch', out)

    def test_one_that_was_changed_is_not_called_here(self):
        """A render refuses it, so the command that is to bring what a render lacks says so too, and what to do."""
        path = self.library.parent / 'project.json'
        path.write_text(json.dumps(self.project), encoding='utf-8')
        self.assertEqual(told('--library', self.library, '--fetch-project', path)[0], 0)
        (self.library / 'fsd50k-eval' / '104.wav').write_bytes(b'edited')
        code, out = told('--library', self.library, '--fetch-project', path)
        self.assertEqual((code, len(self.server.asked)), (1, 4), out)
        self.assertRegex(out, r'104\.wav is not the recording.*move it away')
        code, out = ran('render', path, '--output', self.library.parent / 'r1', '--no-page', '--samples', self.library)
        self.assertEqual(code, 1)
        self.assertRegex(out, r'104\.wav.*has changed.*move it away')

    def test_one_of_the_persons_own_that_was_changed_is_left_to_the_render(self):
        """It is no recording of the release, but it is here: the fetch has nothing to say of it."""
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105', 'fsd50k-dev/201')
        index = self.index()
        row = dict(next(r for r in index['files'] if r['file'] == '103'), library='mine', file='door', path='mine/door.wav')
        samples._write_index(self.library, dict(index, packs=dict(index['packs'], mine=dict(index['packs']['fsd50k-eval'], title='My own')), files=index['files'] + [row]))
        (self.library / 'mine').mkdir()
        (self.library / 'mine' / 'door.wav').write_bytes(b'edited')
        self.project['sounds'][0]['layers'][0]['source'].update(library='mine', file='door')
        path = self.library.parent / 'project.json'
        path.write_text(json.dumps(self.project), encoding='utf-8')
        code, out = told('--library', self.library, '--fetch-project', path)
        self.assertEqual(code, 0, out)
        self.assertIn('nothing to fetch', out)
        self.assertNotIn('mine/door', out)

    def test_a_sound_the_project_does_not_have_is_said(self):
        path = self.library.parent / 'project.json'
        path.write_text(json.dumps(self.project), encoding='utf-8')
        code, out = told('--library', self.library, '--fetch-project', path, '--sound', 'gate')
        self.assertEqual((code, self.server.asked), (1, []))
        self.assertIn('no sound gate', out)

    def test_recordings_that_are_not_the_releases_are_named(self):
        self.project['sounds'][0]['layers'][0]['source'].update(library='mine', file='door')
        path = self.library.parent / 'project.json'
        path.write_text(json.dumps(self.project), encoding='utf-8')
        code, out = told('--library', self.library, '--fetch-project', path)
        self.assertEqual(code, 0, out)
        self.whole('fsd50k-dev/201', 'fsd50k-eval/104', 'fsd50k-eval/105')
        self.assertRegex(out, 'mine/door.*not.*release')


def ran(*args):
    """(exit code, what it printed) of an sfx.py command in this process, with no wait between tries."""
    import sfx
    out = io.StringIO()
    with contextlib.redirect_stdout(out), mock.patch.object(fetch.time, 'sleep'):
        code = sfx.main([str(a) for a in args])
    return code, out.getvalue()


def told(*args):
    return ran('samples', *args)


class Messages(Set):
    """What the commands say of a recording that is not on this computer, and that what they say works."""

    def setUp(self):
        super().setUp()
        self.path = self.library.parent / 'my project.json'
        self.path.write_text(json.dumps(self.project), encoding='utf-8')
        env = mock.patch.dict(os.environ, {samples.DEFAULT_LIBRARY_ENV: str(self.library)})
        env.start()
        self.addCleanup(env.stop)

    def render(self, *args, name='r1'):
        return ran('render', self.path, '--output', self.library.parent / name, '--no-page', *args)

    def commands(self, out):
        """The fetching commands in a message, as their words."""
        return [shlex.split(line.split('sfx.py', 1)[1], posix=os.name != 'nt') for line in out.splitlines() if 'sfx.py samples' in line and '--fetch' in line]

    def follow(self, out):
        for words in self.commands(out):
            code, said = ran(*(w.strip('"') for w in words))
            self.assertEqual(code, 0, said)

    def test_a_render_names_everything_it_lacks_and_the_command_that_brings_it(self):
        with mock.patch.object(catalogue, 'size_text', '{} bytes'.format):
            code, out = self.render()
        self.assertEqual((code, self.server.asked), (1, []))
        size = f"{sum(self.rows[n]['at'][2] for n in ('fsd50k-dev/201', 'fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105'))} bytes"
        for words in ('4 recordings', size, 'fsd50k-eval/103', 'fsd50k-dev/201', 'sk the person first'):
            self.assertIn(words, out)
        self.assertFalse((self.library.parent / 'r1').exists())
        self.assertEqual(len(self.commands(out)), 1)
        self.follow(out)
        self.assertEqual(len(self.server.asked), 4)
        code, out = self.render()
        self.assertEqual(code, 0, out)

    def test_the_recordings_come_before_a_take_that_is_lacking(self):
        """A project that lacks both: what a fetch brings is named with its command, and then what Surge XT is to play."""
        self.project['sounds'][0]['layers'].insert(0, {'source': {'type': 'surge', 'patch': 'factory/fx/plain', 'notes': [[0, 69, 0.1, 100]], 'tail': 0.1}, 'length': 0.2})
        self.path.write_text(json.dumps(self.project), encoding='utf-8')
        code, out = self.render()
        self.assertEqual((code, len(self.commands(out))), (1, 1), out)
        self.assertIn('4 recordings', out)
        self.follow(out)
        code, out = self.render()
        self.assertEqual((code, self.commands(out)), (1, []), out)
        self.assertIn('--record-takes', out)

    def test_a_render_of_one_sound_speaks_of_that_sound_only(self):
        code, out = self.render('--sound', 'step')
        self.assertEqual(code, 1)
        self.assertIn('2 recordings', out)
        self.follow(out)
        self.whole('fsd50k-dev/201', 'fsd50k-eval/105')
        self.assertEqual(self.render('--sound', 'step')[0], 0)

    def test_they_go_into_the_library_the_render_was_given(self):
        other = self.library.parent / 'on another drive'
        self.bring('fsd50k-eval/103', library=other)
        code, out = self.render('--samples', other)
        self.assertEqual(code, 1)
        self.assertIn('3 recordings', out)
        self.follow(out)
        self.nothing_kept()
        self.assertEqual(self.render('--samples', other)[0], 0)

    def test_what_the_default_library_holds_needs_no_fetch(self):
        """A folder named by mistake, such as a pack's name, is not a reason to ask the person for a download."""
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105')
        asked = len(self.server.asked)
        code, out = self.render('--samples', 'fsd50k-eval', '--sound', 'door')
        self.assertEqual((code, self.commands(out)), (1, []), out)
        for words in ('at fsd50k-eval', f'The library at {self.library} holds', 'render again without --samples'):
            self.assertIn(words, out)
        self.assertNotIn('sk the person', out)
        self.assertEqual(self.render('--sound', 'door', name='r2')[0], 0)
        code, out = self.render('--samples', 'fsd50k-eval')                                      # one it plays is not there: 201
        self.assertEqual((code, len(self.commands(out))), (1, 1), out)
        for option in ('--events', '--map', '--spectrogram'):
            code, out = told('--library', self.library.parent / 'elsewhere', option, 'fsd50k-eval/103')
            self.assertEqual((code, self.commands(out)), (1, []), out)
            self.assertIn(f'the library at {self.library} holds it', out)
            self.assertIn('without --library', out)
        self.assertEqual(len(self.server.asked), asked)

    def test_what_the_default_library_holds_is_copied_into_another(self):
        """The person said yes to what a search showed with a size: a recording this computer has is no part of that, wherever it is to go."""
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105')
        changed = self.library / 'fsd50k-eval' / '104.wav'
        changed.write_bytes(changed.read_bytes()[:-2] + b'zz')                                    # not that recording any more
        other, asked = self.library.parent / 'the game', len(self.server.asked)
        with mock.patch.object(catalogue, 'size_text', '{} bytes'.format):
            code, out = self.render('--samples', other)
        size = sum(self.rows[n]['at'][2] for n in ('fsd50k-dev/201', 'fsd50k-eval/104'))
        self.assertEqual((code, len(self.commands(out))), (1, 1), out)
        for words in ('4 recordings', f'{size} bytes to fetch', f'2 of them are in the library at {self.library} and are copied from there', 'sk the person first'):
            self.assertIn(words, out)
        self.assertEqual(len(self.server.asked), asked)
        with mock.patch.object(catalogue, 'size_text', '{} bytes'.format):
            code, out = told('--library', other, '--fetch-project', self.path, '--json')
        got = json.loads(out)
        self.assertEqual((code, got['fetched'], got['copied'], got['here'], got['bytes']), (0, ['fsd50k-eval/104', 'fsd50k-dev/201'], ['fsd50k-eval/103', 'fsd50k-eval/105'], [], size))
        self.assertEqual({name for name, *_ in self.server.asked[asked:]}, {self.place(n)[0] for n in got['fetched']})
        self.assertEqual(len(self.server.asked), asked + 2)
        self.assertEqual(self.render('--samples', other, name='r2')[0], 0)
        code, out = told('--library', self.library.parent / 'a third', '--fetch', 'fsd50k-eval/103')
        self.assertEqual((code, len(self.server.asked)), (0, asked + 2), out)
        self.assertIn(f'1 recording copied from the library at {self.library}', out)
        self.assertIn('--events PACK/FILE', out)                                                 # the next step, as after a fetch

    def test_the_games_own_recordings_stay_the_ones_it_plays(self):
        """The default library holds the release's, another folder the game's own: they play together, and no other recording takes the place of one under the same name."""
        def own(library, pitch, licence='own', author=''):
            folder = self.library.parent / f'step {pitch}'
            folder.mkdir(exist_ok=True)
            (folder / 'step.wav').write_bytes(ts.wav_bytes(ts.tone(pitch, 0.3)))
            samples.add(folder, library, licence=licence, author=author, pack='game', confirm_licence=True)
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105')
        asked, game = len(self.server.asked), self.library.parent / 'the game'
        own(game, 300)
        self.project['sounds'].append(layered('own_step', {'library': 'game', 'file': 'step'}, category='foley'))
        self.path.write_text(json.dumps(self.project), encoding='utf-8')
        given = ('--sound', 'door', '--sound', 'own_step', '--samples', game)
        code, out = self.render(*given)
        self.assertEqual((code, self.commands(out)), (1, []), out)
        self.assertIn(f'render again with --samples "{self.library}" as well', out)
        self.assertEqual(self.render(*given, '--samples', self.library, name='r2')[0], 0)
        own(self.library, 300)                                                                   # the very same step: that library is enough
        self.assertIn('render again without --samples', self.render(*given)[1])
        self.assertEqual(self.render(*given[:-2], name='r3')[0], 0)
        for name, *step in (('another game', 500), ('bought', 300, 'CC-BY-4.0', 'Ann Example')):   # another step under the name, or this one under terms that ask for credit
            other = self.library.parent / name
            own(other, *step)                                                                    # neither alone nor beside it
            code, out = self.render(*given[:-1], other)
            self.assertEqual((code, len(self.commands(out))), (1, 1), out)
            for words in ('render again with', 'sk the person', 'MB'):                           # that library gets a copy of them, and nothing is fetched
                self.assertNotIn(words, out.replace('render again:', ''))
            self.follow(out)
            self.assertEqual(self.render(*given[:-1], other, name=f'with {name}')[0], 0)
        self.assertEqual(len(self.server.asked), asked)

    def test_a_search_in_another_library_tells_what_the_default_one_holds(self):
        """Another library named, by mistake or not, makes no download of what is on this computer."""
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104')
        other, held = ('--library', self.library.parent / 'elsewhere'), ('fsd50k-eval/103', 'fsd50k-eval/104')
        code, out = told(*other, '--find', 'clip', '--limit', '0')
        self.assertEqual(code, 0, out)
        rows = [line for line in out.splitlines() if line.startswith('  fsd50k-')]
        self.assertEqual(len(rows), len(self.rows), out)
        for line in rows:
            self.assertEqual('to fetch' in line, line.split()[0] not in held, line)
        self.assertIn(f'The library at {self.library} holds 2 of them already: ask again without --library', out)
        self.assertNotIn('Not on this computer', out)
        self.assertEqual(len(self.commands(out)), 1)                                               # for the others
        given = json.loads(told(*other, '--find', 'clip', '--json')[1])['to_fetch']
        self.assertEqual({f"{f['library']}/{f['file']}": f.get('held_at') for f in given}, {n: str(self.library) if n in held else None for n in self.rows})
        code, out = told(*other, '--find', 'clip 103', '--limit', '1')
        self.assertEqual((code, self.commands(out)), (0, []), out)
        self.assertNotIn('sk the person', out)
        for what in ('--labels', '--limit=1'):                                                     # the classes, and a library's own recordings
            code, out = told('--library', self.library.parent / 'elsewhere', what)
            self.assertEqual(code, 0, out)
        self.assertIn(f'{len(self.rows) - 2} of the recordings are not on this computer', told(*other, '--labels')[1])
        self.assertIn('Not on this computer yet', told('--library', self.library, '--find', 'clip')[1])

    def test_a_search_says_what_fetching_takes_where_the_default_library_holds_a_changed_file(self):
        """A fetch into another library copies only what still is the recording, and brings the rest from the release: the person has seen the size of all that is fetched."""
        names = ['fsd50k-eval/103', 'fsd50k-eval/104']
        self.bring(*names)
        changed = self.library / 'fsd50k-eval' / '104.wav'
        changed.write_bytes(changed.read_bytes()[:-2] + b'zz')
        other = ('--library', self.library.parent / 'elsewhere')
        given = {f"{f['library']}/{f['file']}": f for f in json.loads(told(*other, '--find', 'clip', '--json')[1])['to_fetch']}
        self.assertEqual([given[name].get('held_at') for name in names], [str(self.library), None])
        code, out = told(*other, '--find', 'clip', '--limit', '0')
        rows = {line.split()[0]: line for line in out.splitlines() if line.startswith('  fsd50k-')}
        self.assertEqual((code, ['to fetch' in rows[name] for name in names]), (0, [False, True]), out)
        self.assertIn('holds 1 of them already', out)
        got = json.loads(told(*other, '--fetch', *names, '--json')[1])
        self.assertEqual((got['copied'], got['fetched'], got['bytes']), (names[:1], names[1:], given[names[1]]['bytes_to_fetch']))

    def test_a_default_library_that_cannot_be_read_holds_nothing(self):
        """Its index was cut short, say, by a full disk: what is asked of another library is answered all the same, and what is asked of it says what is wrong."""
        other = self.library.parent / 'another'
        self.bring('fsd50k-eval/103', library=other)
        self.library.mkdir()
        for damaged in (b'{"schema": "sfx-samples/1", "packs": {"fsd', b'', b'\xff\xfe{', b'[]', b'{}', json.dumps(dict(samples.load_index(other), packs={})).encode('utf-8')):
            (self.library / samples.INDEX).write_bytes(damaged)
            for words in (['--labels'], ['--labels', '--json'], ['--find', 'clip'], ['--find', 'clip', '--json']):
                code, out = told('--library', other, *words)
                self.assertEqual(code, 0, out)
            self.assertEqual(len(json.loads(out)['to_fetch']), len(self.rows) - 1)
            code, out = self.render('--samples', other)
            self.assertEqual((code, len(self.commands(out))), (1, 1), out)
            for code, out in (told('--find', 'clip'), told('--fetch', 'fsd50k-eval/104'), self.render()):
                self.assertEqual((code, len(out.splitlines())), (1, 1), out)
                self.assertIn(str(self.library / samples.INDEX), out)
            self.assertIn(str(self.library / samples.INDEX), ran('doctor')[1])
            self.assertEqual((self.library / samples.INDEX).read_bytes(), damaged)

    def test_an_index_that_reads_but_holds_no_library_is_damaged_too(self):
        """Every command that opens one says so in the words it has for a cut one (the test before)."""
        self.library.mkdir()
        path = self.library / samples.INDEX
        for packs, files in ((None, []), ({}, None), ([], []), ({}, {}), ({}, 'files'), ({}, ['a']), ({}, [None]), ({'mine': {}}, [{'library': 'mine'}]), ({'mine': {}}, [{'file': 'a'}]), ({'mine': {}}, [{'library': ['mine'], 'file': 'a'}])):
            whole = {'schema': samples.SCHEMA, 'packs': packs, 'files': files}
            for held in (whole, {k: v for k, v in whole.items() if v is not None}):
                path.write_text(json.dumps(held), encoding='utf-8')
                with self.assertRaises(samples.SampleError, msg=held) as caught:
                    samples.load_index(self.library)
                self.assertIn(f'{path} is damaged', str(caught.exception))
        path.write_text(json.dumps(samples.new_index()), encoding='utf-8')
        self.assertEqual(samples.load_index(self.library), samples.new_index())
        with mock.patch.object(samples.Path, 'read_text', side_effect=PermissionError(13, 'Permission denied')), self.assertRaises(samples.SampleError) as caught:
            samples.load_index(self.library)
        self.assertIn(f'{path} cannot be read (Permission denied)', str(caught.exception))

    def test_a_library_that_is_still_to_be_made_lacks_everything(self):
        """The person names the folder their recordings are to go to before anything is in it: the render sends them there, not to the whole selection."""
        new, empty, other = (self.library.parent / name for name in ('not made yet', 'made but empty', 'holds other things'))
        empty.mkdir()
        other.mkdir()
        (other / 'notes.txt').write_bytes(b'mine')
        for folder in (new, empty, other):
            with self.subTest(folder=folder.name):
                code, out = self.render('--samples', folder, name=f'first {folder.name}')
                self.assertEqual(code, 1)
                for words in ('4 recordings', f'at {folder}', 'sk the person first'):
                    self.assertIn(words, out)
                self.assertNotIn('download', out)
                self.follow(out)
                code, out = self.render('--samples', folder, name=f'second {folder.name}')
                self.assertEqual(code, 0, out)
        self.assertEqual((other / 'notes.txt').read_bytes(), b'mine')
        self.nothing_kept()

    def test_one_of_several_libraries_may_still_be_to_be_made(self):
        one, new = self.library.parent / 'one', self.library.parent / 'not made yet'
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105', library=one)
        code, out = self.render('--samples', new, '--samples', one)
        self.assertEqual((code, len(self.commands(out))), (1, 1), out)
        self.assertIn(f'at {new}, {one}', out)
        self.follow(out)
        code, out = self.render('--samples', new, '--samples', one)
        self.assertEqual(code, 0, out)

    def test_a_pack_of_the_persons_own_is_asked_of_the_library_named(self):
        self.project['sounds'] = [layered('mine', {'library': 'mine', 'file': 'door'}, category='foley')]
        self.path.write_text(json.dumps(self.project), encoding='utf-8')
        folder = self.library.parent / 'not made yet'
        code, out = self.render('--samples', folder)
        self.assertEqual(code, 1)
        self.assertRegex(out, "no pack 'mine'.*not made yet")

    def test_of_several_libraries_each_gets_its_own_packs(self):
        one, two = self.library.parent / 'one', self.library.parent / 'two'
        self.bring('fsd50k-eval/103', library=one)
        self.bring('fsd50k-dev/200', library=two)
        code, out = self.render('--samples', one, '--samples', two)
        self.assertEqual((code, len(self.commands(out))), (1, 2), out)
        self.follow(out)
        code, out = self.render('--samples', one, '--samples', two)
        self.assertEqual(code, 0, out)

    def test_a_recording_of_the_persons_own_is_named_beside_them(self):
        self.project['sounds'][0]['layers'][0]['source'].update(library='mine', file='door')
        self.path.write_text(json.dumps(self.project), encoding='utf-8')
        code, out = self.render()
        self.assertEqual(code, 1)
        self.assertIn('3 recordings', out)
        self.assertRegex(out, 'mine/door.*not.*release')
        self.follow(out)
        code, out = self.render()
        self.assertEqual(code, 1)
        self.assertIn("no pack 'mine'", out)

    def test_one_whose_file_is_gone_is_named_too(self):
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-eval/105', 'fsd50k-dev/201')
        (self.library / 'fsd50k-eval' / '104.wav').rename(self.library.parent / 'away.wav')
        code, out = self.render()
        self.assertEqual(code, 1)
        self.assertIn('1 recording ', out)
        self.follow(out)
        self.assertEqual(self.render()[0], 0)

    def test_a_look_at_one_that_is_not_here_names_the_command(self):
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104')
        (self.library / 'fsd50k-eval' / '104.wav').rename(self.library.parent / 'away.wav')
        for option in ('--events', '--map', '--spectrogram'):
            for case, folder, name in (('no library', 'none', 'fsd50k-eval/105'), ('not in it', 'library', 'fsd50k-eval/105'), ('gone', 'library', 'fsd50k-eval/104')):
                with self.subTest(option=option, case=case):
                    code, out = told('--library', self.library.parent / folder, option, name)
                    self.assertEqual(code, 1)
                    self.assertIn(f'--fetch {name}', out)
                    self.assertIn(catalogue.size_text(self.rows[name]['at'][2]), out)
                    self.assertIn(str(self.library.parent / folder), out)
        self.assertIn("no recording '9' in fsd50k-eval", told('--events', 'fsd50k-eval/9')[1])
        self.assertIn("no pack 'mine'", told('--events', 'mine/door')[1])
        self.assertEqual(told('--events', 'fsd50k-eval/103')[0], 0)

    def test_doctor_says_how_many_can_be_fetched(self):
        out = ran('doctor', '--music-skill', '')[1]
        self.assertRegex(out, 'sample library: none yet.*12 recordings.*one at a time')
        self.bring('fsd50k-eval/103')
        self.assertRegex(ran('doctor', '--music-skill', '')[1], 'sample library: .*1 recordings, 1 pass.*; 11 more.*one at a time')

    def test_doctor_counts_no_recording_whose_file_is_gone(self):
        self.bring('fsd50k-eval/103', 'fsd50k-eval/104', 'fsd50k-dev/201')
        (self.library / 'fsd50k-eval' / '104.wav').rename(self.library.parent / 'away.wav')
        self.assertRegex(ran('doctor', '--music-skill', '')[1], 'sample library: .*2 recordings, 2 pass.*; the file of 1 more is gone; 10 more.*one at a time')
        (self.library / 'fsd50k-dev').rename(self.library.parent / 'away')
        self.assertRegex(ran('doctor', '--music-skill', '')[1], 'sample library: .*1 recordings, 1 pass.*; the files of 2 more are gone; 11 more')


class Command(Case):
    def test_it_says_what_it_brought_and_where(self):
        code, out = told('--library', self.library, '--fetch', 'fsd50k-eval/103', '--fetch', 'fsd50k-dev/201', 'fsd50k-dev/202')
        self.assertEqual(code, 0, out)
        self.whole('fsd50k-eval/103', 'fsd50k-dev/201', 'fsd50k-dev/202')
        for words in ('3 recordings', str(self.library), self.server.url, 'clip 103', '--events'):
            self.assertIn(words, out)
        self.assertEqual(len(re.findall(r"(?m)^  fsd50k-\w+/\d+  0\.40 s  'clip \d+'  0\.0\d MB; one sound of 0\.40 s$", out)), 3, out)

    def test_its_json_is_for_programs(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code, out = told('--library', self.library, '--fetch', 'fsd50k-eval/103', '--json')
        self.assertEqual(code, 0, out)
        got = json.loads(out)
        self.assertEqual((got['fetched'], got['here'], got['library']), (['fsd50k-eval/103'], [], str(self.library)))
        self.assertIn('1 recording', err.getvalue())

    def test_a_failure_is_said_and_fails(self):
        self.server.script = ['ok', ('status', 404)]
        code, out = told('--library', self.library, '--fetch', 'fsd50k-eval/103', 'fsd50k-eval/104')
        self.assertEqual(code, 1)
        self.assertIn('1 of 2', out)
        self.assertIn('update the skill', out)

    def test_without_a_network_it_gives_the_command_for_the_persons_own_terminal(self):
        with mock.patch.object(fsd50k, '_urlopen', side_effect=urllib.error.URLError(OSError('no route'))):
            code, out = told('--library', self.library, '--fetch', 'fsd50k-eval/103', 'fsd50k-eval/104')
        self.assertEqual(code, 1)
        line = next(text for text in out.splitlines() if 'sfx.py' in text)
        self.assertIn(str(helpers.SCRIPTS / 'sfx.py'), line)
        self.assertIn(str(self.library.resolve()), line)
        self.assertTrue(line.rstrip().endswith('--fetch fsd50k-eval/103 fsd50k-eval/104'), line)

    def test_a_folder_that_cannot_be_written_names_another_way(self):
        self.library.write_bytes(b'a file, not a folder')
        code, out = told('--library', self.library, '--fetch', 'fsd50k-eval/103')
        self.assertEqual(code, 1)
        self.assertIn('--library', out)


class TheReleaseCheck(Case):
    """tools/check_release.py, against a stand-in of the release."""

    def setUp(self):
        super().setUp()
        import check_release
        self.check = check_release
        self.pack_index = fsd50k.read_pack_index(self.release)
        for patch in (mock.patch.object(fsd50k, 'RELEASE_URL', self.server.url), mock.patch('builtins.print')):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_list_that_says_what_the_index_says_passes(self):
        self.pack_index['files'][0]['title'] += chr(0x8E)                 # which the list leaves out
        self.check.check_list(self.pack_index)

    def test_an_entry_that_differs_or_is_missing_is_named(self):
        for change in (lambda rows: rows[3].update(author='another'), lambda rows: rows.pop(3), lambda rows: rows[3].update(sha256='0' * 64)):
            index = json.loads(json.dumps(self.pack_index))
            path = index['files'][3]['path']
            change(index['files'])
            with self.assertRaisesRegex(SystemExit, path):
                self.check.check_list(index)
        self.pack_index['parts'][0]['bytes'] += 1
        with self.assertRaisesRegex(SystemExit, 'parts'):
            self.check.check_list(self.pack_index)

    def test_one_of_every_part_is_fetched_and_the_example_rendered(self):
        path = self.library.parent / 'example.json'
        path.write_text(json.dumps({'schema': 'sound-effects/1', 'title': 'A set', 'seed': 7, 'sounds': [
            layered('door', {'library': 'fsd50k-eval', 'file': '103'}, category='foley')]}), encoding='utf-8')
        with mock.patch.object(self.check, 'EXAMPLE', path):
            self.check.check_fetching()
            self.assertEqual({name for name, _, _ in self.server.asked}, {p['name'] for p in catalogue.load()['parts']})
            self.server.script = [('status', 404)]
            with self.assertRaises(fetch.FetchError):
                self.check.check_fetching()


class Making(unittest.TestCase):
    """tools/make_fsd50k_packs.py follows an example's recordings as a render does."""

    def test_a_take_with_its_own_library_is_that_librarys(self):
        folder = helpers.scratch('fetch_example_files')
        (folder / 'one.json').write_text(json.dumps({'sounds': [layered('x', {'library': 'fsd50k-eval', 'file': [
            '105', {'file': '201', 'library': 'fsd50k-dev'}]})]}), encoding='utf-8')
        self.assertEqual(set(maker.example_files(folder)), {('fsd50k-eval', '105'), ('fsd50k-dev', '201')})


if __name__ == '__main__':
    unittest.main()
