# anima-cpu

日本語 | [English](README.en.md)

**バージョン: v1.1**（[変更履歴](#変更履歴)。モデルの Anima Turbo v1.1 とは別の番号）

GPUなしのCPU環境（Muse VMなど、空きメモリ約1.1GB）で Anima のイラストを生成するための手順とスクリプトです。

非公式のプロジェクトで、Anima の開発元（CircleStone Labs）、stable-diffusion.cpp、SnapRef とは関係ありません。

## 何ができるか

- stable-diffusion.cpp（sd-cli）+ 最小構成モデルで、CPUのみでAnimaのイラストを生成
- Muse VM での実測（2026-12-23、今の Q4 モデル、各1回）。Muse は共有CPUのため、混み具合で2倍近く変わる:

  | 設定 | CPUが空いているとき | 混んでいるとき |
  |---|---|---|
  | 512×512・4ステップ | 1分24秒 | 未計測 |
  | 512×512・キャラLoRAあり | 未計測 | 2分38秒 |
  | 832×1216・二段階生成 | 2分45秒 | 5分10秒 |
  | 512×512・参照画像あり（SnapRef）、1枚目 | 未計測 | 3分15秒〜3分28秒 |
  | 512×512・参照画像あり（SnapRef）、同じ参照画像の2枚目 | 未計測 | 2分38秒 |

  空いているときの値は1つ前の sd-cli（anima-lowmem-4）、混んでいるときの値は今の sd-cli（anima-lowmem-5）で計測。
  - キャラLoRAを使うと以前は約1.3倍かかった。今の sd-cli では上乗せがほぼなくなった（WSL2で計測。Muse では上乗せ分を比べていない）。空きメモリが少ないとデコードが遅くなる
  - 832×1216 などの大きい画像は、半分のサイズで描いてから拡大して仕上げる二段階生成で、時間が約4割になる（Muse の実測で 約7分 → 2分45秒）。同じシードでも構図は変わる
  - 測定値と設定の根拠は [docs/benchmarks.md](docs/benchmarks.md)（英語）
- sd-scripts形式のキャラLoRAを sd.cpp 形式に変換して適用可能（`tools/convert_lora.py`、手順は SKILL.md）
- **LoRAなしで、参照画像1枚からキャラを再現**（[SnapRef](https://github.com/ArcAnima/SnapRef) v3 を sd.cpp に移植。`-r 画像 --snapref snapref_v3.safetensors`）。同じ参照画像の2枚目からは、保存した解析結果を使うので短くなる（Muse の実測で 3分15秒 → 2分38秒）

## Q3 から Q4 への変更（WSL2 実測、2026-12-22）

**この節の Q4 の数値は、自作の Q4（1316MB）で測ったもの。** install.sh が取得するのは公開版の Q4_K_M（1384MB）で、圧縮のしかたが違い、この表の項目は未計測（Muse での時間は上の表）。

| | 以前（Q3） | 今（Q4＋低メモリ版 sd-cli） |
|---|---|---|
| 圧縮前のモデルとの近さ（PSNR、6プロンプト平均） | 12.3 dB | 16.7 dB |
| 最大メモリ | 1876 MiB | 約 1140 MiB（描画中。画像への変換中は約 720 MiB） |
| サンプリング（メモリ上限 1000 MB / 800 MB） | 83.7秒 / 84.7秒 | 86.6秒 / 84.4秒 |

- モデルは約290MB大きいが（公開版は約360MB）、1回で済む計算の重みを先に手放し、空きメモリに入らない分だけをディスクから流し読みするので、描画のメモリと時間はほぼ変わらない。
- 最後に画像へ変換する処理は、捨てるフレームの計算を省いて約3割短くなった（WSL2で 7.8秒 → 5.4秒）。出力画像は変わらない。
- 腕や手の破綻は残る。圧縮前のモデルでも出る。
- 画像の画素は sd-cli が出力したまま。PNG に埋め込まれる生成情報だけを削除している。

## 作例（以前の Q3、Muse 実測、2026-12-13）

<img src="docs/images/muse_512x512_4step.png" width="384" alt="作例">

- 512×512・4ステップ・`--cfg-scale 1`・euler・`-t 2` で 149.9秒（サンプリング 122.6秒、デコード 24.4秒）。Muse の CPU が混んでいる時間帯の値。
- 同じ条件でキャラLoRA を使うと 198.1秒（サンプリング 168.0秒、デコード 24.6秒）で、約1.3倍かかった。
- 画像の画素は sd-cli が出力したまま（リサイズや補正などの加工なし）。PNG に埋め込まれる生成情報（プロンプトなど）だけを削除している。

## 参照画像からキャラを再現（SnapRef、以前の Q3、WSL2 実測、2026-12-17）

<img src="docs/images/snapref_reference.png" width="256" alt="参照画像"> <img src="docs/images/wsl_snapref_512x512_4step.png" width="256" alt="SnapRefあり"> <img src="docs/images/wsl_nosnapref_512x512_4step.png" width="256" alt="SnapRefなし">

左から、参照画像・SnapRefあり・SnapRefなし（同じプロンプトとシード）。プロンプトには髪・目・服を書かず、シーンだけ（`1girl, solo, upper body, sitting at a cafe table, holding a coffee cup, ...`）。

- 512×512・4ステップ・`--cfg-scale 1`・euler・`-t 2`（Intel Core i3-12100F、WSL2）で、SnapRefなし78.7秒 → あり115.6秒（参照画像の処理23.9秒を含む）。
- 参照画像は sd-cli が約512×512（0.25メガピクセル、縦横比維持、拡大はしない）に縮小して使う。
- 実装は ComfyUI の公式 SnapRef ノードと同じ結果になることを確認済み（同じモデル・シードで、ComfyUI と sd.cpp の差は SnapRef なしのときと同程度、PSNR 35.1 dB）。詳細は [docs/benchmarks.md](docs/benchmarks.md)。
- 生成画像の画素は sd-cli が出力したまま。PNG に埋め込まれる生成情報だけを削除している。

## インストール

Linux x86_64 用。`curl` と `sha256sum`、zip 展開用に `unzip` か `python3` が必要。

```sh
git clone --depth 1 https://github.com/sepiablue-ai/anima-cpu ~/anima-cpu
bash ~/anima-cpu/install.sh
```

- `~/anima/` に sd-cli（`bin-lowmem/`）とモデルを置く（保存先は環境変数 `ANIMA_HOME` で変更可）。合計約2GB。以前の `bin/`・`bin-snapref/`・`anima-q3.gguf` には触らない。
- リポジトリの `assets/` にファイルがあれば、ダウンロードせずにそれを使う（SHA256 は同じように照合する）。
- 全ファイルの SHA256 を照合する。何度実行してもよく、揃っているものは取り直さず、途中で切れたダウンロードは続きから取る。
- sd-cli は `libgomp.so.1` を使う。無い環境では install.sh が止まるので、`sudo apt install libgomp1` などで入れる。
- 参照画像からキャラを描く（SnapRef）ときは `bash ~/anima-cpu/install.sh --snapref` を一度実行する。SnapRef v3 のアダプタ（764MB）を追加で取得する。`--snapref` を付けなければ何も追加されず、これまでと同じ。

### install.sh がすること

実行する前に中身を確認できるよう、動作をまとめておきます。

- **ダウンロード先（5か所）:** sd.cpp の fork のリリース（sd-cli の zip）、Hugging Face の3リポジトリ（Q4 モデル、テキストエンコーダ、VAE）、GitHub の madebyollin/taehv（軽量VAE）。`--snapref` のときは Hugging Face の SnapRef v3 も。詳細は下の「構成」の表。
- **確認:** どのファイルも、置く前に install.sh に書かれた SHA256 と照合し、一致しなければ置かない。
- **書き込み先:** `~/anima/`（`ANIMA_HOME` で変更可）だけ。sudo は使わない。
- **実行するもの:** 展開した sd-cli を `--version` で1回起動して、動くことを確かめる。

## 生成のしかた

インストール後、手順は [skills/anima-cpu/SKILL.md](skills/anima-cpu/SKILL.md) にまとめてある（コマンド例、LoRA の変換）。Claude などのエージェントのスキルとしても使える形式。

## Muse で使うときの注意

- **インストール中と生成中は、Muse のチャットの返事が遅くなる。** Muse の VM は共有CPU（実効1.5コア相当）で、エージェント自身も同じ VM の CPU とメモリを使うため。インストールは数分、生成は1枚あたり約1.5〜7分かかるので、その間はチャットの応答が重くなることを見込んでおく。
- 生成は1枚ずつ、フォアグラウンドで行う（2つ同時に動かすとメモリ不足で強制終了される）。

## 構成（モデルは同梱しない）

モデル本体はこのリポジトリに入れない。install.sh が次の配布元から取得する（Anima と Qwen3 は第三者による GGUF 量子化版）。

| 保存名 | 中身 | 配布元 |
|---|---|---|
| `anima-q4.gguf` | Anima Turbo v1.1 の Q4_K_M（約1.4GB） | vanes430/Anima-Turbo-V1.1-GGUF |
| `qwen3-q4.gguf` | Qwen3-0.6B-Base Q4_K_S（約366MB、テキストエンコーダ） | mradermacher/Qwen3-0.6B-Base-GGUF |
| `vae.safetensors` | qwen_image_vae（243MB） | Comfy-Org/Qwen-Image |
| `taew.safetensors` | TAEHV taew2_1（22MB、軽量VAE。VAEデコード179秒→27秒） | madebyollin/taehv（GitHub） |
| `snapref_v3.safetensors` | SnapRef v3 アダプタ（764MB、`--snapref` のときだけ） | 0ppxnhximxr/snapref-v3 |
| `bin-lowmem/` | stable-diffusion.cpp `master-1239-786ac39` に SnapRef と低メモリ化を加えた Linux x86_64 CPU版（下記） | sepiablue-ai/stable-diffusion.cpp（fork） |

### bin-lowmem/ の sd-cli について

SnapRef を移植した [sepiablue-ai/stable-diffusion.cpp](https://github.com/sepiablue-ai/stable-diffusion.cpp/tree/anima-snapref)（ブランチ `anima-snapref`、c449be7）に、[patches/anima_lowmem.patch](patches/anima_lowmem.patch)（低メモリ化）と [patches/tae_skip_frames.patch](patches/tae_skip_frames.patch)（画像への変換の無駄を省く）、[patches/modulate_simd.patch](patches/modulate_simd.patch) と [patches/ggml_attention.patch](patches/ggml_attention.patch)（計算の無駄を省く。後者は `ggml` フォルダで当てる）、[patches/snapref_cache.patch](patches/snapref_cache.patch)（SnapRef の解析結果を保存して使い回す。最後に当てる）を当て、公式の Linux リリースと同じ CMake 設定に `GGML_LLAMAFILE=ON` を加えてビルドしたもの（LoRA の計算とデコードが速くなる。小数の丸め順が変わるので、以前のビルドと画像がごくわずかに違う）。どのパッチも画像を変えない（SnapRef を使うときだけ、丸めの違いでごくわずかに変わる）。`SD_ANIMA_LOWMEM=0` で低メモリ化を切り、`SD_ANIMA_RAM_MB=N` で重みに使うメモリを指定できる（既定は空きメモリ − 300MB）。SnapRef を使うときの最大メモリは、参照画像ごとの1枚目が 2034 MiB、2枚目から 1389 MiB（512×512、WSL2）。

## ライセンス

このリポジトリのファイル（スクリプトとドキュメント）は [MIT License](LICENSE)。適用されるのはこのリポジトリ内のファイルだけで、install.sh がダウンロードするモデルと stable-diffusion.cpp には、それぞれの配布元のライセンスが適用される。

`bin-lowmem/` の sd-cli は stable-diffusion.cpp（MIT License）の fork で、SnapRef のコード（Apache-2.0）を移植した部分を含む。ライセンス表記は fork と zip に同梱。SnapRef v3 のアダプタは Anima と同じ CircleStone Labs Non-Commercial License。

`anima-q4.gguf` は Anima Turbo v1.1 を第三者が量子化した改変版で、公式の製品ではない。

Animaは CircleStone Labs Non-Commercial License。モデルと派生物（LoRA含む）は非商用目的のみ。`tools/convert_lora.py` で変換したLoRAも元のLoRAの派生物なので、同じく非商用のみ。生成画像（Outputs）自体は商用利用可とされている。詳細は公式モデルカードとLICENSEを確認すること。

## 状態

- **Muse の VM（2026-12-23、公開版の Q4_K_M）:** 512×512、832×1216 の二段階生成、キャラLoRA、SnapRef（解析結果の保存と読み込み）を確認済み。
- **WSL2（Ubuntu 24.04）:** 同じものを Anima base の Q4 で確認済み。

## 変更履歴

### v1.1（2026-12-23）

- モデルを Q3 から Q4 に変更
- 空きメモリに合わせて動く低メモリ版の sd-cli に変更
- 描画、デコード、LoRA の計算を高速化
- 832×1216 などの大きい画像を短い時間で描く二段階生成の手順を追加
- SnapRef で、参照画像の解析結果を保存して使い回す（最後に使った5件を残す）

### v1.0（2026-12-17）

- Q3 モデルでの生成、キャラLoRA の変換と適用、SnapRef（LoRAなしで参照画像のキャラを描く）
