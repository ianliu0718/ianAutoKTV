import contextlib
import json
import sys
import warnings


MODEL_NAMES = {'tiny', 'base', 'small', 'medium', 'large-v3'}


def _configure_stdio():
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        reconfigure = getattr(stream, 'reconfigure', None)
        if reconfigure:
            reconfigure(encoding='utf-8', errors='replace')


def _serialize_result(result):
    payload = result.to_dict()
    segments = []
    for segment in payload.get('segments', []):
        words = []
        for word in segment.get('words') or []:
            word_text = str(word.get('word', word.get('text', '')))
            if not word_text.strip():
                continue
            words.append({
                'text': word_text,
                'start': word.get('start'),
                'end': word.get('end'),
                'confidence': word.get('probability'),
            })
        probabilities = [
            word['confidence'] for word in words
            if isinstance(word['confidence'], (int, float))
        ]
        segments.append({
            'text': str(segment.get('text', '')).strip(),
            'start': segment.get('start'),
            'end': segment.get('end'),
            'confidence': sum(probabilities) / len(probabilities) if probabilities else None,
            'words': words,
        })
    return segments


def _run(command, payload):
    warnings.filterwarnings('ignore')
    with contextlib.redirect_stdout(sys.stderr), contextlib.redirect_stderr(sys.stderr):
        import stable_whisper
        if command == 'check':
            if not hasattr(stable_whisper, 'load_model'):
                raise RuntimeError('stable-ts 模組缺少 load_model API。')
            return {'success': True, 'message': 'stable-ts 已安裝，首次辨識時會下載所選 Whisper 模型。'}
        if not hasattr(stable_whisper, 'load_model'):
            raise RuntimeError('stable-ts 模組缺少 load_model API。')
        audio_path = payload.get('audio_path')
        model_name = payload.get('model', 'base')
        language = payload.get('language', 'zh')
        if not audio_path:
            raise ValueError('缺少音訊檔案路徑。')
        if model_name not in MODEL_NAMES:
            raise ValueError('不支援的 Whisper 模型。')
        model = stable_whisper.load_model(model_name, device='cpu')
        if command == 'transcribe':
            result = model.transcribe(
                audio_path,
                language=None if language == 'auto' else language,
                word_timestamps=True,
                verbose=None,
            )
        elif command == 'align':
            lyrics = payload.get('lyrics')
            if not isinstance(lyrics, str) or not lyrics.strip():
                raise ValueError('沒有提供要重新對時的歌詞。')
            result = model.align(
                audio_path,
                lyrics,
                language=language,
                original_split=True,
                verbose=None,
            )
        else:
            raise ValueError('不支援的字幕 AI 工作。')
    return {'success': True, 'segments': _serialize_result(result)}


def main():
    _configure_stdio()
    command = sys.argv[1] if len(sys.argv) > 1 else ''
    try:
        payload = json.load(sys.stdin) if command != 'check' else {}
        response = _run(command, payload)
    except Exception as error:
        response = {'success': False, 'error': str(error)}
        print(json.dumps(response, ensure_ascii=False))
        return 1
    print(json.dumps(response, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
