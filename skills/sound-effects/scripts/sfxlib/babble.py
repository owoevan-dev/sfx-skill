"""Babble: a line of text in any language spoken as the syllables of a made-up one, and the table that times each character of the text.

From text to units, by what kind of character each one is (Unicode's data, as Python's unicodedata gives it), so that no language is listed:
- A character that is a syllable or a word in its writing (East Asian wide characters: Han, kana, Hangul and the like) is one unit; a small kana
  joins the unit before it, and a long-vowel mark lengthens it.
- Letters of any alphabet form words; a word becomes about one unit per 2.5 letters (at least one), its letters shared among them in order.
- A digit is one unit. A space is a short gap. Punctuation is a pause, longer at the end of a sentence (Unicode's Sentence_Terminal set, and the
  ellipses); a run of marks is one pause, the strongest. Anything else (emoji, symbols) has no sound, and takes the time of what comes before it.

Characters are graphemes, what a reader sees as one: a base with its combining marks, joiners, variation selectors and emoji modifiers, and a
pair of regional indicators (a flag), and an Indic conjunct (a consonant, a virama and the consonant it links, in the six scripts whose
viramas Unicode lists) - an approximation of Unicode's UAX #29 written down here, since Python's library has none. The units are
found on the text normalized to NFC (the same text typed two ways sounds the same); the table's characters and offsets are those of the text as
written, in code points and in UTF-16 units, so that a game indexes its own string.

A unit's syllable is drawn from its dialect's syllables by SHA-256 of the dialect and the unit's text (casefolded), so a word always sounds the
same in one dialect, and a doubled character repeats its syllable. The line's pitch rises and falls by the rule in intonation.py, each phrase
ending as its mark asks; its pace, its pauses and its emotion are this skill's choice, their directions from the sources named in
references/voices.md."""
import hashlib
import re
import unicodedata
from itertools import accumulate

from . import intonation, voice

# Unicode 15.1, PropList.txt, Sentence_Terminal (the version of Python's unicodedata here). Data of the Unicode Character Database,
# Copyright (c) 1991-2026 Unicode, Inc., under the Unicode License v3 (LICENSES/Unicode-3.0.txt)
SENTENCE_TERMINALS = (
    (0x0021, 0x0021), (0x002E, 0x002E), (0x003F, 0x003F), (0x0589, 0x0589), (0x061D, 0x061F), (0x06D4, 0x06D4), (0x0700, 0x0702), (0x07F9, 0x07F9),
    (0x0837, 0x0837), (0x0839, 0x0839), (0x083D, 0x083E), (0x0964, 0x0965), (0x104A, 0x104B), (0x1362, 0x1362), (0x1367, 0x1368), (0x166E, 0x166E),
    (0x1735, 0x1736), (0x17D4, 0x17D5), (0x1803, 0x1803), (0x1809, 0x1809), (0x1944, 0x1945), (0x1AA8, 0x1AAB), (0x1B5A, 0x1B5B), (0x1B5E, 0x1B5F),
    (0x1B7D, 0x1B7E), (0x1C3B, 0x1C3C), (0x1C7E, 0x1C7F), (0x203C, 0x203D), (0x2047, 0x2049), (0x2E2E, 0x2E2E), (0x2E3C, 0x2E3C), (0x2E53, 0x2E54),
    (0x3002, 0x3002), (0xA4FF, 0xA4FF), (0xA60E, 0xA60F), (0xA6F3, 0xA6F3), (0xA6F7, 0xA6F7), (0xA876, 0xA877), (0xA8CE, 0xA8CF), (0xA92F, 0xA92F),
    (0xA9C8, 0xA9C9), (0xAA5D, 0xAA5F), (0xAAF0, 0xAAF1), (0xABEB, 0xABEB), (0xFE52, 0xFE52), (0xFE56, 0xFE57), (0xFF01, 0xFF01), (0xFF0E, 0xFF0E),
    (0xFF1F, 0xFF1F), (0xFF61, 0xFF61), (0x10A56, 0x10A57), (0x10F55, 0x10F59), (0x10F86, 0x10F89), (0x11047, 0x11048), (0x110BE, 0x110C1),
    (0x11141, 0x11143), (0x111C5, 0x111C6), (0x111CD, 0x111CD), (0x111DE, 0x111DF), (0x11238, 0x11239), (0x1123B, 0x1123C), (0x112A9, 0x112A9),
    (0x1144B, 0x1144C), (0x115C2, 0x115C3), (0x115C9, 0x115D7), (0x11641, 0x11642), (0x1173C, 0x1173E), (0x11944, 0x11944), (0x11946, 0x11946),
    (0x11A42, 0x11A43), (0x11A9B, 0x11A9C), (0x11C41, 0x11C42), (0x11EF7, 0x11EF8), (0x11F43, 0x11F44), (0x16A6E, 0x16A6F), (0x16AF5, 0x16AF5),
    (0x16B37, 0x16B38), (0x16B44, 0x16B44), (0x16E98, 0x16E98), (0x1BC9F, 0x1BC9F), (0x1DA88, 0x1DA88))
ELLIPSES = {'\u2026', '\u2025', '\u22ef', '\ufe19', '\ufe30'}     # ..., .., the midline ellipsis, the vertical forms of the first two:
                                                                   # a sentence's end here too (this skill's choice)
