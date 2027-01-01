# Changelog

## 0.6.1

- **Star the sounds you like.** Tell the agent to star a sound, and it goes into your library with a star (`samples --star`). One that is already
  there can be starred too, or a whole pack. Among the sounds that fit your words, a search lists your starred ones first, then the rest of
  yours, then everything else. The guide tells the agent to use a starred sound where it fits and to say so, and when another one goes in,
  `make`, `fit` and `render` say that you have starred one of the same kind. Only `samples --star` sets a star.
- **Kept sounds can be found, corrected and taken out.** Sounds from `make` and `render` bring tags of their own into the library, and `--tags`
  and `--tag` add more. `--change` corrects a title, author, licence or page. `--drop` moves a sound into the library's `.sfx-trash` without
  deleting it. A single file can be kept too; before, it had to be in a folder or a zip. `listen --starred` makes a page of what you starred.
- **A kept sound can be made again, a little differently.** The library keeps its recipe and values, so `make coin=first-game/coin,base_hz=x1.1`
  gives your next game that coin a little higher.
- **One search takes several names.** `samples --find "door latch, door bolt"` looks for one sound under both. When nothing matches a name in
  full, the words of all the names are weighed together and the closest recordings come first. Words that no recording has are named. Each line
  of the list says how many sounds or strikes a recording holds, how long they last and, if there are several, where the best ones are. It also
  counts those that are too faint beside the rest, and warns when a phone's speaker would hardly play the recording. This project's own
  recordings are described the same way, before anything is downloaded.
- **Clips start where the sound starts.** A clip that begins with a strike is cut right at the strike, without the room noise or the faint
  rustling before it. `takes=` and `strikes=` leave out bounces and anything else much fainter than the rest. If that leaves fewer than you asked
  for, you get those, and the command says so. `each=0.2-0.5` sets how short and how long each may be. The files are numbered on from the name
  you give: `step1=walk.wav,strikes=3` writes `step1`, `step2` and `step3`, and `step_a=` goes on with `step_b`; `step=` writes `step_1` to
  `step_3`, as before.
- **A loop as long as you ask.** `rain=rain.wav,loop,seconds=12` cuts a 12-second loop from the most even part of the recording. Something that
  beats evenly, like a clock, loops after the next whole number of beats, and after an even number when its tick differs from its tock. If the
  recording is too short, the command says how long a loop it can give.
- **One room for a set.** With `--room 0.8`, `make` and `fit` put all sounds of the command in one room, which dies away in 0.8 seconds. Nothing
  gets a room unless you ask for one. The record keeps it, so a sound you change later stays in its room.
- **Every command now gives the same answer about whom to credit.** This fixes the known issues of 0.6.0. A finished file that you renamed or
  swapped by hand is still credited to its maker, or named as not on record, even when your library lies inside the game's folder. When two
  makers are on record for the same file, both are credited. `samples --add` counts what went in under each licence.
- **Searches by several names and long loops take less time.** On our computer, a search by eight names takes 1.3 seconds instead of 3.8, and
  levelling a 16-second loop with high peaks 3.7 instead of 10.
- `--even` makes all one-shots of a command equally loud in one go, and so all of its loops. Before, one with high peaks could stay a few
  decibels softer in an empty folder, or below a `--level` that the others reached; now the others come down to what it can reach, and the
  command says so. Name the sounds that are there already as well, and they come down too.
- `--map`, `--events` and `--spectrogram` take several recordings, along with a search, in one command. With `--json`, several searches come back
  as a list (before, only the last one did), and each recording's entry says in `holds` what is in it.
