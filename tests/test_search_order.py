"""A search: an order of the project's own within coarse bands of cleanliness, partial matches when few hold every word, music last."""
import json
import subprocess
import sys
import unittest

import helpers
from sfxlib import samples


def rec(name, title='', labels=(), clean=30.0, screen=(), seconds=1.0, tags=()):
    return {'library': 'fsd50k-eval', 'file': name, 'path': f'fsd50k-eval/{name}.wav', 'sha256': '0' * 64, 'title': title or name, 'labels': list(labels), 'tags': list(tags), 'seconds': seconds,
            'channels': 1, 'measures': {'range_db': clean}, 'screen': list(screen)}


def library(*files):
    return {'packs': {'fsd50k-eval': {'title': 'A dataset', 'licence': 'CC0-1.0', 'files': len(files)}}, 'files': list(files)}


class OrderOfAProject(unittest.TestCase):
    index = library(*[rec(f'door_{i:02d}', labels=['Door'], clean=40.0 - i * 0.1) for i in range(30)])

    def names(self, project, text='door', index=None):
        return [f['file'] for f in samples.find(index or self.index, text, project=project)]

    def test_two_projects_start_from_different_recordings(self):
        self.assertNotEqual(self.names('hollow')[:5], self.names('ember')[:5])
        self.assertEqual(sorted(self.names('hollow')), sorted(self.names('ember')))

    def test_one_project_sees_the_same_order_each_time(self):
        self.assertEqual(self.names('hollow'), self.names('hollow'))
        shuffled = library(*reversed(self.index['files']))
        self.assertEqual(self.names('hollow', index=shuffled), self.names('hollow'))

    def test_the_cleanest_band_comes_first_in_every_project(self):
        index = library(*[rec(f'clean_{i}', labels=['Door'], clean=50.0) for i in range(6)], *[rec(f'noisy_{i}', labels=['Door'], clean=43.9) for i in range(6)])
        for project in ('a', 'b', 'c', 'd'):
            self.assertEqual({n[:5] for n in self.names(project, index=index)[:6]}, {'clean'}, project)

    def test_a_band_is_counted_down_from_the_best_of_its_rank(self):
        index = library(rec('best', labels=['Door'], clean=44.1), rec('close', labels=['Door'], clean=38.2), rec('next', labels=['Door'], clean=38.0))
        orders = {tuple(self.names(p, index=index)) for p in 'abcdefghij'}
        self.assertTrue(all(o[2] == 'next' for o in orders))                    # 6.1 dB under the best: the next band
        self.assertEqual({o[0] for o in orders}, {'best', 'close'})             # 44.1 and 38.2 lie within one band

    def test_cleanliness_above_the_cap_is_all_one(self):
        index = library(rec('a', labels=['Door'], clean=90.0), rec('b', labels=['Door'], clean=60.0))
        self.assertEqual({tuple(self.names(p, index=index))[0] for p in 'abcdefghij'}, {'a', 'b'})

    def test_passing_still_comes_before_failing(self):
        index = library(rec('fails', labels=['Door'], clean=59.0, screen=['clipped']), rec('passes', labels=['Door'], clean=10.0))
        self.assertEqual(self.names('x', index=index), ['passes', 'fails'])

    def test_where_the_word_is_still_comes_before_cleanliness(self):
        index = library(rec('thing', title='door slam', labels=['Door'], clean=10.0), rec('other', title='a slam', labels=['Door'], clean=50.0),
                        rec('tagged', title='a noise', tags=['door'], clean=59.0))
        self.assertEqual(self.names('x', index=index), ['thing', 'other', 'tagged'])