DOTS = {'.', '\u3002', '\uff0e', '\uff61', '\u00b7', '\u30fb', '\uff65'}     # full stops and middle dots: two or more together are an ellipsis
# What stands inside a word or a number, by Unicode's UAX #29 (WB6, WB7, WB7b, WB7c, WB11 to WB13b): the middle dot of Catalan, a hyphenation point and
# Hebrew's gershayim between two letters (but no full stop, after which a space is often left out); between two digits a point, a comma and the
# spaces that part a number's thousands
WORD_MARKS = {'\u00b7', '\u2027', '\u05f4'}
NUMBER_MARKS = {'.', ',', '\uff0e', '\uff0c', '\u066b', '\u066c', '\u00a0', '\u2007', '\u2009', '\u202f'}
COMMAS, POINTS = {',', '\uff0c'}, {'.', '\uff0e', '\u066b'}
FROM_TO = set('~\u223c\uff5e|\u2044\u2215\u2236')   # signs of mathematics by their Unicode category that lead from one number to another, as a hyphen, a slash or a colon does
TIMES = set('*\u00b7')                      # multiplication signs that are none by theirs
BEHIND = set('%\u2030\u2031\u066a\uff05\ufe6a\u2032\u2033\u2034')              # percent, minutes, seconds: signs that stand behind their number
# How a number is written with commas in it, each digit as 0: parted in thousands (1,000), in India by twos before them (12,34,567), and before its decimals
GROUPED = re.compile(r'(?<![0.])0{1,3}(?:,000)+(?!0)(?:\.0+)?')
BY_TWOS, DECIMAL_COMMA = re.compile(r'0{1,2}(?:,00)+,000(?:\.0+)?'), re.compile(r'0{1,3}(?:[.\s\u066c]000)+,0+|0+,0+')
NUMBER = re.compile(r'[0.,\u066b\u066c\xa0\u2007\u2009\u202f]+')     # what may be one number: its digits and its marks (NUMBER_MARKS)
CLOSED_BY = {'\u201c': '\u201e\u201d', '\u2018': '\u201a', '\u00ab': '\u00bb', '\u2039': '\u203a'}     # a mark that opens a quotation: those it closes
ARMENIAN_MARKS = {'\u055b', '\u055c', '\u055e'}     # emphasis, exclamation and question, which stand over a word's vowel
SMALL_KANA = set('ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶㇰㇱㇲㇳㇴㇵㇶㇷㇸㇹㇺㇻㇼㇽㇾㇿｧｨｩｪｫｬｭｮｯ')
LONG_MARKS = {'ー', 'ｰ'}                         # the long-vowel marks of katakana, full and half width
JOINERS = {"'", '\u2019', '\u02bc', '-', '\u2010', '\u2011',    # inside a word they join, they do not pause: apostrophes, hyphens,
           '\u055b', '\u055c', '\u055e'}                          # and Armenian's emphasis, exclamation and question marks, which stand
                                                                   # over a vowel inside the word (_ending reads them there)
# Unicode 15.1, LineBreak.txt, class SA: the scripts whose words are written with no space between them (Thai and Lao, Myanmar, Khmer, Tai Le and
# New Tai Lue, Tai Tham, Myanmar's extensions and Tai Viet, Ahom), as the blocks their letters stand in. Data of the Unicode Character Database,
# Copyright (c) 1991-2026 Unicode, Inc., under the Unicode License v3 (LICENSES/Unicode-3.0.txt)
UNSPACED = ((0x0E01, 0x0EDF), (0x1000, 0x109F), (0x1780, 0x17DD), (0x1950, 0x19DF), (0x1A20, 0x1AAD), (0xA9E0, 0xA9FE), (0xAA60, 0xAADF),
            (0x11700, 0x11746))
LETTERS_PER_UNIT = 2.5
LONG_FACTOR = 0.8                  # a long mark adds this much of a syllable
GAP, PAUSE, END = 0.3, 1.5, 3.0    # a space, a pause and a sentence's end, in syllables of the voice's rate (this skill's choice)
QUESTION_SHAPES = ('rise', 'fall', 'level')

# Emotions: the directions of each change follow the cue trends Juslin, Laukka and Banziger (2018, Table 3) report (happiness, fear and anger
# higher in pitch than sadness; happiness and anger wider in range and louder in their changes; anger faster and brighter; sadness slower, with
# longer pauses) and, for happiness, Kamiloglu, Fischer and Sauter (2020); tenderness, which neither covers, follows the plan's soft, slow and low.
# The amounts are this skill's choice. trim_db is the sound's default level against the set (the level step keeps it).
EMOTIONS = {
    'neutral': {'rate': 1.0, 'pitch': 0.0, 'range': 1.0, 'trim_db': 0.0, 'breath': 0.0, 'rough': 0.0, 'pause': 1.0},
    'happy': {'rate': 1.08, 'pitch': 2.0, 'range': 1.4, 'trim_db': 1.0, 'breath': 0.0, 'rough': 0.0, 'pause': 0.9},
    'angry': {'rate': 1.12, 'pitch': 1.5, 'range': 1.3, 'trim_db': 3.0, 'breath': 0.0, 'rough': 0.25, 'pause': 0.85},
    'sad': {'rate': 0.82, 'pitch': -2.0, 'range': 0.6, 'trim_db': -3.0, 'breath': 0.1, 'rough': 0.0, 'pause': 1.4},
    'afraid': {'rate': 1.12, 'pitch': 3.0, 'range': 0.8, 'trim_db': -1.0, 'breath': 0.1, 'rough': 0.0, 'pause': 1.0},
    'tender': {'rate': 0.85, 'pitch': -1.0, 'range': 0.8, 'trim_db': -3.0, 'breath': 0.15, 'rough': 0.0, 'pause': 1.2},
}
DEFAULT_DIALECT = {'consonants': 'soft', 'vowels': 'aeiou', 'syllables': 12}       # soft and small: references/voices.md says why