- Instrument banks in the public domain are allowed (music-skill's Salamander piano was refused), and a bank whose licence text says that a part
  of it needs credit is refused. `banks --find` goes by a bank's own name as well, and a damaged bank is named when it is first played.
- Fixed: a very quiet loop came out far too loud, a search for "knock" passed over `knock01.wav`, a record (`sounds.origin.json`) that Windows
  PowerShell had saved could not be read, `make` and `fit` refused sounds named after the options (`fit a=a.wav --into game/sounds b=b.wav`), and
  a joined sound could not take one strike of a clip (`can=snap.wav,strikes=1+hiss.wav`).
- Security: the list of a library made by somebody else could name sound files outside that library, and they were read as its own. Such a list
  is refused now.
- Projects and files made with 0.6.0 stay as they are. A clip you cut again may start later than before, right at its sound. If 0.6.0 still
  writes to the same library, adding to a starred pack there takes the star off that pack.

## 0.6.0

- **Small sounds take one command.** `make coin=retro.coin,base_hz=1175 jump=retro.jump --into game/sounds` writes any number of recipe sounds
  straight into the game's folder, at the loudness of the sounds there and in their rate (up to 48 kHz), channels and format (WAV, Ogg, MP3 or FLAC;
  among MP3s a loop comes as WAV, since an MP3 cannot go round without a gap). In an empty folder the first ones come out equally loud, with hovers,
  ticks and other small cues softer (`--even` makes them all the same). `seconds=` sets how long one lasts, `variants=` writes several, and `--list`
  reads the sounds from a file. There is no project file to write.
- **Sounds you already have go in the same way.** `fit` takes files, folders and recordings of the library, whoever or whatever made them. It cuts the
  silence and hiss around a sound, makes a loop of a clip (a ticking clock keeps time across the join), and can write a file for each sound of a clip
  that holds several, or for single steps out of a run of them. It can play one lower or higher, make it shorter or longer at its own pitch, and join
  clips into one sound (`gate=creak.wav+latch.wav`). A clip that cannot be read, or whose end is missing, is named and the others go in. Any licence
  text that came with the clips is named too. Your own clips are never changed.
- **A sound is changed by its name.** `make coin,base_hz=x1.12` or `fit door,seconds=x0.5` changes one that these commands put into the folder, unless
  somebody has edited it since. Neither command writes over a file of yours.
- **Each file's origin is kept** in `sounds.origin.json` beside the folder `sounds`: the recipe with its values, or the clip with its cut, author and
  licence, and who you say made it, so that you can say which sounds were generated if a store asks. A clip that nobody has said the maker of is named
  when it goes in, and on the page of `listen`. `samples --add` reads that record too, so a finished game's sounds can go into your library for the next
  one without losing whom to credit.
- **`listen` makes a page of any folder**, when you ask for one. Play one sound or all of them in a row; what you mark can be pasted back to the agent.
- **The agent reads one page first.** `SKILL.md` was 26 KB and is 7 KB now, with all that a small job needs. The rest moved to
  `references/designing.md`, for layered sounds, voices, ambience and sets judged in rounds, and works as before.
- **Loops render faster.** A rain loop that took 169 seconds on our computer takes 13, and its files are the same byte for byte.
- **Searching for recordings finds the right ones sooner.** `samples --find` skips words such as "in" and "from", so "boots in snow" no longer
  starts with coins in a glass. When no recording holds every word, the rarest word counts most. Several searches fit in one command, and the list
  says how many separate sounds a recording on this computer holds if it is no longer than a minute, and where they lie if there are at most
  twelve. `samples --spectrogram` draws several recordings at once.
- FFmpeg is also found where WinGet, Scoop, Chocolatey, Homebrew and MacPorts put it, when the PATH does not name it. With FFmpeg, M4A, AAC, Opus and
  CAF files can be read too.
- A project made with 0.5.3 sounds the same, and every earlier command takes the same options.

## 0.5.3

- **What exists in the real world starts from a recording.** The guide has the agent ask of every sound whether anything in the world makes
  it. People, animals, steps, doors, metal, wood, glass, water, weather and engines do, and their sounds are built on recordings, cut, shaped and
  layered; a monster starts from recordings of what it is like. Interface tones, chip sounds, magic, energy weapons and characters' talk
  without words are synthesized as before. The agent asks you once for the whole set before it fetches anything; if you say no it synthesizes
  those sounds too, says which, and does not ask again in that project. The recipes for real things (`impact.*`, `ambience.*` and
  `scifi.explosion`) say that they stand in for one and name the words to search, in `recipes --json` too (`stands_for`).
