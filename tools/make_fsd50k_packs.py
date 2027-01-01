"""Build the packs of FSD50K's CC0 recordings that a release publishes, from a sample library that imported both sets.

    python tools/make_fsd50k_packs.py LIBRARY OUT_FOLDER [--part-bytes N]
    python tools/make_fsd50k_packs.py --list PACKS_FOLDER
    python tools/make_fsd50k_packs.py --shapes LIBRARY

Takes every recording of the packs fsd50k-eval and fsd50k-dev that is CC0, passes all of the skill's screens and has not
been withdrawn (fsd50k.WITHDRAWN), and those the project's examples play, and writes, into a new folder:

- fsd50k-cc0-NN.zip: the recordings as they came, unchanged, in parts small enough for a release asset (2 GiB);
- fsd50k-cc0-index.json: their library entries and each part's size and SHA-256 (what `sfx.py samples` reads);
- CREDITS.csv: each recording's title, Freesound page and author (unless the name is an email address);
- NOTICE.txt: where the recordings and the dataset come from, their licences and what was changed;
- SHA256SUMS.txt: the sums of all of the above.

Once fsd50k.py names the release they went to and their index's sum, --list writes the list of them that ships with the skill
(assets/recordings, read by sfxlib/catalogue.py): their entries, where each one's bytes lie in the parts, and what each holds as
`sfx.py fit` cuts it. After a change of how it cuts (sfxlib/clips.py, sfxlib/shapes.py), --shapes writes that last column anew, from a
library that holds the release's recordings (sfx.py samples --download-fsd50k).

Nothing is uploaded here, and nothing in the library is changed."""
import argparse
import concurrent.futures
import csv
import hashlib
import io
import json
import struct
import sys
import unicodedata
import zipfile
import zlib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'skills' / 'sound-effects' / 'scripts'))
from sfxlib import catalogue, fsd50k, samples, shapes, wav  # noqa: E402

PACKS = ('fsd50k-eval', 'fsd50k-dev')
PART_BYTES = 1_900_000_000          # of audio per part, under a release asset's 2 GiB even if nothing compresses
DATE = (2026, 1, 1, 0, 0, 0)        # the same bytes each time the packs are built
ENTRY_BYTES = 110                   # a zip entry's two headers, without its name (counted twice)
PART_END_BYTES = 200                # a part's end records
MAX_PARTS = 999
TABLE_BYTES = 240_000               # of one table of the list: plugin directories read text files under 256 KiB
NEVER = {'author note', 'adult content', 'speech or singing'}      # screens that keep a recording out whatever else
NOTICE = """FSD50K recordings, packed for sfx-skill

This is a selection from the FSD50K dataset, made by the sfx-skill project. The dataset's authors have no part in this
project and do not endorse it.

The recordings. Each audio file is a recording from FSD50K whose author dedicated it to the public domain under CC0 1.0
on Freesound (https://creativecommons.org/publicdomain/zero/1.0/). No credit is required. That mark is each author's own
statement and comes with no warranty. CREDITS.csv gives each recording's title and Freesound page all the same, and its
author unless the name is an email address: the people who made these sounds gave them away. If one
of them is yours or holds your work and you would rather it were not included, tell us and it will come out of the
release as soon as we can (no Freesound account needed):
https://github.com/owoevan-dev/sfx-skill/issues/new?template=remove_recording.yml

The dataset. FSD50K, by Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic Font and Xavier Serra, created at the Music
Technology Group of Universitat Pompeu Fabra: https://doi.org/10.5281/zenodo.4060432. If you use it, or part of it,
please cite the authors' paper: E. Fonseca, X. Favory, J. Pons, F. Font and X. Serra, "FSD50K: An Open Dataset of
Human-Labeled Sound Events", IEEE/ACM Transactions on Audio, Speech, and Language Processing, vol. 30, pp. 829-852, 2022.
The dataset as a whole (its selection, labels and metadata) is licensed under CC BY 4.0
(https://creativecommons.org/licenses/by/4.0/). No warranties are given.

What was changed: a subset was selected (the CC0 recordings that pass this project's own quality screens, and a few more
that its examples play; leaving out those that FSD50K labels as speech or singing, those whose title or tags name adult
content, and those whose source, terms of use or content left room for doubt when their descriptions were read), and the
dataset's metadata for them was reorganised into fsd50k-cc0-index.json with this project's measurements added. An author
whose Freesound name is an email address is credited through the recording's page instead. The audio files are unchanged.
"""
ABOUT = ('The recordings of this project\'s release, as a list: selected from FSD50K, by Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic Font '
         'and Xavier Serra (Music Technology Group, Universitat Pompeu Fabra), https://doi.org/10.5281/zenodo.4060432, whose labels and metadata '
         'are licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/), without warranties. What was changed: the metadata of the '
         'recordings selected was reorganised, this project\'s measurements and each recording\'s place in the release\'s files were added, and an '
         'author whose Freesound name is an email address is credited through the recording\'s page. The recordings themselves are CC0 1.0.')


