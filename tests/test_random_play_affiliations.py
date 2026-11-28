import os
import tempfile
import unittest
from unittest.mock import patch

import main


class RandomPlayAffiliationTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.original_song_dir = main.SONGS_DIR
        self.original_playlist_queue = main.playlist_queue
        self.original_random_play_enabled = main.random_play_enabled
        self.original_random_play_explicitly_enabled = main.random_play_explicitly_enabled
        self.original_random_play_categories = main.random_play_categories
        main.SONGS_DIR = self.temporary_directory.name
        main.playlist_queue = []
        main.random_play_enabled = True
        main.random_play_explicitly_enabled = True
        main.random_play_categories = set()

    def tearDown(self):
        main.SONGS_DIR = self.original_song_dir
        main.playlist_queue = self.original_playlist_queue
        main.random_play_enabled = self.original_random_play_enabled
        main.random_play_explicitly_enabled = self.original_random_play_explicitly_enabled
        main.random_play_categories = self.original_random_play_categories
        self.temporary_directory.cleanup()

    def _create_songs(self):
        filenames = [
            '歌曲甲-歌手-國-0001-ian.mp4',
            '歌曲乙-歌手-國-0002-昕.mp4',
            '歌曲丙-歌手-國-0003.mp4',
        ]
        for filename in filenames:
            with open(os.path.join(main.SONGS_DIR, filename), 'wb') as song_file:
                song_file.write(b'media')
        return filenames

    def _start_random_song(self, expected_candidates):
        with patch.object(main, 'can_start_random_song', return_value=True), \
                patch.object(main, 'random') as random_module, \
                patch.object(main, '_room_drive_download_dir', return_value=None), \
                patch.object(main, '_qnap_shared_download_dir', return_value=None), \
                patch.object(main, '_record_song_play_start'), \
                patch.object(main, '_play_video_payload', return_value={}), \
                patch.object(main, 'broadcast_current_song'), \
                patch.object(main, 'emit') as emit:
            random_module.choice.side_effect = lambda candidates: candidates[0]
            started = main.start_random_song()

        self.assertEqual(started, bool(expected_candidates))
        if expected_candidates:
            self.assertIn(main.playlist_queue[-1], expected_candidates)
            self.assertCountEqual(random_module.choice.call_args.args[0], expected_candidates)
        else:
            emit.assert_not_called()

    def test_selects_songs_from_any_selected_affiliation(self):
        filenames = self._create_songs()
        main.random_play_categories = {'ian', '昕'}

        self._start_random_song(filenames[:2])

    def test_empty_selection_keeps_all_songs_eligible(self):
        filenames = self._create_songs()

        self._start_random_song(filenames)

    def test_no_matching_affiliation_does_not_play_another_category(self):
        self._create_songs()
        main.random_play_categories = {'不存在的歸屬'}

        self._start_random_song([])

    def test_affiliation_parser_matches_unmarked_song_category(self):
        self.assertEqual(main._song_affiliation('歌名-歌手-國-0001-ian-昕.mp4'), 'ian-昕')
        self.assertEqual(main._song_affiliation('歌名-歌手-國-0002.mp4'), '未標記')

    def test_category_setting_is_broadcast_to_remote_clients(self):
        with patch.object(main, 'IANAUTOKTV_CLOUD_MODE', False), \
                patch.object(main, 'can_start_random_song', return_value=False), \
                patch.object(main, 'emit') as emit:
            main.handle_random_play_categories({'categories': ['ian', '昕']})

        self.assertEqual(main.random_play_categories, {'ian', '昕'})
        emit.assert_called_once_with(
            'random_play_categories',
            {'categories': ['ian', '昕']},
            broadcast=True,
        )

    def test_lan_remote_settings_render_the_random_affiliation_selector(self):
        with patch.object(main, 'IANAUTOKTV_CLOUD_MODE', False):
            response = main.app.test_client().get('/remote')

        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)
        group_start = html.index('<div class="random-play-setting-group">')
        next_setting = html.index('id="screen-wake-lock"', group_start)
        random_toggle = html.index('id="random-play"', group_start, next_setting)
        affiliation_filter = html.index('id="random-play-affiliation-filter"', group_start, next_setting)
        self.assertLess(group_start, random_toggle)
        self.assertLess(random_toggle, affiliation_filter)
        self.assertNotIn('隨機播放歸屬（未選擇代表全部）', html)
        self.assertIn('id="random-play-affiliation-filter"', html)
        self.assertIn('id="random-play-affiliation-options"', html)
        self.assertIn('#random-play-affiliation-options {\n            position: fixed;', html)
        self.assertIn('function positionRandomPlayAffiliationOptions()', html)
        response.close()


if __name__ == '__main__':
    unittest.main()