- **Recordings come one at a time.** The list of the 6,718 recordings on this project's release now comes with the skill, so `samples --find` and
  `--labels` search them with nothing downloaded and show the size of each and who recorded it. `samples --fetch PACK/FILE ...` brings only those you
  name, most of them under 1 MB, and `--fetch-project PROJECT` those a project plays and the computer lacks, each checked against its SHA-256; what
  the usual library holds is copied into another one, not fetched again. A fetch that is interrupted keeps what arrived, and the same command goes on
  from there; given again while the first still runs, it waits for that one, so that nothing is fetched twice. With `--json`, `samples --find` lists
  them under `to_fetch`, and `--labels` counts the library's own as before. The whole selection (2.9 GB) can still be downloaded with
  `--download-fsd50k`.
- **What is missing is named with the command that fetches it.** A render says at once how many recordings it lacks and how large they are, instead of
  stopping at the first; `--events`, `--map` and `--spectrogram` name the command too, and `doctor` says how many recordings are here and how many
  more can be fetched.
- **One character, one voice.** The guide builds a character's cries from recordings of one person or one animal, as far as one has them; a search for
  cries ends with the authors who have several, first those whose titles say what was searched for, to choose that one from; and a render notes sounds
  named alike (`wolf_attack`, `wolf_hurt`) whose cries are by different authors, a sound of the `voice` category in which recordings of different
  people or animals are heard at once, and, in a render of the whole project, sounds whose only cry is a synthesized `call` in a voice nobody in the
  project talks in. It also notes a layer that plays nothing because its `offset` lies before the sound begins, and says where it begins, one whose
  envelope leaves a recording 10 dB or more under its loudest moment, and a sound of something real whose recordings lie 3 LU or more under what is
  synthesized beside them. Notes are not flags. A layer cut from plain silence alone is silent now, stretched or moved in pitch too: what rounding
  left there, or a stretch's long frames brought in from beside the cut, was brought up to full level.
- **A mono sound plays the side of a stereo recording that sounds in it.** It took the louder channel of the recording from the cut on, so that a knock
  beside the cut, or one under a closed envelope, could leave the step in the other channel out. What the layer plays while its envelope is open
  decides now, at the pitch it plays it and before its filter. What a stretch smears in from beside it does not count, unless next to nothing else
  sounds. One case is left: where a fast fade stops short of 0 right before a much louder sound, that sound can still decide, so let such a fade go to
  0. A layer with Surge XT effects keeps the take it has until the layer changes.
- **A recording loops as one layer.** A recording for a loop's whole length was refused with a word about two crossfaded takes; the message now gives
  the `length` and `env` to write, with which it plays on past the loop's end and fades into its own start.
- **A new set gets a project file of its own.** The guide called every project `project.json`, a name that some engines give a file of their
  own and that an earlier set had too, and `sfxkit.save` wrote over whatever bore it. The guide names a project for its set now (`village.sfx.json`),
  and `save` leaves as it is what is no sound project or holds sounds the script does not write, with an error that says to save under another name. A
  script that is run again writes its own project anew, as before, and projects of any name work as they did.
- An import that is stopped in the middle, by a full disk or by being closed, no longer leaves a cut file that every later import refuses, and
  importing a sound, or a whole set, again brings back its files that are gone. `--events`, `--map` and `--spectrogram` refuse a recording that was
  changed since it came in, as a render does. A download is no longer followed from an https address to one without it, and two downloads into one
  folder take turns instead of writing into the same partial file. A download of a whole set on a bad line stops after six tries that came no further
  than one before them, and says so, instead of starting over without end. A library whose index is damaged is said to be, and a download whose list of
  the files arrives cut short, or with a network's sign-in page in its place, says so, where the commands stopped with a traceback.
- **A search puts what a title or a class says before what only tags say.** Asked for a wolf's howl it listed barks that somebody had tagged "wolf" and
  "howl" before "Howling wolves". A word finds its irregular plural too (wolf, wolves; leaf, leaves), and two words what is written as one (gun shot,
  gunshot).
- **A recorded bed goes on while its events move.** `vary.scatter_s` moved the two takes that `looped` makes of a recording as if they were
  events, each by itself, so that the rain in a loop's later variants could stop for a second or two. `looped` marks them as the loop's bed now, with a
  layer's new field `bed`, and what is marked stays where it is. In a project written before they move as they did, until you put `"bed": true` on
  both or write the loop again with `looped`.