class WordsOnlyTagsHold(unittest.TestCase):
    """People tag a recording with whatever goes with it: a bark tagged "wolf" and "howl" is no howl."""

    def names(self, index, text):
        return [f['file'] for f in samples.find(index, text, project='x')]

    def test_the_more_of_them_the_later_it_comes_however_clean(self):
        index = library(rec('tags', title='Barking 4', labels=['Bark', 'Dog'], tags=['wolf', 'howl'], clean=59.0), rec('title', title='A howl', labels=['Dog'], tags=['wolf'], clean=40.0),
                        rec('label', title='Night', labels=['Howl'], tags=['wolf'], clean=20.0), rec('between', title='A howl', labels=['Wolf'], clean=15.0),
                        rec('both', title='Wolf howl', labels=['Wolf', 'Howl'], clean=10.0))
        self.assertEqual(self.names(index, 'wolf howl'), ['both', 'between', 'title', 'label', 'tags'])

    def test_it_holds_for_those_with_some_of_the_words(self):
        index = library(rec('tags', title='Barking 4', labels=['Bark'], tags=['wolf', 'howl'], clean=59.0), rec('title', title='A howl', tags=['wolf'], clean=20.0))
        self.assertEqual(self.names(index, 'grey wolf howl'), ['title', 'tags'])

    def test_one_word_is_searched_as_before(self):
        index = library(rec('tags', title='Barking 4', tags=['wolf'], clean=59.0), rec('label', title='Night', labels=['Wolf'], clean=20.0), rec('title', title='A wolf', clean=10.0))
        self.assertEqual(self.names(index, 'wolf'), ['title', 'label', 'tags'])

    def test_two_words_written_as_one_are_both(self):
        index = library(rec('toy', title='ToyGun 3', tags=['shot'], clean=59.0), rec('one', title='Gunshots 2', tags=['gun', 'shot'], clean=20.0), rec('tags', title='a bang', tags=['gun', 'shot'], clean=59.0),
                        rec('untagged', title='Gunshot', clean=12.0))
        self.assertEqual(self.names(index, 'gun shot'), ['one', 'untagged', 'toy', 'tags'])
        self.assertEqual([samples.matched_tags(f, 'gun shot') for f in index['files']], [['shot'], [], ['gun', 'shot'], []])
        self.assertEqual([samples.titled(f, 'gun shot') for f in index['files']], [1, 2, 0, 2])
        self.assertEqual(self.names(index, 'shot gun'), ['toy', 'tags', 'one'])                  # not in that order

    def test_a_word_finds_its_plural_and_back(self):
        index = library(*[rec(str(i), title=title) for i, title in enumerate(('Howling wolves', 'a knife', 'dry leaves', 'bare feet', 'a man', 'a cafe'))])
        for i, pair in enumerate((('wolf', 'wolves'), ('knife', 'knives'), ('leaf', 'leaves'), ('foot', 'feet'), ('man', 'men'))):
            for word in pair:
                self.assertEqual(self.names(index, word), [str(i)], word)
        self.assertEqual(self.names(index, 'caves'), [])