class BabbleError(ValueError):
    """A line that cannot be spoken."""


def _terminal(c):
    o = ord(c)
    return any(a <= o <= b for a, b in SENTENCE_TERMINALS) or c in ELLIPSES


def _extends(c):
    o = ord(c)
    return (unicodedata.category(c) in ('Mn', 'Me', 'Mc') or 0xFE00 <= o <= 0xFE0F or 0xE0100 <= o <= 0xE01EF or 0x1F3FB <= o <= 0x1F3FF
            or 0xE0020 <= o <= 0xE007F or o in (0x200C, 0x200D))


def _regional(c):
    return 0x1F1E6 <= ord(c) <= 0x1F1FF


# Unicode 15.1, DerivedCoreProperties.txt, Indic_Conjunct_Break: the viramas that link a conjunct (Linker) and the consonants they link
# (Consonant), in Devanagari, Bengali, Gujarati, Oriya, Telugu and Malayalam, for UAX #29's rule GB9c. Data of the Unicode Character
# Database, Copyright (c) 1991-2026 Unicode, Inc., under the Unicode License v3 (LICENSES/Unicode-3.0.txt)
CONJUNCT_LINKERS = frozenset((0x094D, 0x09CD, 0x0ACD, 0x0B4D, 0x0C4D, 0x0D4D))
CONJUNCT_CONSONANTS = (
    (0x0915, 0x0939), (0x0958, 0x095F), (0x0978, 0x097F), (0x0995, 0x09A8), (0x09AA, 0x09B0), (0x09B2, 0x09B2), (0x09B6, 0x09B9),
    (0x09DC, 0x09DD), (0x09DF, 0x09DF), (0x09F0, 0x09F1), (0x0A95, 0x0AA8), (0x0AAA, 0x0AB0), (0x0AB2, 0x0AB3), (0x0AB5, 0x0AB9),
    (0x0AF9, 0x0AF9), (0x0B15, 0x0B28), (0x0B2A, 0x0B30), (0x0B32, 0x0B33), (0x0B35, 0x0B39), (0x0B5C, 0x0B5D), (0x0B5F, 0x0B5F),
    (0x0B71, 0x0B71), (0x0C15, 0x0C28), (0x0C2A, 0x0C39), (0x0C58, 0x0C5A), (0x0D15, 0x0D3A))


def _consonant(c):
    o = ord(c)
    return any(lo <= o <= hi for lo, hi in CONJUNCT_CONSONANTS)


def _conjoins(cluster, c):
    """GB9c: a consonant after a consonant, a linking virama and nothing but combining marks or a zero-width joiner (Indic_Conjunct_Break's
    Extend, near enough) stays in that character: a conjunct such as Hindi's 'kya' is one."""
    if not _consonant(c):
        return False
    linked = False
    for ch in reversed(cluster):
        if ord(ch) in CONJUNCT_LINKERS:
            linked = True
        elif _consonant(ch):
            return linked
        elif not (ch == '\u200d' or unicodedata.combining(ch)):
            return False
    return False


def _hangul(c):
    """The character's Hangul_Syllable_Type: 'L', 'V' or 'T' (a conjoining letter), 'LV' or 'LVT' (a block), or None."""
    o = ord(c)
    if 0x1100 <= o <= 0x115F or 0xA960 <= o <= 0xA97C:
        return 'L'
    if 0x1160 <= o <= 0x11A7 or 0xD7B0 <= o <= 0xD7C6:
        return 'V'
    if 0x11A8 <= o <= 0x11FF or 0xD7CB <= o <= 0xD7FB:
        return 'T'
    if 0xAC00 <= o <= 0xD7A3:
        return 'LV' if (o - 0xAC00) % 28 == 0 else 'LVT'
    return None


HANGUL_JOINS = {('L', 'L'), ('L', 'V'), ('L', 'LV'), ('L', 'LVT'), ('LV', 'V'), ('LV', 'T'), ('V', 'V'), ('V', 'T'), ('LVT', 'T'), ('T', 'T')}


