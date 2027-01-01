<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-dark-1200.png">
    <img src="assets/brand/logo-1200.png" alt="sfx-skill" width="440">
  </picture>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <strong>日本語</strong> ·
  <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml"><img src="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-111111" alt="Licence: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-111111" alt="Python 3.10 or newer">
</p>

<p align="center"><strong>効果音を一式まるごとデザイン。いつでも直せる。</strong></p>

sfx-skill は、AI エージェントがゲームの効果音を一式まるごとデザインするための [Agent Skill](https://agentskills.io) です。まずセット全体のスタイルを決め、一つひとつの音をレイヤー（アタック、ボディ、重みを出す低域、テール）で組み立て、バリエーションとループを作り、ラウドネスをそろえて、お使いのゲームエンジン向けに書き出します。

素材は、合成音でも、実際のフィールド録音でも、手元にある音でもかまいません。一式をデザインするときは、どの音もプロジェクトファイル内の読める設定になります。数週間後に扉をもっと重くしたくなっても、そのレイヤーを変えるだけで、作り直す必要はありません。

小さな仕事はコマンド一つで済みます。コインの音、メニュー音一式、ほかのツールで作った音のフォルダーなどです。ファイルはゲームの音フォルダーに直接入り、音量はそこにある音に合わせます。形式も同じです（WAV、Ogg、MP3、FLAC。MP3 のフォルダーではループだけ WAV になります。MP3 はつなぎ目が途切れるためです）。元からあるファイルは変更しません。どの音を何から作ったかはフォルダーの横に記録されるので、来週コインの音を少し高くしたくなっても直せます。気に入った音に星を付けておくと、次のゲームで音を探すとき、合うものが先頭に並びます。

## 試聴

オリジナルゲームの短いシーンと 6 つの効果音です。どの音も、エージェントがこのスキルで合成音と CC0 のフィールド録音から編集できるレイヤーとして作りました。ここで紹介するのは、最初にできた音をさらに調整したものです。どのバージョンを使うかは人が聴き比べて決め、効果音のうち 1 つは修正を依頼しました。シーン内の音の配置とミックスは別のスクリプトで行っています。

**音声をオンにしてください。** 『雨の社』0:40：雨の中で鉄の門をくぐると、闇にひそむ怪物。封印と一閃のあと、遺物を手に、また雨の中へ。[MP3](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/the-rain-shrine.mp3)

https://github.com/user-attachments/assets/23ff56ba-839f-43e6-ab21-d8557511ab95

<sub>この動画と下の効果音は、2026 年 11 月にバージョン 0.1 で作ったものです。動画には実際の録音を 40 件使い、合成した音を重ねています。その後のバージョンでは、キャラクターが架空の言語で話すなど、できることが増えています。</sub>

<table>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3"><img src="assets/listen/iron-gate.jpg" alt="鉄の門の音のスペクトログラム"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">鉄の門</a></b><br>1 つの門の 3 つのバージョン：<a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3">普通に閉まる</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3">ずっと重く、鈴のように鳴らない</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">ゆっくり開いて、激しく閉まる</a><br><sub>1 つ目は墓地の鉄の門の録音 1 つだけ。3 つ目は、きしむ木の扉、閉まる金属の扉、落ちる鎖を加え、すべて音を低くして、合成した低い衝撃音を重ねています</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3"><img src="assets/listen/chain-seal.jpg" alt="鎖の封印の音のスペクトログラム"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3">鎖の封印</a></b><br>両側から鎖が迫り、鉄の一撃で閉じる。4 秒<br><sub>素材：落ちる鎖、閉まる金属の扉、逆再生した銅鑼、約 1 オクターブ下げたクリスタルベルとシンギングボウル</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3"><img src="assets/listen/swift-slash.jpg" alt="疾風斬りの音のスペクトログラム"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3">疾風斬り</a></b><br>三連撃と締めの一太刀。2 秒<br><sub>素材：剣を振る音、振り回した小枝とプラスチックの管、打ち合わせた 2 本のナイフと 2 本のフライ返し、破れる紙と布、逆再生したガラスの割れる音</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3"><img src="assets/listen/abyss-growl.jpg" alt="深淵のうなりの音のスペクトログラム"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3">深淵のうなり</a></b><br>録音したうなり声を低くして重ね、より巨大な生き物に。4 秒<br><sub>素材：犬のうなり声と逆再生した息の音。どちらも音を低くし、合成した低音を重ねています</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3"><img src="assets/listen/rain-and-thunder.jpg" alt="雨と遠雷の音のスペクトログラム"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3">雨と遠雷</a></b><br>24 秒のシームレスなループ<br><sub>素材：4 種類の雨音、水滴、遠くの雷に、合成した風の音</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3"><img src="assets/listen/rare-chest.jpg" alt="レアな宝箱の音のスペクトログラム"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3">レアな宝箱</a></b><br>ピクセルの宝箱とオリジナルの短い旋律。チップ音源のみ。3 秒<br><sub>録音は使わず、どの音も合成です</sub></td>
</tr>
</table>

これらの音とプロジェクトファイルは CC0 です。リリース [examples-1](https://github.com/owoevan-dev/sfx-skill/releases/tag/examples-1) に、[使用した録音の一覧](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/CREDITS.md)とともに置いています。

## クイックスタート

1. スキルをインストールします。Claude Code では:

   ```
   /plugin marketplace add owoevan-dev/sfx-skill
   /plugin install sfx-skill@sfx-skill
   ```

   Codex などのエージェントでは: `npx skills add owoevan-dev/sfx-skill`
2. 普段の言葉で頼むか、手元の音を渡します:

   > 私の Godot の RPG 用に効果音を作って。石畳と草地の足音、剣を振る音と当たる音、重い扉、コイン、メニュー音、村の環境音ループ。

   > このフォルダーに、自分で録った足音がある。ノイズを取って、一歩ずつ分けて、巨人の足音にして。

   > この音を、ほかの音となじむように game/sounds に入れて。

3. 聴いてみます。小さな音はもうゲームのフォルダーに入っています。聴き比べたいときはページを頼んでください。どのフォルダーの音でも再生でき、付けた印はエージェントに貼り付けて返せます。一式をデザインしたときは必ず試聴ページが付き、音ごとに「採用」「修正」「不採用」を選べます。気に入った音があれば、今後のゲームのために星を付けるよう、エージェントに伝えてください。

## 依頼から一式の効果音まで

すでにエージェントがゲームを作っているなら、それぞれの音が何に合わせるものかを知っています。画面で何が起きるか、どれくらい繰り返されるか、同時に何が鳴っているか。スキルは次の手順で進めます。

1. **スタイルを決める。** ゲームの世界と材質、音が必要なイベント、ループにするものを整理し、セット全体で共有するスタイルと空間を決めます。
2. **レイヤーでデザインする。** レイヤーごとに音源、長さ、ピッチ、フィルター、音量の変化があります。材質、大きさ、力の表し方は、ガイドに出典付きのルールがあります。43 のレシピは、手を加えるための出発点です。
3. **セットをそろえる。** 各音をバリエーションごと 48 kHz 24-bit WAV で書き出し、セット全体をトゥルーピークの上限内で同じラウドネスにそろえます。
4. **聴けないエージェントの代わりに調べる。** スキルが各ファイルを測定します。クリック、途切れた終わり、ループのつなぎ目、一番大きい瞬間、帯域ごとの時間変化です。
5. **あなたが聴く。** 試聴ページは一つのファイルです。各バリエーション、高速連打、ループを再生でき、ゲームの音楽に重ねても聴けます。
6. **指摘した所を直す。** 変わった音は、前の版と聴き比べられます。
7. **ゲームに入れる。** Godot、Unity、Unreal、Roblox、Web 向けのファイルと、推奨設定のマニフェストを出力します。Godot と Unity の書き出しは実際にエンジンへ読み込んで確認済みです。Unreal と Roblox の書き出しは各エンジンのドキュメントに従っており、使ってみた結果の[報告](https://github.com/owoevan-dev/sfx-skill/issues)を歓迎します。

**キャラクターも、言葉を使わずに話せます。** セリフは、句読点と強調する語に合わせた抑揚をつけて、架空の言語の音節で話されます。会話ボックスの文字送りに合わせたタイミング表も付きます。一文字ごとのブリップ音、どんな文にも使える音節バンク、そのキャラクター自身の短い叫び声もあります。声はキャラクターに合わせて様式化したもので、実在の人はまねません。

## いつでも直せる

どこが違うかを普段の言葉で伝えると、エージェントがそのレイヤーを変えてレンダリングし直します。

> 扉が明るすぎるし、閉まる音が遅い。その二点を直してレンダリングし直して。

> 剣が当たる音を、もっと重い、もっと明るい、もっと短いの三案ちょうだい。

同じ鉄の門を 2 回直した結果です: [普通に閉まる](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3) → [ずっと重く、鈴のように鳴らない](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3) → [ゆっくり開いて、激しく閉まる](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3)。手元にある音も同じように直せます。切り分ける、ノイズを取る、低く大きくする、伸ばす、空間を加える、ループにする、そしてセットの音量にそろえる。

## 音の出どころ

| 音源 | 向いている音 | 必要なもの |
|---|---|---|
| フィールド録音 | 現実にある音: 人、動物、扉、足音、金属、水 | CC0 の録音 6,718 本から、セットに必要なものだけ。エージェントが確認してからダウンロード |
| 合成 | 現実にない音: UI、レトロ、SF、魔法 | 追加のインストールは不要 |
| 手元のファイル | 自分で録った音、買った音、ダウンロードした音、ほかのツールで作った音 | ファイル、フォルダー、zip のどれかをエージェントに渡す |
| Surge XT とサンプル音源 | 音色が自然に変化して余韻が残る音、メロディー | [music-skill](https://github.com/owoevan-dev/music-skill) のインストール |

重ねて使うこともできます。重い扉なら、本物の扉の録音の下に合成の低音を敷く、といった具合です。録音の一覧はスキルに付属しているので、エージェントはオフラインで探せます。ダウンロードはほとんどが 1 MB 未満です。

**音楽も必要ですか？** [music-skill](https://github.com/owoevan-dev/music-skill) は、編集できる音符でオリジナルの器楽曲やゲーム用ループを作ります。両方を入れると、エージェントが曲のテンポ、セクション、和音を読み取ってテーマのメロディーを効果音に引用でき、試聴ページでは効果音を曲に重ねて聴けます。ほかのツールで作った曲も、MIDI ファイルから引用できます。music-skill の標準セットアップには [Surge XT](https://surge-synthesizer.github.io) も含まれ、そのエフェクトは 1 つのレイヤーにかけられます。どちらのスキルも単独で使えます。

## 詳しく

<a id="install"></a>

<details>
<summary><b>インストール</b></summary>

**どこで動くか。** あなたのコンピューター上で、そこでコマンドを実行できるエージェントを通して動きます。Python 3.10 以降と NumPy が必要です。このリポジトリのフォルダでインストールしてください（インストール済みのスキルのフォルダにも `requirements.txt` があり、`doctor` がコマンドを表示します）:

```
python -m pip install -r skills/sound-effects/requirements.txt
```

**Claude Code**

```
/plugin marketplace add owoevan-dev/sfx-skill
/plugin install sfx-skill@sfx-skill
```

**Codex**

```
codex plugin marketplace add owoevan-dev/sfx-skill
codex plugin add sfx-skill@sfx-skill
```

**そのほかのエージェント**

```
npx skills add owoevan-dev/sfx-skill
```

または `skills/sound-effects` をエージェントの skills フォルダーにコピーします。

**任意。** Ogg、MP3、FLAC の書き出しと、WAV 以外の音の取り込みには、[FFmpeg](https://ffmpeg.org) が必要です。サンプリング楽器と Surge XT のレイヤーには [music-production](https://github.com/owoevan-dev/music-skill) スキル（music-skill に含まれます）が必要です。

**何を実行し、取得し、送信するか。** スキルはあなたのコンピューターで自身の Python スクリプトと、お持ちの場合は FFmpeg を実行し、オフラインでレンダリングします。ネットワークを使うのは録音のダウンロードに同意したときだけで、取得先はこのプロジェクトのリリースか Zenodo のデータセットのページです。すべてのファイルは公開されたチェックサムと照合します。あなたのものは何も送信しません。一般のダウンロードと同じく、取得先のサイトにはネットワークアドレスと要求したファイルが伝わります。詳しくは [PRIVACY.md](PRIVACY.md) と [SECURITY.md](SECURITY.md) をご覧ください。

</details>

<details>
<summary><b>使い方</b></summary>

ほかにもこんな頼み方ができます:

> パズルゲームのメニュー音を作って。カーソル移動、選択、戻る、やわらかいエラー音。温かく、控えめに。

> ホラーゲーム用に、きしみながら開いて、バタンと閉まる重い鉄の扉がほしい。

> 宇宙シューティングのレーザー、プラズマ砲、大爆発を作って、Unity 向けに書き出して。

> 夜のシーン用に、12 秒のステレオのシームレスな雨のループを作って。

</details>

<details>
<summary><b>録音と、それを録った人たち</b></summary>

合成だけなら他に何もいりません。現実にある音は録音から作ります。録音は二種類です:

- **FSD50K。** このプロジェクトのリリースには、ポンペウ・ファブラ大学 Music Technology Group が公開した研究データセット [FSD50K](https://doi.org/10.5281/zenodo.4060432) の一部を収めています。作者が [Freesound](https://freesound.org) で CC0 としてパブリックドメインに提供し、このスキルで品質を確認した 6,718 本の録音で、説明を読んで出所、利用条件、内容に疑いが残ったものは除いています。これらで作った音にクレジットは不要です。リリースには各録音のタイトルとページ、および作者名(名前がメールアドレスの場合を除く)の一覧があります。
- **すでにお持ちの音。** ファイル、フォルダー、zip をエージェントに渡してください。それを材料に新しい音を作るとき（「この足音を使って」）は取り込みます。エージェントは同梱のライセンス文をあなたに見せて一度確認します。以後、それを使ったレンダリング結果、試聴ページ、書き出しには、ライセンスの条件とクレジットが記されます。ゲームに入れるだけのときは、同梱のライセンス文があれば知らせます。パックに付いていた著作権表示や免責の表示は、共有するときにあなたが添えてください。取り込み時に残した文書はライブラリに、それ以外は元のパックにあります。

この中にあなたの録音や、あなたの作品を含むものがあり、収録を望まない場合は、[issue を開いてください](https://github.com/owoevan-dev/sfx-skill/issues/new?template=remove_recording.yml)。できるだけ早くリリースから外します。Freesound のアカウントは不要です。

これらの録音は、作った方々が無償で提供してくれたものです。このスキルが役に立ったら、次の方法で支援できます:

- Freesound は Music Technology Group が立ち上げて運営しており、[寄付](https://freesound.org/donations/donate/)を受け付けています。
- 研究で FSD50K を使う場合は[論文を引用してください](THIRD_PARTY_NOTICES.md#recordings)。
- レンダリングごとに、使った録音が一覧になります。ゲームのクレジットで作者にお礼を伝えたいときに、そのまま使えます。

**サウンドデザイナー自身のパックを収録しない理由。** FSD50K は研究チームが公開しているデータセットで、私たちはその中から選んでいるだけです。デザイナー自身が出しているパックは事情が違います。多くの独立したサウンドデザイナーが、すばらしいパックを無料で、しばしば CC0 で公開しています。そして彼らのページこそ、人々が彼らを知り、支援する場所です。ライセンスが再パッケージを認めていても、私たちは皆さんを彼らのもとへ案内したいと考えています。気に入ったものは作者からダウンロードして、エージェントに渡してください。

</details>

<details>
<summary><b>テストの内容</b></summary>

変更のたびに、Linux（Python 3.10、3.13、3.14）、macOS、Windows でテストを実行します。すべてのレシピをレンダリングして測定し、ラウドネスメーターを FFmpeg と照合します。CI はさらに、同じプロジェクトを各システムでレンダリングしてサンプル単位で比較し、試聴ページを Chromium、Firefox、WebKit で開き、Godot 向けの書き出しを Godot 本体に読み込みます。

効果音の良し悪しは、こうしたテストでは判断できません。実際に聴いてみて初めてわかります。

</details>

<details>
<summary><b>よくある質問</b></summary>

**商用ゲームで使えますか？** はい。合成、Surge XT、スキルが認める楽器バンク、CC0 やパブリックドメインの録音、ご自身の録音で作った音は、クレジット不要でどんな用途にも使えます。メロディーを引用した音にはそのメロディーの権利がそのまま残るため、引用するのはご自身の音楽か使用が認められた音楽だけにしてください。録音の CC0 表示は各作者自身の表明で保証は付かないため、すべてが正しいとはこのプロジェクトも約束できません。別のライセンスの録音を取り込んで重ねた場合は、その音にそのライセンスの条件が適用され、レンダリング結果、試聴ページ、各書き出しに明記されます。

**どのエージェントで使えますか？** Agent Skills を読み込めて Python を実行できるエージェントです。Claude Code（プラグイン）、Codex、`npx skills` 経由のその他のエージェント。

**インターネットや GPU は必要ですか？** インターネットは録音をダウンロードするときだけ必要で、同じ録音は一度で済みます。レンダリングは CPU でオフラインで行います。

**自分の音は使えますか？** はい。WAV、FLAC、Ogg、MP3、AIFF、M4A、Opus のファイルか、それを入れたフォルダーや zip をエージェントに渡してください。残しておくよう頼めば、このスキルがパソコンに持つ専用のライブラリに入り、長さ、音量、ライセンスも記録されます。気に入った音には星を付けられます。次のゲームに必要な音をエージェントが探すと、合う音のうち星を付けたものが先に並び、手元のほかの音、それ以外の音と続きます。名前、作者、ライセンスの誤りは後から直せます。

**エージェントだけでも効果音は作れます。それでも必要ですか？** 手元にある音をゲームになじませたいとき、音を取っておいて次のゲームでも使いたいとき、本物の録音を使って一つひとつのライセンスをはっきりさせたいとき、いくつか聴き比べて選びたいとき、一式を作ったあとも何度も直すときに役立ちます。簡単な音が一つ二つのときや、短い効果音をゼロから大量に作るときは、エージェントだけで十分です。

**録音は必須ですか？** いいえ。UI、レトロ、SF、魔法の音は合成です。現実にある音（人、動物、扉、足音、金属、水）は録音から作り、エージェントがセットごとに一度、何本で合計どれくらいの大きさかを伝えて確認します。断った場合はそれらも合成し、どの音かを伝えます。

</details>

<details>
<summary><b>できないこと</b></summary>

- エージェントは音を聴けません。チェックは問題の場所を示しますが、結果を聴くのは人間です。スキルはエージェントに、聴いたと主張しないよう指示しています。
- 波形エディターではありません。ドラッグできるタイムラインはなく、直したい所を言葉で伝えると、エージェントが変更します。
- 作るのはオフラインのファイルです。実行時のオーディオエンジンではなく、ゲームの実行時には何も加えません。
- FSD50K はコミュニティが録音したものなので品質にばらつきがあり、商用のフォーリーライブラリではありません。近くで聴き比べれば、最良の有料ライブラリのほうが上です。
- 合成した金属やエンジンなど複雑な物理音は、録音ほどの説得力がありません。
- 音声や音楽は作りません。音楽は [music-skill](https://github.com/owoevan-dev/music-skill) をご覧ください。

</details>

## ドキュメント

| | |
|---|---|
| [SKILL.md](skills/sound-effects/SKILL.md) | エージェントが最初に読む 1 ページ。小さな仕事のコマンド |
| [designing.md](skills/sound-effects/references/designing.md) | 一式をレイヤーでデザインする手順とすべてのコマンド |
| [library.md](skills/sound-effects/references/library.md) | 自分のライブラリ。音を残す、星を付ける、名前や作者、ライセンスを直す |
| [sound-design.md](skills/sound-effects/references/sound-design.md) | 依頼内容に合わせた効果音一式の作り方。全体のスタイル、音ごとのレイヤー構成、録音の使い方 |
| [project-format.md](skills/sound-effects/references/project-format.md) | プロジェクトファイル |
| [categories.md](skills/sound-effects/references/categories.md)、[ui-sounds.md](skills/sound-effects/references/ui-sounds.md) | レシピと、その規則および出典 |
| [checks.md](skills/sound-effects/references/checks.md) | レベル調整と各測定の意味 |
| [export.md](skills/sound-effects/references/export.md) | 各エンジンが受け取るもの |

## コントリビュート

バグ報告や聴いた感想は [issue](https://github.com/owoevan-dev/sfx-skill/issues) へ、質問やアイデアは [Discussions](https://github.com/owoevan-dev/sfx-skill/discussions) へお願いします。外部からの Pull Request は現在受け付けていません。理由と代わりの方法は [CONTRIBUTING.md](CONTRIBUTING.md) にあります。

## ライセンス

このプロジェクトのコードとドキュメントは [MIT](LICENSE) です。第三者の素材はそれぞれの条件に従い、[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) に記載しています。