class SeveralNames(unittest.TestCase):
    """'boot step, footsteps wood': commas part the names that one sound may go by, and one list comes of them."""

    def found(self, index, text):
        return [(f['file'], f.get('sought')) for f in samples.find(index, text, project='x')]

    def test_the_best_of_each_come_in_turn_and_none_twice(self):
        index = library(rec('boot_step_a', clean=59.0), rec('step_wood_boot', clean=45.0), rec('boot_step_b', clean=30.0), rec('wood_step', clean=30.0), rec('box'))
        self.assertEqual(self.found(index, 'boot step, wood step,'),
                         [('boot_step_a', 'boot step'), ('step_wood_boot', 'wood step'), ('boot_step_b', 'boot step'), ('wood_step', 'wood step')])
        self.assertEqual(self.found(index, 'boot step, '), [(name, None) for name in ('boot_step_a', 'step_wood_boot', 'boot_step_b')] + self.found(index, 'boot step')[3:])

    def test_what_the_person_starred_and_kept_comes_first_whichever_name_finds_it(self):
        index = library(rec('boot_step_a', clean=59.0), rec('boot_step_b', clean=50.0), rec('wood_step_a', clean=59.0), dict(rec('wood_step_b', clean=9.0), starred=True), dict(rec('boot_step_c', clean=9.0), library='mine'))
        index['packs']['mine'] = {'title': 'mine', 'licence': 'own', 'files': 1}
        self.assertEqual([name for name, _ in self.found(index, 'boot step, wood step')], ['wood_step_b', 'boot_step_c', 'boot_step_a', 'wood_step_a', 'boot_step_b'])

    def test_a_name_that_nothing_has_in_full_keeps_its_best_three(self):
        """'iron gate, metal clang': 40 clangs, and the gate that was wanted is among those that say 'gate' alone."""
        clangs = [rec(f'metal_clang_{i}', clean=50.0 - 10 * i) for i in range(5)]
        index = library(*clangs, *[rec(f'gate_{i}', clean=59.0 - 10 * i) for i in range(5)], rec('metal_box'))
        found = samples.find(index, 'iron gate, metal clang', project='x')
        self.assertEqual([f['file'] for f in found], ['gate_0', 'metal_clang_0', 'gate_1', 'metal_clang_1', 'gate_2', 'metal_clang_2', 'metal_clang_3', 'metal_clang_4'])
        self.assertEqual([f.get('matched_words') for f in found[:2]], [['gate'], None])

    def test_with_few_in_full_the_list_goes_on_with_those_that_hold_some_words(self):
        index = library(rec('boot_step'), rec('wood_step', clean=59.0), rec('boot_box', clean=50.0), rec('wood_box', clean=40.0))
        found = samples.find(index, 'boot step, wood step', project='x')
        self.assertEqual([(f['file'], f.get('matched_words')) for f in found], [('boot_step', None), ('wood_step', None), ('boot_box', ['boot']), ('wood_box', ['wood'])])       # each once, and as what fits best

    def test_what_holds_one_name_in_full_is_told_of_by_that_one(self):
        """'step' is all that 'iron step' has here: the wooden one is what the other name asks for, not one that lacks its iron."""
        found = samples.find(library(rec('wood_step', clean=59.0), rec('snow_step', clean=30.0)), 'iron step, wood step', project='x')
        self.assertEqual([(f['file'], f['sought'], f.get('matched_words')) for f in found], [('snow_step', 'iron step', ['step']), ('wood_step', 'wood step', None)])

    def test_the_tags_that_are_told_are_those_of_the_name_that_found_it(self):
        entry = dict(rec('a17', title='wood step', tags=['boot', 'floor']), sought='floor step')
        self.assertEqual(samples.matched_tags(entry, 'boot step, floor step'), ['floor'])
        self.assertEqual(samples.titled(entry, 'wood knock, floor step'), 1)


    def test_a_word_of_several_names_counts_for_each_of_them(self):
        """'tennis ball, ball bounce, rubber ball' gave things of rubber first, since fewer recordings have that word. Of 2,000 lists of three names out of the titles of one class's recordings, with
        all taken out that holds one in full, one of that class was among the first ten in 60 %, and in 77 % since."""
        index = library(*[rec(f'rubber_{i}', clean=59.0) for i in range(2)], *[rec(f'ball_{i}', clean=20.0) for i in range(4)], rec('bounce_a', clean=59.0), rec('bounce_ball_box', tags=['tennis'], clean=9.0), *[rec(f'box_{i}') for i in range(20)])
        text = 'tennis racket, tennis court, ball bounce, rubber ball, ball game'
        found = samples.find(index, text, project='x')
        ball, rubber = ('ball', 'rubber ball', ['ball']), ('rubber', 'rubber ball', ['rubber'])                                    # each goes by the first name that has the most of it
        self.assertEqual([(f['file'][:-2], f['sought'], f.get('matched_words')) for f in found],
                         [ball, ('bounce_ball_b', 'ball bounce', None), ball, ball, rubber, ball, rubber, ('bounce', 'ball bounce', ['bounce'])])
        self.assertEqual(len({f['file'] for f in found}), len(found))

    def test_names_that_nothing_has_in_full_share_their_turns(self):
        """With one name found in full and four that are not, four in five of the first lines held some words only."""
        index = library(*[rec(f'metal_clang_{i}', clean=50.0 - 10 * i) for i in range(5)], *[rec(f'gate_{i}', clean=59.0 - 10 * i) for i in range(5)], *[rec(f'fence_{i}', clean=59.0 - 10 * i) for i in range(5)], rec('box'))
        found = samples.find(index, 'iron gate, metal clang, iron fence', project='x')
        self.assertEqual([f['file'] for f in found], ['gate_0', 'metal_clang_0', 'fence_0', 'metal_clang_1', 'gate_1', 'metal_clang_2', 'fence_1', 'metal_clang_3', 'gate_2', 'metal_clang_4', 'fence_2'])
        self.assertEqual([f['sought'] for f in found[:3]], ['iron gate', 'metal clang', 'iron fence'])