def graphemes(text):
    """The text cut into what a reader sees as one character (see the module's notes)."""
    out, i, n = [], 0, len(text)
    while i < n:
        j = i + 1
        if text[i] == '\r' and j < n and text[j] == '\n':
            j += 1
        elif _regional(text[i]) and j < n and _regional(text[j]):
            j += 1
        else:
            while j < n and (_hangul(text[j - 1]), _hangul(text[j])) in HANGUL_JOINS:     # a block written as its letters
                j += 1
        while j < n and _extends(text[j]):
            j += 2 if text[j] == '\u200d' and j + 1 < n else 1             # a joiner takes the character after it in
        while j < n and _conjoins(text[i:j], text[j]):                      # a conjunct goes on with the consonant its virama links
            j += 1
            while j < n and _extends(text[j]):
                j += 2 if text[j] == '\u200d' and j + 1 < n else 1
        out.append(text[i:j])
        i = j
    return out


def kind(grapheme):
    """What a grapheme is to the rule: 'wide', 'small', 'long', 'letter', 'joiner', 'digit', 'space', 'end', 'pause' or 'silent'."""
    base = unicodedata.normalize('NFC', grapheme)[:1] or grapheme[:1]
    cat = unicodedata.category(base)
    if base.isspace() or cat in ('Zs', 'Zl', 'Zp'):
        return 'space'
    if base in SMALL_KANA:
        return 'small'
    if base in LONG_MARKS:
        return 'long'
    if base in JOINERS:
        return 'joiner'
    if _terminal(base):
        return 'end'
    if cat.startswith('P'):
        return 'pause'
    if cat.startswith('N'):
        return 'digit'
    if cat.startswith('L'):
        return 'wide' if unicodedata.east_asian_width(base) in ('W', 'F') else 'letter'
    return 'silent'


def pieces(text, each=False):
    """The line as pieces in order: a unit {'unit': its NFC casefolded text, 'graphemes': [i...], 'long': marks}, a gap {'gap'}, a pause
    {'pause': True, 'end': whether one of its marks ends a sentence}; each with the indices of the graphemes it covers ('graphemes') and of
    silent ones it carries ('silent'). With `each` (blips), every letter is a unit of its own and a joiner inside a word a gap. Returns
    (graphemes, pieces)."""
    gs = graphemes(text)
    kinds = [kind(g) for g in gs]
    out, word = [], []

    def flush():
        if not word:
            return
        letters = [i for i in word if kinds[i] == 'letter']
        count = max(1, round(len(letters) / LETTERS_PER_UNIT))
        bounds = [round(len(letters) * k / count) for k in range(count + 1)]
        starts = [0] + [word.index(letters[bounds[k]]) for k in range(1, count)] + [len(word)]     # a joiner goes with the letters before it
        for k in range(count):
            chunk = letters[bounds[k]:bounds[k + 1]]
            out.append({'unit': unicodedata.normalize('NFC', ''.join(gs[i] for i in chunk)).casefold(), 'graphemes': word[starts[k]:starts[k + 1]],
                        'long': 0, 'silent': []})
        word.clear()

    for i, (g, k) in enumerate(zip(gs, kinds)):
        if k == 'letter':
            word.append(i)
            if each:
                flush()
            continue
        if each and k == 'joiner' and out and 'unit' in out[-1] and i + 1 < len(gs) and kinds[i + 1] == 'letter':
            out.append({'gap': True, 'graphemes': [i], 'silent': []})                    # a beat of its own, as a typewriter shows it
            continue
        if k == 'joiner' and word and i + 1 < len(gs) and kinds[i + 1] == 'letter':
            word.append(i)
            continue
        flush()
        if k == 'joiner':
            k = 'pause'
        if k in ('wide', 'digit') or (k == 'small' and not (out and 'unit' in out[-1])):
            out.append({'unit': unicodedata.normalize('NFC', g).casefold(), 'graphemes': [i], 'long': 0, 'silent': []})
        elif k == 'small':
            out[-1]['graphemes'].append(i)
            out[-1]['unit'] += unicodedata.normalize('NFC', g).casefold()
        elif k == 'long' and out and 'unit' in out[-1]:
            out[-1]['graphemes'].append(i)
            out[-1]['long'] += 1
        elif k == 'space':
            if out and 'gap' in out[-1]:
                out[-1]['graphemes'].append(i)
            elif out and 'pause' in out[-1]:
                out[-1]['silent'].append(i)                                # a space after a pause adds nothing to it
            else:
                out.append({'gap': True, 'graphemes': [i], 'silent': []})
        elif k in ('end', 'pause'):
            end = k == 'end'
            if out and 'gap' in out[-1]:                                   # "word ." : the space before the mark joins its pause
                gap = out.pop()
                out.append({'pause': True, 'end': end, 'graphemes': gap['graphemes'] + [i], 'silent': gap['silent']})
            elif out and 'pause' in out[-1]:
                out[-1]['graphemes'].append(i)
                out[-1]['end'] = out[-1]['end'] or end
            else:
                out.append({'pause': True, 'end': end, 'graphemes': [i], 'silent': []})
        else:                                                              # silent, or a long mark with nothing before it
            if out:
                out[-1]['silent'].append(i)
            else:
                out.append({'gap': True, 'graphemes': [], 'silent': [i], 'lead': True})
    flush()
    return gs, out


OPENING = ('INVERTED', 'INITIAL')            # in the names of marks that open a sentence, Spanish's and Adlam's: they say nothing of the one before


