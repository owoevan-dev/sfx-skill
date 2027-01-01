# What sound-effects uses from music-production

sound-effects needs music-production only for instrument layers (its FluidSynth and sample banks), for finding Surge patches and effects
(`sfx.py surge` reads its catalog and its table) and for recording the takes of Surge layers and of effects (its Surge XT and Surge XT Effects); FFmpeg can come from its configuration or from elsewhere (`--ffmpeg`,
`SFX_SKILL_FFMPEG`, the PATH: sfxlib/ffmpeg.py), and everything else works without it, also a project whose Surge takes
are already recorded. `sfx.py music` reads a music-production project file and needs nothing else of it. It uses
music-production only through its configuration file, its command line and the data files named below, and never imports
its modules. This list is the whole contract. `tests/test_music_production_contract.py` checks it against the installed
copy where it can: its configuration (FFmpeg with the codecs used, FluidSynth, the banks and their presets), its doctor, a
project's bars, parts, notes and length against `studio.py validate`, quoted notes played on an instrument layer, and a
Surge take and an effect take recorded through their hosts and played again.
How a quote names what the performance adds (rubato, swing, legato, controllers) follows music-production's guide and code
as written down here, and no test renders those against it. Written against music-production 0.8.0; checked again
against 0.9.1 on 2026-11-22, the Surge part written against 0.9.2 and the effects part against 0.11.0.

## Finding music-production

In this order: a path given with `--music-skill`; a `music-production` folder beside this skill (the two installed in
the same skills folder); `~/.claude/skills/music-production`. A folder counts when it holds `scripts/studio.py`.

## Configuration file (the one music-production's `bootstrap.py` writes)

| Field | Used for |
|---|---|
| `ffmpeg.path` | one of the places FFmpeg is found (encoding exports, decoding recordings that are not WAV) |
| `fluidsynth.path`, `fluidsynth.sha256` | the FluidSynth program that plays instrument layers (`sfx.py render --config`); the hash goes into each layer's cache key |
| `soundfont.path`, `.license`, `.sha256` | the default bank (`"soundfont": "default"` in an instrument layer) |
| `soundfonts.<name>.path`, `.license`, `.sha256` | the named banks; a bank is used only when its licence starts with CC0, Public domain, University of Iowa, Unlicense or MIT, and nothing else in it may put a limit on the sound: no licence that asks for something, no credit to be given, no use left out; a word that `instruments.py` does not know counts as one, so the names in a new bank's text are added to its `WORDS` (music-production's soundbanks.md: music rendered with the banks its setup installs needs no credit). `sfx.py banks` lists them all, marking those it may not use. The file of a bank is checked against its hash when a render first plays it, from 0.6.1 |
| `surge.path`, `.binary`, `.sha256`, `.version`, `.catalog` | the Surge XT plugin (its bundle, and the file inside it checked by hash), and the folder of its 3,008 patches |
| `surge_fx.path`, `.binary`, `.sha256`, `.version` | the Surge XT Effects plugin, from 0.11 (its bundle, and the file inside it checked by hash) |
| `pedalboard.path`, `.record_sha256`, `.version` | the folder of the pedalboard package the host loads; each of its files is checked against its `RECORD` before a take is recorded |

The FFmpeg it names must have these encoders, decoders and filters: `pcm_s16le`, `pcm_s24le`, `pcm_f32le`,
`libvorbis`, `libmp3lame`, `flac`; `vorbis`, `mp3`, `flac`; `ebur128`, `aresample`.

## FluidSynth command line (instrument layers)

`fluidsynth -n -i -q -R 0 -C 0 -g 0.5 -r 48000 -o synth.midi-bank-select=mma -O float -T wav -F OUT.wav BANK.sf2 IN.mid`:
no MIDI input, no shell, quiet; its own reverb and chorus off (the layer comes back dry); 48 kHz floating point; MMA
bank select as music-production uses it. The MIDI file is written by `sfxlib/midi.py` (format 0, 960 ticks a quarter
at 60 quarters a minute) and ends three seconds after the last note, so releases ring out.

## FFmpeg command lines (sfx.py export and sample layers)

