<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-dark-1200.png">
    <img src="assets/brand/logo-1200.png" alt="sfx-skill" width="440">
  </picture>
</p>

<p align="center">
  <strong>English</strong> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml"><img src="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-111111" alt="Licence: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-111111" alt="Python 3.10 or newer">
</p>

<p align="center"><strong>Design the whole set. Change any sound, any time.</strong></p>

sfx-skill is an [Agent Skill](https://agentskills.io) that lets an AI agent design a full set of sound effects for your game. It settles a style for the set, builds each sound in layers (an attack, a body, a low layer for weight, a tail), makes variants and loops, brings everything to one loudness and exports the files for your engine.

The material can be synthesis, real field recordings or sounds you already have. In a set, every sound is a readable entry in a project file: when a door should be heavier three weeks later, the agent changes that layer instead of starting over.

Small jobs take one command: a coin, a set of menu sounds, or a folder of clips from another tool. The files go straight into your game's sound folder, as loud as the sounds already there and in the same format (WAV, Ogg, MP3 or FLAC; if yours are MP3, loops come as WAV, since an MP3 can't repeat without a gap). Your own files stay as they are. A record beside the folder says what each new file was made from, so the agent can still make that coin a little higher next week. Star the sounds you like: in your next game, a search lists the ones that fit first.

## Listen

A short scene from an original game and six sounds. An agent built each sound with this skill, as editable layers from synthesis and CC0 field recordings. These examples have been refined since the first pass. Someone listened to the different versions, chose which ones to use and sent one sound back for changes. The scene was arranged and mixed with a separate script.

**Turn the sound on.** *The Rain Shrine*, 0:40: through the rain and an iron gate, something in the dark, a seal and a blade, a relic, and back out into the rain. [MP3](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/the-rain-shrine.mp3)

https://github.com/user-attachments/assets/23ff56ba-839f-43e6-ab21-d8557511ab95

<sub>This scene and the sounds below were made with version 0.1, in November 2026. The scene is built from 40 recordings, with synthesis layered in. Later versions can do more, such as characters who talk in a made-up language.</sub>

<table>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3"><img src="assets/listen/iron-gate.jpg" alt="Iron Gate: a picture of its sound"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">Iron Gate</a></b><br>One gate, three versions: <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3">a plain close</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3">much heavier, no bell-like ring</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">pushed open slowly, then slammed</a><br><sub>The first is one recording of a cemetery gate; the third adds a creaking wooden door, metal doors closing and a dropped chain, all lowered in pitch, over a synthesized low thump</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3"><img src="assets/listen/chain-seal.jpg" alt="Chain Seal: a picture of its sound"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3">Chain Seal</a></b><br>chains close in from both sides, then one iron strike, 4 s<br><sub>Made from a dropped chain, metal doors closing, a gong played backwards, and a crystal bell and a singing bowl lowered by about an octave</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3"><img src="assets/listen/swift-slash.jpg" alt="Swift Slash: a picture of its sound"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3">Swift Slash</a></b><br>three cuts and a finishing stroke, 2 s<br><sub>Made from a sword's swish, a twig and a plastic tube swung through the air, two knives and two kitchen spatulas struck together, torn paper and cloth, and breaking glass played backwards</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3"><img src="assets/listen/abyss-growl.jpg" alt="Abyss Growl: a picture of its sound"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3">Abyss Growl</a></b><br>a recorded growl, lowered and layered into something larger, 4 s<br><sub>Made from a dog's growl and a breath played backwards, both lowered in pitch, over a synthesized low tone</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3"><img src="assets/listen/rain-and-thunder.jpg" alt="Rain and Thunder: a picture of its sound"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3">Rain and Thunder</a></b><br>a seamless 24-second loop<br><sub>Made from four different recordings of rain, with dripping water, distant thunder and synthesized wind</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3"><img src="assets/listen/rare-chest.jpg" alt="Rare Chest: a picture of its sound"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3">Rare Chest</a></b><br>a pixel chest and an original tune, chip voices only, 3 s<br><sub>No recordings: every note is synthesized</sub></td>
</tr>
</table>