def _asks(mark):
    """Whether a mark asks: any script's question mark, as its Unicode name says, an interrobang, and Syriac's, whose name says how it looks."""
    return _named(mark, 'QUESTION', 'INTERROBANG', 'SYRIAC SUBLINEAR COLON SKEWED RIGHT') and not _named(mark, *OPENING)


def _exclaims(mark):
    return _named(mark, 'EXCLAMATION', 'INTERROBANG') and not _named(mark, *OPENING)


def sounding(text):
    """Whether the line has a unit to say."""
    return any('unit' in p for p in pieces(text)[1])


def dialect_syllables(spec, name):
    """The syllables of a dialect: its consonants ('soft', 'hard', 'all' or a list, '' for a bare vowel) with its vowels, `syllables` of them
    drawn by SHA-256 of its seed (its name unless it gives one), the same on every system."""
    spec = dict(DEFAULT_DIALECT, **(spec or {}))
    consonants = spec['consonants']
    consonants = (voice.SOFT if consonants == 'soft' else voice.HARD if consonants == 'hard' else
                  voice.CONSONANTS if consonants == 'all' else tuple(consonants))
    pairs = sorted({c + v for c in consonants for v in spec['vowels']})
    seed = str(spec.get('seed', name))
    pairs.sort(key=lambda s: hashlib.sha256(f'{seed}\x1f{s}'.encode('utf-8')).hexdigest())
    return pairs[:max(1, int(spec['syllables']))]


def syllable_of(unit, name, syllables):
    """The syllable a unit says in a dialect: drawn by SHA-256 of the dialect's name and the unit's text."""
    digest = hashlib.sha256(f'{name}\x1f{unit}'.encode('utf-8')).digest()
    return syllables[int.from_bytes(digest[:8], 'big') % len(syllables)]


def with_emotion(settings, emotion):
    """A voice's settings as the emotion moves them (pace, pitch level, range, breath and roughness), kept within the voice's limits."""
    e = EMOTIONS[emotion]
    out = dict(settings)
    for key, value in (('rate', settings['rate'] * e['rate']), ('pitch', settings['pitch'] * 2 ** (e['pitch'] / 12)),
                       ('range', settings['range'] * e['range']), ('breath', settings['breath'] + e['breath']), ('rough', settings['rough'] + e['rough'])):
        lo, hi = voice.LIMITS[key]
        out[key] = min(max(float(value), lo), hi)
    return out


def _unit_draw(*parts):
    digest = hashlib.sha256('\x1f'.join(str(p) for p in parts).encode('utf-8')).digest()
    return int.from_bytes(digest[:8], 'big') / 2 ** 64


def _named(grapheme, *words):
    """Whether the Unicode name of a grapheme's base character holds one of these words."""
    return any(w in unicodedata.name(unicodedata.normalize('NFC', grapheme)[0], '') for w in words)


def _category(grapheme):
    """The Unicode category of a grapheme, by its first character."""
    return unicodedata.category(grapheme[0])


def _shuts(gs, i):
    """Whether the mark at i closes a bracket or a quotation; a straight one does after a word or a mark, not after a space or what opens something."""
    if gs[i] not in '"\'':
        return _category(gs[i]) in ('Pe', 'Pf') or _closes(gs, i)
    return i > 0 and (_shuts(gs, i - 1) if gs[i - 1] in '"\'' else not (gs[i - 1].isspace() or _category(gs[i - 1]) in ('Ps', 'Pi', 'Pd')))


def _leads(gs, i):
    """Whether the mark at i is the point a number starts with, as in ".5" or "$.50": no letter, digit, other point, sign that stands behind a number ("50%",
    "20\u00b0") or mark that closes something stands before it."""
    return i >= 0 and gs[i] in POINTS and [kind(g) for g in gs[i + 1:i + 2]] == ['digit'] and \
        not (i and (kind(gs[i - 1]) in ('letter', 'digit', 'wide') or gs[i - 1] in DOTS or gs[i - 1] in BEHIND or _category(gs[i - 1]) == 'So' or _shuts(gs, i - 1)))


def _listed(gs, i):
    """Whether the comma at i, between two digits, parts the numbers of a list, a countdown's for one ("5,4,3,2,1", "30,20,10", "0.5,1.0,1.5"), and is not one
    number's: what the digits around it write, with single marks between them, is no one number, and no number of it is parted in thousands there. Where both
    kinds of comma stand, the full-width ones part the numbers; a full-width one parts no decimals. Another mark leads from one number to the next ("3,5-4,5"),
    unless it stands inside what a list holds ("1-2,3-4", "12:30,13:45"), where neither the first nor the last number has a comma. A sign that reckons with
    numbers ("2\u00d73,5\u00d74") stands between two, and in no list."""
    if gs[i] not in COMMAS:
        return False
    digit = lambda k: 0 <= k < len(gs) and kind(gs[k]) == 'digit'
    parts = lambda g, stop: g in stop or g in TIMES or _category(g) == 'Sm' and g not in FROM_TO or kind(g) in ('letter', 'wide')

    def around(stop):
        a, b = i, i
        while digit(a - 1) or digit(a) and digit(a - 2) and not parts(gs[a - 1], stop):
            a -= 1
        while digit(b + 1) or digit(b) and digit(b + 2) and not parts(gs[b + 1], stop):
            b += 1
        return a, ''.join('0' if digit(k) else gs[k][0] for k in range(a, b + 1))        # one character for each
    a, run = around(())
    wide = '\uff0c' in run
    if set(run) >= COMMAS:                               # 1,000 and 2,000 with a full-width one between them, which parts them
        if gs[i] != ',':
            return True
        a, run = around(('\uff0c',))
        wide = False
    run = run.replace('\uff0c', ',')
    numbers = list(NUMBER.finditer(run))
    if ',' in numbers[0].group() + numbers[-1].group():
        its = next(m for m in numbers if m.start() <= i - a < m.end())
        a, run = a + its.start(), its.group()
    if BY_TWOS.fullmatch(run) or not wide and DECIMAL_COMMA.fullmatch(run):
        return False
    return bool(re.search(r'(?<![0.])0000', run)) or not any(m.start() < i - a < m.end() for m in GROUPED.finditer(run))