def example_files(folder=REPO / 'skills' / 'sound-effects' / 'examples'):
    """(pack, file) of every recording the project's examples play."""
    found = set()

    def walk(value):
        if isinstance(value, dict):
            if value.get('type') == 'sample':
                takes = value.get('file')
                for take in takes if isinstance(takes, list) else [takes]:
                    take = take if isinstance(take, dict) else {'file': take}
                    found.add((take.get('library', value.get('library')), take['file']))
            for v in value.values():
                walk(v)
        elif isinstance(value, list):
            for v in value:
                walk(v)
    for path in sorted(Path(folder).glob('*.json')):
        walk(json.loads(path.read_text(encoding='utf-8')))
    return found


def chosen(index, also=()):
    """The library entries that go into the packs, in a fixed order: the CC0 recordings that pass every screen, and
    those the examples play (`also`) whatever else their screens say, unless their author's description asks for
    something or they are adult content, speech or singing. Never one the project has withdrawn."""
    named = set(also)
    rows = [r for r in index['files'] if r['library'] in PACKS and r.get('licence') == 'CC0-1.0'
            and not fsd50k.withdrawn(r['library'], r['file']) and isinstance(r.get('screen'), list)
            and (not r['screen'] or ((r['library'], r['file']) in named and not NEVER & set(r['screen'])))]
    return sorted(rows, key=lambda r: (PACKS.index(r['library']), int(r['file'])))


def published(row):
    """A library entry as the packs publish it: an author whose Freesound name is an email address is credited through
    the recording's page, so that the packs do not repeat the address."""
    name = row.get('author', '')
    credit = fsd50k.credited_author(name)
    return row if credit == name else dict(row, author=credit)


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def build(library, out, part_bytes=PART_BYTES, log=print, also=None):
    """Write the packs into the new folder `out`; returns their index. `also`: recordings to include beside those that
    pass every screen (by default those the project's examples play)."""
    library, out = Path(library), Path(out)
    out.mkdir(parents=True, exist_ok=False)
    index = samples.load_index(library)
    absent = [p for p in PACKS if p not in index['packs']]
    if absent:
        raise SystemExit(f"this library has not imported {', '.join(absent)}: import both FSD50K sets first")
    rows = [published(r) for r in chosen(index, example_files() if also is None else also)]
    if not rows:
        raise SystemExit('no recordings to pack: import the FSD50K sets into this library first')
    parts, current, size = [], None, 0

    def finish():
        nonlocal current
        if current is not None:
            current.close()
            path = out / parts[-1]['name']
            parts[-1]['bytes'] = path.stat().st_size
            parts[-1]['sha256'] = fsd50k.sha256_of(path)
            log(f"{parts[-1]['name']}: {parts[-1]['files']} recordings, {parts[-1]['bytes'] / 1e9:.2f} GB")
            current = None

    for row in rows:
        blob = (library / row['path']).read_bytes()
        if _sha256(blob) != row['sha256']:
            raise SystemExit(f"{row['path']} has changed since it was imported")
        name = f"{row['library']}/{row['file']}.wav"
        cost = len(blob) + ENTRY_BYTES + 2 * len(name)
        if cost + PART_END_BYTES > part_bytes:
            raise SystemExit(f'{name} is larger than a part ({part_bytes} bytes)')
        if current is None or size + cost + PART_END_BYTES > part_bytes:
            finish()
            if len(parts) >= MAX_PARTS:
                raise SystemExit(f'more than {MAX_PARTS} parts: use a larger --part-bytes')
            parts.append({'name': f'fsd50k-cc0-{len(parts) + 1:02d}.zip', 'files': 0})
            current = zipfile.ZipFile(out / parts[-1]['name'], 'w', zipfile.ZIP_DEFLATED, compresslevel=6)
            size = 0
        info = zipfile.ZipInfo(name, date_time=DATE)
        info.compress_type = zipfile.ZIP_DEFLATED
        info.create_system = 3                     # the same bytes whichever system builds them
        info.external_attr = 0o100644 << 16
        current.writestr(info, blob)
        parts[-1]['files'] += 1
        size += cost
    finish()
    packs = {}
    for pack_id in PACKS:
        mine = [r for r in rows if r['library'] == pack_id]
        if mine:
            packs[pack_id] = {'title': index['packs'][pack_id]['title'], 'author': index['packs'][pack_id]['author'],
                              'licence': 'CC0-1.0', 'page': fsd50k.PAGE, 'status': fsd50k.PACK_STATUS,
                              'files': len(mine), 'passing': sum(1 for r in mine if not r.get('screen'))}
    result = {'schema': fsd50k.PACK_SCHEMA, 'packs': packs, 'parts': parts, 'files': rows}
    (out / fsd50k.PACK_INDEX).write_text(json.dumps(result, ensure_ascii=False, indent=0) + '\n', encoding='utf-8',
                                         newline='\n')
    text = io.StringIO(newline='')
    writer = csv.writer(text, lineterminator='\n')
    writer.writerow(['pack', 'file', 'title', 'author', 'licence', 'freesound_page'])
    for r in rows:
        writer.writerow([r['library'], r['file'], r.get('title', ''), r.get('author', ''), r['licence'], r.get('page', '')])
    (out / 'CREDITS.csv').write_bytes(text.getvalue().encode('utf-8'))
    (out / 'NOTICE.txt').write_text(NOTICE, encoding='utf-8', newline='\n')
    names = [p['name'] for p in parts] + [fsd50k.PACK_INDEX, 'CREDITS.csv', 'NOTICE.txt']
    sums = ''.join(f'{fsd50k.sha256_of(out / n)}  {n}\n' for n in names)
    (out / 'SHA256SUMS.txt').write_text(sums, encoding='utf-8', newline='\n')
    log(f'{len(rows)} recordings in {len(parts)} parts; the index\'s SHA-256 is {fsd50k.sha256_of(out / fsd50k.PACK_INDEX)}')
    return result


