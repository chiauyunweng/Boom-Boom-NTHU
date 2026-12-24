"""產生大草坪音遊「我才是奶龍」的配樂 assets/bgm/nailong_rhythm.wav。

曲子和譜面都寫在 scenes/rhythm_game.py 的 SONG；改了 SONG 之後重新執行：
    uv run python tools/make_nailong_rhythm.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from scenes.rhythm_game import SONG_PATH, song_length, song_wav_bytes  # noqa: E402

if __name__ == "__main__":
    SONG_PATH.write_bytes(song_wav_bytes())
    print(f"已寫入 {SONG_PATH}（{song_length():.1f} 秒，{SONG_PATH.stat().st_size // 1024} KB）")
