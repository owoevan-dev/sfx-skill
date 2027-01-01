"""One's own library: what a sound that a person keeps for their next game brings along beside whose it is.

How it was made, so that it is there what it was here: a loop goes round at its own length, a soft one stays soft, a finished one is not cut again, and a recipe's can be made anew by its
values. And the words it is found by: those of its recipe, or those of the recordings it was cut out of, since a name such as SFX_042 tells a search nothing. Whose it is never comes from
here: that the library's row says, by what the record or the person said of it when it came in."""
import contextlib
import difflib
import functools
import os
import re
from pathlib import Path

from . import catalogue, licences, recipes, samples
from . import folder as places

HOW = ('made', 'recipe', 'asked', 'values', 'by', 'of', 'variant', 'slower', 'dry', 'room', 'since', 'clip', 'clip_sha256', 'cut_s', 'at', 'loop', 'frames', 'seconds', 'level', 'gain_db', 'rate', 'channels', 'bits')
# What the folders of sounds are called in every game, which says nothing of whose they are.
SAYS_NOTHING = re.compile(r'(?:sounds?|audio|sfx|snd|fx|(?:sound[ _-]?)?effects?|(?:streaming)?assets?|res|resources?|content|ui|media|master|public|static|src|source|game|files?|data|raw|wavs?|'
                          r'(?:16|24|32)[ _-]?bit|out(?:put)?|build|dist|exports?|new|old|temp|tmp|candidates?|choice|音效|声音|聲音|音频|音頻|音訊|効果音|音声|サウンド|효과음|사운드|소리)[ _-]?\d*', re.I)
# Folders that are a person's and no game's, whatever lies in them; those of a cloud may carry the name of whoever they are, or of their employer.
THEIRS = re.compile(r'desktop|(?:mobile )?documents|downloads|music|users|home|onedrive\b.*|dropbox\b.*|google ?drive.*|icloud.*|com~apple.*', re.I)


NOTED = 12                         # how many words of a design's note on a sound: its first sentence says what it is
A_FILES = re.compile('(?:%s)$' % '|'.join(map(re.escape, samples.AUDIO + samples.FILMED)), re.I)      # what is left in a title of the file it was


def how(row):
    """How a row of the record says that a sound was made, and nothing of whose it is."""
    out = {k: row[k] for k in HOW if k in row}
    if isinstance(row.get('origin'), dict):
        out['origin'] = how(row['origin'])
    if isinstance(row.get('parts'), list):
        out['parts'] = [how(part) for part in row['parts'] if isinstance(part, dict)]
    if of := [{k: one[k] for k in ('clip', 'clip_sha256') if k in one} for one in (row['also'] if isinstance(row.get('also'), list) else ()) if isinstance(one, dict) and isinstance(one.get('clip_sha256'), str)]:
        out['also'] = of                                   # what a rendered sound has in it: by this it is known where one of these is put right
    return out


def _words_of_a_recipe(name):
    """What a recipe says that it makes: by its name, by what it stands for, and by its description as far as the first detail of how it sounds."""
    try:
        found = recipes.get(name)
    except KeyError:                                       # a later version's
        return samples._words(name)
    said, detail, _ = found.summary.partition(':')
    return samples._words(' '.join([name, found.stands_for, *(re.sub(r'\(.*?\)', ' ', said),) * bool(detail)]))


def by_values(row):
    """The row by which a recipe's sound is made again: this one, or, where the sound came into a folder or a library as a file, what it was made as, with how long and how loud it is now, and in which room. None for a
    sound that no recipe made."""
    first = row if row.get('made') == 'recipe' else {**(row.get('origin') or {}), **{k: row[k] for k in ('seconds', 'gain_db', 'sha256', 'room') if k in row}}
    return first if first.get('made') == 'recipe' and not places._odd(first) else None


def finder(index):
    """A function that gives the row of a recording by its PACK/FILE, or None: one of a library's `index`, or one of the release's, whose list comes with the skill."""
    @functools.cache
    def rows(of_the_release):
        return {f'{pack}/{file}': f for (pack, file), f in catalogue.listed().items()} if of_the_release else {f"{f['library']}/{f['file']}": f for f in index['files']}
    return lambda name: rows(False).get(name) or rows(True).get(name)


