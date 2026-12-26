# Third-party notices

Nothing in this list is bundled in the repository, apart from what [Code](#code), [Data](#data) and [Brand](#brand) name.

## Code

A few small helpers (WAV reading, loudness measurement, a tempo map's clock, a Surge patch's tempo, a package check, the run of Surge XT's effects and a search of the PATH) are copied or adapted from the
[music-production](https://github.com/owoevan-dev/music-skill) skill under its MIT licence:
[skills/sound-effects/LICENSES/music-production-MIT.txt](skills/sound-effects/LICENSES/music-production-MIT.txt). The files
that hold them say so.

## Data

`skills/sound-effects/scripts/sfxlib/babble.py` holds, as data, the code points to which the Unicode Character Database (Unicode 15.1,
`PropList.txt`) gives the Sentence_Terminal property, the marks that end a sentence, and those to which it gives the Indic_Conjunct_Break
values Linker and Consonant (`DerivedCoreProperties.txt`), which keep a conjunct one character, and, as blocks, the scripts of the class SA
(`LineBreak.txt`), whose words are written with no space between them. Copyright © 1991-2026 Unicode, Inc., under the Unicode
License v3: [skills/sound-effects/LICENSES/Unicode-3.0.txt](skills/sound-effects/LICENSES/Unicode-3.0.txt).

`skills/sound-effects/scripts/sfxlib/voice.py` holds, as its vowel targets, mean formants of 45 adult men from the measurements of
Hillenbrand, Getty, Clark and Wheeler (1995), as the descriptive statistics of their data (`vowdata.ds`) give them. The data were read from
the copy at https://github.com/santiagobarreda/hillenbrand_et_al_1995, hosted there with Jim Hillenbrand's permission under the MIT licence
(Copyright (c) 2024 Santiago Barreda); the values and their source are named in `references/voices.md`.

The tables in `skills/sound-effects/assets/recordings` are the list of the recordings in this project's release: their titles, authors,
labels, measurements and places in the release's files. It was selected and reorganised from the metadata of FSD50K, which is licensed under
CC BY 4.0; [Recordings](#recordings) below names its authors and what was changed, and so does
[skills/sound-effects/LICENSES/FSD50K-metadata.txt](skills/sound-effects/LICENSES/FSD50K-metadata.txt).

## Software

| Software | Licence | How it is used |
|---|---|---|
| [NumPy](https://numpy.org) | BSD-3-Clause | required; installed from PyPI |
| [FFmpeg](https://ffmpeg.org) | LGPL or GPL, by build | optional; your own copy, run as a separate program for Ogg, MP3 and FLAC |
| [music-production](https://github.com/owoevan-dev/music-skill) with FluidSynth | MIT and GPL-3.0-or-later; FluidSynth LGPL-2.1-or-later | optional; run as separate programs for layers on sampled instruments |
| [Surge XT](https://surge-synthesizer.github.io) and Surge XT Effects with [pedalboard](https://github.com/spotify/pedalboard) | GPL-3.0-or-later and GPL-3.0 | optional; installed by music-production's setup and run by its own separate programs for Surge layers and effects. Neither they nor any patch are in this repository. Surge's [FAQ](https://surge-synthesizer.github.io/faq/) says the sounds you make with it are yours |

## Recordings

This repository holds no recordings, only the [list](#data) of those in its release. With the user's agreement, the skill fetches
the ones a project uses from that release, or the whole selection, or the dataset itself from Zenodo.

**FSD50K**, by Eduardo Fonseca, Xavier Favory, Jordi Pons, Frederic Font and Xavier Serra, created at the Music Technology
Group of Universitat Pompeu Fabra: <https://doi.org/10.5281/zenodo.4060432>. If you use it, or part of it, please cite the
authors' paper:

> E. Fonseca, X. Favory, J. Pons, F. Font and X. Serra, "FSD50K: An Open Dataset of Human-Labeled Sound Events", *IEEE/ACM
> Transactions on Audio, Speech, and Language Processing*, vol. 30, pp. 829-852, 2022.

```bibtex
@article{fonseca2022FSD50K,
  title={{FSD50K}: an open dataset of human-labeled sound events},
  author={Fonseca, Eduardo and Favory, Xavier and Pons, Jordi and Font, Frederic and Serra, Xavier},
  journal={IEEE/ACM Transactions on Audio, Speech, and Language Processing},
  volume={30},
  pages={829--852},
  year={2022},
  publisher={IEEE}
}
```

- The dataset as a whole is licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), which gives no
  warranties. Its authors have no part in this project and do not endorse it.
- What this project changed: it selected recordings (those under CC0 that pass its own quality screens and the few its
  examples play, leaving out those whose source, terms of use or content left room for doubt when their descriptions were
  read), reorganised the dataset's labels and metadata for them and added its own measurements and each one's place in the
  release's files. The audio files are unchanged.
- Each recording keeps the licence its author gave it on [Freesound](https://freesound.org). The skill uses those dedicated
  to the public domain under [CC0 1.0](https://creativecommons.org/publicdomain/zero/1.0/), and records each one's title,
  page and author (an author whose Freesound name is an email address is credited through the page). The release lists
  them all in `CREDITS.csv`.

## Brand

The wordmark in `assets/brand` is set in [Noto Serif](https://fonts.google.com/noto) (SIL Open Font License 1.1) and outlined
into paths.

## Sources

The rules the skill states are cited where they appear, in `skills/sound-effects/references/`. Game engines and products
named in this repository belong to their owners, and this project is not affiliated with them.
