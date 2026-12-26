"""What a published release depends on outside this repository is still there.

Usage: python tools/check_release.py                    every pack of the release answers with its size, the index is
                                                        the one this version names, the list that ships with the skill is
                                                        that index's, the recordings of the recorded example and one of
                                                        every pack come when fetched one at a time and the example
                                                        renders from them, the dataset's record answers
       python tools/check_release.py --full DATA LIB    instead downloads the packs (the index checked against the sum
                                                        this version names, every part against the index), imports them
                                                        into a new library and renders the recorded example from it (about
                                                        7.2 GB of disk); the first form checks the links, the dataset's too

A version that names no release yet has nothing to check."""
import argparse
import hashlib
import json
import sys
import tempfile
import urllib.error
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / 'skills' / 'sound-effects' / 'scripts'))
sys.path.insert(0, str(REPO / 'tools'))
from make_fsd50k_packs import as_listed  # noqa: E402
from sfxlib import catalogue, fetch, fsd50k, project, render  # noqa: E402

DATASET = 'https://zenodo.org/records/4060432'
EXAMPLE = REPO / 'skills' / 'sound-effects' / 'examples' / 'hollow-road-recorded.json'


def size_of(url):
    with urllib.request.urlopen(urllib.request.Request(url, method='HEAD'), timeout=60) as reply:
        return int(reply.headers.get('Content-Length') or -1)


def dataset_answers():
    """The dataset's record is there. A refusal of this client (403, 429), which the site gives some shared cloud runners while it
    answers others, is not a record that is gone, which answers 404 or 410: it is said, and the check goes on."""
    try:
        size_of(DATASET)
    except urllib.error.HTTPError as error:
        if error.code not in (403, 429):
            raise
        print(f'the dataset record refused this runner (HTTP {error.code}); a record that is gone answers 404 or 410')


def check_links():
    base = fsd50k.RELEASE_URL.rstrip('/')
    with urllib.request.urlopen(f'{base}/{fsd50k.PACK_INDEX}', timeout=120) as reply:
        blob = reply.read()
    if hashlib.sha256(blob).hexdigest() != fsd50k.RELEASE_INDEX_SHA256:
        raise SystemExit(f'{fsd50k.PACK_INDEX} on the release is not the one this version names')
    index = json.loads(blob)
    parts = index['parts']
    for part in parts:
        got = size_of(f"{base}/{part['name']}")
        if got != int(part['bytes']):
            raise SystemExit(f"{part['name']}: {got} bytes on the release, {part['bytes']} in the index")
    check_list(index)
    check_fetching()
    dataset_answers()
    print(f'{len(parts)} packs on the release answer with their sizes; the index is the one named; the dataset record was asked')


def check_list(index):
    """The list that ships with the skill says of every recording what the release's index says, and names its parts."""
    listing = catalogue.load()
    said = {r['path']: {k: v for k, v in r.items() if k != 'at'} for r in listing['files']}
    kept = {r['path']: as_listed(r) for r in index['files'] if not fsd50k.withdrawn(r['library'], r['file'])}
    wrong = sorted(path for path in said.keys() | kept.keys() if said.get(path) != kept.get(path))
    if wrong or listing['url'] != fsd50k.RELEASE_URL or listing['parts'] != [{'name': p['name'], 'bytes': p['bytes']} for p in index['parts']]:
        raise SystemExit(f"the list of recordings that ships with the skill is not the release's: {', '.join(wrong[:5]) or 'its address or parts differ'}")
    print(f"the skill's list of {len(said)} recordings says what the release's index says")


def check_fetching():
    """The recordings of the recorded example, and one of every part, come one at a time as a person's command brings them, and the example renders."""
    example = project.load(EXAMPLE)
    names = [fetch.name_of(r) for r in fetch.lacking(example, None)[0]]
    names += {r['at'][0]: fetch.name_of(r) for r in catalogue.load()['files']}.values()
    with tempfile.TemporaryDirectory() as scratch:
        library = Path(scratch) / 'library'
        got = fetch.fetch(names, library)
        report = render.render(example, Path(scratch) / 'render', samples=library, page=False)
        notes = json.loads((Path(scratch) / 'render' / 'check.json').read_text(encoding='utf-8'))['notes']
    print(f"{len(got['fetched'])} recordings fetched one at a time; {EXAMPLE.name} from them: {report['files']} files, {report['flags']} flags, {len(notes)} notes")
    if report['flags'] or notes:
        raise SystemExit('the recorded example has flags or notes when rendered from recordings fetched one at a time')


def check_install(data, library):
    fsd50k.download_packs(data)
    added = fsd50k.add_packs(data, library, log=lambda *a: None)
    print(f"imported {added['files']} recordings into a new library")
    with tempfile.TemporaryDirectory() as scratch:
        report = render.render(project.load(EXAMPLE), Path(scratch) / 'render', samples=library)
    print(f"{EXAMPLE.name}: {report['files']} files, {report['flags']} flags")
    if report['flags']:
        raise SystemExit('the recorded example has flags when rendered from the release')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--full', nargs=2, metavar=('DATA', 'LIBRARY'))
    args = ap.parse_args()
    if not fsd50k.RELEASE_URL:
        if args.full:
            raise SystemExit('this version names no release (RELEASE_URL), so the packs a release must carry cannot be checked')
        print('this version names no release yet: nothing to check')
        return 0
    if args.full:              # its download checks more than the sizes; the links are the job of the first form
        check_install(*args.full)
    else:
        check_links()
    return 0


if __name__ == '__main__':
    sys.exit(main())