| Command line | Used for |
|---|---|
| `ffmpeg -hide_banner -loglevel error -f wav -protocol_whitelist file -i MASTER.wav -c:a libvorbis -q:a 5 -n OUT.ogg` | Ogg Vorbis from a 24-bit master |
| `ffmpeg -hide_banner -loglevel error -f wav -protocol_whitelist file -i MASTER.wav -c:a libmp3lame -q:a 2 -n OUT.mp3` | MP3 from a 24-bit master |
| `ffmpeg -hide_banner -loglevel error -f wav -protocol_whitelist pipe -i pipe:0 -c:a flac -n OUT.flac` | FLAC from the 16-bit dithered WAV bytes given on standard input |
| `ffmpeg -hide_banner -loglevel error -f OGG_MP3_OR_FLAC -protocol_whitelist file -i FILE -f f32le -c:a pcm_f32le -ac C -ar 48000 pipe:1` | every encoded file decoded back to float frames for measurement |
| `ffmpeg -hide_banner -nostdin -protocol_whitelist file -f CONTAINER -i FILE` (its stderr: `Audio: ..., RATE Hz, mono` or `stereo`) | a library recording's own rate and channels (`sfx.py samples --add`, sample layers) |
| `ffmpeg -hide_banner -loglevel error -nostdin -protocol_whitelist file -f CONTAINER -i FILE -map 0:a:0 -t SECONDS -f f32le -c:a pcm_f32le -ac C pipe:1` | a library recording that is not WAV (FLAC, Ogg, MP3, AIFF, M4A, AAC, Opus, CAF) decoded at its own rate; this skill resamples it to 48 kHz itself |