class SomeOfTheWords(unittest.TestCase):
    def test_each_word_has_its_turn(self):
        """'rubber ball' gave everything of rubber before any ball. Of 2,000 pairs of words out of recordings' titles, one of that recording's kind was among the first ten in 52 %, and in 72 % since."""
        index = library(*[rec(f'rubber_{i:02d}', clean=59.0) for i in range(12)], *[rec(f'ball_{i:02d}', clean=30.0) for i in range(24)], *[rec(f'box_{i}') for i in range(40)])
        found = samples.find(index, 'rubber ball', project='x')
        self.assertEqual(''.join(f['matched_words'][0][0] for f in found[:12]), 'rrrrrbrbrbrb')          # the rarer first, each a tenth less than the one before
        self.assertEqual(sorted(f['file'] for f in found), sorted(f['file'] for f in index['files'] if 'box' not in f['file']))
        self.assertEqual(found, samples.find(index, 'rubber ball', project='x'))

    def test_of_two_that_count_alike_the_one_that_passes_comes_first(self):
        for files in ([rec('left_a', screen=['clipped'], clean=59.0), rec('right_b', clean=9.0)], [rec('right_a', clean=9.0), rec('left_b', screen=['clipped'], clean=59.0)]):
            self.assertEqual(samples.find(library(*files), 'left right', project='x')[0]['screen'], [])

    def test_few_full_matches_go_on_with_partial_ones_after_them(self):
        index = library(rec('heavy_door', labels=['Door']), rec('door_a', labels=['Door'], clean=59.0), rec('heavy_box'), rec('plain'))
        found = samples.find(index, 'heavy door', project='x')
        self.assertEqual(found[0]['file'], 'heavy_door')
        self.assertNotIn('matched_words', found[0])
        self.assertEqual(sorted((f['file'], tuple(f['matched_words'])) for f in found[1:]), [('door_a', ('door',)), ('heavy_box', ('heavy',))])

    def test_enough_full_matches_add_nothing(self):
        index = library(*[rec(f'heavy_door_{i}', labels=['Door']) for i in range(samples.FULL_MATCHES)], rec('door_a', labels=['Door']))
        found = samples.find(index, 'heavy door')
        self.assertEqual(len(found), samples.FULL_MATCHES)
        self.assertFalse(any('matched_words' in f for f in found))

    def test_four_full_matches_are_few_and_five_are_enough(self):
        four = library(*[rec(f'heavy_door_{i}', labels=['Door']) for i in range(4)], rec('door_a', labels=['Door']))
        self.assertEqual(len(samples.find(four, 'heavy door')), 5)
        five = library(*[rec(f'heavy_door_{i}', labels=['Door']) for i in range(5)], rec('door_a', labels=['Door']))
        self.assertEqual(len(samples.find(five, 'heavy door')), 5)

    def test_most_words_come_first(self):
        index = library(rec('big_old_door'), rec('big_door', clean=20.0), rec('door', clean=59.0))     # more words before a cleaner recording
        found = samples.find(index, 'big old door', project='x')
        self.assertEqual([f['file'] for f in found], ['big_old_door', 'big_door', 'door'])
        self.assertEqual(found[1]['matched_words'], ['big', 'door'])

    def test_one_word_has_no_partial_matches(self):
        self.assertEqual(samples.find(library(rec('box')), 'door'), [])

    def test_the_library_is_not_changed(self):
        index = library(rec('door_a'), rec('heavy_b'))
        before = json.dumps(index, sort_keys=True)
        samples.find(index, 'heavy door')
        self.assertEqual(json.dumps(index, sort_keys=True), before)

    def test_every_filter_holds_for_partial_matches(self):
        index = library(rec('heavy_door'), rec('door_fails', screen=['clipped']), rec('door_long', seconds=9.0), rec('door_metal', tags=['metal']), rec('door_ok'))
        found = [f['file'] for f in samples.find(index, 'heavy door', passing=True, exclude=['metal'], max_seconds=5.0)]
        self.assertEqual(sorted(found), ['door_ok', 'heavy_door'])

    def test_partial_matches_rank_by_where_their_own_words_are(self):
        index = library(rec('a', title='door in the labels too', labels=['Door'], clean=20.0), rec('b', title='door only here', clean=59.0))
        found = samples.find(index, 'heavy door', project='x')
        self.assertEqual([f['file'] for f in found], ['a', 'b'])