- The two takes that a loop of up to about 5 seconds is crossfaded from are no longer flagged as events its bed drowns (`buried_event`): raising one,
  as the flag asks, made the loop swell. A project, or a round's notes, that begins with a byte order mark, as Windows PowerShell saves files, is
  read.
- **Voices rise and fall as they talk.** A `babble` line, and a `voice` layer without `notes`, was one level note a syllable, stepping a
  little and falling at every pause. Now accents rise from a slowly falling line at speech's rhythm, one every 0.3 to 0.7 s at all but the
  slowest paces, mostly on the first syllables of the longer words; the pitch glides between them, each move in the time a voice needs for
  it; and each phrase ends as its mark asks: down at a full stop, down from higher accents at `!`, up at a question, held up where the line
  goes on (a comma, a dash), level where it trails off (an ellipsis). The rule names no language and works in every script a line may be
  written in. A line that closes on a quotation mark or a bracket ends as a sentence does, and every script's question mark is heard as one,
  Greek's semicolon and the mark Armenian writes in the word that asks among them.
- **`stress` names the word that matters**: `"stress": ["not"]` on a babble line gives that word its phrase's highest pitch (a question's end
  still rises over it) and a quarter more time, and makes the accents after it smaller. **`contour` draws the whole line's pitch** instead: a
  list of 1 to 32 numbers, semitones from the voice's pitch, spread evenly over the line. `sfxkit.babble` takes both.
- **The default voices move more.** `range` is 12 semitones for a person (it was 7) and 14 for a critter (it was 8), so that a line varies about
  as much as lively speech does. A voice that names its `range` keeps it, and the new rule moves within it. The guide's roles and the example
  widen with the defaults.
