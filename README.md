# anima-cpu

日本語 | [English](README.en.md)

GPUなしのCPU環境（Muse VMなど、空きメモリ約1.1GB）で Anima のイラストを生成するための手順とスクリプトです。

非公式のプロジェクトで、Anima の開発元（CircleStone Labs）や stable-diffusion.cpp とは関係ありません。

## 何ができるか

- stable-diffusion.cpp（sd-cli）+ 最小構成モデルで、CPUのみでAnimaのイラストを生成
- 実測（Muse VM、2026-12-13）。Muse は共有CPUのため、混み具合で約1.5倍変わる:

  | 設定 | CPUが空いているとき | 混んでいるとき |
  |---|---|---|
  | 512×512・4ステップ | 1分32秒 | 約2分25秒 |
  | 512×768・8ステップ | 約3分（キャッシュ有効時2分42秒） | 約7分（空きメモリ385MB時） |
  | 512×768・10ステップ | 5分7秒 | 未計測 |

  - キャラLoRAを使うと約1.3倍かかる。空きメモリが少ないとデコードが遅くなる
  - 測定値と設定の根拠は [docs/benchmarks.md](docs/benchmarks.md)（英語）
- sd-scripts形式のキャラLoRAを sd.cpp 形式に変換して適用可能（`tools/convert_lora.py`、手順は SKILL.md）

## 作例（Muse 実測、2026-12-13）

<img src="docs/images/muse_512x512_4step.png" width="384" alt="作例">

- 512×512・4ステップ・`--cfg-scale 1`・euler・`-t 2` で 149.9秒（サンプリング 122.6秒、デコード 24.4秒）。Muse の CPU が混んでいる時間帯の値。
- 同じ条件でキャラLoRA を使うと 198.1秒（サンプリング 168.0秒、デコード 24.6秒）で、約1.3倍かかった。
- 画像の画素は sd-cli が出力したまま（リサイズや補正などの加工なし）。PNG に埋め込まれる生成情報（プロンプトなど）だけを削除している。

## インストール

Linux x86_64 用。`curl` と `sha256sum`、zip 展開用に `unzip` か `python3` が必要。

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- `~/anima/` に sd-cli（`bin/`）とモデルを置く（保存先は環境変数 `ANIMA_HOME` で変更可）。合計約1.7GB。
- 全ファイルの SHA256 を照合する。何度実行してもよく、揃っているものは取り直さず、途中で切れたダウンロードは続きから取る。
- sd-cli は `libgomp.so.1` を使う。無い環境では install.sh が止まるので、`sudo apt install libgomp1` などで入れる。

### install.sh がすること

実行する前に中身を確認できるよう、動作をまとめておきます。

- **ダウンロード先（5か所）:** GitHub の stable-diffusion.cpp リリース（sd-cli の zip）、Hugging Face の3リポジトリ（モデル3つ）、GitHub の madebyollin/taehv（軽量VAE）。詳細は下の「構成」の表。
- **確認:** どのファイルも、置く前に install.sh に書かれた SHA256 と照合し、一致しなければ置かない。
- **書き込み先:** `~/anima/`（`ANIMA_HOME` で変更可）だけ。sudo は使わない。
- **実行するもの:** 展開した sd-cli を `--version` で1回起動して、動くことを確かめる。

## 生成のしかた

インストール後、手順は [skills/anima-cpu/SKILL.md](skills/anima-cpu/SKILL.md) にまとめてある（コマンド例、プロンプトの書き方、LoRA の変換）。Claude などのエージェントのスキルとしても使える形式。

## Muse で使うときの注意

- **インストール中と生成中は、Muse のチャットの返事が遅くなる。** Muse の VM は共有CPU（実効1.5コア相当）で、エージェント自身も同じ VM の CPU とメモリを使うため。インストールは数分、生成は1枚あたり約1.5〜7分かかるので、その間はチャットの応答が重くなることを見込んでおく。
- 生成は1枚ずつ、フォアグラウンドで行う（2つ同時に動かすとメモリ不足で強制終了される）。

## 構成（モデルは同梱しない）

モデル本体はこのリポジトリに入れない。install.sh が次の配布元から取得する（Anima Turbo と Qwen3 は第三者による GGUF 量子化版）。

| 保存名 | 中身 | 配布元 |
|---|---|---|
| `anima-q3.gguf` | Anima Turbo v1.1 Q3_K_M（約975MB） | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S（約366MB、テキストエンコーダ） | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae（243MB） | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1（22MB、軽量VAE。VAEデコード179秒→27秒） | madebyollin/taehv（GitHub） |
| `bin/` | stable-diffusion.cpp `master-1239-786ac39` の Linux x86_64 CPU版 | leejet/stable-diffusion.cpp |

## ライセンス

このリポジトリのファイル（スクリプトとドキュメント）は [MIT License](LICENSE)。適用されるのはこのリポジトリ内のファイルだけで、install.sh がダウンロードするモデルと stable-diffusion.cpp には、それぞれの配布元のライセンスが適用される。

Animaは CircleStone Labs Non-Commercial License。モデルと派生物（LoRA含む）は非商用目的のみ。`tools/convert_lora.py` で変換したLoRAも元のLoRAの派生物なので、同じく非商用のみ。生成画像（Outputs）自体は商用利用可とされている。詳細は公式モデルカードとLICENSEを確認すること。

## 状態

Muse の VM と WSL2（Ubuntu 24.04）で、インストール・生成・LoRA の変換と適用を確認済み（2026-12-13）。