class MusicLast(unittest.TestCase):
    def test_recordings_labelled_only_as_music_come_after_the_others(self):
        index = library(rec('bow_violin', labels=['Bowed_string_instrument', 'Musical_instrument', 'Music'], clean=59.0),
                        rec('bow_and_arrow', labels=['Whoosh_and_swoosh_and_swish'], clean=12.0))
        self.assertEqual([f['file'] for f in samples.find(index, 'bow')], ['bow_and_arrow', 'bow_violin'])

    def test_a_word_that_asks_for_music_keeps_them_in_their_place(self):
        index = library(rec('violin_bow', labels=['Bowed_string_instrument', 'Music'], clean=59.0), rec('violin_case', labels=['Tap'], clean=12.0))
        self.assertEqual([f['file'] for f in samples.find(index, 'violin')][0], 'violin_bow')

    def test_a_plural_asks_too(self):
        index = library(rec('drums_a', labels=['Drum', 'Music'], clean=59.0), rec('drums_b', labels=['Tap'], clean=12.0))
        self.assertEqual(samples.find(index, 'drums')[0]['file'], 'drums_a')

    def test_a_recording_with_another_class_is_not_only_music(self):
        index = library(rec('hit_a', labels=['Thump_and_thud', 'Drum', 'Music'], clean=59.0), rec('hit_b', labels=['Tap'], clean=12.0))
        self.assertEqual(samples.find(index, 'hit')[0]['file'], 'hit_a')

    def test_no_labels_is_not_music(self):
        self.assertFalse(samples._only_music(rec('x')))

    def test_a_class_of_the_world_is_not_on_the_list(self):
        for label in ('Bell', 'Chime', 'Cowbell', 'Wind_chime', 'Church_bell', 'Door', 'Wind'):
            self.assertNotIn(label, samples.MUSIC_LABELS)
        for word in ('wind', 'bow', 'bell', 'key', 'door'):
            self.assertNotIn(word, samples.MUSIC_WORDS)


class TheCommand(unittest.TestCase):
    def setUp(self):
        self.base = helpers.scratch(f'search_{self.id().rsplit(".", 1)[-1]}')
        self.library = self.base / 'library'
        self.library.mkdir()
        files = [rec(f'door_{i}', labels=['Door']) for i in range(12)] + [rec('heavy_box', labels=['Thump_and_thud'])]
        (self.library / samples.INDEX).write_text(json.dumps({'schema': samples.SCHEMA, 'packs': {'fsd50k-eval': {'title': 'A dataset', 'licence': 'CC0-1.0', 'files': len(files)}}, 'files': files}), encoding='utf-8')

    def cli(self, *args, cwd=None):
        return subprocess.run([sys.executable, str(helpers.SCRIPTS / 'sfx.py'), 'samples', '--library', str(self.library), *args], capture_output=True, text=True,
                              encoding='utf-8', errors='replace', env=helpers.child_env(), cwd=cwd or self.base, timeout=120)

    def test_the_order_comes_from_the_folder_it_runs_in(self):
        one, two = self.base / 'hollow', self.base / 'ember'
        one.mkdir(), two.mkdir()
        order = lambda cwd: [f['file'] for f in json.loads(self.cli('--find', 'door', '--json', cwd=cwd).stdout)['files']]
        index = json.loads((self.library / samples.INDEX).read_text(encoding='utf-8'))
        self.assertEqual(order(one), [f['file'] for f in samples.find(index, 'door', project='hollow')])
        self.assertNotEqual(order(one), order(two))

    def test_partial_matches_are_marked_in_text_and_json(self):
        done = self.cli('--find', 'heavy door')
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn('(holds only: door)', done.stdout)
        self.assertIn('(holds only: heavy)', done.stdout)
        self.assertIn("0 recordings match 'heavy door', and 13 more hold some of its words (marked)", done.stdout)
        data = json.loads(self.cli('--find', 'heavy door', '--json').stdout)
        self.assertEqual((data['matched'], data['files']), (0, []))           # as in 0.1.3: files and matched hold every word
        self.assertEqual(len(data['some_words']), 13)
        self.assertTrue(all(f['matched_words'] in (['door'], ['heavy']) for f in data['some_words']))
        data = json.loads(self.cli('--find', 'door', '--json').stdout)
        self.assertEqual((data['matched'], len(data['files']), data['some_words']), (12, 12, []))

    def test_a_full_search_reads_as_before(self):
        done = self.cli('--find', 'door')
        self.assertIn("12 recordings match 'door'", done.stdout)
        self.assertNotIn('holds only', done.stdout)


if __name__ == '__main__':
    unittest.main()
