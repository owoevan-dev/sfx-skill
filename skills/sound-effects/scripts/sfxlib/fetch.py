"""Recordings of this project's release, fetched one at a time.

The list that ships with the skill (catalogue.py) says where in the release's parts each recording lies, so a request for just those bytes brings
it. It is kept only when it is the recording the list names, by its SHA-256, and what is told before the first byte is all that is asked for: a
connection that drops goes on from the bytes already here, and an answer that is not the part asked for is not read. What arrived before a stop
stays, each recording whole and in the library's index, and the same command goes on with the rest. Nothing is fetched unless a command asks for it.

`played` says which recordings a project's render plays, and `lacking` which of them are not on this computer: the render's message and the command
that fetches them ask the same function, so that both speak of the same recordings and the same size."""
import contextlib
import functools
import hashlib
import os
import re
import time
import zlib
from pathlib import Path

from . import catalogue, fsd50k, samples, shapes, variants
from .record import is_link

TRIES = 3                        # a recording, each going on from the bytes the last one brought
WAIT_S = 2                       # before the second, twice that before the third
TIMEOUT_S = 20                   # without a byte: with no network at all three tries end within the two minutes agents often give a command
PATIENCE_S = 30                  # a recording may take this long beside the time it needs at SLOWEST
SLOWEST = 4096                   # bytes a second
BLOCK = 1 << 16
LOCK = '.fetch.lock'             # held in the library's folder by the command that fetches into it


class FetchError(samples.SampleError):
    """Why the fetching stopped; what arrived before it is in the library."""


class Unreachable(FetchError):
    """No server answered: the network is down, or closed to this program."""


def name_of(row):
    return f"{row['library']}/{row['file']}"


def total(rows):
    """What fetching these entries of the list takes, in bytes."""
    return sum(r['at'][2] for r in rows)


def chosen(names):
    """The list's entries of `names` (PACK/FILE), each once, in the order given; SampleError with every name that cannot be fetched."""
    listed = {name_of(r): r for r in catalogue.load()['files']}
    wrong = []
    for name in dict.fromkeys(names):
        pack, _, file = name.partition('/')
        if fsd50k.withdrawn(pack, file):
            wrong.append(f"{name} has been withdrawn from this project's library: choose another recording")
        elif name not in listed:
            number = re.search(r'[0-9]+', name.rpartition('/')[2])
            near = [n for n in (f'fsd50k-{which}/{number.group()}' for which in fsd50k.SETS) if n in listed] if number else []
            wrong.append(f"'{name[:80]}' is not a recording of this project's release" + (f" (did you mean {' or '.join(near)}?)" if near else ''))
    if wrong:
        raise samples.SampleError('; '.join(wrong) + '. sfx.py samples --find WORDS lists what can be fetched')
    return [listed[name] for name in dict.fromkeys(names)]


def _there(path, row):
    """Whether the recording lies at `path`, whole; SampleError when something else does."""
    if is_link(path):                                    # wherever it leads: what lies there may change without the library knowing
        raise samples.SampleError(f'{path} is a link, and a recording is not kept through one: move it away, or name another folder with --library')
    if not os.path.lexists(path):
        return False
    if not path.is_file() or fsd50k.sha256_of(path) != row['sha256']:
        raise samples.SampleError(f'{path} is not the recording the release holds (it was changed, or is another file), and nothing is written over it: '
                                  'move it away, or name another folder with --library')
    return True


def _folder(row, library):
    """A recording's pack folder in the library: never one that is a link."""
    folder = library / row['library']
    if is_link(folder):
        raise samples.SampleError(f'{folder} is a link, and a recording is not written through one: name another folder with --library')
    return folder


def _keep(row, blob, listing, library):
    """Put a recording and its entry into the library, the file whole and then the index; `blob` is None for one whose file is there already."""
    with samples.locked(samples.made(library)):
        folder, path = _folder(row, library), library / row['path']
        if not _there(path, row):                        # another fetch may have brought it meanwhile
            folder.mkdir(exist_ok=True)
            samples._write_whole(path, blob)
        index = samples.load_index(library) if (library / samples.INDEX).is_file() else samples.new_index()
        fsd50k.hold(index, {row['library']: listing['packs'][row['library']]}, [{k: v for k, v in row.items() if k != 'at'}])
        samples._write_index(library, index)