def places(path):
    """{member: (the first of its compressed bytes in the part, how many there are, how many they become)}: read from each member's own
    header, whose length the zip's directory does not give."""
    out = {}
    with zipfile.ZipFile(path) as z, open(path, 'rb') as f:
        for info in z.infolist():
            f.seek(info.header_offset)
            head = f.read(30)
            if head[:4] != b'PK\x03\x04' or info.compress_type != zipfile.ZIP_DEFLATED or info.flag_bits & 1:
                raise SystemExit(f'{Path(path).name}: {info.filename} is not a plain deflated member')
            name, extra = struct.unpack('<HH', head[26:30])
            out[info.filename] = (info.header_offset + 30 + name + extra, info.compress_size, info.file_size)
    return out


def shown(text):
    """Text without the characters that do not show (a control character in a title), which no list should pass on."""
    return ''.join(c for c in text if unicodedata.category(c) not in ('Cc', 'Cf', 'Zl', 'Zp', 'Co', 'Cs'))


def as_listed(row):
    """An entry of the packs' index as the list gives it."""
    return dict(row, title=shown(row['title']), author=shown(row['author']), tags=[shown(tag) for tag in row['tags']])


def make_list(packs, folder=catalogue.FOLDER, url=None, log=print):
    """Write the list of the recordings in the folder `packs` into `folder`: the packs of the release fsd50k.py names, whose index has the sum
    it pins. Every recording is read back from its place first, and its SHA-256 compared."""
    packs, folder = Path(packs), Path(folder)
    index = fsd50k.read_pack_index(packs)
    where = {}
    for number, part in enumerate(index['parts']):
        path = packs / part['name']
        if fsd50k.sha256_of(path) != part['sha256']:
            raise SystemExit(f"{part['name']} is not the one the index names")
        with open(path, 'rb') as f:
            for name, (start, size, full) in places(path).items():
                f.seek(start)
                blob = zlib.decompress(f.read(size), -zlib.MAX_WBITS)
                where[name] = [number, start, size, full, _sha256(blob), blob_shape(blob)]
    rows = {pack: [] for pack in PACKS}
    for r in index['files']:
        *place, sha256, shape = where[r['path']]
        if sha256 != r['sha256']:
            raise SystemExit(f"{r['path']}: the bytes at its place are not the recording")
        rows[r['library']].append(catalogue.line_of(as_listed(r), place, shape))
    listing = {'schema': catalogue.SCHEMA, 'about': ABOUT, 'url': fsd50k.RELEASE_URL if url is None else url,
               'index_sha256': fsd50k.sha256_of(packs / fsd50k.PACK_INDEX), 'recordings': len(index['files']), 'packs': index['packs'],
               'parts': [{'name': p['name'], 'bytes': p['bytes']} for p in index['parts']]}
    return _write_list(folder, listing, rows, log)