def about(said, entry):
    """What goes into a library with a sound, by what is written down of it (`folder.answer`): {'record': how it was made, 'tags' and 'labels': the words it is found by}, each where there is
    some. `entry`: `finder` of the library, which may hold the recordings that it was cut out of."""
    if not said or said['changed']:
        return {}
    if said['lies']:                                       # it comes out of another library
        return {k: said['entry'][k] for k in ('record', 'tags', 'own_tags', 'labels') if said['entry'].get(k)}
    rows, design = samples.made_of(said['row']) if said['row'] else [], said['list'].get('design', {})
    names = [row['clip'] for row in rows if isinstance(row.get('clip'), str)] or said['list'].get('of', ())
    found = [f for name in dict.fromkeys(names) if (f := entry(name))]
    tags = [word for row in (*rows, design) if isinstance(row.get('recipe'), str) for word in _words_of_a_recipe(row['recipe'])]
    tags += samples._words(design.get('category', '')) + samples._words(re.split(r'[.:;(]', str(design.get('notes') or ''))[0])[:NOTED]
    tags += [tag for f in found for tag in (*samples._words(A_FILES.sub('', f.get('title', ''))), *f.get('tags', []), *f.get('own_tags', []))]
    out = {'record': how(said['row'] or {**{k: said['list'][k] for k in ('by', 'loop', 'frames') if said['list'].get(k)}, 'also': [*said['list'].get('owed', ()), *said['list'].get('free', ())]}),
           'tags': list(dict.fromkeys(tag for tag in tags if tag.lower() not in samples.IDLE)), 'labels': list(dict.fromkeys(label for f in found for label in f.get('labels', [])))}
    return {k: v for k, v in out.items() if v}


def completed(row, brings):
    """Gives the row of a sound that a library has already what it lacks of what the same sound `brings` now; whether that was any."""
    more = {k: v for k, v in brings.items() if k != 'own_tags' and k not in row}
    if left := [word for word in brings.get('own_tags', ()) if word not in row.get('own_tags', ())]:
        more['own_tags'] = [*row.get('own_tags', ()), *left]
    row.update(more)
    return bool(more)


def meant(index):
    """A function that gives the rows which a name stands for, and the pack where it stands for all in one: PACK/FILE; the pack and the name that the sound came in by, of which FILE keeps little
    where it is in another script; the sound's own file, wherever a copy of it lies; or a pack. SampleError with the nearest where it stands for none."""
    rows, titles, sums = {}, {}, {}
    for f in index['files']:
        rows[f"{f['library']}/{f['file']}"] = sums[f['sha256']] = f
        titles.setdefault(f"{f['library']}/{f.get('title')}", []).append(f)

    def one(name):
        if name in rows or len(titles.get(name, ())) == 1:
            return [rows.get(name) or titles[name][0]], None
        if mine := [f for f in index['files'] if f['library'] == name]:
            return mine, index['packs'][name]
        if os.path.isfile(name):
            if (digest := samples._sha256(Path(name).read_bytes())) in sums:
                return [sums[digest]], None
            raise samples.SampleError('it is not in the library: samples --add puts it there')
        if tuple(name.split('/')) in catalogue.listed():
            raise samples.SampleError('it is not on this computer yet: samples --fetch brings it')
        near = difflib.get_close_matches(name, [*index['packs'], *rows], n=2, cutoff=0.6) or [known for known in rows if known.partition('/')[2].lower() == name.lower()][:2]
        raise samples.SampleError('the library has no such sound or pack' + (f" (did you mean {' or '.join(near)}?)" if near else ''))
    return one


@contextlib.contextmanager
def _changing(library):
    """(the list of a library, `meant` for it), while no other command changes it."""
    if not (Path(library) / samples.INDEX).is_file():
        samples.load_index(library)                        # which says so, before the lock makes a folder of it
    with samples.locked(library):
        index = samples.load_index(library)
        yield index, meant(index)


def _each(names, do):
    """Does what is asked with each name: {a name with which it cannot be done: why}. One that is wrong keeps none of the others back."""
    why = {}
    for name in dict.fromkeys(names):
        try:
            do(name)
        except (samples.SampleError, OSError) as error:
            why[name] = str(error)
    return why


def _name(row):
    return f"{row['library']}/{row['file']}"