- **Render your voices again.** What changes: the pitch of babble lines and of `voice` layers without `notes`, at any `range`, and with such a layer
  its Surge XT effects, recorded again with `--record-takes --config CONFIG` where music-production and Surge XT's effects are; and, where a voice
  names no `range`, the steps of its blips and of its bank's syllables, which widen with the default (`"range": 7`, or 8 for a critter, keeps them).
  What stays: when every syllable and character starts and ends (a time held to the end of the file follows the file's new end); `notes` you wrote and
  calls, with their recorded effects; and every sound that is not a voice (but a layer cut from plain silence, and one that plays the other side
  of its stereo recording now), up to the level step: in a project levelled to `match`, where a voice sets the set's level, its new peaks can move
  the whole set, and `level.target_lufs` holds it where you put it as far as its peaks allow.

## 0.5.2

- **Large, low voices no longer crackle where one sound meets the next.** 0.5.1 did not remove that crackle: it had two causes, and both
  are gone now. The breath rode the glottal cycle, a beat at a low voice's fundamental where the ear hears roughness: it follows the
  voicing held steady, at the power it had on average. And a consonant's noise (a stop's burst, a fricative's hiss, an aspiration), which
  reached 24 kHz, stood alone over a large voice whose resonances hold nothing above about 5 kHz: no consonant has noise of its own now, in
  any voice. A consonant sounds by its closure, its voicing and its resonances' move into the vowel; a voiceless one has no sound, only a gap
  up to its vowel into which the sound before may ring, and a `hard` dialect breaks a line with closures and gaps rather than hisses.
- **Render your voices again.** A voice, babble line, call or bank syllable sounds different where a consonant had noise (a stop, a
  fricative, `h`) or the breath rode the voicing (a voice with `breath` above 0, a whisper aside); a line with neither (a robot's or a
  whisper's of vowels and sonorants) and blips stay as they were, and every sound that is not a voice renders as before up to the level
  step (a layer with next to nothing in it aside: the last point). In a project levelled to `match`, where a voice is the sound that sets the
  set's level, its new peaks can move the whole set; `level.target_lufs` holds a set where you put it as far as its peaks allow, and the
  render says which sound holds it lower; a bank's syllables, levelled together, move with the loudest of them. A voice or call layer with
  Surge XT effects records its take again: render with
  `--record-takes --config CONFIG` where music-production and Surge XT's effects are (a project that only replays its takes needs them
  recorded there first).
- **Take the new timing files with the new sounds.** In them a syllable that begins with a voiceless consonant (`p t k f s sh h`) now starts
  with its vowel, where it sounds, so that the text does not run ahead of the voice: its characters share the time from there to its end, and
  a mark that showed with the first of them still does. Every other syllable's and character's time stays, but one held to the end of the
  file (a final pause) follows the file's new end. The guide's Godot script for a timed line no longer takes a character back when the
  playback's position steps back for a moment: if you copied it, its last line is new.
- A bank's file whose syllable begins with a voiceless consonant opens with that consonant's gap: import it without trimming silence, or the
  vowels come unevenly. The guide's web player for a bank now stops every syllable still sounding when the next line begins; it stopped the
  last one alone, so that others rang on in a bank with a `room` or a `delay`. If you copied it, copy it again.
- Let a voice layer's envelope reach its first vowel: one that closes inside a voiceless first consonant, before its voicing begins,
  leaves the layer silent; in a sound with nothing else audible that stops the render, and a silent layer's effects cannot be recorded (nor
  those of a layer whose envelope closes at the very start of its voicing, too quiet for them). A
  breathless voice taken down to a few tens of hertz (its pitch with its notes and a variant's cents) can fall silent the same way, a
  syllable between two of its pulses. A voice line in an interface sound whose first syllable begins with a voiceless consonant now starts
  at its vowel, and the check's onset flag for interface sounds may name it.
- A voice's first line no longer takes half a second more to measure its consonants; a minute of voice takes about three seconds of
  processor time on a recent desktop computer, as before.
- A line that opens with a pause synthesizes nothing before its first sound (a master's dither aside). In any sound, a layer whose envelope
  closes before its source first sounds, or leaves less than -150 dB of its own peak (more than a 24-bit file holds beneath it), is silent:
  what was left (an FFT's round-off or a filter's pre-ringing that a drive spreads before the sound, or the far tail of a decay) the level
  step raised to its ceiling. The bed of a loop is held to the second alone, since its filter and drive bring the end of the loop round to
  its start.

## 0.5.1

- **Voices no longer crackle where one sound meets the next.** A large or low voice crackled at the joins of its syllables: the tract's
  filters changed once a millisecond, and a long tract's low, narrow resonances rang at each change. They are drawn by straight lines and
  change every eighth of a millisecond now, and a nasal's antiresonance at every sample.
- **A large or low voice's consonants stand over its vowels as a person's do.** Such a voice's vowels are weak between 2 and 10 kHz, where
  the ear is most sensitive, and its consonants' noise much less so. Each consonant's noise is now turned down before each vowel so that it
  stands over that vowel as in the default voice, at the line's own pitch (its notes and a variant's cents; a line of written notes alike at
  any `range`); it is never turned up, and a consonant that already stood no further over its vowel than the default voice's is left as it
  was. A robot's and a whisper's consonants' noise is not turned down (a robot's resonances step by design; a whisper has no voicing to stand
  over).
