"""The list of the release's recordings that ships with the skill: written from the packs, read, and searched with nothing downloaded."""
import contextlib
import hashlib
import io
import json
import re
import unicodedata
import unittest
import zipfile
import zlib
from pathlib import Path
from unittest import mock

import helpers
import make_fsd50k_packs as maker
import test_fsd50k_packs as packs
from sfxlib import catalogue, fsd50k, samples, shapes

URL = 'https://example.invalid/r'
MEASURED = {'peak_db': -6.0, 'clipped_runs': 0, 'floor_db': -40.5, 'range_db': 30.0, 'top_db': -20.0}


def setUpModule():
    """The packs made here are stand-ins, and this version accepts only the published index."""
    global _published
    _published = mock.patch.object(fsd50k, 'RELEASE_INDEX_SHA256', '')
    _published.start()


def tearDownModule():
    _published.stop()


def stand_in(folder, count=6, part_bytes=None):
    """(the packs' folder, the list's folder) of a small release made in `folder`, every recording of its library passing."""
    index = packs.stand_in_library(folder / 'source', count)
    for i, r in enumerate(index['files']):                                       # none as clean as another
        r.update(screen=[], licence='CC0-1.0', measures=dict(MEASURED, range_db=round(40 - 1.7 * i, 1)))
    samples._write_index(folder / 'source', index)
    maker.build(folder / 'source', folder / 'release', log=lambda m: None, also=(), **({'part_bytes': part_bytes} if part_bytes else {}))
    maker.make_list(folder / 'release', folder / 'list', url=URL, log=lambda m: None)
    return folder / 'release', folder / 'list'


def reading(folder):
    """The skill reading the list in `folder` in place of its own."""
    return mock.patch.object(catalogue, 'FOLDER', folder)