def star(library, names, on=True):
    """Puts the person's star on sounds and packs of a library, or takes it off with `on` False: ([the names of those that have it now, or have it no more], {a name of which that is not so: why})."""
    done = []

    def do(name):
        rows, pack = meant(name)
        if on and pack and not samples.is_own(rows[0]):
            raise samples.SampleError('a whole set of recordings would come before everything else in each search: star the ones that they like (PACK/FILE)')
        if not on and not pack and samples.is_starred(index, rows[0]) and not rows[0].get('starred'):
            raise samples.SampleError(f"it is its whole pack that is starred: --unstar {rows[0]['library']}")
        one = pack or rows[0]
        one.pop('starred', None)
        one.update({'starred': True} if on else {})
        done.append(name if pack else _name(one))
    with _changing(library) as (index, meant):
        why = _each(names, do)
        if done:
            samples._write_index(library, index)
    return done, why


def with_stars(folders, held=None):
    """The index of a library, or of several read as one, when the person has starred something in it, else None. One without a star is only looked through for the word: the list of FSD50K alone is 16 MB.
    `held`: what this command has open already (samples.opened)."""
    folders = [folders] if isinstance(folders, (str, os.PathLike)) else folders or ()
    if held and len(folders) == 1 and (there := held.get(Path(os.path.realpath(folders[0])))):
        return there.index if any('starred' in entry for entry in (*there.index['packs'].values(), *there.index['files'])) else None
    try:
        return samples.Library(folders).index if any(b'"starred"' in (Path(folder) / samples.INDEX).read_bytes() for folder in folders) else None
    except (OSError, samples.SampleError):
        return None


def _liked(index, there):
    """{PACK/FILE: its row} of what the person has starred and the game does not have yet."""
    return {name: f for f in index['files'] if samples.is_starred(index, f) and (name := _name(f)) not in there}


# How a recording was taken, which many of them say and which tells nothing of what it is of.
TAKEN = frozenset('field foley sample samples multisample single one shot loop stereo mono zoom wav noise short long realistic pack'.split())
# FSD50K's classes that stand above others: a slam and a creak are both a Door's.
GENERAL = frozenset('''
    Aircraft Alarm Animal Bell Bicycle Bird Bird_vocalization_and_bird_call_and_bird_song Brass_instrument Breathing Car Cat Chime Clock Cymbal Dog
    Domestic_animals_and_pets Domestic_sounds_and_home_sounds Door Drum Engine Explosion Fowl Glass Guitar Hands Human_group_actions Human_voice Insect
    Keyboard_(musical) Laughter Liquid Livestock_and_farm_animals_and_working_animals Mallet_percussion Mechanisms Motor_vehicle_(road) Music Musical_instrument
    Ocean Percussion Plucked_string_instrument Pour Power_tool Rail_transport Rain Respiratory_sounds Shout Singing Speech Telephone Thunderstorm Tools Typing
    Vehicle Water Wild_animals'''.split())


def _kind(row):
    """What tells of what kind a sound of a library is: the words of its name, its title and its tags, each with its forms, and the closest of its classes."""
    said = [A_FILES.sub('', row.get('title') or ''), *row.get('tags', ()), *row.get('own_tags', ()), *([row['file']] if samples.is_own(row) else [])]
    labels = row.get('labels') or ()
    return ({word: samples._forms(word) for text in said for word in map(samples.unnumbered, samples._words(text)) if len(word) > 2 and not word.isdigit() and word not in samples.IDLE | TAKEN},
            {label for label in labels if label not in GENERAL} or set(labels))


def _alike(one, other):
    """How many words two sounds share, each given by its `_kind`, where that tells that they are of one kind, else 0: one is enough where they have a closest class in common, two where one of
    them has no class, four where they have none in common."""
    (said, a), (theirs, b) = one, other
    shares = lambda words, others: sum(any(word in forms or their in words[word] for their, forms in others.items()) for word in words)
    shared = min(shares(said, theirs), shares(theirs, said))                             # 'door' and 'doors' of the one are one 'door' of the other
    return shared if shared >= (1 if a & b else 4 if a and b else 2) else 0