def _closes(gs, i):
    """Whether the mark at i, which opens a quotation by its Unicode category, closes one here: the low marks of German and Czech are closed by it, as the
    ones that point at the word are (Danish, German books), which open one where they stand before a word and not after it."""
    for j in range(i - 1, -1, -1):
        if gs[j] == gs[i]:
            return False
        if gs[j] in CLOSED_BY.get(gs[i], ''):
            return _category(gs[j]) == 'Ps' or not gs[j + 1].isspace() and (not j or gs[j - 1].isspace() or _category(gs[j - 1]) in ('Ps', 'Pi', 'Pd'))
    return False


def _own_marks(gs, ps, k):
    """What stands between the phrase before the pause ps[k], or before the line's end, and the next unit, as far as it is that phrase's: a space, or
    an opening quotation mark or bracket, after a mark that says how the phrase ends starts what opens the next one ("I see. ...Thank you."), but
    a space before a mark that asks or exclaims, or closes a quotation, parts nothing (French sets one there), unless the next word follows that mark at
    once. The point a number starts with is the number's. And the indices of the characters it stands between."""
    left = next((p['graphemes'][-1] for p in reversed(ps[:k]) if 'unit' in p), -1)
    right = next((p['graphemes'][0] for p in ps[k:] if 'unit' in p), len(gs))
    right -= right < len(gs) and _leads(gs, right - 1)
    run = ''.join('\u201d' if _closes(gs, i) else gs[i] for i in range(left + 1, right))
    run = re.sub(r'(?<=[.])\s(?=[.](?![.]))', '', run)                                 # the dots of an ellipsis may stand apart
    said, cries = False, lambda c: _asks(c) or _exclaims(c)
    ends = lambda c: cries(c) or unicodedata.category(c) in ('Pf', 'Pe')
    for i, c in enumerate(run):
        if said and (c.isspace() or unicodedata.category(c) in ('Ps', 'Pi')):
            rest = run[i:].lstrip()
            if not (any(map(ends, rest[:1])) and (right == len(gs) or not all(map(ends, rest)))):
                return run[:i], left, right
        said = said or cries(c) or _terminal(c) or c in DOTS or unicodedata.category(c) == 'Pd' or _named(c, 'COMMA', 'COLON')
    return run, left, right


def _ending(gs, ps, k, question):
    """How the phrase before the pause ps[k], or before the line's end, ends (intonation.ENDINGS): by `question` at a question mark, from higher at
    an exclamation, level where an ellipsis lets it trail off, down where a sentence ends or the line does; held up where more is said after the
    pause, a number's decimals too, and at the line's end by a mark that leaves it unfinished, a comma, a colon, a semicolon or a dash of any
    script. Greek asks with a semicolon (a line is Greek where two of its letters stand together: one alone is a symbol), Armenian with a mark in
    the word that asks, which holds for the rest of its phrase where it stands at the word's end and is a pause by itself."""
    marks, left, right = _own_marks(gs, ps, k)
    alone = lambda p: set(''.join(gs[i] for i in p['graphemes'])) <= ARMENIAN_MARKS | {' '}
    first = next((j + 1 for j in range(k - 1, -1, -1) if 'pause' in ps[j] and not alone(ps[j])), 0)
    inside = {c for p in ps[first:k] for i in p['graphemes'] for c in gs[i] if c in ('\u055e', '\u055c')}
    greek = lambda: any(_named(a, 'GREEK') and _named(b, 'GREEK') for a, b in zip(gs, gs[1:]))
    if any(map(_asks, marks)) or '\u055e' in inside or '\u037e' in marks or ';' in marks and greek():
        return question
    if any(map(_exclaims, marks)) or inside:
        return 'exclaim'
    if marks in NUMBER_MARKS and right == left + 2 < len(gs) and kind(gs[left]) == kind(gs[right]) == 'digit':
        return 'held'
    for c, after in zip(marks, marks[1:] + ' '):                                      # the first that says it: a full stop, or an ellipsis
        if c in ELLIPSES or c in DOTS and after in DOTS:
            return 'level'
        if _terminal(c):
            return 'fall'
    return 'held' if right < len(gs) or any(unicodedata.category(c) == 'Pd' or _named(c, 'COMMA', 'COLON') for c in marks) else 'fall'