class Writing(unittest.TestCase):
    def test_it_says_where_each_recordings_bytes_lie(self):
        folder = helpers.scratch('catalogue_where')
        release, path = stand_in(folder, part_bytes=80_000)
        with reading(path):
            listing = catalogue.load()
        self.assertGreater(len(listing['parts']), 1)
        self.assertEqual(len(listing['files']), 12)
        for row in listing['files']:
            part, start, size, full = row['at']
            data = (release / listing['parts'][part]['name']).read_bytes()[start:start + size]
            blob = zlib.decompressobj(-zlib.MAX_WBITS).decompress(data)
            self.assertEqual((len(blob), hashlib.sha256(blob).hexdigest()), (full, row['sha256']), row['path'])

    def test_it_says_what_each_holds(self):
        folder = helpers.scratch('catalogue_shapes')
        release, path = stand_in(folder)
        with reading(path):
            listing = catalogue.load()
            for row in listing['files']:
                x, rate = samples.decode(folder / 'source' / row['path'])
                self.assertEqual(catalogue.shape(row), shapes.read(x, rate))
                self.assertEqual(shapes.said(catalogue.shape(row)), 'one sound of 0.40 s')
            self.assertIsNone(catalogue.shape(dict(row, sha256='0' * 64)))                        # another file under that name
            self.assertIsNone(catalogue.shape({}))
        with reading(folder / 'nowhere'):
            self.assertIsNone(catalogue.shape(row))

    def test_that_is_written_anew_after_a_change_of_how_it_is_read(self):
        """The recordings of the release are no part of the project: a library that holds them is enough, and nothing else of the list changes."""
        folder = helpers.scratch('catalogue_renewed')
        release, path = stand_in(folder)
        as_it_was = {p.name: p.read_bytes() for p in path.iterdir()}
        for p in path.glob('*.csv'):                                                             # as a release from before had it, without the column
            rows = [line.rsplit(',', 1)[0] for line in p.read_text(encoding='utf-8').splitlines()]
            p.write_bytes(('\n'.join(rows) + '\n').encode('utf-8'))
        with reading(path), self.assertRaises(samples.SampleError):
            catalogue.load()
        maker.renew_shapes(folder / 'source', path, log=lambda m: None, workers=2)
        self.assertEqual({p.name: p.read_bytes() for p in path.iterdir()}, as_it_was)
        gone = folder / 'source' / 'fsd50k-dev' / '201.wav'
        sound = gone.read_bytes()
        gone.write_bytes(sound[:-2] + b'zz')
        with self.assertRaisesRegex(SystemExit, '201.wav: not the recording that the list tells of'):
            maker.renew_shapes(folder / 'source', path, log=lambda m: None, workers=2)
        gone.rename(gone.with_suffix('.elsewhere'))
        with self.assertRaisesRegex(SystemExit, "lacks 1 of the list's 12 recordings, 201.wav for one"):
            maker.renew_shapes(folder / 'source', path, log=lambda m: None, workers=2)
        self.assertEqual({p.name: p.read_bytes() for p in path.iterdir()}, as_it_was)

    def test_its_entries_are_the_packs_own(self):
        folder = helpers.scratch('catalogue_entries')
        release, path = stand_in(folder)
        index = fsd50k.read_pack_index(release)
        with reading(path):
            listing = catalogue.load()
        self.assertEqual([{k: v for k, v in r.items() if k != 'at'} for r in listing['files']], index['files'])
        self.assertEqual(listing['packs'], index['packs'])
        self.assertEqual((listing['url'], listing['index_sha256']), (URL, fsd50k.sha256_of(release / fsd50k.PACK_INDEX)))

    def test_a_long_list_goes_into_several_small_tables(self):
        folder = helpers.scratch('catalogue_tables')
        with mock.patch.object(maker, 'TABLE_BYTES', 600):
            _, path = stand_in(folder)
        tables = sorted(p.name for p in path.glob('*.csv'))
        self.assertGreater(len(tables), 2)
        self.assertLessEqual(max(p.stat().st_size for p in path.glob('*.csv')), 600)
        with reading(path):
            self.assertEqual(len(catalogue.load()['files']), 12)

    def test_text_that_needs_quoting_comes_back_whole(self):
        folder = helpers.scratch('catalogue_quoting')
        index = packs.stand_in_library(folder / 'source')
        for r in index['files']:
            r.update(screen=[], licence='CC0-1.0', measures=dict(MEASURED), labels=['Door', 'Wind_chime'], tags=['old-door', 'x'], predominant=False)
        title = 'a "slam", heavy; ' + chr(0xE9) + chr(0x6728)
        index['files'][0].update(title=title, screen=['noisy', 'not predominant'], author=chr(0x8E) + 'one')
        samples._write_index(folder / 'source', index)
        maker.build(folder / 'source', folder / 'release', log=lambda m: None, also=[('fsd50k-eval', '100')])
        maker.make_list(folder / 'release', folder / 'list', url=URL, log=lambda m: None)
        with reading(folder / 'list'):
            row = next(r for r in catalogue.load()['files'] if r['file'] == '100')
        self.assertEqual((row['title'], row['screen'], row['labels'], row['tags'], row['predominant']),
                         (title, ['noisy', 'not predominant'], ['Door', 'Wind_chime'], ['old-door', 'x'], False))
        self.assertEqual(row['author'], 'one')                                        # without the control character

    def test_a_place_is_read_from_the_members_own_header(self):
        folder = helpers.scratch('catalogue_extra')
        info = zipfile.ZipInfo('fsd50k-eval/1.wav')
        info.compress_type, info.extra = zipfile.ZIP_DEFLATED, bytes((0xFE, 0xCA, 4, 0)) + b'more'
        with zipfile.ZipFile(folder / 'part.zip', 'w') as z:
            z.writestr(info, b'sound' * 100)
        start, size, full = maker.places(folder / 'part.zip')['fsd50k-eval/1.wav']
        data = (folder / 'part.zip').read_bytes()[start:start + size]
        self.assertEqual((zlib.decompress(data, -zlib.MAX_WBITS), full), (b'sound' * 100, 500))

    def test_a_part_that_is_not_the_indexs_is_refused(self):
        folder = helpers.scratch('catalogue_other_part')
        release, _ = stand_in(folder)
        part = next(release.glob('*.zip'))
        part.write_bytes(part.read_bytes() + b'\0')
        with self.assertRaisesRegex(SystemExit, 'not the one'):
            maker.make_list(release, folder / 'other', url=URL, log=lambda m: None)
        self.assertFalse((folder / 'other').exists())

    def test_a_place_that_holds_another_recording_is_refused(self):
        folder = helpers.scratch('catalogue_swapped')
        release, _ = stand_in(folder)
        real = maker.places

        def swapped(path):
            out = real(path)
            first, second = list(out)[:2]
            out[first], out[second] = out[second], out[first]
            return out
        with mock.patch.object(maker, 'places', swapped), self.assertRaisesRegex(SystemExit, 'not the recording'):
            maker.make_list(release, folder / 'other', url=URL, log=lambda m: None)