These sounds and their project files are CC0. They are on the release [examples-1](https://github.com/owoevan-dev/sfx-skill/releases/tag/examples-1), with [credits for every recording they use](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/CREDITS.md).

## Quick start

1. Install the skill. In Claude Code:

   ```
   /plugin marketplace add owoevan-dev/sfx-skill
   /plugin install sfx-skill@sfx-skill
   ```

   For Codex and other agents: `npx skills add owoevan-dev/sfx-skill`.
2. Ask for sounds in plain words, or hand over sounds you have:

   > Make the sound effects for my Godot RPG: footsteps on stone and grass, a sword swing and hit, a heavy door, coins, menu sounds and a village ambience loop.

   > These are footsteps I recorded. Take the noise out, separate the steps and turn them into a giant's.

   > Put these clips into game/sounds so they fit in with the rest.

3. Listen. Small sounds are already in your game's folder. When you want to compare, ask for a page: it plays any folder of sounds, and what you mark there can be pasted back to the agent. A designed set always comes with its audition page, where you mark each sound keep, change or drop. When you like a sound, tell the agent to star it for your later games.

## From a request to a whole set

If an agent is already building your game, it knows what each sound has to go with: what happens on screen, how often it repeats, what plays over it. The skill takes it through these steps:

1. **Settle the style.** The game's world and materials, which events need sounds and which of them loop, and the style and space the whole set shares.
2. **Design in layers.** Each layer has its own source, length, pitch, filter and envelope. The guide gives rules for material, size and force, with their sources. Forty-three recipes are starting points to adapt.
3. **Level the set.** Every sound comes out with its variants as 48 kHz 24-bit WAV, the set at one loudness under a true-peak ceiling.
4. **Check what the agent cannot hear.** The skill measures each file for it: clicks, cut endings, the joins of loops, the loudest moment, and how each band changes over time.
5. **Listen.** The audition page is a single file. It plays every variant, rapid repeats and loops, also over your game's music.
6. **Revise.** The agent makes the changes you ask for, and you can hear each changed sound against the version before.
7. **Put them in the game.** Files and a manifest of suggested settings for Godot, Unity, Unreal, Roblox and the web. The Godot and Unity exports have been imported into those engines; the Unreal and Roblox ones follow their documentation, and [reports](https://github.com/owoevan-dev/sfx-skill/issues) from either are welcome.

**Characters can talk too, without words.** A line of text is spoken as the syllables of a made-up language, its pitch rising and falling with its punctuation and the words you stress, timed for the dialogue box. There are also blips, a bank of syllables for any text, and the character's own grunts and cries. The voices are stylized for the character and imitate no one.

## Change any sound

Say what is wrong in plain words. The agent changes those layers and renders again:

> The door is too bright and the slam comes too late. Fix those two things and render again.

> Give me three versions of the sword hit: heavier, brighter and shorter.

One iron gate, changed twice: [a plain close](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3) → [much heavier, no bell-like ring](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3) → [pushed open slowly, then slammed](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3). Sounds you already have can be changed the same way: cut apart, cleaned of noise, made lower and larger, stretched, placed in a space, looped, and brought to the level of the set.

## Where the sounds come from

| Source | Good for | What it takes |
|---|---|---|
| Field recordings | real-world sounds: people, animals, doors, footsteps, metal, water | only the ones your set needs, out of 6,718 CC0 recordings, once the agent has asked you |
| Synthesis | sounds with no real-world counterpart: interface, retro, sci-fi, magic | nothing more to install |
| Your files | sounds you recorded, bought, downloaded or made with another tool | hand the agent a file, a folder or a zip |
| Surge XT and sampled instruments | sounds that evolve and ring out on their own, and melodies | [music-skill](https://github.com/owoevan-dev/music-skill) installed |

They can be layered: a heavy door can be a recording of a real one with a synthesized low layer under it. The list of the recordings comes with the skill, so the agent searches them offline; most are under 1 MB to download.

**Need music too?** [music-skill](https://github.com/owoevan-dev/music-skill) writes original instrumental music and game loops as editable notes. With both installed, the agent can read your music's tempo, sections and harmony and quote its theme in a sound, and you hear the sounds over the track on the audition page. Music made with anything else can be quoted from a MIDI file. The default setup for music-skill includes [Surge XT](https://surge-synthesizer.github.io). You can apply its effects to individual layers. Each skill works without the other.

## More

<a id="install"></a>

<details>
<summary><b>Install</b></summary>

**Where it runs.** On your own computer, through an agent that runs commands there. It needs Python 3.10 or newer with NumPy. Install it from this repository's folder (an installed skill has `requirements.txt` in its own folder, and `doctor` prints the command):

```
python -m pip install -r skills/sound-effects/requirements.txt
```

**Claude Code**

```
/plugin marketplace add owoevan-dev/sfx-skill
/plugin install sfx-skill@sfx-skill
```

**Codex**

```
codex plugin marketplace add owoevan-dev/sfx-skill
codex plugin add sfx-skill@sfx-skill
```

**Other agents**

```
npx skills add owoevan-dev/sfx-skill
```

Or copy `skills/sound-effects` into your agent's skills folder.

**Optional.** [FFmpeg](https://ffmpeg.org) for Ogg, MP3 and FLAC exports and for importing sounds that are not WAV. An installed [music-production](https://github.com/owoevan-dev/music-skill) skill (from music-skill) for layers played on sampled instruments and on Surge XT.

**What it runs, fetches and sends.** The skill runs its Python scripts and, if you have it, FFmpeg, on your computer, and renders offline. It goes online only when you agree to download recordings, from this project's release or from the dataset's record on Zenodo, and every file is checked against a published checksum. It sends nothing of yours; as with any download, the site sees your network address and which files were asked for. See [PRIVACY.md](PRIVACY.md) and [SECURITY.md](SECURITY.md).

</details>

<details>
<summary><b>Using it</b></summary>

More requests to try:

> Make menu sounds for my puzzle game: hover, select, back and a soft error. Keep them warm and quiet.

> I need a heavy iron gate that creaks open and slams shut, for a horror game.

> Make a laser, a plasma cannon and a big explosion for my space shooter, then export them for Unity.

> Make a seamless rain loop for a night scene, twelve seconds, in stereo.

</details>

<details>
<summary><b>Recordings, and the people who made them</b></summary>

Synthesis needs nothing else. For real-world sounds, the skill starts with recordings from two sources:

- **FSD50K.** This project's release carries a selection from [FSD50K](https://doi.org/10.5281/zenodo.4060432), the open research dataset from the Music Technology Group of Universitat Pompeu Fabra: the 6,718 screened recordings whose authors dedicated them to the public domain (CC0) on [Freesound](https://freesound.org), leaving out those whose source, terms of use or content left room for doubt when their descriptions were read. Sounds made with them need no credit. The release lists every recording's title and page, and its author unless the name is an email address.
- **Sounds you already have.** Hand the agent a file, a folder or a zip. To build new sounds from them ("use these footsteps"), it imports them. It shows you the licence text that came with them and asks you to confirm it once. Every render, page and export made with them then says what the licence asks for and gives the credits. If they only have to fit into your game, it tells you of any licence text that came with them. A copyright or warranty notice that came in the pack is yours to pass on: the documents the import kept are in the library, any others in the pack as you got it.

If one of these recordings is yours or holds your work and you would rather it were not included, [open an issue](https://github.com/owoevan-dev/sfx-skill/issues/new?template=remove_recording.yml) and it will come out of the release as soon as we can. You don't need a Freesound account.

The people who made these recordings shared them for free. If the skill is useful to you, here is how to support them:

- Freesound, started and hosted by the Music Technology Group, takes [donations](https://freesound.org/donations/donate/).
- If you use FSD50K in research, [cite the paper](THIRD_PARTY_NOTICES.md#recordings).
- Each render lists the recordings it used, ready for your game's credits if you want to thank their authors.

**Why the project doesn't bundle sound designers' own packs.** FSD50K is a research dataset that already shares these recordings openly; we only select from it. A designer's own pack is different. Many independent sound designers publish excellent packs for free, often under CC0, and their own pages are how people find them and support them. A licence may allow repackaging their work; we would rather send you to them. Download what you like from its creator and hand it to the agent.

</details>

<details>
<summary><b>How it is tested</b></summary>

Every change runs the tests on Linux (Python 3.10, 3.13 and 3.14), macOS and Windows. They render every recipe, measure the results and check the loudness meter against FFmpeg's. CI also renders one project on each system and compares the files sample by sample, opens the audition page in Chromium, Firefox and WebKit, and imports a Godot export into Godot itself.

None of this can tell whether a sound is good; for that you have to listen.

</details>

<details>
<summary><b>Questions</b></summary>

**Can I use the sounds in a commercial game?** Yes. A sound made from synthesis, Surge XT, the instrument banks the skill allows, CC0 or public-domain recordings or your own needs no credit and may be used for anything. A sound that quotes a melody keeps that melody's rights, so quote your own music or music you may use. A recording's CC0 mark is its author's own statement and comes with no warranty, so the project cannot promise that every one is right. If you layer a recording you imported under another licence, its conditions apply to that sound, and the render, its audition page and each export say which.

**Which agents can use it?** Any agent that loads Agent Skills and can run Python: Claude Code as a plugin, Codex, and others through `npx skills`.

**Does it need the internet or a GPU?** The internet only to download recordings, each of them once. Rendering runs offline on the CPU.

**Can I use my own sounds?** Yes: hand the agent a WAV, FLAC, Ogg, MP3, AIFF, M4A or Opus file, or a folder or a zip of them. Ask it to keep them, and they go into the skill's own library on your computer, with each one's length, level and licence. You can star the ones you like. When the agent searches for what your next game needs, the starred sounds that fit come first, then the rest of yours, then everything else. A wrong name, author or licence can be corrected later.

**My agent can already make sounds. Do I need this?** It helps when sounds you already have need to fit into your game, when you want to keep them for the next one, when you want real recordings with each one's licence on record, when you'd like a few to choose from, or when you keep changing a whole set. For one or two simple sounds, or a big batch made from nothing, your agent alone will do.

**Do I need the recordings?** No. Interface, retro, sci-fi and magic sounds are synthesized. Real-world sounds (people, animals, doors, footsteps, metal, water) start from recordings, and the agent asks you once for the set, saying how many and how large. If you say no, it synthesizes those too and tells you which.

</details>

<details>
<summary><b>Limits</b></summary>

- The agent cannot listen. The checks locate faults; a person has to hear the result, and the skill tells the agent never to claim it listened.
- It is not a waveform editor: there is no timeline to drag. You say what to change, and the agent changes it.
- It makes files, offline. It is not a runtime audio engine and adds nothing to your game at run time.
- FSD50K was recorded by a community, so its quality varies, and it is not a commercial foley library. Up close, the best paid libraries are still ahead.
- Synthesized metal, engines and other complex physical sounds are less convincing than recordings of them.
- It does not make speech or music. For music, see [music-skill](https://github.com/owoevan-dev/music-skill).

</details>

## Documentation

| | |
|---|---|
| [SKILL.md](skills/sound-effects/SKILL.md) | What the agent reads first: one page, with the commands for small jobs |
| [designing.md](skills/sound-effects/references/designing.md) | How the agent designs a set in layers, and every command |
| [library.md](skills/sound-effects/references/library.md) | Your own library: keeping and starring sounds, and correcting what is written about them |
| [sound-design.md](skills/sound-effects/references/sound-design.md) | How to design a set from a brief: its shared style, each sound's layers, and recordings |
| [project-format.md](skills/sound-effects/references/project-format.md) | The project file |
| [categories.md](skills/sound-effects/references/categories.md), [ui-sounds.md](skills/sound-effects/references/ui-sounds.md) | The recipes, with the rules they follow and their sources |
| [checks.md](skills/sound-effects/references/checks.md) | The level step and what the measurements mean |
| [export.md](skills/sound-effects/references/export.md) | What each engine receives |

## Contributing

Bug reports and listening notes are welcome as [issues](https://github.com/owoevan-dev/sfx-skill/issues). Questions and ideas go to [Discussions](https://github.com/owoevan-dev/sfx-skill/discussions). Pull requests from outside the project are closed for now; [CONTRIBUTING.md](CONTRIBUTING.md) explains why, and what to do instead.

## Licence

[MIT](LICENSE) for this project's code and documentation. Third-party material keeps its own terms, listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
