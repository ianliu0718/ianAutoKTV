import json
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

import main
from subtitle_worker import worker as subtitle_worker


class SubtitleAiTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.original_songs_dir = main.SONGS_DIR
        self.original_subtitle_ai_state_file = main.SUBTITLE_AI_STATE_FILE
        main.SONGS_DIR = self.temporary_directory.name
        main.SUBTITLE_AI_STATE_FILE = os.path.join(self.temporary_directory.name, '.subtitle-ai-state.json')
        self.song_filename = '字幕測試-歌手-國-0001-ian.mp4'
        with open(os.path.join(main.SONGS_DIR, self.song_filename), 'wb') as song_file:
            song_file.write(b'media')
        self.client = main.app.test_client()

    def tearDown(self):
        main.SONGS_DIR = self.original_songs_dir
        main.SUBTITLE_AI_STATE_FILE = self.original_subtitle_ai_state_file
        self.temporary_directory.cleanup()

    @patch.object(main.socketio, 'emit')
    def test_saves_and_reloads_word_timings_and_confidence(self, _emit):
        cues = [{
            'text': '愛你',
            'start': 0,
            'end': 1,
            'confidence': 0.88,
            'words': [
                {'text': '愛', 'start': 0.1, 'end': 0.5, 'confidence': 0.91},
                {'text': '你', 'start': 0.5, 'end': 0.9, 'confidence': 0.85},
            ],
        }]

        response = self.client.post(
            '/api/subtitles/manual',
            json={'song': self.song_filename, 'cues': cues},
        )

        self.assertEqual(response.status_code, 200)
        subtitle_path = os.path.join(
            main.SONGS_DIR,
            os.path.splitext(self.song_filename)[0] + '.vtt',
        )
        with open(subtitle_path, encoding='utf-8') as subtitle_file:
            saved_vtt = subtitle_file.read()
        self.assertIn('KTVAI:', saved_vtt)
        self.assertIn('<00:00:00.500>你', saved_vtt)

        response = self.client.get('/api/subtitles/manual', query_string={'song': self.song_filename})
        payload = json.loads(response.data)
        self.assertTrue(payload['success'])
        self.assertEqual(payload['cues'][0]['text'], '愛你')
        self.assertEqual(payload['cues'][0]['confidence'], 0.88)
        self.assertEqual(payload['cues'][0]['words'], cues[0]['words'])

    def test_manual_save_rejects_out_of_range_word_confidence(self):
        response = self.client.post('/api/subtitles/manual', json={
            'song': self.song_filename,
            'cues': [{
                'text': '愛你',
                'start': 0,
                'end': 1,
                'words': [{'text': '愛你', 'start': 0, 'end': 1, 'confidence': 1.2}],
            }],
        })

        self.assertEqual(response.status_code, 400)
        self.assertIn('信心分數', json.loads(response.data)['error'])

    def test_normalize_ai_segments_clamps_minor_word_boundary_drift(self):
        segments = [
            {'text': '第一段', 'start': 0, 'end': 1, 'words': []},
            {'text': '第二段', 'start': 1, 'end': 2, 'words': []},
            {
                'text': '第三段',
                'start': 2,
                'end': 3,
                'words': [
                    {'text': '第', 'start': 1.98, 'end': 2.4},
                    {'text': '三', 'start': 2.4, 'end': 3.04},
                ],
            },
        ]

        normalized = main._normalize_subtitle_ai_segments(segments)

        self.assertEqual(normalized[2]['words'][0]['start'], 2)
        self.assertEqual(normalized[2]['words'][1]['end'], 3)

    def test_normalize_ai_segments_keeps_lyrics_when_a_word_has_zero_duration(self):
        segments = [{
            'text': '我看你',
            'start': 24.86,
            'end': 27.08,
            'words': [
                {'text': '我', 'start': 24.86, 'end': 26.36},
                {'text': '看', 'start': 26.36, 'end': 27.08},
                {'text': '你', 'start': 27.08, 'end': 27.08},
            ],
        }]

        normalized = main._normalize_subtitle_ai_segments(segments)

        self.assertEqual(normalized[0]['text'], '我看你')
        self.assertEqual([word['text'] for word in normalized[0]['words']], ['我', '看'])

    def test_normalize_alignment_marks_invalid_segments_without_dropping_valid_lines(self):
        segments = [
            {'text': '第一行', 'start': 1, 'end': 2, 'words': []},
            {'text': '第二行', 'start': 2, 'end': 2, 'words': []},
            {'text': '第三行', 'start': 3, 'end': 4, 'words': []},
        ]

        normalized = main._normalize_subtitle_ai_segments(segments, allow_unaligned=True)

        self.assertTrue(normalized[0]['aligned'])
        self.assertFalse(normalized[1]['aligned'])
        self.assertIsNone(normalized[1]['start'])
        self.assertTrue(normalized[2]['aligned'])

    def test_normalize_ai_segments_rejects_large_word_boundary_drift(self):
        segments = [
            {'text': '第一段', 'start': 0, 'end': 1, 'words': []},
            {'text': '第二段', 'start': 1, 'end': 2, 'words': []},
            {
                'text': '第三段',
                'start': 2,
                'end': 3,
                'words': [{'text': '字', 'start': 1.8, 'end': 3}],
            },
        ]

        with self.assertRaisesRegex(ValueError, '第 3 段逐字時間超出歌詞範圍'):
            main._normalize_subtitle_ai_segments(segments)

    @patch.object(main, '_run_subtitle_ai_for_song')
    def test_align_returns_corrected_lyrics_with_word_metadata(self, run_ai):
        run_ai.return_value = [{
            'text': '錯誤辨識',
            'start': 2.0,
            'end': 3.0,
            'confidence': 0.82,
            'words': [{'text': '正確歌詞', 'start': 2.1, 'end': 2.9, 'confidence': 0.82}],
        }]

        with patch.object(main, '_subtitle_ai_python_ready', return_value=True), \
                patch.object(main, '_load_subtitle_ai_state', return_value={'enabled': True, 'install_status': 'ready', 'message': ''}):
            response = self.client.post('/api/subtitles/ai/align', json={
                'song': self.song_filename,
                'model': 'base',
                'language': 'zh',
                'lyrics': ['使用者校正後的歌詞'],
            })

        self.assertEqual(response.status_code, 200)
        payload = json.loads(response.data)
        self.assertEqual(payload['segments'][0]['text'], '使用者校正後的歌詞')
        self.assertEqual(payload['segments'][0]['confidence'], 0.82)
        self.assertTrue(payload['segments'][0]['aligned'])
        run_ai.assert_called_once()

    @patch.object(main, '_run_subtitle_ai_for_song')
    def test_align_keeps_unaligned_lines_identifiable_in_partial_results(self, run_ai):
        run_ai.return_value = [
            {'text': '第一行', 'start': 1.0, 'end': 2.0, 'words': [], 'aligned': True},
            {'text': '第二行', 'start': None, 'end': None, 'words': [], 'aligned': False},
            {'text': '第三行', 'start': 3.0, 'end': 4.0, 'words': [], 'aligned': True},
        ]

        with patch.object(main, '_subtitle_ai_python_ready', return_value=True), \
                patch.object(main, '_load_subtitle_ai_state', return_value={'enabled': True, 'install_status': 'ready', 'message': ''}):
            response = self.client.post('/api/subtitles/ai/align', json={
                'song': self.song_filename,
                'model': 'base',
                'language': 'zh',
                'lyrics': ['使用者歌詞一', '使用者歌詞二', '使用者歌詞三'],
            })

        payload = json.loads(response.data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual([segment['text'] for segment in payload['segments']], [
            '使用者歌詞一',
            '使用者歌詞二',
            '使用者歌詞三',
        ])
        self.assertEqual([segment['aligned'] for segment in payload['segments']], [True, False, True])

    @patch.object(main, '_run_subtitle_ai_for_song')
    def test_transcribe_returns_recognized_segments(self, run_ai):
        run_ai.return_value = [{
            'text': '辨識歌詞',
            'start': 1.0,
            'end': 2.0,
            'confidence': 0.9,
            'words': [],
        }]

        with patch.object(main, '_subtitle_ai_python_ready', return_value=True), \
                patch.object(main, '_load_subtitle_ai_state', return_value={'enabled': True, 'install_status': 'ready', 'message': ''}):
            response = self.client.post('/api/subtitles/ai/transcribe', json={
                'song': self.song_filename,
                'model': 'base',
                'language': 'zh',
            })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.data)['segments'][0]['text'], '辨識歌詞')

    def test_alignment_requires_nonblank_lines(self):
        with patch.object(main, '_subtitle_ai_python_ready', return_value=True), \
                patch.object(main, '_load_subtitle_ai_state', return_value={'enabled': True, 'install_status': 'ready', 'message': ''}):
            response = self.client.post('/api/subtitles/ai/align', json={
                'song': self.song_filename,
                'lyrics': ['第一行', ''],
            })

        self.assertEqual(response.status_code, 400)
        self.assertIn('不可空白', json.loads(response.data)['error'])

    @patch.object(main, '_has_separated_vocal_track', return_value=True)
    @patch.object(main.subprocess, 'run')
    @patch.object(main, 'get_ffmpeg_location')
    def test_audio_extraction_prefers_the_tagged_vocal_channel(
        self, ffmpeg_location, run, _separated_vocal,
    ):
        ffmpeg_directory = os.path.join(self.temporary_directory.name, 'ffmpeg')
        os.makedirs(ffmpeg_directory)
        open(os.path.join(ffmpeg_directory, 'ffmpeg.exe'), 'wb').close()
        ffmpeg_location.return_value = ffmpeg_directory

        def create_output(command, **_kwargs):
            with open(command[-1], 'wb') as audio_file:
                audio_file.write(b'wav')
            return main.subprocess.CompletedProcess(command, 0, '', '')

        run.side_effect = create_output
        output_path = os.path.join(self.temporary_directory.name, 'vocal.wav')
        main._extract_subtitle_audio(
            os.path.join(main.SONGS_DIR, self.song_filename),
            output_path,
        )

        self.assertIn('pan=mono|c0=c2', run.call_args.args[0])

    def test_legacy_vtt_still_parses_without_ai_metadata(self):
        cues = main.parse_vtt_cues(
            'WEBVTT\n\n00:00:01.000 --> 00:00:02.000\n一般歌詞\n',
        )

        self.assertEqual(cues, [{'start': 1.0, 'end': 2.0, 'text': '一般歌詞'}])

    def test_admin_page_renders_unified_subtitle_ai_control(self):
        response = self.client.get('/admin')
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn('btn_subtitle_ai_run', page)
        self.assertIn('onclick="runManualSubtitleAi()"', page)
        self.assertNotIn('btn_subtitle_ai_transcribe', page)
        self.assertNotIn('btn_subtitle_ai_align', page)
        self.assertIn('btn_subtitle_ai_open', page)
        self.assertIn('subtitle_ai_open_reason', page)
        self.assertIn('subtitle_ai_align_status', page)
        self.assertLess(page.index('subtitle_ai_align_status'), page.index('btn_subtitle_ai_run'))

    def test_ai_status_reports_missing_optional_environment(self):
        with patch.object(main, 'SUBTITLE_AI_PYTHON', os.path.join(self.temporary_directory.name, 'missing-python.exe')):
            response = self.client.get('/api/subtitles/ai/status')

        payload = json.loads(response.data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload['ready'])
        self.assertIn('安裝字幕 AI', payload['message'])

    def test_ai_status_keeps_installed_enabled_state_when_worker_check_has_no_result(self):
        with patch.object(main, '_subtitle_ai_python_ready', return_value=True), \
                patch.object(main, '_load_subtitle_ai_state', return_value={
                    'enabled': True,
                    'install_status': 'ready',
                    'message': '字幕 AI 已安裝並開啟。',
                }), \
                patch.object(main, '_run_subtitle_ai_worker', side_effect=RuntimeError('temporary worker failure')):
            response = self.client.get('/api/subtitles/ai/status')

        payload = json.loads(response.data)
        self.assertEqual(response.status_code, 200)
        self.assertTrue(payload['ready'])
        self.assertTrue(payload['enabled'])
        self.assertEqual(payload['install_status'], 'ready')

    def test_run_worker_accepts_pure_json_response(self):
        completed = main.subprocess.CompletedProcess(
            args=['worker'],
            returncode=0,
            stdout='{"success": true, "segments": []}',
            stderr='',
        )
        with patch.object(main, '_subtitle_ai_python_ready', return_value=True), \
                patch.object(main.os.path, 'isfile', return_value=True), \
                patch.object(main.subprocess, 'run', return_value=completed):
            response = main._run_subtitle_ai_worker('transcribe')

        self.assertTrue(response['success'])
        self.assertEqual(response['segments'], [])

    def test_worker_configures_utf8_streams_for_unicode_json(self):
        streams = [Mock(), Mock(), Mock()]
        with patch.object(subtitle_worker.sys, 'stdin', streams[0]), \
                patch.object(subtitle_worker.sys, 'stdout', streams[1]), \
                patch.object(subtitle_worker.sys, 'stderr', streams[2]):
            subtitle_worker._configure_stdio()

        for stream in streams:
            stream.reconfigure.assert_called_once_with(encoding='utf-8', errors='replace')

    def test_run_worker_recovers_json_after_warning_text(self):
        completed = main.subprocess.CompletedProcess(
            args=['worker'],
            returncode=0,
            stdout='warning text\n{"success": true, "segments": [{"text": "歌詞"}]}',
            stderr='',
        )
        with patch.object(main, '_subtitle_ai_python_ready', return_value=True), \
                patch.object(main.os.path, 'isfile', return_value=True), \
                patch.object(main.subprocess, 'run', return_value=completed):
            response = main._run_subtitle_ai_worker('transcribe')

        self.assertTrue(response['success'])
        self.assertEqual(response['segments'][0]['text'], '歌詞')

    def test_ai_open_requires_installed_environment(self):
        with patch.object(main, '_subtitle_ai_python_ready', return_value=False):
            response = self.client.post(
                '/api/subtitles/ai/open',
                json={'enabled': True},
                environ_overrides={'REMOTE_ADDR': '127.0.0.1'},
            )

        payload = json.loads(response.data)
        self.assertEqual(response.status_code, 400)
        self.assertIn('請先完成', payload['error'])

    def test_ai_open_and_close_persist_state(self):
        with patch.object(main, '_subtitle_ai_python_ready', return_value=True):
            open_response = self.client.post(
                '/api/subtitles/ai/open',
                json={'enabled': True},
                environ_overrides={'REMOTE_ADDR': '127.0.0.1'},
            )
            close_response = self.client.post(
                '/api/subtitles/ai/open',
                json={'enabled': False},
                environ_overrides={'REMOTE_ADDR': '127.0.0.1'},
            )

        self.assertTrue(json.loads(open_response.data)['enabled'])
        self.assertFalse(json.loads(close_response.data)['enabled'])

    def test_external_vtt_inline_timestamps_are_available_as_word_timings(self):
        cues = main.parse_vtt_cues(
            'WEBVTT\n\n00:00:01.000 --> 00:00:03.000\n'
            'But<00:00:01.500> when<00:00:02.000> home\n',
        )

        self.assertEqual(cues[0]['text'], 'But when home')
        self.assertEqual(
            [(word['text'], word['start'], word['end']) for word in cues[0]['words']],
            [('But', 1.0, 1.5), ('when', 1.5, 2.0), ('home', 2.0, 3.0)],
        )


if __name__ == '__main__':
    unittest.main()