def beside(row, near):
    """The recording's bytes out of `near`, another library folder of this computer, where its file there is that recording; None otherwise. What says that
    nothing of it is to be fetched asks here, as the fetch does."""
    try:
        blob = (Path(near) / row['path']).read_bytes()
    except OSError:
        return None
    return blob if hashlib.sha256(blob).hexdigest() == row['sha256'] else None


def fetch(names, library, opener=None, sleep=time.sleep, log=print, near=None):
    """Bring the release's recordings `names` (PACK/FILE) into the library folder; returns {'fetched', 'copied', 'here', 'bytes', 'library'}. Every name and
    what lies in the library is checked before anything is asked for, and how many, how large and from where is said before the first byte. What `near`,
    another library folder of this computer, holds is copied from there. One command at a time: a second one waits, and finds what the first has brought."""
    rows, library = chosen(names), Path(library)
    with contextlib.ExitStack() as alone:
        if _looked(rows, library)[1]:
            try:
                alone.enter_context(samples.locked(samples.made(library), lambda: log(f'another command is fetching into {library}: waiting for it to end'), LOCK))
            except OSError as error:
                raise _full(library, error) from None
        return _fetched(rows, library, opener, sleep, log, near)


def _looked(rows, library):
    """The entries of `rows` that the library folder has, and those it has not; SampleError where something else lies in the place of one."""
    here = [r for r in rows if _there(library / r['path'], r)]
    away = [r for r in rows if r not in here]
    for r in away:
        _folder(r, library)
    return here, away


def _full(library, error):
    return FetchError(f'{library} cannot be written into ({error}): make room or name another folder with --library')


def _fetched(rows, library, opener, sleep, log, near):
    """What fetch() does while no other command fetches into the library."""
    listing = catalogue.load()
    index = samples.load_index(library) if (library / samples.INDEX).is_file() else samples.new_index()
    held = {(r['library'], r['file']): r['sha256'] for r in index['files']}
    here, todo = _looked(rows, library)
    for r in here:
        if held.get((r['library'], r['file'])) != r['sha256']:       # its file arrived, and the program was stopped before the index had it
            _keep(r, None, listing, library)

    def keep(row, blob):
        try:
            _keep(row, blob, listing, library)
        except OSError as error:
            raise _full(library, error) from None
    copied = []
    for row in todo if near else ():
        blob = beside(row, near)
        if blob is not None:
            keep(row, blob)
            copied.append(row)
    if copied:
        todo = [r for r in todo if r not in copied]
        log(f"{len(copied)} recording{'s' if len(copied) != 1 else ''} copied from the library at {near}")
    if todo:
        log(f"{len(todo)} recording{'s' if len(todo) != 1 else ''}, {catalogue.size_text(total(todo))}, from {listing['url']} into {library}"
            + (f' ({len(here)} more are here already)' if here else ''))
    opener = opener or functools.partial(fsd50k._urlopen, timeout=TIMEOUT_S)
    for n, row in enumerate(todo):
        try:
            keep(row, _bring(row, listing, opener, sleep))
        except samples.SampleError as error:
            kept = f'{n} of {len(todo)} arrived and stay in {library}: the same command goes on with the rest' if n else 'nothing was fetched'
            raise type(error)(f'{error}. {kept[0].upper()}{kept[1:]}') from None
        holds = shapes.said(catalogue.shape(row))
        log(f"  {name_of(row)}  {row['seconds']:.2f} s  '{row['title'][:60]}'  {catalogue.size_text(row['at'][2])}" + (f'; {holds}' if holds else ''))
    return {'fetched': [name_of(r) for r in todo], 'copied': [name_of(r) for r in copied], 'here': [name_of(r) for r in here], 'bytes': total(todo), 'library': str(library)}


