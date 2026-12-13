# anima-cpu（仮）

日本語 | [English](README.en.md)

GPUなしのCPU環境（Muse VMなど、空きメモリ約1.1GB）で Anima のイラストを生成するための、エージェント向け手順リポジトリ。

> エージェントへ：このリポジトリを渡されて画像生成を頼まれたら、`skills/anima-cpu/SKILL.md` を読んで手順に従ってください。

## 何ができるか

- stable-diffusion.cpp（sd-cli）+ 最小構成モデルで、CPUのみでAnimaのイラストを生成
- 実測（Muse VM、2026-12-13）。Muse は共有CPUのため、混み具合で約1.5倍変わる:

  | 設定 | CPUが空いているとき | 混んでいるとき |
  |---|---|---|
  | 512×512・4ステップ | 1分32秒 | 約2分25秒 |
  | 512×768・8ステップ | 約3分（キャッシュ有効時2分42秒） | 約7分（空きメモリ385MB時） |
  | 512×768・10ステップ | 5分7秒 | 未計測 |

  - 同じ条件で比べると、旧版の sd.cpp（`da52b0f`）と install.sh で固定した版（`master-1239-786ac39`）は同じ速さ（145.9秒 vs 144.6秒）
  - 空きメモリが少ないとデコードが遅くなる（512×512 で 25.7秒 → 47.2秒）
- sd-scripts形式のキャラLoRAを sd.cpp 形式に変換して適用可能（`tools/convert_lora.py`、手順は SKILL.md）

## インストール

Linux x86_64 用。`curl` と `sha256sum`、zip 展開用に `unzip` か `python3` が必要。

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- `~/anima/` に sd-cli（`bin/`）とモデルを置く（保存先は環境変数 `ANIMA_HOME` で変更可）。合計約1.7GB。
- 全ファイルの SHA256 を照合する。何度実行してもよく、揃っているものは取り直さず、途中で切れたダウンロードは続きから取る。
- sd-cli は `libgomp.so.1` を使う。無い環境では install.sh が止まるので、`sudo apt install libgomp1` などで入れる。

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

下書き。標準構成は上記のAnima Turbo Q3_K_M構成で確定（2026-12-13に4step蒸留LoRA sorryhyun/anima-turbo-4step のマージ版を実測したが品質NGで不採用・マージ品は削除済み）。
