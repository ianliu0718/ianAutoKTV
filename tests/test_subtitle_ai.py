import json
import os
import tempfile
import unittest
from unittest.mock import patch

import main


class SubtitleAiTests(unittest.TestCase):
    def setUp(self):
        self.temporary_directory = tempfile.TemporaryDirectory()
        self.original_songs_dir = main.SONGS_DIR
        main.SONGS_DIR = self.temporary_directory.name
        self.song_filename = '字幕測試-歌手-國-0001-ian.mp4'
        with open(os.path.join(main.SONGS_DIR, self.song_filename), 'wb') as song_file:
            song_file.write(b'media')
        self.client = main.app.test_client()

    def tearDown(self):
        main.SONGS_DIR = self.original_songs_dir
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

    @patch.object(main, '_run_subtitle_ai_for_song')
    def test_align_returns_corrected_lyrics_with_word_metadata(self, run_ai):
        run_ai.return_value = [{
            'text': '錯誤辨識',
            'start': 2.0,
            'end': 3.0,
            'confidence': 0.82,
            'words': [{'text': '正確歌詞', 'start': 2.1, 'end': 2.9, 'confidence': 0.82}],
        }]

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
        run_ai.assert_called_once()

    @patch.object(main, '_run_subtitle_ai_for_song')
    def test_transcribe_returns_recognized_segments(self, run_ai):
        run_ai.return_value = [{
            'text': '辨識歌詞',
            'start': 1.0,
            'end': 2.0,
            'confidence': 0.9,
            'words': [],
        }]

        response = self.client.post('/api/subtitles/ai/transcribe', json={
            'song': self.song_filename,
            'model': 'base',
            'language': 'zh',
        })

        self.assertEqual(response.status_code, 200)
        self.assertEqual(json.loads(response.data)['segments'][0]['text'], '辨識歌詞')

    def test_alignment_requires_nonblank_lines(self):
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

    def test_admin_page_renders_whisper_controls(self):
        response = self.client.get('/admin')
        page = response.get_data(as_text=True)

        self.assertEqual(response.status_code, 200)
        self.assertIn('btn_subtitle_ai_transcribe', page)
        self.assertIn('btn_subtitle_ai_align', page)

    def test_ai_status_reports_missing_optional_environment(self):
        with patch.object(main, 'SUBTITLE_AI_PYTHON', os.path.join(self.temporary_directory.name, 'missing-python.exe')):
            response = self.client.get('/api/subtitles/ai/status')

        payload = json.loads(response.data)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(payload['ready'])
        self.assertIn('setup_subtitle_ai.ps1', payload['message'])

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