def starred_beside(used, index, there=()):
    """Two lists of (name, PACK/FILE of a starred sound) for the (name, PACK/FILE) of a library's recordings that went into a game and have no star themselves: those that the starred one was cut from too, and
    those of which it is another of the same kind, not `there` yet; each of these is told of once."""
    rows, cut, same, alike = {_name(f): f for f in index['files']}, {}, [], []
    for star, f in _liked(index, ()).items():
        for clip in samples.clips_in([f.get('record') or {}]):
            cut.setdefault(clip, star)
    liked = {star: _kind(f) for star, f in _liked(index, {*there, *(its for _, its in used), *(cut[its] for _, its in used if its in cut)}).items()}
    for name, its in used:
        if its in cut:
            same.append((name, cut[its]))
        elif its in rows and not samples.is_starred(index, rows[its]):
            mine = _kind(rows[its])
            shared, best = max(((_alike(mine, kind), star) for star, kind in liked.items()), default=(0, None))
            if shared:
                alike.append((name, best))
                del liked[best]
    return same, alike


def held_there(index, rows):
    """{PACK/FILE} of what a game has already of a library, by the rows of its record: under the name that a sound had there, or the very same one however it came."""
    sums = {one.get(of) for row in rows for one in samples.made_of(row) for of in ('sha256', 'clip_sha256')}
    return samples.clips_in(rows) | {_name(f) for f in index['files'] if f['sha256'] in sums}


def starred_themselves(went, index):
    """[(name, PACK/FILE)] of the (name, sum of its bytes) of files from anywhere for those that are in the library too and have the person's star there."""
    liked = {f['sha256']: star for star, f in _liked(index, ()).items()}
    return [(name, liked[digest]) for name, digest in went if digest in liked]


def starred_like(made, index, there=()):
    """[(name, PACK/FILE)] of the (name, recipe) of sounds just made for which the person has starred one of that kind, which is not `there` yet: one that is found by the name, or else one that the same
    recipe made; each of those is told of once."""
    liked, out = _liked(index, there), []
    for name, recipe in made:
        meant = ' '.join(word for word in map(samples.unnumbered, samples._words(name)) if not word.isdigit() and word not in samples.IDLE)
        found = samples.find(dict(index, files=list(liked.values())), meant) if meant else []
        found = [f for f in found if 'matched_words' not in f] or [f for f in liked.values() if any(row.get('recipe') == recipe for row in samples.made_of(f.get('record') or {}))]
        if found:
            out.append((name, _name(found[0])))
            del liked[_name(found[0])]
    return out


def tag(library, given):
    """Gives sounds more words of the person's for a search to find them by: `given` has (a name, [words]) for each. No words take away all that a sound has, but for those that a recording of
    the release came with. ([the rows, as they are now], {a name: why not})."""
    wanted, done = {}, {}
    for name, words in given:
        wanted.setdefault(name, []).append(words)

    def do(name):
        rows, pack = meant(name)
        if pack and not samples.is_own(rows[0]):
            raise samples.SampleError('a whole set of recordings: name the ones that are meant (PACK/FILE)')
        for row in rows:
            for words in wanted[name]:
                row['own_tags'] = list(dict.fromkeys([*row.get('own_tags', ()), *words])) if words else []
                if not words and samples.is_own(row):
                    row.update(tags=[], labels=[])         # there, and empty: one that comes in again brings none of them back
            if not row['own_tags']:
                del row['own_tags']
            done[_name(row)] = row
    with _changing(library) as (index, meant):
        why = _each(wanted, do)
        if done:
            samples._write_index(library, index)
    return list(done.values()), why


def _spelled_out(index, pack_id):
    """The rows of a pack, each with what only the pack's entry said of it: that says what all of them have in common, and they may soon have less of it."""
    pack, mine = index['packs'][pack_id], [f for f in index['files'] if f['library'] == pack_id]
    for f in mine if samples.is_own(mine[0]) else ():
        f.setdefault('licence', pack['licence'])
        f.setdefault('author', pack.get('author') or '')
        f['page'] = f.get('page') or (pack.get('page') or '' if f['author'] == (pack.get('author') or '') else '')
    return mine


def _sum_up(index, pack_id, licence=None):
    """Puts a pack's entry right by the rows that it has now, `_spelled_out` before they were changed; one that has none goes. `licence`: what the person named for some of them."""
    pack, mine = index['packs'][pack_id], [f for f in index['files'] if f['library'] == pack_id]
    if not mine:
        del index['packs'][pack_id]
        return
    pack.update(files=len(mine), passing=sum(not f.get('screen') for f in mine))
    if samples.is_own(mine[0]):
        author, page = ({f[k] for f in mine} for k in ('author', 'page'))
        pack.update(author=author.pop() if len(author) == 1 else '', page=page.pop() if len(page) == 1 else '', **samples._under(mine, (licence, 'named by the person'), pack))


