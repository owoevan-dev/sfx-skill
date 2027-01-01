<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-dark-1200.png">
    <img src="assets/brand/logo-1200.png" alt="sfx-skill" width="440">
  </picture>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <strong>繁體中文</strong> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml"><img src="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-111111" alt="Licence: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-111111" alt="Python 3.10 or newer">
</p>

<p align="center"><strong>設計整套音效，隨時都能改。</strong></p>

sfx-skill 是一個 [Agent Skill](https://agentskills.io)，讓 AI agent 替你的遊戲設計一整套音效。它先定好整組的風格，把每個聲音一層一層疊起來（起音、主體、增加厚重感的低頻、尾音），做出變體和循環，調到一致的響度，再匯出成你的遊戲引擎能用的檔案。

素材可以是合成的聲音、真實的現場錄音，或你手上已經有的音效。整套設計時，每個音效都是專案檔裡看得懂的設定：過幾週想讓門再重一點，改那一層就好，不必重做。

小工作一個指令就完成：一個金幣聲、一組選單音效，或是別的工具做好的一整包音效。檔案直接放進遊戲的音效資料夾，音量跟著裡面原有的音效，格式也是（WAV、Ogg、MP3 和 FLAC；原有的是 MP3 時，循環音效會存成 WAV，因為 MP3 接不順），原有的檔案不會被改動。每個檔案是用什麼做的會記在資料夾旁邊，下週想把金幣聲調高一點，照樣改得了。喜歡的音效可以標星星，做下一個遊戲時，搜尋會把合用的排在最前面。

## 試聽

一段原創遊戲場景和六組音效。每個音效都是 agent 用這個 skill 做的：素材是合成的聲音和 CC0 實地錄音，一層層疊起來，每一層都還能改。這些範例打磨過，不是一次做好的。有人聽過不同版本，挑出要用的，還把一個音效退回去改。場景裡的聲音是另外用腳本排列、混音的。

**記得開聲音。** 《雨夜神社》，0:40：冒雨穿過鐵門，黑暗裡的怪物、封印和刀光，找到遺物，再走回雨中。[MP3](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/the-rain-shrine.mp3)

https://github.com/user-attachments/assets/23ff56ba-839f-43e6-ab21-d8557511ab95

<sub>這段影片和下面的音效都是 2026 年 11 月用 0.1 版做的，影片用了 40 段真實錄音，再疊上合成的聲音。之後的版本能做的更多，例如讓角色用虛構的語言說話。</sub>

<table>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3"><img src="assets/listen/iron-gate.jpg" alt="重鐵門的聲音頻譜"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">重鐵門</a></b><br>同一扇門的三個版本：<a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3">單純關上</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3">重很多、不像鈴鐺</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">慢慢推開再重重撞上</a><br><sub>第一版只用一段墓園鐵門的錄音；第三版加上吱嘎的木門、關上的金屬門和掉落的鐵鍊，全部降低音高，再疊上合成的低沉撞擊</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3"><img src="assets/listen/chain-seal.jpg" alt="鎖鏈封印的聲音頻譜"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3">鎖鏈封印</a></b><br>鎖鏈從兩側收緊，最後一記鐵擊，4 秒<br><sub>素材：掉落的鐵鍊、金屬門關上、倒放的銅鑼，以及降低約一個八度的水晶鈴和頌缽</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3"><img src="assets/listen/swift-slash.jpg" alt="疾風斬的聲音頻譜"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3">疾風斬</a></b><br>三連斬，最後再補一刀，2 秒<br><sub>素材：揮劍聲、揮動的樹枝和塑膠管、互敲的兩把刀和兩支鍋鏟、撕紙、撕布，以及倒放的玻璃碎裂聲</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3"><img src="assets/listen/abyss-growl.jpg" alt="深淵低吼的聲音頻譜"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3">深淵低吼</a></b><br>把錄下的低吼降調，再疊上其他聲音，做成巨大生物的吼聲，4 秒<br><sub>素材：狗的低吼和倒放的呼吸聲，降低音高，再墊上合成的低音</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3"><img src="assets/listen/rain-and-thunder.jpg" alt="雨夜遠雷的聲音頻譜"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3">雨夜遠雷</a></b><br>24 秒無縫循環<br><sub>素材：四段不同的雨聲、滴水、遠處的雷，加上合成的風聲</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3"><img src="assets/listen/rare-chest.jpg" alt="稀有寶箱的聲音頻譜"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3">稀有寶箱</a></b><br>像素寶箱加一段原創旋律，只用晶片音色，3 秒<br><sub>沒有用錄音，每個音都是合成的</sub></td>
</tr>
</table>

這些音效和專案檔都以 CC0 釋出，放在 Release [examples-1](https://github.com/owoevan-dev/sfx-skill/releases/tag/examples-1)，並附上[每段錄音的出處](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/CREDITS.md)。

## 快速開始

1. 安裝 skill。在 Claude Code 中：

   ```
   /plugin marketplace add owoevan-dev/sfx-skill
   /plugin install sfx-skill@sfx-skill
   ```

   Codex 和其他 agent：`npx skills add owoevan-dev/sfx-skill`。
2. 用平常說話的方式提出需求，或把你有的聲音交給它：

   > 幫我的 Godot RPG 做音效：石板和草地的腳步聲、揮劍和擊中、厚重的門、金幣、選單音效，還有村莊環境音循環。

   > 這個資料夾裡是我錄的腳步聲。去掉雜音，一步一步分開，變成巨人的腳步。

   > 把這些音效放進 game/sounds，要跟其他音效搭得起來。

3. 聽聽看。小音效已經在遊戲的資料夾裡。想比較的時候，請它做一頁試聽：任何資料夾裡的音效都能播，你做的標記可以貼回給 agent。設計整套音效時一定會附試聽頁，每個音效可以選「保留」、「修改」或「捨棄」。聽到喜歡的，就叫 agent 標星星，留給以後的遊戲用。

## 從需求到一整套音效

如果 agent 已經在幫你做遊戲，它就知道每個聲音要配合什麼：畫面上發生什麼、多常重複、同時還有什麼在響。這個 skill 帶著它走完這些步驟：

1. **先定風格。** 釐清遊戲的世界和材質，哪些事件需要聲音、哪些要循環，定出整組共用的風格和空間。
2. **一層一層設計。** 每層有自己的來源、長度、音高、濾波和音量變化。材質、大小和力道怎麼表現，指南都寫了規則和出處。43 個配方是可以改造的起點。
3. **整組調到一致。** 每個音效連同變體輸出成 48 kHz 24-bit WAV，整組在真實峰值上限內調到同一響度。
4. **替 agent 檢查。** agent 聽不到聲音，所以 skill 替它量測每個檔案：爆音、被截斷的結尾、循環的接縫、最響的時間點，還有各頻帶隨時間的變化。
5. **由你來聽。** 試聽頁是單一檔案，能播每個變體、快速連發和循環，也能疊在遊戲配樂上聽。
6. **照你的意見修改。** 改過的音效，都能和前一版對照著聽。
7. **放進遊戲。** 替 Godot、Unity、Unreal、Roblox 和網頁輸出檔案，附上建議設定的清單。Godot 和 Unity 的匯出已實際匯入引擎確認；Unreal 和 Roblox 的則依照官方文件製作，歡迎[回報](https://github.com/owoevan-dev/sfx-skill/issues)使用結果。

**角色也能說話，不用任何真實語言。** 一句台詞會變成虛構語言的音節，語調隨標點和你指定的重音起伏，並對齊對話框逐字出現；也有一字一音的嗶聲、可套用任何文字的音節庫，以及同一個角色自己的短促叫聲。聲音會配合角色做風格化處理，不模仿任何真人。

## 隨時都能改

用平常說話的方式告訴 agent 哪裡不對，它改掉那幾層再渲染：

> 這扇門太亮，關門聲又來得太晚。修這兩點再渲染一次。

> 揮劍擊中的聲音給我三個版本：更重、更亮、更短。

同一扇鐵門改了兩次，聽聽看差別：[單純關上](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3) → [重很多、不像鈴鐺](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3) → [慢慢推開再重重撞上](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3)。你原本就有的聲音也能這樣改：剪開、去雜音、變低變大、拉長、加上空間、接成循環，再和整組調到同一響度。

## 聲音從哪裡來

| 來源 | 適合做什麼 | 需要什麼 |
|---|---|---|
| 真實錄音 | 現實裡存在的聲音：人、動物、門、腳步、金屬、水 | 從 6,718 段 CC0 錄音裡只抓這組音效用到的，agent 問過你才下載 |
| 合成 | 現實裡沒有的聲音：介面、復古、科幻、魔法 | 裝好就能用 |
| 你的檔案 | 你錄的、買的、下載的，或用其他工具做的聲音 | 把檔案、資料夾或 zip 交給 agent |
| Surge XT 和取樣樂器 | 音色會自然變化、帶有餘韻的音效，還有旋律 | 安裝 [music-skill](https://github.com/owoevan-dev/music-skill) |

幾種可以疊在一起用：一扇沉重的門，可以是一段真實的門聲，底下再墊一層合成的低音。錄音的目錄隨 skill 附上，agent 不連網就能找；大多數錄音下載不到 1 MB。

**也需要配樂？** [music-skill](https://github.com/owoevan-dev/music-skill) 能寫出可編輯的原創器樂和遊戲循環音樂。兩個都裝好後，agent 能讀出配樂的速度、段落和和弦，把主題旋律引用進音效，你也能在試聽頁上把音效疊在配樂上聽。用其他工具做的配樂，也能從 MIDI 檔引用。設定 music-skill 的執行環境時，預設會一併安裝 [Surge XT](https://surge-synthesizer.github.io)，它的效果器可以套用在單一音層上。兩個 skill 都能單獨使用。

## 更多內容

<a id="install"></a>

<details>
<summary><b>安裝</b></summary>

**在哪裡執行。** 這個 skill 在你自己的電腦上跑，agent 要能在本機執行指令。需要 Python 3.10 以上和 NumPy。請在這個 repo 的資料夾裡安裝（已安裝的 skill 資料夾內也有 `requirements.txt`，`doctor` 會印出指令）：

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

**其他 agent**

```
npx skills add owoevan-dev/sfx-skill
```

或把 `skills/sound-effects` 複製到你的 agent 的 skills 資料夾。

**選用。** 裝了 [FFmpeg](https://ffmpeg.org)，才能匯出 Ogg、MP3、FLAC，以及匯入非 WAV 的音效。裝了 [music-production](https://github.com/owoevan-dev/music-skill) skill（來自 music-skill），才能用取樣樂器和 Surge XT 做音層。

**它會執行、下載和傳送什麼。** skill 在你的電腦上執行自己的 Python 腳本，以及你已安裝的 FFmpeg，全程離線渲染。只有在你同意下載錄音時才會連網，來源是本專案的 Release 或資料集在 Zenodo 的頁面，每個檔案都會比對公開的校驗碼。它不會傳出你的任何東西；和一般下載一樣，對方網站看得到你的網路位址和要了哪些檔案。詳見 [PRIVACY.md](PRIVACY.md) 和 [SECURITY.md](SECURITY.md)。

</details>

<details>
<summary><b>使用方式</b></summary>

還可以這樣說：

> 幫我的解謎遊戲做選單音效：游標移動、選擇、返回和輕柔的錯誤提示，要溫暖、小聲一點。

> 我需要一扇沉重的鐵門，先嘎吱打開再砰地關上，用在恐怖遊戲裡。

> 幫我的太空射擊遊戲做雷射、電漿砲和大爆炸，然後匯出給 Unity。

> 做一段夜景用的無縫雨聲循環，十二秒，立體聲。

</details>

<details>
<summary><b>錄音，以及錄下它們的人</b></summary>

只用合成的話，不需要其他東西。現實裡存在的聲音從錄音做起，錄音有兩種：

- **FSD50K。** 本專案的 Release 收錄了 [FSD50K](https://doi.org/10.5281/zenodo.4060432) 的一部分。這是西班牙龐培法布拉大學音樂科技研究組公開的研究資料集。收錄的 6,718 段錄音，都是作者在 [Freesound](https://freesound.org) 上以 CC0 貢獻到公有領域、並經過本 skill 品質篩選的錄音；讀過說明後，來源、使用條件或內容仍有疑慮的一律不收。用它們做出來的音效不需要標示來源。Release 裡列出每段錄音的標題和頁面，以及作者名稱（名稱是 email 的除外）。
- **你已經有的音效。** 把檔案、資料夾或 zip 交給 agent。要拿它們做新的音效時（「用這些腳步聲」），它會先匯入，並把隨附的授權內容拿給你確認一次。之後用到它們的渲染、試聽頁和匯出，都會寫出授權的要求並列出作者。只是要放進遊戲的話，它會告訴你裡面附了哪些授權說明。包裡附的版權或免責聲明，分享成品時要由你一併附上：匯入時留下的文件在音效庫裡，其他的在你原本的包裡。

如果這裡面有你的錄音，或用到了你的作品，而你不希望被收錄，請[開一個 issue](https://github.com/owoevan-dev/sfx-skill/issues/new?template=remove_recording.yml)，我們會盡快從發行版拿掉。不需要 Freesound 帳號。

這些錄音都是創作者無償分享給大家的。如果這個 skill 對你有幫助，可以這樣支持他們：

- Freesound 由音樂科技研究組創立並維運，接受[捐款](https://freesound.org/donations/donate/)。
- 如果你在研究中使用 FSD50K，請[引用論文](THIRD_PARTY_NOTICES.md#recordings)。
- 每次渲染都會列出用到的錄音，想在遊戲的製作名單裡感謝作者時可以直接用。

**為什麼不收錄創作者自己發行的素材包。** FSD50K 是研究團隊公開發佈的資料集，我們只從中挑選。創作者自己發行的素材包不一樣：許多獨立音效設計師免費公開了很棒的素材包，其中不少是 CC0，而他們自己的頁面正是大家認識和支持他們的地方。授權也許允許重新打包，但我們寧可把你帶到他們那裡。喜歡什麼就向創作者下載，再交給 agent 使用。

</details>

<details>
<summary><b>怎麼測試的</b></summary>

每次改動都會在 Linux（Python 3.10、3.13、3.14）、macOS 和 Windows 上跑測試：渲染每個配方、量測結果，並拿響度計和 FFmpeg 對照。CI 還會在各系統渲染同一個專案並逐取樣比對，在 Chromium、Firefox 和 WebKit 打開試聽頁，並把 Godot 匯出實際匯入 Godot。

光看測試結果，判斷不出音效好不好，得實際聽過才知道。

</details>

<details>
<summary><b>常見問題</b></summary>

**音效可以用在商業遊戲嗎？** 可以。用合成、Surge XT、skill 允許的樂器音色庫、CC0 或公有領域錄音，或你自己的錄音做出來的音效，都不需要標示來源，也能用於任何用途。引用旋律的音效仍保有那段旋律原本的權利，所以請只引用你自己的音樂或你有權使用的音樂。錄音的 CC0 標示是各作者自己的聲明，不附任何保證，本專案也無法承諾每一段都正確。如果疊上你匯入的其他授權錄音，該音效就要遵守那份授權的條件，渲染結果、試聽頁和每次匯出都會寫明。

**哪些 agent 能用？** 任何能載入 Agent Skills 並執行 Python 的 agent：Claude Code（外掛）、Codex，以及透過 `npx skills` 安裝的其他 agent。

**需要網路或 GPU 嗎？** 只有下載錄音時需要網路，每段只要下載一次。渲染全程在 CPU 上離線完成。

**可以用我自己的音效嗎？** 可以，把 WAV、FLAC、Ogg、MP3、AIFF、M4A 或 Opus 檔，或是裝著這些檔案的資料夾、zip 交給 agent 就好。請它留著，就會收進這個 skill 在你電腦上的音效庫，記下每個的長度、音量和授權，喜歡的還可以標星星。agent 替下一個遊戲找音效時，合用的裡面，標了星星的排最前面，接著是你其他的音效，再來才是別的。名稱、作者或授權寫錯了，之後也能改。

**我的 agent 本來就能做音效，還需要它嗎？** 要把手上的音效放進遊戲、想把音效留著下個遊戲再用、想用真實錄音而且每段的授權都要交代清楚、想先聽幾個再挑，或是整套做好之後還會一直改，它都幫得上忙。只要一兩個簡單的聲音，或是從零做一大批小音效，讓 agent 自己做就可以了。

**一定要下載錄音嗎？** 不用。介面、復古、科幻和魔法音效都是合成的。現實裡存在的聲音（人、動物、門、腳步、金屬、水）會從真實錄音做起，agent 會先問你一次，說明要幾段、一共多大。你說不要，它就改用合成，並告訴你是哪幾個。

</details>

<details>
<summary><b>限制</b></summary>

- agent 聽不到聲音。檢查能找出問題，但成品還是要由人來聽，skill 也要求 agent 絕不能宣稱自己聽過。
- 它不是波形編輯器：沒有可以拖拉的時間軸。你用說的，由 agent 去改。
- 它做的是離線檔案，不是遊戲執行時的音訊引擎，也不會在執行時加進你的遊戲。
- FSD50K 由社群錄製，品質參差，也不是商業擬音音效庫。近距離細聽，頂尖的付費音效庫仍然更好。
- 合成的金屬、引擎等複雜物理聲音，不如真實錄音有說服力。
- 它不做語音和音樂。音樂請看 [music-skill](https://github.com/owoevan-dev/music-skill)。

</details>

## 文件

| | |
|---|---|
| [SKILL.md](skills/sound-effects/SKILL.md) | agent 最先讀的一頁，有小工作用的指令 |
| [designing.md](skills/sound-effects/references/designing.md) | agent 怎麼一層一層設計整套音效，以及所有指令 |
| [library.md](skills/sound-effects/references/library.md) | 你自己的音效庫：收進音效、標星星、更正名稱、作者和授權 |
| [sound-design.md](skills/sound-effects/references/sound-design.md) | 如何依照需求設計一整套音效，包括整體風格、各個音效的音層和錄音的用法 |
| [project-format.md](skills/sound-effects/references/project-format.md) | 專案檔格式 |
| [categories.md](skills/sound-effects/references/categories.md)、[ui-sounds.md](skills/sound-effects/references/ui-sounds.md) | 配方、它們遵循的規則和來源 |
| [checks.md](skills/sound-effects/references/checks.md) | 響度步驟和各項量測的意義 |
| [export.md](skills/sound-effects/references/export.md) | 每個引擎會拿到什麼 |

## 參與貢獻

歡迎開 [issue](https://github.com/owoevan-dev/sfx-skill/issues) 回報錯誤或提供試聽意見。有疑問或想法，請到 [Discussions](https://github.com/owoevan-dev/sfx-skill/discussions) 討論。目前不接受外部的 Pull Request，原因和替代做法請見 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 授權

本專案的程式碼和文件採 [MIT](LICENSE) 授權。第三方素材保留各自的條款，列於 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
