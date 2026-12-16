# audio-mosaic(日本語)

曲のプールから 50 ms の断片を探索し、目標の曲を再構成するツールです。詳細は英語の [README](README.md) を参照してください。

動画: [YouTube](https://youtu.be/lTpaK-W3mgw)

## 使い方

Python 3.10 以上と [ffmpeg](https://ffmpeg.org/) が必要です(Windows は `winget install Gyan.FFmpeg`)。

```bash
git clone https://github.com/Darekorrre/audio-mosaic
cd audio-mosaic
python -m venv .venv
.venv\Scripts\activate           # macOS / Linux: source .venv/bin/activate
pip install numpy
python demo/fetch.py             # パブリックドメイン / CC0 の録音(約 115 MB)
python audio_mosaic.py demo/audio/target.ogg demo/audio/library -o demo/out --duration 20
```

`demo/out/` に再構成した音が出力されます。出力例は [demo/samples](demo/samples/) にあります。

動画にする場合は `pip install pillow` の後に `python make_video.py demo/out --sources demo/sources.json` を実行します。

## 補足

- 動画は、曲を 23 区間に分け、区間ごとに選んだ 12 曲から探索して作成しました。このリポジトリのスクリプトは、全曲から探索する汎用版です。
- `--mode target` は目標の曲の位相を使うため、出力は元の曲にかなり近くなります。公開すると、元の曲の権利者の Content ID に一致することがあります。
- 動画で使ったツールをそのまま公開しています。コードの大部分は [Claude](https://claude.com/claude-code) で書きました。Issue と PR は歓迎します。個人の片手間の物なので、返信は遅くなることがあります。
- 動画などで使った場合は、このリポジトリか動画へのリンクをいただけるとうれしいです。

## ライセンス

[MIT](LICENSE)。デモの音源はパブリックドメイン / CC0 です。
