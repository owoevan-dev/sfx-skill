"""How a spoken line's pitch rises and falls: a phrase's targets by rule, in parts of the voice's range, and the time a voice needs to move.

A phrase (what stands between two pauses) falls slowly along a base line. Accents rise from it at speech's rhythm, one every 0.3 to 0.7 s
whatever the voice's pace (stresses come about that far apart in languages of very different rhythm: Dauer 1983), each on the first syllable
of the word that weighs most in reach. The last syllable moves to the ending its mark asks for: down where a sentence ends, up at a question or
where the line goes on; where it trails off, it stays on the pitch the line has come to. A stressed word's peak is higher than any accent and
the accents after it are smaller, as speakers have it (Xu, Xu and Sun 2004); a question's end rises over it. The directions are the sources';
the amounts are this skill's choice, set so that a voice's lines vary about as much as lively speech does (references/voices.md).

Nothing here knows a language: a phrase is when its syllables start and how much each asks for an accent."""

VERSION = 1                                    # the rule's, in the key of an effect take of a line it writes (surgefx.key_of)
ACCENT_S = (0.3, 0.7)                          # seconds from one accented syllable to the next
START, BASE = -0.15, -0.40                     # the base line's start and end over a phrase that ends low (parts of the range)
OPEN = 0.5                                     # a phrase that does not end low falls by this part of that
HEIGHT, LEAST_HEIGHT = 0.70, 0.42              # an accent stands this far over the base, drawn between the two
STEP = 0.05                                    # a syllable without an accent stands this near the base
FLOOR, CEILING = -0.65, 0.65                   # where a sentence ends, and a question: under the base, and over any accent
HELD = 0.30                                    # how far over the base a phrase that goes on ends
BEFORE_AN_END = 0.5                            # the accent nearest a question's end, and one right before a level end, is smaller by this, so that
                                               # the one stands out and the other keeps near the voice's own pitch
EXCLAIMED, LIFT = 1.25, 0.10                   # an exclamation's accents are taller by this, its base higher by this
STRESS, ASKED = 1.0, 0.85                      # a stressed word's peak over the base's start, and in a question that rises, whose end stands
STRESSED_RISE, AFTER = 0.30, 0.4               # higher by the next: over the word. What the accents after a stressed word are smaller by
LONGER = 1.25                                  # how much longer a stressed word's syllables last
ENDINGS = ('fall', 'exclaim', 'rise', 'held', 'level')
UP, DOWN = (0.0896, 0.0087), (0.1004, 0.0058)  # the least seconds a move takes, and for each semitone of it (Xu and Sun 2002)


def least_time(semitones):
    """The least seconds a voice takes to move by so many semitones: 89.6 + 8.7 d ms up, 100.4 + 5.8 d ms down (Xu and Sun 2002)."""
    base, each = UP if semitones > 0 else DOWN
    return base + each * abs(semitones)


def lowest(top, seconds):
    """The lowest pitch a voice can have come down to from `top` in so many seconds; `top` itself where that is no semitone lower."""
    down = (seconds - DOWN[0]) / DOWN[1]
    return top - down if down >= 1 else top


def valley(top, end, seconds):
    """The lowest pitch a voice can come down to from `top` and still rise from to `end` in so many seconds, each move in its least time; `top`
    itself where that is no semitone lower: it then goes straight up."""
    low = (DOWN[0] + DOWN[1] * top + UP[0] + UP[1] * end - seconds) / (DOWN[1] + UP[1])
    return low if low <= top - 1 else top


def accents(weights, times, draw, stressed=()):
    """The indices of a phrase's accented syllables: the stressed ones, and between them one of its first two and then one every ACCENT_S, the
    heaviest in reach or one of the heaviest, always with another between two, never the last nor nearer than that to a stressed one.
    `weights` says how much each syllable asks for one, `times` when it starts (s), `draw(what, index)` gives a number in [0, 1)."""
    if len(weights) == 1:
        return {0}
    apart = lambda j, k: abs(j - k) > 1 and abs(times[j] - times[k]) >= ACCENT_S[0] - 1e-9
    free = [k for k in range(len(weights) - 1) if all(apart(k, s) for s in stressed)]
    out, last = set(stressed), None                                     # `last`: the accent the next one follows
    while True:
        turn = min((s for s in stressed if last is None or s > last), default=len(weights))                   # a stressed one's, if none fits before
        reach = [k for k in free if k < turn and (k < 2 if last is None else k > last and apart(last, k))]
        if last is not None:
            reach = [k for k in reach if times[k] - times[last] <= ACCENT_S[1] + 1e-9] or reach[:1]           # a slow voice's syllables are longer
        if reach:
            heaviest = [j for j in reach if weights[j] == max(weights[k] for k in reach)]
            last = heaviest[int(draw('accent', reach[0]) * len(heaviest))]
            out.add(last)
        elif turn < len(weights):
            last = turn
        else:
            return out


def phrase(weights, times, ending, spread, draw, stressed=()):
    """A phrase's syllables as [{'note': where it stands, 'to': where it moves by its end (semitones from the voice's pitch), 'peak': 1 where it is
    accented, 2 where it is stressed, else 0}]: all but the last hold their own. `ending` is one of ENDINGS, `spread` the voice's range, the
    rest as in accents()."""
    last = len(weights) - 1
    low = ending in ('fall', 'exclaim')
    lift, wide = (LIFT, EXCLAIMED) if ending == 'exclaim' else (0.0, 1.0)
    slope = (BASE - START) * (1.0 if low else OPEN) / max(last, 1)
    base = [START + lift + slope * j for j in range(last + 1)]
    up = accents(weights, times, draw, stressed)
    level = ending == 'level' and last > 0
    small = last - 1 if level else max(up - set(stressed), default=None) if ending == 'rise' else None
    notes = []
    for j, line in enumerate(base):
        if j in stressed:
            notes.append(base[0] + (ASKED if ending == 'rise' else STRESS) * wide)
        elif j in up:
            size = wide * (AFTER if stressed and j > min(stressed) else 1.0) * (BEFORE_AN_END if j == small else 1.0)
            notes.append(line + size * (HEIGHT - (HEIGHT - LEAST_HEIGHT) * draw('height', j)))
        else:
            notes.append(line + 2 * STEP * (draw('step', j) - 0.5))
    if ending == 'rise' or last not in stressed and (last or not low):       # the last starts from the base, unless its one syllable has the
        notes[last] = base[last]                                             # accent too, or a stress falls on it
    if level and last not in stressed:                                       # a move into it would be heard in its vowel: it keeps the pitch of
        notes[last] = notes[last - 1]                                        # the one before it
    to = {'rise': CEILING + (STRESSED_RISE if stressed else 0.0), 'held': max(base[last] + HELD, notes[last]),       # a stressed one is up
          'level': notes[last]}.get(ending, FLOOR)                                                                              # and stays there
    return [{'note': spread * a, 'to': spread * (to if j == last else a), 'peak': (j in up) + (j in stressed)} for j, a in enumerate(notes)]
