# Changelog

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