class Reading(unittest.TestCase):
    def test_a_withdrawn_recording_is_not_in_it(self):
        _, path = stand_in(helpers.scratch('catalogue_withdrawn'))
        with reading(path), mock.patch.object(fsd50k, 'WITHDRAWN', frozenset({'100'})):
            listing = catalogue.load()
        self.assertEqual(len(listing['files']), 11)
        self.assertNotIn('100', [r['file'] for r in listing['files']])

    def changed(self, folder, name, change, table='fsd50k-eval-1.csv'):
        """A copy of the list in `folder` with one of its files put through `change`."""
        out = folder.parent / f'wrong_{name}'
        out.mkdir()
        for p in folder.iterdir():
            text = p.read_text(encoding='utf-8')
            (out / p.name).write_bytes((change(text) if p.name == table else text).encode('utf-8'))
        return out

    def refused(self, folder):
        with reading(folder), self.assertRaisesRegex(samples.SampleError, 'install the skill again'):
            catalogue.load()

    def test_a_list_that_is_missing_or_damaged_says_so(self):
        folder = helpers.scratch('catalogue_damaged')
        _, path = stand_in(folder)
        self.refused(folder / 'none')
        for name, table, change in (('cut', 'fsd50k-eval-1.csv', lambda text: text[:-60]), ('short', 'fsd50k-eval-1.csv', lambda text: ''.join(text.splitlines(True)[:-1])),
                                    ('columns', 'fsd50k-eval-1.csv', lambda text: text.replace('sha256', 'md5')),
                                    ('kind', 'release.json', lambda text: text.replace('recordings/1', 'recordings/2')),
                                    ('json', 'release.json', lambda text: text[:-20]), ('list', 'release.json', lambda text: '[]')):
            with self.subTest(name):
                self.refused(self.changed(path, name, change, table))

    def test_a_line_that_could_lead_elsewhere_is_refused(self):
        _, path = stand_in(helpers.scratch('catalogue_wrong_line'))
        with reading(path):
            row = catalogue.load()['files'][0]
            size = catalogue.load()['parts'][0]['bytes']
        place = ','.join(map(str, row['at'][1:]))
        for name, old, new in (('file', '\n100,', '\n../100,'), ('sum', row['sha256'], 'x' * 64), ('part', f',0,{place},', f',9,{place},'),
                               ('before', f',0,{place},', f",0,-5,{','.join(place.split(',')[1:])},"),
                               ('past', f',0,{place},', f",0,{size - 5},{','.join(place.split(',')[1:])},"),
                               ('large', f',0,{place},', f",0,{','.join(place.split(',')[:2])},{2 ** 40},"),
                               ('empty', f',0,{place},', f",0,{place.split(',')[0]},0,{place.split(',')[2]},"),
                               ('shape', f',0,{place},1 0 1 0 40 ', f',0,{place},1 0 1 0 forty ')):
            def change(text):
                self.assertEqual(text.count(old), 1, name)
                return text.replace(old, new)
            with self.subTest(name):
                self.refused(self.changed(path, name, change))
        (path.parent / 'fsd50k-eval-1.csv').write_bytes((path / 'fsd50k-eval-1.csv').read_bytes())           # one that could be read there
        for name, old, new in (('table', '"fsd50k-eval-1.csv"', '"../fsd50k-eval-1.csv"'), ('zip', '"fsd50k-cc0-01.zip"', '"../../other.zip"')):
            with self.subTest(name):
                self.refused(self.changed(path, name, lambda text: text.replace(old, new), 'release.json'))


