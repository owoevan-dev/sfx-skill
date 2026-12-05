"""Render the small fixed project CI looks at: its masters are compared across systems (ci_compare.py) and its audition
page is opened in real browsers (tests/browser). With a second folder, a render of the same project, three of its sounds (two one-shots, one a
voice's line, and a loop) are changed and the page compares the two.

Usage: python tools/ci_render.py OUT_FOLDER [EARLIER_RENDER]"""
import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'skills' / 'sound-effects' / 'scripts'))
from sfxlib import ffmpeg, project, render  # noqa: E402

PROJECT = {
    'schema': 'sound-effects/1', 'title': 'CI 音效 café', 'seed': 7, 'variants': 2,
    'flows': [{'name': 'menu', 'sounds': ['confirm', 'coin']}],
    'voices': {'mira': {'kind': 'human', 'size': 0.75, 'pitch': 260, 'rate': 6}, 'zib': {'kind': 'critter', 'size': 0.5, 'pitch': 420}},
    'sounds': [
        {'id': 'confirm', 'category': 'ui', 'recipe': 'ui.confirm'},
        {'id': 'coin', 'category': 'retro', 'recipe': 'retro.coin'},
        {'id': 'knock', 'category': 'impact', 'recipe': 'impact.wood_knock'},
        {'id': 'zap', 'category': 'scifi', 'recipe': 'scifi.zap'},
        {'id': 'sparkle', 'category': 'magic', 'recipe': 'magic.sparkle'},
        {'id': 'breeze', 'category': 'ambience', 'recipe': 'ambience.breeze', 'loop': {'seconds': 4}, 'trim_db': -9},
        {'id': 'greeting', 'category': 'voice', 'variants': 2, 'vary': {'time_pct': 10},
         'layers': [{'source': {'type': 'babble', 'voice': 'mira', 'text': 'Hello, traveller! \u4f60\u597d\u3002'}}]},
        {'id': 'mira_bank', 'category': 'voice', 'bank': {'voice': 'mira', 'count': 4}},
        {'id': 'zib_hurt', 'category': 'voice', 'layers': [{'source': {'type': 'call', 'voice': 'zib', 'call': 'hurt'}}]},
    ],
}


def changed(project_data):
    data = copy.deepcopy(project_data)
    for name, params in (('zap', {'start_hz': 900}), ('breeze', {'band_hz': 400.0})):
        next(s for s in data['sounds'] if s['id'] == name)['params'] = params
    next(s for s in data['sounds'] if s['id'] == 'greeting')['layers'][0]['source']['text'] = 'Hello again, traveller? \u4f60\u597d\u3002'
    return data


def main():
    if len(sys.argv) not in (2, 3):
        raise SystemExit(__doc__)
    earlier = sys.argv[2] if len(sys.argv) == 3 else None
    report = render.render(project.validate(changed(PROJECT) if earlier else PROJECT), sys.argv[1], ffmpeg=ffmpeg.find(),      # with FFmpeg the page holds FLAC
                           previous=earlier)
    print(f"{report['files']} files in {sys.argv[1]}, {report['flags']} flags")
    return 1 if report['flags'] else 0


if __name__ == '__main__':
    sys.exit(main())