def _put_right(row, goes):
    """Writes down whose a sound is by now, with what was said of that before."""
    if licences.claim({**row, **goes}) != licences.claim(row):
        row['was'] = [licences.claim(row), *licences.taken_back(row)]
    row.update(goes, conditions=licences.conditions(goes.get('licence', row['licence'])))


def along(index, rows, before, goes):
    """What else of a library goes with `rows` of it, recordings that are put right: `before` is the claim that they had, `goes` what is said of them now. What was cut from them, or joined or
    rendered of one of them alone, is whose they are, unless something else was said of it by itself: [(which that is, {what: (how it was, how it is)})]. What has others in it too stays as it
    is: {PACK/FILE: that, and whose it is said to be}."""
    of, done, others = {row['sha256'] for row in rows}, [], {}
    for f in [f for f in index['files'] if goes and isinstance(f.get('record'), dict) and not any(f is row for row in rows)]:
        if places._which(f['record']) & of and licences.claim(f) == before:
            _spelled_out(index, f['library'])
            changes = {k: (f[k], now) for k, now in goes.items() if f[k] != now}
            _put_right(f, goes)
            _sum_up(index, f['library'])
            done.append((f'{_name(f)}, which was cut from it', changes))
        elif places.in_it(f['record']) & of:
            others[_name(f)] = f"{_name(f)} ({f['licence']}{f' by {who}' if (who := f['author']) else ''})"
    return done, others


def change(library, names, confirmed=False, **said):
    """Puts right what is written down of sounds that the person put in: `said` has the 'title', 'author', 'licence' or 'page' that they name. A pack stands for all in it where one statement does; its
    title is its own. What was cut from one of them goes with it (`along`).
    ([(PACK/FILE or a pack, {what: (how it was, how it is)})], {a name: why not}, [PACK/FILE, and whose it is said to be, of all else that has one of them in it, which stays as it is])."""
    said, done, others, named = {k: v.strip() for k, v in said.items() if v is not None}, [], {}, set()
    if 'licence' in said:
        said['licence'], as_said = licences.normalize(said['licence']), said['licence']
        ok, why = licences.usable(said['licence']) if said['licence'] else (False, f"'{as_said}' is not a licence this skill knows; use one of {', '.join(licences.ACCEPTED)}")
        if not ok:
            raise samples.SampleError(why)

    def do(name):
        rows, pack = meant(name)
        if not samples.is_own(rows[0]):
            raise samples.SampleError("whose a recording of the release is came with it: --star and --tag are for these")
        _spelled_out(index, rows[0]['library'])
        whose = {k: v for k, v in said.items() if not (pack and k == 'title')}
        several = list(dict.fromkeys(f"{f['licence']}{f' by {who}' if (who := f['author']) else ''}" for f in rows))
        if whose and len(several) > 1:
            raise samples.SampleError(f"what is in it is {samples._listed(several)}: name the sounds that are meant (PACK/FILE)")
        for f in rows:
            goes, words = whose.get('licence', f['licence']), f.get('from', '')
            if 'attribution' in licences.conditions(goes) and not whose.get('author', f['author']):
                raise samples.SampleError(f'{goes} asks for credit: name who made it with --author')
            if 'licence' in whose and not confirmed and (against := licences.against(words, goes)):
                raise samples.SampleError('; '.join(samples.against_said({(words, goes): [against, [_name(f)]]})))
        was = dict(rows[0], **({'title': pack.get('title') or name} if pack else {}))
        for f in rows:
            _put_right(f, whose)
            named.add(_name(f))
        if pack:
            pack['title'] = said.get('title', was['title'])
        _sum_up(index, rows[0]['library'], whose.get('licence'))
        done.append((name if pack else _name(rows[0]), {k: (was.get(k) or '', now) for k, now in said.items() if (was.get(k) or '') != now}))
        went, more = along(index, rows, licences.claim(was), {k: now for k, now in whose.items() if k != 'title'})
        done.extend(went)
        others.update(more)
    with _changing(library) as (index, meant):
        why = _each(names, do)
        if any(changes for _, changes in done):
            samples._write_index(library, index)
    return done, why, [said for name, said in others.items() if name not in named]


