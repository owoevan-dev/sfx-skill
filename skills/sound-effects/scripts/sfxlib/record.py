"""A render folder as the commands that read it take it. Its records may have come from someone else, so the names in them
are checked before any is used as a path: a sound is a plain id and a master a file in master/, and a master must still be
at the rate a render writes."""
import hashlib
import json
import os
import re
import stat
from pathlib import Path

from . import RATE, wav

SOUND_RE = re.compile(r'[a-z][a-z0-9_]{0,31}')
WRITTEN = ('resolved.json', 'check.json', 'audition.html', 'files.json', 'report.json', 'master', 'spectrograms')
MASTER_RE = re.compile(r'master/[a-z][a-z0-9_]{0,31}_[0-9]{2}\.wav')
NAME_SURROGATE = 0x20000000        # Windows: the bit of a reparse tag saying that it stands for another path


class RecordError(ValueError):
    """A render folder's record cannot be used as it stands."""


def is_link(path):
    """True for a symbolic link and, on Windows, a reparse point that stands for another path: a directory junction is
    not `is_symlink`. A file the system keeps in another form (a cloud placeholder, a compressed file) has a reparse point
    too, and is an ordinary file to read."""
    try:
        st = os.lstat(path)
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, 'st_reparse_tag', 0) & NAME_SURROGATE)


def load(folder):
    """resolved.json of a render folder, after checking that what a render writes there is not a link and that every sound
    id and master path in it is one a render writes."""
    for name in WRITTEN:
        if is_link(Path(folder) / name):
            raise RecordError(f'{Path(folder) / name} is a link: a render holds its own files, so it is not read or written')
    data = json.loads((Path(folder) / 'resolved.json').read_text(encoding='utf-8-sig'))          # Windows PowerShell begins what it saves with a byte order mark
    for sound in data.get('sounds', []):
        if not SOUND_RE.fullmatch(str(sound.get('id'))):
            raise RecordError(f"{folder}: {sound.get('id')!r} is not a sound id this skill writes; the record was changed")
        for v in sound.get('variants', []):
            if not MASTER_RE.fullmatch(str(v.get('file'))):
                raise RecordError(f"{folder}: {v.get('file')!r} is not a master file of this render; the record was changed")
    return data


def as_it_was(data, sha256):
    """Whether the sound in a file's bytes is the one a record tells of: they are the same, or, of a WAV, but for what somebody wrote beside its sound, such as a title."""
    return sha256 is not None and (hashlib.sha256(data).hexdigest() == sha256 or data[:4] == b'RIFF' and hashlib.sha256(wav.bare(data)).hexdigest() == sha256)


def sums(folder):
    """{a file of a render or an export: the checksum it was written with}, by its list; {} where it has none, as an early version's. RecordError where that cannot be read: which of them holds which sound is not known then."""
    listed = Path(folder) / 'files.json'
    try:
        return {row['path']: row['sha256'] for row in json.loads(listed.read_text(encoding='utf-8-sig'))}
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, RecursionError) as error:
        raise RecordError(f'{listed} cannot be read ({error}), and it says which sound each file here holds: mend it, or render or export this anew, and run this again') from None


def as_it_lies(folder, resolved, only=None):
    """(what a render wrote down, held to the finished files that lie there now; those that hold a sound it did not write; {one that holds the sound of another of them: that one}), by the sums in
    its list, and nothing said of any where it has none. Somebody may have edited a finished file, or laid one over another: of a sound that is known to be another file's, the recordings are that
    one's. `only`: the files to look at."""
    listed, wrote, changed, moved = sums(folder), {}, [], {}
    for v in (v for s in resolved['sounds'] for v in s['variants']):
        wrote.setdefault(listed.get(v['file']), []).append(v)
    for name in (v['file'] for s in resolved['sounds'] for v in s['variants'] if v['file'] in listed and (only is None or v['file'] in only)):
        data = (Path(folder) / name).read_bytes()
        if as_it_was(data, listed[name]):
            continue
        if of := next((wrote[digest] for digest in wrote if as_it_was(data, digest)), None):
            moved[name] = of
        else:
            changed.append(name)
    return _credited_so(resolved, moved) if moved else resolved, changed, {name: of[0]['file'] for name, of in moved.items()}


def _credited_so(resolved, moved):
    """A render's record in which each of these finished files has the recordings of the ones whose sound it holds, and its list none that is in no file any more."""
    def those(variants):
        return list(dict.fromkeys(name for v in variants for name in v.get('recordings', ())))

    def one(thing, names):
        return {**{k: v for k, v in thing.items() if k != 'recordings'}, **({'recordings': names} if names else {})}
    sounds = []
    for s in resolved['sounds']:
        variants = [one(v, those(moved[v['file']])) if v['file'] in moved else v for v in s['variants']]
        sounds.append(one(dict(s, variants=variants), those(variants)) if any(v['file'] in moved for v in variants) else s)
    out = {name for s in resolved['sounds'] for name in those(s['variants'])} - {name for s in sounds for name in those(s['variants'])}
    return dict(resolved, sounds=sounds, **({'recordings': [r for r in resolved['recordings'] if f"{r.get('library')}/{r.get('file')}" not in out]} if resolved.get('recordings') else {}))


def master(folder, rel):
    """A master file's samples, refused when it is no longer at the rate a render writes: played as if it were, an edited
    file would change in pitch and length."""
    if is_link(Path(folder) / rel):
        raise RecordError(f'{rel} is a link: a render holds its own files, so it is not read')
    data, info = wav.read(Path(folder) / rel)
    if info['rate'] != RATE:
        raise RecordError(f"{rel} is at {info['rate']} Hz, not the {RATE} Hz of a render: it was changed after rendering. "
                          'Render again, or resample it')
    return data