def told(*args):
    """(exit code, what it printed, what it said on stderr) of `sfx.py samples` in this process."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        code, out = packs.command('samples', *args)
    return code, out, err.getvalue()


class Searching(unittest.TestCase):
    """A search of the release's recordings with nothing downloaded, and beside a library that holds some of them."""

    def setUp(self):
        self.folder = helpers.scratch(f'catalogue_search_{self._testMethodName}')
        self.release, path = stand_in(self.folder)
        self.library = self.folder / 'library'
        patch = reading(path)
        patch.start()
        self.addCleanup(patch.stop)

    def hold(self, *files):
        """A library that holds these recordings of the release (all of them when none is named)."""
        index = fsd50k.read_pack_index(self.release)
        held = samples.new_index()
        held['files'] = [r for r in index['files'] if not files or r['file'] in files]
        held['packs'] = {k: dict(v, files=sum(r['library'] == k for r in held['files'])) for k, v in index['packs'].items()
                         if any(r['library'] == k for r in held['files'])}
        for r in held['files']:
            (self.library / r['library']).mkdir(parents=True, exist_ok=True)
            (self.library / r['path']).write_bytes((self.folder / 'source' / r['path']).read_bytes())
        samples._write_index(self.library, held)

    def rows(self, out):
        return re.findall(r'^  (fsd50k-(?:eval|dev)/\d+) ', out, re.M)

    def test_without_a_library_it_finds_what_can_be_fetched(self):
        code, out, _ = told('--library', self.library, '--find', 'clip')
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.rows(out)), 12)
        self.assertIn('12 recordings match', out)
        self.assertIn('--fetch PACK/FILE', out)
        self.assertIn('ask the person first', out)
        self.assertIn(str(self.library), out)
        self.assertRegex(out, r"fsd50k-eval/100  0\.40 s mono  'clip 100' by author100 \[Door\] .*passes; one sound of 0\.40 s; 0\.0\d MB to fetch")
        self.assertFalse(self.library.exists())                                           # a search makes nothing

    def test_what_is_here_already_is_said_to_need_no_fetch(self):
        """An agent that is to ask before it fetches must see that these need no question."""
        said = 'They are on this computer already: a layer plays them as they are, nothing to fetch'
        self.assertNotIn(said, told('--library', self.library, '--find', 'clip')[1])                                             # none is
        self.hold('100', '201')
        out = told('--library', self.library, '--find', 'clip')[1]
        self.assertRegex(out, rf"(?m)^2 recordings match 'clip'\. {said}$")
        self.assertRegex(out, r"(?m)^10 more recordings match 'clip'$")
        self.assertIn(f"2 recordings match 'clip' (the best 1 shown; --limit 0 lists all). {said}", told('--library', self.library, '--find', 'clip', '--limit', '1')[1])
        for text, words in (('nowhere', "0 recordings match 'nowhere'"), ('100', "1 recording matches '100'. It is on this computer already: a layer plays it as it is, nothing to fetch")):
            self.assertIn(words, told('--library', self.library, '--find', text)[1].splitlines())
        for name, gone in (('fsd50k-eval/100', '1 whose file is gone'), ('fsd50k-dev/201', '2 whose files are gone')):
            (self.library / f'{name}.wav').replace(self.library / f"{name.replace('/', '_')}.elsewhere")
            for limit in ((), ('--limit', '1')):                                                  # of those that are not shown too
                self.assertRegex(told('--library', self.library, '--find', 'clip', *limit)[1], rf"(?m)^2 recordings match 'clip'.*\. {said} but {gone}$")

    def test_a_size_is_told_rounded_up(self):
        """The person says yes to a size: none is told smaller than what is fetched, and none reads as nothing."""
        self.assertEqual([catalogue.size_text(n) for n in (2412, 44000, 90_000, 90_001, 312000, 12_400_000, 12_400_001)],
                         ['0.01 MB', '0.05 MB', '0.09 MB', '0.1 MB', '0.4 MB', '12.4 MB', '12.5 MB'])
        for size in range(1, 3_000_000, 3_331):
            told = float(catalogue.size_text(size).split()[0]) * 1e6
            self.assertTrue(size <= told + 1e-6 and told < size + (100_000 if size > 90_000 else 10_000), (size, told))

    def test_it_says_whose_each_recording_is(self):
        """One character's cries come from one person or one animal, and recordings of one author are where to look for them."""
        self.hold('100')
        index = json.loads((self.library / samples.INDEX).read_text(encoding='utf-8'))
        index['files'][0]['author'] = 'someone' + '@' + 'example.org'                     # an older library may hold an address
        samples._write_index(self.library, index)
        out = told('--library', self.library, '--find', 'clip')[1]
        self.assertIn(f"'clip 100' by {fsd50k.NO_ADDRESS} [Door]", out)
        self.assertIn("'clip 102' by author102 [Door]", out)
        self.assertNotIn('example.org', out)

    def test_a_maker_of_ones_own_library_is_named_as_they_are(self):
        """A search called them a Freesound user where their name holds an address, though the person had given it for the credits."""
        self.hold('100', '102')
        theirs, index = 'studio' + '@' + 'example.org', json.loads((self.library / samples.INDEX).read_text(encoding='utf-8'))
        for pack, shown in (('fsd50k-eval', fsd50k.NO_ADDRESS), ('mine', theirs)):
            if pack == 'mine':
                (self.library / 'fsd50k-eval').rename(self.library / pack)
            for row in index['files']:
                row.update(library=pack, author=theirs, path=f"{pack}/{Path(row['path']).name}")
            index['packs'][pack] = dict(next(iter(index['packs'].values())), title=pack, author='')
            samples._write_index(self.library, index)
            with self.subTest(pack), mock.patch.object(samples, 'VOICE_LABELS', frozenset({'Door'})):
                out = told('--library', self.library, '--find', 'clip', '--limit', '1')[1]
                self.assertRegex(out, rf"(?m)^  {pack}/10\d .*'clip 10\d' by {re.escape(shown)} \[Door\]")
                self.assertRegex(out, rf"(?m)^  by {re.escape(shown)}: {pack}/10\d 'clip 10\d'.*, {pack}/10\d 'clip 10\d'")

    def test_whose_cries_go_together_is_read_from_both_lists(self):
        self.hold('100', '102')
        index = json.loads((self.library / samples.INDEX).read_text(encoding='utf-8'))
        for row in index['files']:
            row['author'] = 'author104'
        samples._write_index(self.library, index)
        with mock.patch.object(samples, 'VOICE_LABELS', frozenset({'Door'})):
            out = told('--library', self.library, '--find', 'clip', '--limit', '1')[1]
        sets = re.findall(r'^  by (\w+): (.+)$', out, re.M)
        size = {r['file']: catalogue.size_text(r['at'][2]) for r in catalogue.load()['files']}
        self.assertEqual([(who, sorted(those.split(', '))) for who, those in sets],
                         [('author104', ["fsd50k-eval/100 'clip 100'", "fsd50k-eval/102 'clip 102'", f"fsd50k-eval/104 'clip 104' ({size['104']} to fetch)"])])
        (self.library / 'fsd50k-eval' / '102.wav').replace(self.library / '102.elsewhere')
        with mock.patch.object(samples, 'VOICE_LABELS', frozenset({'Door'})):
            out = told('--library', self.library, '--find', 'clip', '--limit', '1')[1]
        self.assertRegex(out, rf"(?m)^  by author104: .*fsd50k-eval/102 'clip 102' \(its file is gone; {size['102']} to fetch it again\)")

    def test_what_each_holds_is_said_without_a_look_into_it(self):
        """Whoever chooses knows how many sounds one holds and how long they are, before anything is fetched and with no file read."""
        self.hold('100', '201')
        with mock.patch.object(samples, 'decode', side_effect=AssertionError('read')):
            code, out, _ = told('--library', self.library, '--find', 'clip')
            data = json.loads(told('--library', self.library, '--find', 'clip', '--json')[1])
        self.assertEqual((code, len(re.findall(r'(?m)^  fsd50k-.* passes; one sound of 0\.40 s(?:; 0\.0\d MB to fetch)?$', out))), (0, 12), out)
        self.assertEqual([f['holds'] for f in data['files'] + data['to_fetch']], ['one sound of 0.40 s'] * 12)
        index = json.loads((self.library / samples.INDEX).read_text(encoding='utf-8'))
        blob = packs.wav_for(100) + packs.wav_for(100)[44:]                                       # another file under a name of the release: what that holds is read from it
        for row in index['files']:
            if row['file'] == '100':
                row.update(sha256=hashlib.sha256(blob).hexdigest())
                (self.library / row['path']).write_bytes(blob[:4] + (len(blob) - 8).to_bytes(4, 'little') + blob[8:40] + (len(blob) - 44).to_bytes(4, 'little') + blob[44:])
        samples._write_index(self.library, index)
        self.assertRegex(told('--library', self.library, '--find', 'clip')[1], r"(?m)^  fsd50k-eval/100 .* passes; 2 strikes in one sound of 0\.80 s, ")

    def test_an_ffmpeg_that_is_not_there_leaves_the_json_whole(self):
        """A recording that only FFmpeg reads is looked into for what it holds, and what is wrong with the FFmpeg that was named is no part of the answer."""
        self.hold('100')
        index = json.loads((self.library / samples.INDEX).read_text(encoding='utf-8'))
        index['files'][0].update(path='fsd50k-eval/100.flac', sha256='1' * 64)
        (self.library / 'fsd50k-eval' / '100.wav').replace(self.library / 'fsd50k-eval' / '100.flac')
        samples._write_index(self.library, index)
        for asked in ((), ('--json',)):
            code, out, err = told('--library', self.library, '--find', 'clip', '--ffmpeg', self.folder / 'no ffmpeg here', *asked)
            self.assertEqual((code, 'no ffmpeg here' in out, 'no ffmpeg here' in err), (0, not asked, bool(asked)), out + err)
        self.assertIsNone(json.loads(out)['files'][0]['holds'])

    def test_its_json_keeps_the_librarys_keys_and_adds_what_can_be_fetched(self):
        self.hold('100', '201')
        code, out, _ = told('--library', self.library, '--find', 'clip', '--json')
        data = json.loads(out)
        self.assertEqual((data['matched'], sorted(f['file'] for f in data['files']), data['some_words']), (2, ['100', '201'], []))
        self.assertEqual(len(data['to_fetch']), 10)
        row = next(f for f in data['to_fetch'] if f['file'] == '103')
        self.assertNotIn('at', row)
        size = next(r for r in catalogue.load()['files'] if r['file'] == '103')['at'][2]
        self.assertEqual((row['bytes_to_fetch'], row['title']), (size, 'clip 103'))

    def test_what_is_here_reads_as_before_and_the_rest_follows(self):
        self.hold('100', '201')
        with mock.patch.object(catalogue, 'load', side_effect=samples.SampleError('none')):
            before = told('--library', self.library, '--find', 'clip')[1]
        code, out, _ = told('--library', self.library, '--find', 'clip')
        self.assertEqual(code, 0, out)
        self.assertTrue(out.startswith(before.split("Into a game's folder")[0]), out)
        self.assertEqual(sorted(self.rows(before)), ['fsd50k-dev/201', 'fsd50k-eval/100'])
        self.assertEqual(len(self.rows(out)), 12)
        self.assertEqual(len(set(self.rows(out))), 12)
        self.assertIn('10 more recordings match', out)

    def test_a_library_that_holds_them_all_reads_as_before(self):
        self.hold()
        for args in (['--find', 'clip'], ['--labels'], [], ['--limit', '3'], ['--json'], ['--labels', '--json']):
            with mock.patch.object(catalogue, 'load', side_effect=samples.SampleError('none')):
                before = told('--library', self.library, *args)[1]
            self.assertEqual(told('--library', self.library, *args)[1:], (before, ''), args)
        self.assertEqual(json.loads(told('--library', self.library, '--find', 'clip', '--json')[1])['to_fetch'], [])

    def test_fetching_one_moves_none_of_the_others(self):
        order = [f['file'] for f in json.loads(told('--library', self.library, '--find', 'clip', '--json')[1])['to_fetch']]
        for held in (order[:1], order[:3], order[4:6]):
            self.hold(*held)
            after = [f['file'] for f in json.loads(told('--library', self.library, '--find', 'clip', '--json')[1])['to_fetch']]
            self.assertEqual(after, [n for n in order if n not in held])

    def test_one_whose_file_is_gone_is_said_to_be(self):
        self.hold('100', '201')
        self.assertNotIn('file is gone', told('--library', self.library, '--find', 'clip')[1])
        (self.library / 'fsd50k-eval' / '100.wav').rename(self.folder / 'elsewhere.wav')
        out = told('--library', self.library, '--find', 'clip')[1]
        line = next(text for text in out.splitlines() if 'fsd50k-eval/100' in text)
        self.assertRegex(line, r'its file is gone; 0\.0\d MB to fetch it again')
        self.assertEqual(out.count('its file is gone'), 1)
        files = json.loads(told('--library', self.library, '--find', 'clip', '--json')[1])['files']
        self.assertEqual({f['file']: f.get('gone', False) for f in files}, {'100': True, '201': False})

    def test_the_options_of_a_search_hold_for_both(self):
        self.hold('100', '101', '102')
        out = told('--library', self.library, '--find', 'clip', '--limit', '2')[1]
        self.assertEqual(len(self.rows(out)), 4)                                          # two that are here, two that are not
        self.assertIn('3 recordings match', out)
        self.assertIn('9 more recordings match', out)
        out = told('--library', self.library, '--find', 'clip', '--min-seconds', '5')[1]
        self.assertEqual(self.rows(out), [])
        self.assertIn('0 recordings match', out)
        self.assertNotIn('--fetch', out)
        self.assertEqual(self.rows(told('--library', self.library, '--find', 'clip', '--not', 'door')[1]), [])

    def test_words_only_some_hold_are_marked_there_too(self):
        out = told('--library', self.library, '--find', 'clip zebra')[1]
        self.assertIn('(holds only: clip)', out)
        self.assertIn('0 recordings match', out)
        self.assertIn('12 more hold some of its words', out)
        self.assertEqual(out.count('No title, tag or class here has the word zebra: a search for it again finds nothing'), 1)
        self.hold('100', '201')                                                             # and of both lists together
        self.assertEqual(told('--library', self.library, '--find', '101 zebra')[1].count('has the word zebra: a'), 1)

    def test_the_classes_count_both_and_none_twice(self):
        for held in ((), ('100', '201')):
            if held:
                self.hold(*held)
            self.assertIn('Door 12', told('--library', self.library, '--labels')[1])

    def test_the_classes_as_json_are_the_librarys_as_before(self):
        """What reads them counts what is there to play: the others are told of beside the JSON."""
        for held, counted in ((), {}), (('100', '201'), {'Door': 2}):
            if held:
                self.hold(*held)
            code, out, err = told('--library', self.library, '--labels', '--json')
            self.assertEqual((code, json.loads(out)), (0, counted))
            self.assertIn(f'{12 - len(held)} more recordings of the release', err)

    def test_without_a_library_it_says_what_can_be_done_now(self):
        code, out, _ = told('--library', self.library)
        self.assertEqual(code, 0, out)
        self.assertIn('12 field recordings', out)
        for words in ('--find', '--fetch PACK/FILE', '--download-fsd50k', '--add FOLDER_OR_ZIP', 'ask the person first', str(self.library)):
            self.assertIn(words, out)
        self.assertLess(out.index('--find'), out.index('--download-fsd50k'))

    def test_a_library_with_some_says_that_there_are_more(self):
        self.hold('100', '201')
        out = told('--library', self.library)[1]
        self.assertIn('2 recordings in all', out)
        self.assertIn('10 more', out)

    def test_a_search_it_cannot_read_says_so_without_a_library_too(self):
        code, out, _ = told('--library', self.library, '--find', chr(0x5287))
        self.assertEqual(code, 1)
        self.assertIn('in English', out)

    def test_a_copy_without_the_list_still_searches_the_library(self):
        self.hold('100', '201')
        with reading(self.folder / 'none'):
            code, out, err = told('--library', self.library, '--find', 'clip')
            self.assertEqual((code, len(self.rows(out))), (0, 2))
            self.assertIn('install the skill again', err)
            code, out, err = told('--library', self.folder / 'no_library', '--find', 'clip')
        self.assertEqual(code, 1)
        self.assertIn('install the skill again', out + err)