def blob_shape(blob):
    """What a recording holds, as its line has it (shapes.packed), from the bytes of its file."""
    x, info = wav.decode(blob)
    return shapes.packed(shapes.read(x, info['rate']))


def _shape_there(path, sha256):
    blob = Path(path).read_bytes()
    if _sha256(blob) != sha256:
        raise SystemExit(f'{path}: not the recording that the list tells of')
    return blob_shape(blob)


def renew_shapes(library, folder=catalogue.FOLDER, log=print, workers=None):
    """Write anew what each recording of the list in `folder` holds, from the files of `library`; nothing else of the list changes."""
    folder, listing, rows = Path(folder), json.loads((Path(folder) / catalogue.RELEASE).read_text(encoding='utf-8')), {pack: [] for pack in PACKS}
    for name in listing.pop('tables'):
        with open(folder / name, encoding='utf-8', newline='') as f:
            rows[catalogue.TABLE_RE.fullmatch(name).group(1)] += list(csv.DictReader(f))
    every = [(row, Path(library) / pack / f"{row['file']}.wav") for pack in PACKS for row in rows[pack]]
    lacking = [path for _, path in every if not path.is_file()]
    if lacking:
        raise SystemExit(f"{library} lacks {len(lacking)} of the list's {len(every)} recordings, {lacking[0].name} for one")
    with concurrent.futures.ProcessPoolExecutor(workers) as pool:
        for (row, _), shape in zip(every, pool.map(_shape_there, [path for _, path in every], [row['sha256'] for row, _ in every], chunksize=16)):
            row['shape'] = shape
    return _write_list(folder, listing, {pack: [[row[k] for k in catalogue.COLUMNS] for row in rows[pack]] for pack in PACKS}, log)


def _write_list(folder, listing, rows, log):
    """The list's files in `folder`: release.json, and the lines `rows` of each pack in tables small enough to be read."""
    tables = {}
    for pack in PACKS:
        head, lines, size, count = _line(catalogue.COLUMNS), [], 0, 0
        for line in map(_line, rows[pack]):
            if not lines or size + len(line) > TABLE_BYTES:
                count, size = count + 1, len(head)
                lines = tables[f'{pack}-{count}.csv'] = [head]
            lines.append(line)
            size += len(line)
    listing = dict(listing, tables=list(tables))
    folder.mkdir(parents=True, exist_ok=True)
    (folder / catalogue.RELEASE).write_bytes((json.dumps(listing, ensure_ascii=False, indent=1) + '\n').encode('utf-8'))
    for name, lines in tables.items():
        (folder / name).write_bytes(b''.join(lines))
    left = sorted(f.name for f in folder.iterdir() if f.name != catalogue.RELEASE and f.name not in tables)
    log(f"{folder}: {listing['recordings']} recordings in {len(tables)} tables, {sum(len(line) for lines in tables.values() for line in lines) / 1e6:.2f} MB"
        + (f"; not of this list, to be removed by hand: {', '.join(left)}" if left else ''))
    return listing


def _line(values):
    text = io.StringIO(newline='')
    csv.writer(text, lineterminator='\n').writerow(values)
    return text.getvalue().encode('utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('library', nargs='?', help='a sample library holding the fsd50k-eval and fsd50k-dev packs')
    parser.add_argument('out', nargs='?', help='a new folder for the packs')
    parser.add_argument('--part-bytes', type=int, default=PART_BYTES, help='audio bytes per part')
    parser.add_argument('--list', metavar='PACKS_FOLDER', help="write the skill's list of the recordings in this folder of packs")
    parser.add_argument('--shapes', metavar='LIBRARY', help="write anew what each recording of the skill's list holds, from this library")
    args = parser.parse_args()
    if args.list:
        make_list(args.list)
    elif args.shapes:
        renew_shapes(args.shapes)
    elif args.library and args.out:
        build(args.library, args.out, args.part_bytes)
    else:
        parser.error('name a library and a new folder, --list and a folder of packs, or --shapes and a library')


if __name__ == '__main__':
    main()