def _weights(gs, ps, at):
    """How much each of a phrase's units ps[k], k in `at`, asks for an accent (intonation.accents): the first of a written word as much as the word
    has units, its others nothing (a longer word is a rarer one, in every language counted: Bentz and Ferrer-i-Cancho 2016, and a rarer one says
    more and is accented more often: Pan and McKeown 1999); a character that is a syllable or a word by itself 1, a hiragana, which writes
    particles and endings, nothing."""
    first = lambda k: gs[ps[k]['graphemes'][0]]
    spelled = lambda k: 0 <= k < len(ps) and 'unit' in ps[k] and (kind(first(k)) in ('letter', 'digit') or _named(first(k), 'HANGUL'))
    out = []
    for k in at:
        units = 0 if _named(first(k), 'HIRAGANA') else 1
        if spelled(k):
            units = 0 if spelled(k - 1) else next(n for n in range(1, len(ps) + 1) if not spelled(k + n))
        out.append(units)
    return out


def places(line, word):
    """Where a word of a line (what pieces() made of its text) stands, as it is written there: for each place, the units that say it. A run of
    several words is one place. A part of a longer word, or of a number, is refused by its name, but in writing that sets no space between words
    (wide characters, half-width katakana and the scripts of UNSPACED), where any run of characters may be one."""
    gs, ps = line
    written, wanted = ([unicodedata.normalize('NFC', g) for g in run] for run in (gs, graphemes(word.strip())))
    found = [i for i in range(len(gs) - len(wanted) + 1) if wanted and written[i:i + len(wanted)] == wanted]
    if not found:
        raise BabbleError(f'{word!r} is not in the text: write it as it stands there, capitals and accents too')
    kinds = [kind(g) for g in gs]
    spelled = {i for i, k in enumerate(kinds) if k in ('letter', 'digit')}

    def joins(i):
        """Whether the mark at i writes one word, or one number, with what stands on both its sides (Hebrew's geresh: before it; the point a number
        starts with: after it)."""
        a, b = kinds[i - 1:i], kinds[i + 1:i + 2]
        if written[i] == '\u05f3':
            return a == ['letter']
        if _leads(gs, i):
            return True
        if not (a and b and {*a, *b} <= {'letter', 'digit'}):
            return False
        if kinds[i] == 'joiner' or _named(gs[i], 'HYPHEN', 'MAQAF', 'LOW LINE'):                    # room A-1 is a word too, and 3-4 two numbers
            return not (a == b == ['digit'] and _named(gs[i], 'HYPHEN'))
        if written[i] == '"':
            return _named(gs[i - 1], 'HEBREW') and _named(gs[i + 1], 'HEBREW')
        return written[i] in NUMBER_MARKS and a == b == ['digit'] and not _listed(gs, i) or written[i] in WORD_MARKS and a == b == ['letter']           # $3.14 has no 14
    spelled |= {i for i in range(len(gs)) if joins(i)}
    unspaced = lambda i: kinds[i] != 'digit' and any(lo <= ord(written[i][0]) <= hi for lo, hi in UNSPACED) or _named(written[i], 'KATAKANA')
    inside = lambda i: {i - 1, i} <= spelled and (not (unspaced(i - 1) or unspaced(i)) or _named(written[i], 'VOICED SOUND MARK'))        # one word
    whole = [i for i in found if not inside(i) and not inside(i + len(wanted))]
    if not whole:
        a, b = found[0], found[0] + len(wanted)
        while inside(a):
            a -= 1
        while inside(b):
            b += 1
        raise BabbleError(f"{word!r} stands in the text only as a part of {''.join(gs[a:b])!r}: give the whole word")
    out = []
    for i in whole:
        share = {k: sum(i <= g < i + len(wanted) for g in p['graphemes']) / len(p['graphemes']) for k, p in enumerate(ps) if 'unit' in p}
        most = max(share.values(), default=0.0)
        if most:                                           # a unit is of the place it lies in by half, or, where none does, by the most
            out.append([k for k, part in share.items() if part >= min(most, 0.5)])
    if not out:
        raise BabbleError(f'{word!r} says nothing: it holds no letter, character or digit to speak')
    return out


def planned(src):
    """plan() of a babble layer's source as the project resolved it: the one plan its length, its sound and its table come from."""
    return plan(src['text'], src['settings'], src['dialect']['name'], src['dialect']['syllables'], src.get('emotion', 'neutral'),
                src.get('question', 'rise'), src.get('stress', ()))