class Shipped(unittest.TestCase):
    """The list in this copy of the skill."""

    def setUp(self):
        _published.stop()
        self.addCleanup(_published.start)
        self.release = json.loads((catalogue.FOLDER / catalogue.RELEASE).read_text(encoding='utf-8'))

    def test_it_is_of_the_release_this_version_names(self):
        self.assertEqual(self.release['url'], fsd50k.RELEASE_URL)
        self.assertTrue(self.release['url'].startswith('https://'))
        self.assertEqual(self.release['index_sha256'], fsd50k.RELEASE_INDEX_SHA256)
        self.assertEqual(self.release['recordings'], fsd50k.RELEASE_RECORDINGS)
        listing = catalogue.load()
        self.assertEqual(sum(1 for r in listing['files'] if r['library'] == 'fsd50k-eval'), self.release['packs']['fsd50k-eval']['files'])
        self.assertEqual(len({r['path'] for r in listing['files']}), len(listing['files']))
        self.assertEqual(len({tuple(r['at'][:2]) for r in listing['files']}), len(listing['files']))

    def cries(self, *args):
        code, out, _ = told('--library', helpers.REPO / 'work' / 'no library here', *args)
        self.assertEqual(code, 0, out)
        return out, re.findall(r'^  by (.+?): (.+)$', out, re.M)

    def test_a_search_for_cries_names_who_has_several(self):
        """A character's cries come from one animal or person, and the searches for them bring many: whose go together is said with them."""
        rows = {f"{r['library']}/{r['file']}": r for r in catalogue.load()['files']}
        for word in ('dog', 'scream', 'cat', 'grunt'):
            with self.subTest(word):
                out, sets = self.cries('--find', word, '--passing')
                self.assertIn('one animal or one person', out)
                self.assertTrue(1 <= len(sets) <= 3, sets)
                for author, those in sets:
                    named = re.findall(r"(fsd50k-\w+/\d+) '", those)
                    self.assertGreater(len(named), 1)
                    for name in named:
                        self.assertEqual(rows[name]['author'], author)
                        self.assertFalse(samples.VOICE_LABELS.isdisjoint(rows[name]['labels']), name)
                        self.assertIn(rows[name]['title'][:20], those)
                        self.assertRegex(those, rf"{name} '[^/]*' \({re.escape(catalogue.size_text(rows[name]['at'][2]))} to fetch\)", 'what fetching each takes, shown above or not')
                        self.assertEqual(rows[name]['screen'], [])
        self.assertEqual([a for a, _ in self.cries('--find', 'dog', '--passing')[1]], [a for a, _ in self.cries('--find', 'dog', '--passing', '--limit', '3')[1]])

    def test_those_whose_titles_say_what_was_asked_for_come_first(self):
        """A dog that barks may be tagged after wolves that howl: a bark is no howl, however low."""
        out, sets = self.cries('--find', 'dog howl', '--passing')
        self.assertIn('whose titles go together and name the cries you need', out)
        self.assertGreater(len(re.findall('howl', sets[0][1], re.I)), 1)
        barks = [those for author, those in sets if author == 'Mrthenoronha']
        self.assertEqual(['found by their tags' in those for those in barks], [False])                                     # one title says dog
        out, ((author, those),) = self.cries('--find', 'wolf howl', '--passing')
        self.assertEqual(re.findall(r"^  fsd50k\S+ .*?'(.+?)' by ", out, re.M)[:2], ['Howling wolves', 'dog howling.wav'])                       # before the barks
        self.assertEqual(author, 'Mrthenoronha')
        self.assertTrue(those.endswith("; found by their tags: none of these titles says 'wolf howl'"), those)

    def test_wings_feet_and_a_meal_are_no_cry(self):
        """The classes of an animal's recording may say only which animal: then its title tells."""
        rows = {f"{r['library']}/{r['file']}": r for r in catalogue.load()['files']}
        for name, cry in (('fsd50k-dev/153277', False), ('fsd50k-eval/319512', True), ('fsd50k-dev/330963', False), ('fsd50k-dev/180941', False), ('fsd50k-dev/240476', False),
                          ('fsd50k-dev/23500', False), ('fsd50k-dev/237309', False), ('fsd50k-dev/388391', False), ('fsd50k-dev/319990', False),       # hoofs by their tags, a cow's bell
                          ('fsd50k-dev/149024', True), ('fsd50k-dev/233118', True), ('fsd50k-eval/352698', True)):          # a whinny; a pig's breath, tagged 'chewing' too
            self.assertEqual(samples.is_cry(rows[name]), cry, rows[name]['title'])
        for title, labels, cry in (('Dog Whine 1.wav', ['Dog', 'Animal'], True), ('horse galloping', ['Animal'], False), ('ratNibbling2', ['Animal'], False), ('Wing Commander.wav', ['Screaming', 'Human_voice'], True),
                                   ('chickenwings, clucking', ['Chicken_and_rooster', 'Animal'], True), ('footsteps', ['Walk_and_footsteps'], False), ('', ['Animal'], True), ('a scream', [], False)):
            self.assertEqual(samples.is_cry({'title': title, 'labels': labels}), cry, title)

    def test_a_search_for_other_things_says_nothing_of_cries(self):
        for args in (('door',), ('rain',), ('metal hit',), ('footsteps gravel',), ('bird flap',)):
            self.assertNotIn('one animal or one person', self.cries('--find', *args)[0], args)

    def test_where_nobody_has_two_it_says_that(self):
        out, sets = self.cries('--find', 'frog', '--passing')
        self.assertEqual(sets, [])
        self.assertRegex(out, 'one animal or one person.*several out of one recording.*none of these authors has two')

    def test_it_holds_no_address_and_no_character_that_does_not_show(self):
        for p in catalogue.FOLDER.glob('*.csv'):
            text = p.read_text(encoding='utf-8')
            self.assertIsNone(fsd50k.EMAIL_NAME.search(text), p.name)
            self.assertEqual({c for c in text if unicodedata.category(c) in ('Cc', 'Cf', 'Zl', 'Zp', 'Co', 'Cs')}, {'\n'}, p.name)

    def test_it_credits_the_dataset(self):
        notice = (helpers.REPO / 'skills' / 'sound-effects' / 'LICENSES' / 'FSD50K-metadata.txt').read_text(encoding='utf-8')
        for text in (self.release['about'], notice):
            for words in ('Fonseca', 'https://doi.org/10.5281/zenodo.4060432', 'https://creativecommons.org/licenses/by/4.0/', 'changed'):
                self.assertIn(words, text)
        self.assertIn('assets/recordings', (helpers.REPO / 'THIRD_PARTY_NOTICES.md').read_text(encoding='utf-8'))

    def test_its_folder_holds_its_files_and_no_others_all_small(self):
        files = {p.name: p.stat().st_size for p in catalogue.FOLDER.iterdir()}
        self.assertEqual(set(files), {catalogue.RELEASE, *self.release['tables']})
        self.assertLess(max(files.values()), 256 * 1024)


if __name__ == '__main__':
    unittest.main()