def drop(library, names):
    """Takes sounds out of a library. What is written down of them goes first into the list of its `samples.TRASH`, which is a library too, so that a file which is added again from there is whose and
    what it was; then they leave the library's own list; then the files go. Whatever stops this, no list of the library has a sound whose file is not there. ([(PACK/FILE, where its file lies
    now, None for one that was gone)], {a name: why not})."""
    library, out, done = Path(library), {}, []
    with _changing(library) as (index, meant):
        def take(name):
            rows = meant(name)[0]
            for pack_id in {row['library'] for row in rows}:
                samples.inside(library, library / pack_id)     # what lies behind a link is not the library's to move
            out.update({_name(row): row for row in rows})
        why = _each(names, take)
        if not out:
            return [], why
        packs = {row['library'] for row in out.values()}
        for pack_id in packs:
            _spelled_out(index, pack_id)
        trash = samples.made(samples.inside(library, library / samples.TRASH))
        left, moves = samples.index_or_none(trash), {}
        there = {_name(f): f for f in left['files']}
        for name, row in out.items():
            at, to = library / row['path'], trash / row['path']
            if not at.is_file():
                moves[name] = at, None
                continue
            if os.path.lexists(to) and not (to.is_file() and samples._sha256(to.read_bytes()) == row['sha256']):
                to = samples._free(to.parent, row['file'], to.suffix)              # an earlier version gave its name to another
            entry = dict(row, file=to.stem, path=f"{row['library']}/{to.name}")
            there[_name(entry)], moves[name], left['packs'][row['library']] = entry, (at, to), index['packs'][row['library']]
        left['files'] = sorted(there.values(), key=lambda f: (f['library'], f['file']))
        samples._write_index(trash, left)
        index['files'] = [f for f in index['files'] if _name(f) not in out]
        for pack_id in packs:
            _sum_up(index, pack_id)
        samples._write_index(library, index)
        for name, (at, to) in moves.items():
            try:
                if to:
                    to.parent.mkdir(exist_ok=True)
                    os.replace(at, to)
                done.append((name, to))
            except OSError as error:
                why[name] = f'the library does not have it any more, but its file stays where it is, {at} ({error.strerror or error})'
    return done, why


NAMELESS = re.compile(r'\d+|[a-z]\d*|(?:snd|fx|se|audio|track|clip|sample|file|take|untitled|unnamed|noname|new|final|test|copy|wav|ogg|mp3|flac|aiff?|sounds?|effects?|sfx|recordings?)\d*')


def says_nothing(row):
    """Whether a search finds a sound by nothing that says what it is: its name is a number, or in letters that a search does not read, and no other words are known of it."""
    return not any(row.get(k) for k in ('tags', 'own_tags', 'labels')) and all(NAMELESS.fullmatch(word) for word in samples._words(row.get('title') or row['file']))


def named_after(source):
    """What the pack of a folder, a zip or a file is called where nobody names it: as its folder is, or, where that is called what the folder of every game is, as the project that it lies in,
    or as the nearest folder over it that has a name of its own. None is called after the person: a game that used a sound of it would carry their name in its record."""
    source = Path(os.path.abspath(source))
    folder, home = source.parent if source.is_file() else source, places.up_to(os.path.expanduser('~'))
    own = source if source.is_file() and not samples.is_sound(source) else folder              # a zip has a name of its own
    ways = [(samples._source_name(at), at) for at in dict.fromkeys((own, folder, *folder.parents)) if not {at, Path(os.path.realpath(at))} & home and at.parent.name.lower() not in ('users', 'home')]
    ways = [(name, at) for name, at in ways if re.search(r'\w', name) and not THEIRS.fullmatch(name)]
    over = [(name, at) for name, at in ways if not SAYS_NOTHING.fullmatch(name)]
    if over and over[0][1] == own:
        return over[0][0]
    return next((name for name, at in over if at.is_dir() and places._is_project(at)), None) or next((name for name, _ in over or ways), 'sounds')


def words(text):
    """The words of what a person or an agent says a sound is, for its row; SampleError where one of them has no letter that a search reads."""
    out = []
    for piece in re.split(r'[\s,;]+', text.strip()):
        found = samples._words(piece)
        if piece and not found:
            raise samples.SampleError(f"'{piece}' has no letters A to Z: tags are in English, whatever language the person speaks, for a search reads nothing else")
        out += found
    return list(dict.fromkeys(out))