def plan(text, settings, dialect_name, syllables, emotion='neutral', question='rise', stress=()):
    """(items for voice.lay_out, the pieces they come from, the voice as the emotion moves it): each unit's syllable, its length (a little
    longer or shorter by a draw from its text and place, longer for a long mark and before a phrase's end), its note and the one it moves to
    (intonation.phrase: accents within the voice's range, the ending the phrase's mark asks for, a question's by `question`); pauses by their
    kind, longer or shorter by the emotion. Each word of `stress` is said higher and longer wherever it stands (places)."""
    gs, ps = pieces(text)
    if not any('unit' in p for p in ps):
        raise BabbleError('the line says nothing: it holds no letter, character or digit to speak (only punctuation, spaces or symbols)')
    v = with_emotion(settings, emotion)
    e = EMOTIONS[emotion]
    spots = [place for word in stress for place in places((gs, ps), word)]
    items, phrases, endings = [], [[]], []               # each phrase the places of its syllables in items
    for k, p in enumerate(ps):
        spoken = any('syllable' in i for i in items)       # before the first unit, a mark or a space takes no time: the voice starts at once
        if 'unit' in p:
            length = (1.0 + 0.16 * (_unit_draw('length', dialect_name, p['unit'], k) - 0.5)) * (1 + LONG_FACTOR * p['long'])
            if any(k in place for place in spots):
                length *= intonation.LONGER
            phrases[-1].append(len(items))
            items.append({'syllable': syllable_of(p['unit'], dialect_name, syllables), 'length': length, '_piece': k})
        elif 'pause' in p:
            phrases.append([])
            endings.append(_ending(gs, ps, k, question))
            items.append({'pause': ',' if not p['end'] else '.', 'length': (END if p['end'] else PAUSE) * e['pause'] if spoken else 0.0, '_piece': k})
        elif p.get('graphemes'):
            items.append({'pause': ' ', 'length': GAP if spoken else 0.0, '_piece': k})
    endings.append(_ending(gs, ps, len(ps), question))
    said = [(phrase, ending) for phrase, ending in zip(phrases, endings) if phrase]                     # a mark that opens a line ends none
    for phrase, _ in said:
        items[phrase[-1]]['length'] *= voice.FINAL_LENGTHENING
    times = [0.0, *accumulate(item['length'] / v['rate'] for item in items)]
    for n, (phrase, ending) in enumerate(said):
        at = [items[i]['_piece'] for i in phrase]
        draw = lambda what, j: _unit_draw(what, dialect_name, n, j, ps[at[j]]['unit'])
        peaks = {min(at.index(k) for k in place if k in at) for place in spots if set(place) & set(at)}       # its first syllable in the phrase
        for i, moves in zip(phrase, intonation.phrase(_weights(gs, ps, at), [times[i] for i in phrase], ending, v['range'], draw, peaks)):
            items[i].update(moves)
    return items, (gs, ps), v


def table(text, plan_pieces, items, events, start_s=0.0, rate=voice.RATE, frames=None):
    """When each grapheme of the text (as written) starts and ends, in frames of the final file: a unit's graphemes share its syllable's span, from
    where it sounds (voice.sounds_from) to its end, in order, a pause's or a gap's share its span, and a silent one sits at the end of what it
    follows, where a syllable starts there with that syllable's first. `start_s` is the layer's start in the sound; `frames`, the final file's
    length, ends any span the file's tidy ending cut. Returns {'graphemes': [...], 'syllables': [...]}."""
    gs, ps = plan_pieces
    span = {}
    for item, e in zip(items, events):
        span[item['_piece']] = (e['start'], voice.sounds_from(e), e['end'])
    cp = [0]
    u16 = [0]
    for g in gs:
        cp.append(cp[-1] + len(g))
        u16.append(u16[-1] + sum(2 if ord(c) > 0xFFFF else 1 for c in g))
    times, laid = [None] * len(gs), [None] * len(gs)      # `laid`: each one's start in the schedule, which a silent consonant has not moved
    last_end = 0.0
    for k, p in enumerate(ps):
        start, a, b = span.get(k, (last_end, last_end, last_end))
        members = p.get('graphemes', [])
        for j, i in enumerate(members):
            times[i] = (a + (b - a) * j / len(members), a + (b - a) * (j + 1) / len(members))
            laid[i] = start + (b - start) * j / len(members)
        for i in p.get('silent', []):
            times[i], laid[i] = (b, b), b
        last_end = b
    for i, t in enumerate(times):
        if t is None:
            times[i], laid[i] = (last_end, last_end), last_end
    for i in range(len(times) - 2, -1, -1):              # in the text's order: a silent character shows with what follows it, never after,
        silent = times[i][0] == times[i][1]               # and takes none of its time; one laid where a syllable starts waits for its sound
        if times[i][0] > times[i + 1][0] or silent and laid[i] == laid[i + 1]:
            times[i] = (times[i + 1][0], times[i + 1][0])

    def frame(t, start=False):                           # a start lies on a frame the file has, so that it is reached
        f = int(round(start_s * rate)) + int(round(t * rate))    # the layer's start and a time in it each rounded, as synthesis places them
        return f if frames is None else min(f, frames - 1) if start else min(f, frames)
    def span(a, b):                                       # a span of no length stays so, also where it is held inside the file
        first = frame(a, True)
        return first, (max(first, frame(b)) if b > a else first)
    out = [dict(zip(('text', 'cp', 'u16', 'start', 'end'), (g, [cp[i], cp[i + 1]], [u16[i], u16[i + 1]], *span(a, b))))
           for i, (g, (a, b)) in enumerate(zip(gs, times))]
    syl = [dict(zip(('syllable', 'start', 'end'), (item['syllable'], *span(voice.sounds_from(e), e['end'])))) for item, e in zip(items, events)
           if 'syllable' in item]
    return {'graphemes': out, 'syllables': syl}