Observed with the FFmpeg of music-production's configuration (9.0.2): MP3 files decode to their master's length (the
encoder's gapless information is honoured); Ogg one-shots of a fraction of a second may decode up to one long Vorbis
block longer or shorter at their end, and ten-second loops to their exact length. The export reports each file's
difference rather than relying on either.

## Commands

| Command | Used for | Expected |
|---|---|---|
| `studio.py doctor --config <config>` | `sfx.py doctor` reports whether music-production's own setup passes | exit status 0 when it passes |
| `studio.py validate song.json` | the contract test holds `sfx.py music`'s count of a project against it | exit status 0 and JSON with `bars`, `tracks`, `notes` and `seconds` (the score plus `tail_seconds`) |

## The project file (`sfx.py music`)

A `song.json` of schema `music-production/v1`, read as data.

| Field | Used for |
|---|---|
| `clock.bars`, `.meter`, `.tempo`, `.tail_seconds` | bars, quarter notes a bar and seconds along the step tempo map; the score's length, apart from the render's |
| `clock.rubato` | said, and named when a quote leaves it out; its curve is not applied |
| `title`, `sections[].id`, `.start_bar` (from 0), `.bars`, `.intent` | printed, with bars counted from 1 |
| `harmony[].bar` (from 1), `.beat` (quarter notes into the bar), `.symbol`, `.transpose_semitones`, or an older free-form value | printed as declared, a transposed chord beside its symbol |
| `plan` | printed as written |
| `tracks[].id`, `.name`, `.role`, `.engine`, `.drums`, `.range`, `.patch.bank` | printed; the engines `drum_synth` and `noise` have no pitch classes, nor does a SoundFont part on a kit's bank (128) or one with `drums` and no `patch` (music-production plays it on the drum channel); with `drums` and a patch off the kit's bank it is played as pitches |
| `tracks[].notes[].id`, `.on`, `.duration`, `.pitch` | the written notes, in quarter notes |
| `tracks[].performance.notes.<id>.velocity` | a quoted note's velocity |
| `.performance.notes.<id>.timing_ms`, `.gate`, `.performance.swing`, `.offset_ms`, `.bend`, `.cc`, `.cc_mode`, `.legato`, `.dynamics`, `tracks[].key_map`, `.reverse` | named when a quote leaves them out: a bend or controller where it reaches the quoted bars (a value set before them too) and the part's engine plays it (Surge XT the mod wheel and sustain pedal; the additive synth expression, brightness and the mod wheel; a SoundFont preset any; the built-in synth, drum machine and noise engine none), and a SoundFont part's legato where it joins quoted notes |

## Surge host (recording a take)

`python <music-production>/scripts/surge_host.py JOB.json`, with the scripts folder as the working directory. It is a GPL-3.0-or-later program of music-production that
runs as its own process: only files pass between it and this skill. The job, the patch copy and the take it writes are in the
render's own folder (`surge_work`), and emptied once the take is read; `surge_takes` beside the project holds only the takes and
their receipts. `JOB.json` holds:

| Field | Value |
|---|---|
| `plugin`, `pylib` | `surge.path`, `pedalboard.path` |
| `patch` | a copy of the checked patch file's bytes, with its tempo-synced delays and LFOs set free for the layer's `bpm` |
| `out` | the WAV to write, stereo, at `rate`, of `duration` x `rate` frames less `trim` (within 2), or the take is not kept. The host writes 32-bit float; 8-, 16-, 24- and 32-bit PCM are read as well |
| `rate` | 48000 |
| `events` | `[hex MIDI, seconds]`: note on and off, pitch bend, CC1; each 0.1 s late, and at one time controls first, then note-offs, then note-ons |
| `duration`, `trim` | 0.1 s + the last note-off + the layer's `tail`; 4800 frames, which take that lead off again |
| `macros`, `bend_range` | the patch's macros (`"1"` to `"8"`, 0 to 1); the bend range in semitones |

## Effects host (recording an effect take), from 0.11

`python <music-production>/scripts/surgefx_host.py JOB.json`, with the scripts folder as the working directory: a GPL-3.0-or-later program of music-production that runs as its own
process, as the Surge host does. The job, the audio in and out and the report are in the render's own folder (`surge_work`), emptied once they are read. `JOB.json` holds:

| Field | Value |
|---|---|
| `plugin`, `pylib` | `surge_fx.path`, `pedalboard.path` |
| `rate` | 48000 |
| `input`, `output` | raw 32-bit float stereo, interleaved: the layer at a peak of 0.5 with its `tail` of silence after it; as many frames come back, or the take is not kept |
| `report` | the file of the report: a list of one entry an effect, `type` (the plugin's own name) and `shown`, what the plugin shows of each control it was given |
| `chain` | the effects in order: `type`, `type_raw` (the raw value that selects it), `params` (each control of the type, by the plugin's name: a name from its `values`, or `{"unit", "value"}`) and `preroll_s` where the table has one |

`references/surge-fx.json`, under `types.<id>` (`airwindows` is not used): `surge`, `raw`, `params.<control>` (`plugin`, and `unit`, `min`, `max`, `steps` or `values`, `default`, and `shown_by_mode` where a control
is shown by another one's mode), `fixed`, `preroll_s` and, for what `sfx.py surge --effects` says, `varies_when`.

## Surge catalog

`references/surge-catalog.json`, under `presets.<id>`: `path`, `bytes`, `sha256` (the patch file inside `surge.catalog`), `transpose` (added to each written key), `flags` (`MPE` and
`silent on a plain note` are not offered), and for listing `name`, `category`, `role`, `source`, `license`, `character`, `measured`, `macros`, `wheel`.

## Bank files

The SF2 and SF3 files the configuration names are played by FluidSynth (above) and read only for their preset headers
by `sfx.py banks`: the `phdr` chunk of the `pdta` list, as the SoundFont 2.04 specification lays it out (38-byte
records: name, program, bank, ...; the sample data is skipped). Every configured bank lists its presets this way.

## Output files

None but the hosts' audio above: instrument layers are rendered by this skill's own FluidSynth command line, not by music-production's renders.

## Code copied or adapted from music-production (MIT)

| Here | From music-production 0.8.0 | What |
|---|---|---|
| `sfxlib/wav.py` (reader part) | `scripts/musiclib/wavfile.py` | bounded RIFF/WAVE reader with `smpl` loops |
| `sfxlib/loudness.py` (K-weighting part) | `scripts/musiclib/measure.py` | BS.1770 K-weighting at 48 kHz, momentary and integrated loudness |
| `sfxlib/surge.py` (`at_tempo`, `board_intact`), from 0.9.2 | `scripts/musiclib/surge.py` | a patch's tempo-synced parameters set free; a package checked against its `RECORD` |
| `sfxlib/surgefx.py` (adapted: `host_chain`, `check_report`, `_shown`, `_through_host`), from 0.11.0 | `scripts/musiclib/surgefx.py` | the effects as their host is given them, the host run, what it reports checked |
| `sfxlib/ffmpeg.py` (adapted: `_on_path`), from 0.11.0 | `scripts/bootstrap.py` | a program found in the folders the PATH names |
| `sfxlib/music.py` (`Clock`; adapted: `_swung`), from 0.9.2 | `scripts/musiclib/model.py` | seconds along the step tempo map, each tempo held as whole microseconds a quarter note; where a swing plays a written position |
| `sfxlib/filters.py` (adapted: `response_at`) | `scripts/musiclib/measure.py` | second-order sections' response at a DFT's frequencies |

Each file keeps music-production's MIT notice in its header.