- **Render your voices again.** A voice, babble line, call or bank syllable sounds a little different wherever its resonances move or its
  consonants' noise is turned down, a large or low voice's most; where neither happens (a held vowel, a whisper's `h`) it stays as it was.
  Blips, and every sound that is not a voice, render as before up to the level step, which can move them with a voice (below). Timing tables
  keep every syllable's and character's time; a time held to the end of the file (a final pause) follows the file's new end. In a project
  levelled to `match`, where a voice is the sound that sets the set's level (the render names it), its new peaks can move the whole set up or
  down; `level.target_lufs` holds a set where you put it as far as its peaks allow, and the render says which sound holds it lower.
  A voice or call layer with Surge XT effects records its take again: render with `--record-takes` where music-production is.
- A given length with the frames of its line is accepted at either rounding (the found length's six places or the unrounded one), and a
  length raised to the found one no longer takes a stretched variant past 30 s by a frame.
- A voice whose settings the check refuses (a `rate` that is not a number, or far under the limits) is reported instead of stopping
  validation.
- A minute of voice takes about three seconds of processor time on a recent desktop computer (two before), and two or three times that on a
  shared cloud machine.
- references/voices.md says how a call's rate is held to a voice's, and that a change of a whisper's pitch can draw its breath anew.

## 0.5.0

- **Voices.** A project names voices for its characters, stylized by design and never an imitation of a person (human, critter, robot or
  whisper, with a size, pitch, range, pace, breath and roughness; left to its defaults, a voice is a light character quicker than speech,
  and references/voices.md gives starting points for six roles, from a sprite to a brute), and a `voice` layer says made-up syllables in
  one: a glottal pulse through a model of the vocal tract, its vowels and consonants from measured speech, every resonance scaled by the
  voice's size. `sfxkit` has `voice(...)`, and references/voices.md tells what each setting does.
- **A line of text in any language, spoken in a made-up one.** A `babble` layer turns text into syllables by what kind each character is (a
  Han character, a kana or a Hangul block one syllable, a word of letters about one for every two and a half letters, punctuation a pause),
  so no language is listed; a dialect gives a people its own syllables (by default a small, soft set), and a word always sounds the same in it. An emotion moves the
  pace, pitch and range, a question rises. Each render times every character of the text, in `resolved.json` and in a `<file>.timing.json`
  beside each exported file, for a game to show the text with the voice; the new `voice` category renders a line once and the check leaves its
  syllables' bursts alone.
- **Blips, banks and creature calls.** A `blips` layer sounds the same line as one short tone a character, with the same timing. A sound can be
  a voice's `bank` of syllables (up to 64, one a variant) for a game to play while any text appears; the export lists its pace and pauses,
  Godot gets its randomizer, and references/voices.md gives the GDScript, C# and JavaScript that play it. A `call` layer is a creature's
  idle murmur, alert, attack, hurt cry or death in a voice. `sfxkit` has `blips(...)`, `call(...)` and `bank(...)`.
- **The audition page speaks the lines.** A line's card shows its text in a dialogue box, revealed by its timing table as each clip plays
  ("previous, then this" reveals each version by its own), and a bank's card plays any line typed into it a syllable a letter, as a game
  would; the typed line stays in the page.
- `validate` looks each layer's Surge XT effects up in music-production's table where it finds one, so that an effect, a control or a value a
  recording would refuse is named before any render; it says when it could not look.
- What would stop a render on a layer (a library, pack or recording not there, a recording that needs an FFmpeg there is not, an instrument with
  no configuration, recordings whose licences cannot share a file) stops it before it makes its folder, so the same name can be used again; a
  render that stops later keeps its folder and says to render into a new one.
- `samples` names `--library` when a pack is not in the library, and `render --help` says that a layer's effects are recorded like a Surge layer.
- An import that makes a library's folder puts a `.gdignore` in it, so a library kept inside a Godot project is not imported by the editor.
- Where `--config` is left out, `render`, `banks` and `doctor` take music-production's configuration from `MUSIC_SKILL_CONFIG`, as
  music-production's own commands do; `doctor` says which configuration it used, and FFmpeg is found as before.

## 0.4.0

- **FFmpeg is found in the folders the PATH names, in their order.** A file called `ffmpeg` in the folder you work in is no longer found first on
  Windows, unless the PATH names that folder. Exports tell FFmpeg what each file is and let it open nothing else.
- **The audition page shows what changed.** `render --previous render_1` (or `audition`) marks each sound as changed, moved only in level, the same or new, plays a changed sound's
  earlier version beside the new one (a loop goes over at the same spot, "previous, then this" plays one after the other), and shows what you asked for and what was changed
  (`--round`). The earlier render is read, never written, and no more sounds are designed for it.
- **Surge XT effects on a layer.** With [music-skill](https://github.com/owoevan-dev/music-skill) 0.11 or later, a layer (`surge_fx`) goes through one to four of nineteen of Surge XT's effects: ring
  modulator, frequency shifter, flanger, phaser, chorus, resonator, tape, delays, reverbs and more. As with a Surge layer, the result is recorded once (`render --record-takes`)
  into `surge_takes`, and every later render plays it with no Surge. `sfx.py surge --effects` lists the effects and their controls, `doctor` says whether they can be recorded, and
  `sfxkit` has `effects(layer, ...)`.
- The audition page keeps each render's notes apart, so a new render in a folder of an old one's name starts without the old notes.
- A library of WAV recordings renders without FFmpeg, also with a configuration that names none.
- The hint for a Python without NumPy asks you to run pip outside a project's folder.
- When it would help and is missing, the guide asks once about music-skill, with its size (about 1 GB for Surge XT, up to about 12 GB with every instrument
  bank) and the address it comes from, and keeps a refusal with the project.

## 0.3.0

- **Read a sound as numbers.** `sfx.py readout RENDER` (or a WAV file) prints each sound's ten octave bands over time from its
  onset, its steady pitches with note names and its sudden rises, so the agent reads exactly what it used to estimate from a
  spectrogram. A steady line at a mains frequency is marked, and the main event follows the sound's `peak_at`. It describes and
  flags nothing; the spectrogram stays for what it leaves open.
- **A closer look when the overview leaves a question.** `readout render_1 --sound ID --from 0.2 --to 0.4` zooms into a window
  with finer slices and every pitch and rise in it (`--hz` for some bands, `--channel` for one side, `--variant` for another
  variant). `--view decay` gives each octave band's attack, its slope, the time to fall 60 dB and how it ends.
  `--view compare --against render_1` reads a new render against the last one in dB by band and slice, with the pitches and
  rises that changed, came or went. Each prints a page per sound; most sounds need none of them.
- **Quote a MIDI file.** `sfx.py music theme.mid` lists a Standard MIDI File's tempo, meter and parts, and `--track 2 --bars 1-2`
  quotes a part's notes for an instrument or Surge layer, as for a music-skill project. Music written in any program can now be
  quoted.
- **Shelves in `eq`.** `low_shelf` and `high_shelf` (`{"hz", "gain_db"}`) move everything below or above a frequency by that many
  dB, so a punch's low end can sit 3 dB lower against the rest with one field.
- Importing FSD50K's own sets from its Zenodo record now also screens a recording's description for adult content, not only its
  title and tags.
- `sfx.py` is split into a module per family of commands, with no change of behaviour.

## 0.2.0

- **Surge XT layers.** With [music-skill](https://github.com/owoevan-dev/music-skill) installed, a `surge` layer plays one of the
  2,915 Surge XT patches that take a plain note, with its macros, pitch bend and mod wheel, then the filter, envelope and chain every
  layer has. Two plays of a note differ, so each take is recorded once (`render --record-takes`) into `surge_takes` beside the
  project, and every later render plays that file: a project with its takes renders the same without Surge. `sfx.py surge` finds
  patches by word, role and measured character, `doctor` says whether Surge XT is ready, and the guide shows how to build casts,
  charges, heals, shimmers and portals with them.
- **The game's music.** `sfx.py music song.json` reads a music-skill project: tempo, meter, sections by bar and second, the harmony
  and plan it declares, and what each part holds. `--track ID --bars 5-6` prints those bars' written notes, ready for an instrument
  or Surge layer, so a pickup can quote the game's theme. It works out no key and changes no music.
- **Music on the audition page.** A track picked on your computer loops under the sounds at its own level. It stays in the page.
- **The page in your language.** English, Traditional and Simplified Chinese, Japanese and Korean, from the browser's language, with a
  menu. The feedback is the same in every language.
- **A smaller page.** With FFmpeg, the page holds each clip as FLAC where that decodes to the same samples and is smaller than the WAV
  (a very short clip stays WAV): about half the size for a game's set of sounds.
- The audition page open in two windows keeps both windows' feedback: each change is written into what was saved last.
- **Search.** Recordings about as clean as each other come in an order of the project's own, so two games start from different
  recordings. When fewer than five recordings hold every word, the list goes on with those holding some of them, marked (in `--json`,
  `files` and `matched` still hold only recordings with every word, and the others are in `some_words`). Among recordings that pass
  the same screens, those labelled only as music come after the others unless you ask for music; then the better match comes first,
  and the order of the project's own sorts only recordings within 6 dB of each other's cleanliness (the range between body and
  noise floor, counted up to 60 dB).
- `doctor --library LIB` reports on a sample library kept elsewhere.
- A sound still at its recipe's default parameters gets a note (not a flag) asking to set them for the game.
- `check` flags an attack inside an instrument layer's sample that none of its notes explains (`stray_attack`): a tick left in a
  sample, which the click test let through.

## 0.1.3 (2026-11-23)

- The library now holds 6,718 recordings. Two more whose source or author's wishes left room for doubt were taken out. As before, the
  skill no longer offers them and a library that imported them earlier keeps the files, and a mistyped number no longer suggests one.
- The credits no longer repeat an author name that is an email address. The recording's page still credits them.
- A search with no Latin letters or digits now says so and asks for English words. It used to match the whole library.
- When a game needs sounds that are hard to synthesize, the agent now suggests the recordings once and mentions that you can hand it
  sounds of your own.
- The removal form also works for someone whose sound was uploaded by another person, with no Freesound account needed, and a recording
  comes out as soon as we can rather than waiting for the next release.
- A file that is no longer on the release stops the download with a clear message, instead of retrying as if the connection had dropped.
- The guide now says that with `reverse`, `offset` counts from the recording's end, and that a check with no flags does not prove a sound
  is clean.

## 0.1.2 (2026-11-23)

- The library now holds 6,720 recordings in the same 190 classes. 283 more whose source, terms of use or content left room for
  doubt when their descriptions were read were taken out, to keep it clean. As in 0.1.1, the skill no longer offers them, and a
  library that imported them earlier keeps the files. The download is now 2.9 GB, 4.3 GB once imported, about 7.2 GB until the
  downloaded archives are removed.

## 0.1.1 (2026-11-23)

- The library now holds 7,003 recordings. 402 whose source, terms of use or content left room for doubt when their descriptions
  were read were taken out, to keep it clean. Search, the packs and the dataset import no longer offer them, and a project that
  names one is asked to choose another. A library that imported them earlier keeps the files.
- The READMEs and the packs' notice say plainly that a recording's CC0 mark is its author's own statement, with no warranty.
- `check` flags a loop within 3 dB of the loudest one-shot (`loop_level`). The level step brings a bed to the one-shots' loudness,
  so an untrimmed one sits on top of them. The worked example's sea now sits 9 dB under its set.
- The READMEs and the guide give the library's whole disk cost: a 3.0 GB download, 4.5 GB once imported, about 7.4 GB until the
  downloaded archives are removed.

## 0.1.0 (2026-11-22)

The first version.

**Designing sounds.** An agent writes a game's sounds into a project file, as layers it can read and change: oscillators,
two-operator FM, chip voices after the NES, noise, struck modes, bubble populations, wind, dry notes from an installed
music-production skill's sample banks, and recordings. Each layer has its own pitch curve, envelope, filter, drive,
vibrato and tremolo; each sound a short chain (console filters, EQ, tilt, saturation, compressor, delay, room); a project
a shared style. 43 recipes (interface, retro, impact, sci-fi, magic, ambience) are starting points, each with the rules
it encodes and their sources.

**Recordings.** `sfx.py samples` fetches and imports 7,405 recordings of the FSD50K dataset that their authors dedicated
to the public domain (CC0), screened for quality and packed with this release, each with its author, labels and measures,
and imports folders or zips
the user already has, showing them the licence text that came with the sounds and importing once they confirm it. What
a licence asks for is carried into every record of the sounds made with it. A recording can be trimmed, reversed, moved
up to four octaves, stretched in time without changing pitch, and cleaned of steady noise.

**Working without ears.** `samples --find` ranks recordings by whole-word match and how clean they measured, `--events`
lists a recording's strikes as takes ready to paste into a layer, and `--map` shows its level, pitch and noise over time.
A render reports each layer's peak and when it comes. `scripts/sfxkit.py` holds the usual building blocks for writing a
whole set in one script.

**Rendering and checking.** Variants of each sound, one loudness for a set under a true-peak ceiling (one-shots matched by
their loudest 200 ms, loops by integrated loudness, and the set can be held at a level you choose), seamless loops, 48 kHz
24-bit masters, measured traits for the agent to read, flags for faults it cannot hear (clicks, cut endings, DC, a loudest
moment in the wrong place, a layer that runs out of its recording, variants landing at different times, an event buried
under a loop's bed), spectrogram pictures, and a single-file audition page where the developer listens and leaves notes.

**Export.** Files and a manifest of suggested settings for Godot, Unity, Unreal, Roblox and the web, with notes on what to
watch for when playing them in a browser.

**Keeping a project tidy.** `clean` lists old renders and moves them whole into the project's `.sfx-trash`, from where they
can be moved back. Nothing is deleted.
