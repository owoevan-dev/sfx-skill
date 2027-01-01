"""What a recording holds, in a few words and as `fit` cuts it: how many sounds, how many single strikes, which of them come first when only some are wanted, how long
those are, and whether a phone would play them.

A search prints it beside each recording, so that whoever chooses one knows what `strikes=3` or `takes=3` gives and need not look into it first. The release's recordings
have theirs in the list that comes with the skill (catalogue.py), as a word of text (`packed`) that tools/make_fsd50k_packs.py writes with this very code; that of any
other recording is read when it is listed."""
import re

import numpy as np

from . import clips
from .traits import SMALL_SPEAKER_HZ

FAINT_DB = -15.0                   # where so little of a recording's loudest second lies above SMALL_SPEAKER_HZ, a phone's speaker hardly plays it
PACKED = re.compile(r'(\d{1,4}) (\d{1,2}(?:/\d{1,2})*) (\d{1,4}) (\d{1,4}) (\d{1,5}) ([sqd]{0,3})-((?: \d{1,5}-\d{1,5}){1,8})')


def of(x):
    """The shape of a clip at clips.RATE, its offset taken out (clips.shape), and whether a phone's speaker hardly plays it; None for silence."""
    shape = clips.shape(x)
    return shape and dict(shape, dull=_dull(x))


def read(x, rate):
    """The same of a recording as it was decoded."""
    return of(clips.rated(clips.centred(x)[0], rate, clips.RATE))


def _dull(x):
    n, power = min(len(x), clips.RATE), np.concatenate([[0.0], np.cumsum(np.mean(np.square(x), axis=1))])
    at = int(np.argmax(power[n:] - power[:len(power) - n]))
    spectrum = np.sum(np.abs(np.fft.rfft(x[at:at + n], axis=0)) ** 2, axis=1)
    kept = float(np.sum(spectrum[np.fft.rfftfreq(n, 1 / clips.RATE) >= SMALL_SPEAKER_HZ]))
    return kept < 10 ** (FAINT_DB / 10) * float(np.sum(spectrum))


def packed(shape):
    """A shape as a word of the list that comes with the skill; '' for none."""
    if not shape:
        return ''
    marks = 's' * (shape['named'] == 'strikes') + 'q' * (not shape['loudest']) + 'd' * shape['dull']
    return (f"{shape['sounds']} {'/'.join(map(str, shape['groups'])) or 0} {shape['strikes']} {shape['faint']} {round(100 * (shape['seconds'] or 0))} {marks}-"
            + ''.join(f' {round(100 * a)}-{round(100 * b)}' for a, b in shape['at']))


def unpacked(text):
    """The shape that `packed` wrote as `text`, None for ''; ValueError for anything else."""
    if not text:
        return None
    found = PACKED.fullmatch(text)
    if not found:
        raise ValueError(f'{text[:40]!r} is no shape of a recording')
    sounds, groups, strikes, faint, seconds, marks, at = found.groups()
    return {'sounds': int(sounds), 'groups': [int(n) for n in groups.split('/') if int(n)], 'strikes': int(strikes), 'named': 'strikes' if 's' in marks else 'sounds',
            'at': [tuple(int(t) / 100 for t in span.split('-')) for span in at.split()], 'faint': int(faint), 'seconds': int(seconds) / 100 or None,
            'loudest': 'q' not in marks, 'dull': 'd' in marks}


def said(shape):
    """A shape in words: '24 strikes in 3 sounds, the best 0.28 to 0.35 s long, at 3.30-3.61 5.12-5.40 8.01-8.36 1.22-1.52 2.40-2.71 2.90-3.21 s', '' for none."""
    if not shape:
        return ''
    sounds, strikes, single = shape['sounds'], shape['strikes'], shape['named'] == 'strikes'
    whole = f"one sound of {shape['seconds']:.2f} s" if sounds == 1 else f"{sounds} sounds"
    many, words = strikes if single else sounds, f'{strikes} strikes in {whole}' if single else whole
    if not single and sounds > 1:
        words += f' with {strikes} strikes in them' if strikes > sounds else ''
        words += f" ({' and '.join(f'takes={n}' for n in shape['groups'])} give{'s' * (len(shape['groups']) == 1)} them in groups)" if shape['groups'] else ''
    words += f" ({shape['faint']} more too faint)" if shape['faint'] else ''
    if many > 1:
        low, high = (f'{pick(b - a for a, b in shape["at"]):.2f}' for pick in (min, max))
        words += (f"{', the best' if many > len(shape['at']) else ','} {low if low == high else f'{low} to {high}'} s long, at {' '.join(f'{a:.2f}-{b:.2f}' for a, b in shape['at'])} s"
                  + ('' if shape['loudest'] else '; the loudest moment is in none of them'))
    return words + ("; a phone's speaker hardly plays it" if shape['dull'] else '')