def _bring(row, listing, opener, sleep):
    """The recording's bytes, out of its part of the release."""
    import http.client
    import urllib.error
    part, start, size, _ = row['at']
    url, name = f"{listing['url']}/{listing['parts'][part]['name']}", name_of(row)
    packed, answered, why = bytearray(), False, ''
    ends = time.monotonic() + PATIENCE_S + size / SLOWEST
    for k in range(TRIES):
        if k:
            sleep(WAIT_S * k)
        first = start + len(packed)
        try:
            with opener(url, {'Range': f'bytes={first}-{start + size - 1}'}) as answer:
                answered = True
                if answer.status != 206 or fsd50k._range_start(answer) != first:
                    raise FetchError(f'{name}: the server did not send the part asked for (status {answer.status}), so nothing of it was read. A proxy in '
                                     'between can cause this: try another network, or import the whole set (--download-fsd50k)')
                _receive(answer, packed, size, ends, name)
            why = 'the connection ended early'
        except urllib.error.HTTPError as error:
            answered, why = True, f'the server answers {error.code}'
            if error.code in (404, 410, 416):
                raise FetchError(f'{name}: the release no longer holds it where this version of the skill looks ({error.code}): update the skill to its latest '
                                 'version') from None
            if error.code in (401, 403, 407, 429):
                raise FetchError(f'{name}: the server turns the request away for now ({error.code}): try again later, or from another network') from None
            if error.code < 500:
                raise FetchError(f'{name}: {why}') from None
        except (OSError, http.client.HTTPException) as error:
            reason = getattr(error, 'reason', error)
            why = str(reason) or type(reason).__name__
            if type(reason).__name__ == 'SSLCertVerificationError':
                raise FetchError(f"{name}: the server's certificate could not be checked ({why}). With Python from python.org on macOS, run its \"Install "
                                 'Certificates.command" once; on a company network, ask who runs it') from None
        except fsd50k.FSD50KError as error:
            raise FetchError(f'{name}: {error}') from None
        if len(packed) == size:
            return _unpacked(packed, row)
    if not answered:
        raise Unreachable(f'{name}: the release cannot be reached from here ({why})')
    raise FetchError(f'{name}: {why}, {TRIES} times: try again later')


def _receive(answer, packed, size, ends, name):
    """Add an answer's bytes to `packed`, which holds at most `size`."""
    while True:
        block = answer.read1(min(BLOCK, size + 1 - len(packed)))
        if not block:
            return
        packed += block
        if len(packed) > size:
            raise FetchError(f'{name}: the server sends more than the {size} bytes of it, so it was not kept')
        if time.monotonic() > ends:
            raise FetchError(f'{name}: it arrives too slowly to go on ({len(packed)} of {size} bytes): try again later, or from another network')


def _unpacked(packed, row):
    full = row['at'][3]
    unzip = zlib.decompressobj(-zlib.MAX_WBITS)
    try:
        blob = unzip.decompress(bytes(packed), full + 1)
    except zlib.error:
        blob = b''
    if not unzip.eof or len(blob) != full or hashlib.sha256(blob).hexdigest() != row['sha256']:
        raise FetchError(f'{name_of(row)}: what arrived is not the recording (its SHA-256 differs), so it was not kept. Something between here and the '
                         'release changes it: try another network')
    return blob


def not_the_releases(others):
    """What to say of recordings, as (pack, file), that `lacking` found nowhere."""
    names = ', '.join(f'{pack}/{file}' for pack, file in others)
    return (f"{names}: not of this project's release, so not to be fetched; the project needs the library it was made with (sfx.py samples --add imports "
            'sounds a person has)')


def played(proj):
    """(pack, file) of every recording a render of `proj` (validated, with the sounds it is to render) plays, each once: what its variants play, as the
    render reads them, a take's own library among it."""
    found = {}
    for sound in proj['sounds']:
        for v in range(sound['variants']):
            for layer in variants.spec_for(sound, proj['seed'], v)[0]['layers']:
                source = layer.get('source', {})
                if source.get('type') == 'sample':
                    found[source['library'], source['file']] = True
    return list(found)


def is_here(library, key, read=False):
    """Whether `library` (samples.Library, or None for none) has the recording `key`, (pack, file), and its file; with `read`, the file it took in."""
    if library is None or key not in library.files:
        return False
    path = library.path(key[0], library.files[key])
    return path.is_file() and not (read and fsd50k.sha256_of(path) != library.files[key]['sha256'])


def lacking(proj, library, read=False):
    """What a render of `proj` plays and `library` (as is_here takes it) does not have: ([the list's entries, which can be fetched], [(pack, file) of the
    others]). With `read`, one of the list whose file was changed counts too: fetch() then says what to do about it."""
    changed = catalogue.listed() if read else ()
    away = [key for key in played(proj) if not is_here(library, key, key in changed)]
    listed = catalogue.listed() if away else {}
    return [listed[key] for key in away if key in listed], [key for key in away if key not in listed]
