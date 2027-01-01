"""The recordings of this project's release as a list that ships with the skill, so that a search needs no download.

The release holds the recordings in a few large zip parts (fsd50k.py). The list, assets/recordings, is written from those parts by
tools/make_fsd50k_packs.py --list, as text: release.json names the release and its parts, and the tables beside it give each recording
a line, with its entry as the packs' own index has it (title, author, tags, classes, measures, SHA-256), where its data lies (the
number of its part, the first of its compressed bytes there, how many there are and how many they become) and what it holds (shapes.py).
`load` checks all of it, since those numbers and names become requests and paths, and leaves out what the project has withdrawn since."""
import csv
import functools
import json
import re
from pathlib import Path

from . import fsd50k, samples, shapes

FOLDER = Path(__file__).resolve().parents[2] / 'assets' / 'recordings'
RELEASE = 'release.json'
SCHEMA = 'sound-effects-recordings/1'
MEASURES = ('peak_db', 'clipped_runs', 'floor_db', 'range_db', 'top_db')
COLUMNS = ('file', 'title', 'author', 'seconds', 'tags', 'labels', 'predominant', *MEASURES, 'screen', 'sha256', 'part', 'start', 'bytes', 'becomes', 'shape')
TABLE_RE = re.compile(r'(fsd50k-(?:eval|dev))-[0-9]{1,3}\.csv')
SHA256_RE = re.compile(r'[0-9a-f]{64}')
MAX_RECORDING_BYTES = 64 * 2 ** 20       # what one may become (30 s of 16-bit mono at 44.1 kHz are 2.6 MB)


def line_of(row, place, shape):
    """A recording's line in its table: the values of COLUMNS from its entry in the packs' index, its place and what it holds (shapes.packed)."""
    return [row['file'], row['title'], row['author'], row['seconds'], ' '.join(row['tags']), ' '.join(row['labels']), int(row['predominant']),
            *(row['measures'][k] for k in MEASURES), '; '.join(row['screen']), row['sha256'], *place, shape]


def _entry(pack, line, parts):
    """A recording's entry in the packs' index, and its place as `at`, from its line; ValueError when a value is not what it should be."""
    v = dict(zip(COLUMNS, line))
    name = f"{pack}/{v['file']}.wav"
    at = [int(v[k]) for k in ('part', 'start', 'bytes', 'becomes')]
    if (len(line) != len(COLUMNS) or not fsd50k.PACK_MEMBER_RE.fullmatch(name) or not SHA256_RE.fullmatch(v['sha256']) or min(at) < 0
            or at[0] >= len(parts) or not 0 < at[2] <= parts[at[0]]['bytes'] - at[1] or not 0 < at[3] <= MAX_RECORDING_BYTES
            or v['shape'] and not shapes.PACKED.fullmatch(v['shape'])):
        raise ValueError(f'a wrong line for {name[:60]}')
    return {'library': pack, 'file': v['file'], 'path': name, 'sha256': v['sha256'], 'seconds': float(v['seconds']), 'channels': 1, 'rate': 44100,
            'title': v['title'], 'author': v['author'], 'page': f"https://freesound.org/s/{v['file']}/", 'licence': 'CC0-1.0', 'tags': v['tags'].split(),
            'labels': v['labels'].split(), 'predominant': v['predominant'] == '1',
            'measures': {k: int(v[k]) if k == 'clipped_runs' else float(v[k]) for k in MEASURES},
            'screen': v['screen'].split('; ') if v['screen'] else [], 'at': at}


@functools.lru_cache(maxsize=4)
def _read(folder):
    folder = Path(folder)
    try:
        data = json.loads((folder / RELEASE).read_text(encoding='utf-8'))
        if data['schema'] != SCHEMA:
            raise ValueError(f'{RELEASE} is not of a kind this version reads')
        if not all(fsd50k.PACK_PART_RE.fullmatch(part['name']) and part['bytes'] > 0 for part in data['parts']):
            raise ValueError('a part has a wrong name or size')
        data['files'], data['shapes'] = [], {}
        for name in data['tables']:
            pack = TABLE_RE.fullmatch(name)
            if not pack or pack.group(1) not in data['packs']:
                raise ValueError(f'{name[:60]!r} is not the name of a table')
            with open(folder / name, encoding='utf-8', newline='') as f:
                lines = csv.reader(f)
                if tuple(next(lines, ())) != COLUMNS:
                    raise ValueError(f'{name} has other columns')
                for line in lines:
                    data['files'].append(_entry(pack.group(1), line, data['parts']))
                    data['shapes'][data['files'][-1]['sha256']] = line[-1]
        if len(data['files']) != data['recordings']:
            raise ValueError(f"it holds {len(data['files'])} recordings of {data['recordings']}")
    except (OSError, ValueError, KeyError, TypeError, AttributeError, csv.Error) as error:
        raise samples.SampleError(f'the list of recordings that comes with the skill ({folder}) cannot be used: {error}; install the skill again') from None
    return data


def load():
    """The list as {'packs', 'files', 'parts', 'url', 'index_sha256', ...}: an index samples.find can search, each entry with its place as `at`.
    SampleError when this copy of the skill holds none that can be used. The entries are shared: read, never changed."""
    data = _read(str(FOLDER))
    return dict(data, files=[r for r in data['files'] if not fsd50k.withdrawn(r['library'], r['file'])])


def listed():
    """{(pack, file): entry} of the list; empty when this copy of the skill holds none that can be used, which stops nothing that is on the computer."""
    try:
        return {_key(r): r for r in load()['files']}
    except samples.SampleError:
        return {}


def shape(row):
    """What the recording of an entry, the list's or a library's, holds, as the list has it (shapes.py); None where it does not tell of that very file."""
    try:
        return shapes.unpacked(_read(str(FOLDER))['shapes'].get(row.get('sha256'), ''))
    except samples.SampleError:
        return None


def size_text(size):
    """A download's size as it is told, rounded up so that none is told smaller than it is: 0.4 MB, 12.4 MB, 0.05 MB."""
    return f'{-(-size // 100_000) / 10:.1f} MB' if size > 90_000 else f'{-(-size // 10_000) / 100:.2f} MB'


def _key(row):
    return row['library'], row['file']


def absent(index):
    """The list's recordings that `index`, a library's, does not hold."""
    here = set(map(_key, index['files']))
    return [r for r in load()['files'] if _key(r) not in here]


def find(index, text, **how):
    """samples.find among the recordings `absent` gives. They are ranked with the list's others, so that fetching one moves none of the rest."""
    away = set(map(_key, absent(index)))
    return [f for f in samples.find(load(), text, **how) if _key(f) in away] if away else []
