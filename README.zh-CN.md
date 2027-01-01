<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/logo-dark-1200.png">
    <img src="assets/brand/logo-1200.png" alt="sfx-skill" width="440">
  </picture>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <strong>简体中文</strong> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a>
</p>

<p align="center">
  <a href="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml"><img src="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-111111" alt="Licence: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-111111" alt="Python 3.10 or newer">
</p>

<p align="center"><strong>设计整套音效，随时都能改。</strong></p>

sfx-skill 是一个 [Agent Skill](https://agentskills.io)，让 AI agent 为你的游戏设计一整套音效。它先定好整组的风格，把每个声音一层一层叠起来（起音、主体、增加厚重感的低频、尾音），做出变体和循环，调到一致的响度，再导出成你的游戏引擎能用的文件。

素材可以是合成的声音、真实的现场录音，或你手上已经有的音效。整套设计时，每个音效都是项目文件里看得懂的设置：过几周想让门再重一点，改那一层就好，不必重做。

小活儿一条命令就完成：一个金币声、一组菜单音效，或是别的工具做好的一整包音效。文件直接放进游戏的音效文件夹，音量跟着里面原有的音效，格式也是（WAV、Ogg、MP3 和 FLAC；原有的是 MP3 时，循环音效会存成 WAV，因为 MP3 接不顺），原有的文件不会被改动。每个文件是用什么做的会记在文件夹旁边，下周想把金币声调高一点，照样改得了。喜欢的音效可以标星星，做下一个游戏时，搜索会把合用的排在最前面。

## 试听

一段原创游戏场景和六组音效。每个音效都是 agent 用这个 skill 做的：素材是合成的声音和 CC0 实地录音，一层层叠起来，每一层都还能改。这些示例打磨过，不是一次做好的。有人听过不同版本，挑出要用的，还把一个音效退回去改。场景里的声音是另外用脚本编排、混音的。

**记得打开声音。** 《雨夜神社》，0:40：冒雨穿过铁门，黑暗里的怪物、封印和刀光，找到遗物，再走回雨中。[MP3](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/the-rain-shrine.mp3)

https://github.com/user-attachments/assets/23ff56ba-839f-43e6-ab21-d8557511ab95

<sub>这段视频和下面的音效都是 2026 年 11 月用 0.1 版做的，视频用了 40 段真实录音，再叠上合成的声音。之后的版本能做的更多，例如让角色用虚构的语言说话。</sub>

<table>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3"><img src="assets/listen/iron-gate.jpg" alt="重铁门的声音频谱"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">重铁门</a></b><br>同一扇门的三个版本：<a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3">单纯关上</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3">重很多、不像铃铛</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">慢慢推开再重重撞上</a><br><sub>第一版只用一段墓园铁门的录音；第三版加上吱嘎的木门、关上的金属门和掉落的铁链，全部降低音高，再叠上合成的低沉撞击</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3"><img src="assets/listen/chain-seal.jpg" alt="锁链封印的声音频谱"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3">锁链封印</a></b><br>锁链从两侧收紧，最后一记铁击，4 秒<br><sub>素材：掉落的铁链、金属门关上、倒放的铜锣，以及降低约一个八度的水晶铃和颂钵</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3"><img src="assets/listen/swift-slash.jpg" alt="疾风斩的声音频谱"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3">疾风斩</a></b><br>三连斩，最后再补一刀，2 秒<br><sub>素材：挥剑声、挥动的树枝和塑料管、互敲的两把刀和两支锅铲、撕纸、撕布，以及倒放的玻璃碎裂声</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3"><img src="assets/listen/abyss-growl.jpg" alt="深渊低吼的声音频谱"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3">深渊低吼</a></b><br>把录下的低吼降调，再叠上其他声音，做成巨大生物的吼声，4 秒<br><sub>素材：狗的低吼和倒放的呼吸声，降低音高，再垫上合成的低音</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3"><img src="assets/listen/rain-and-thunder.jpg" alt="雨夜远雷的声音频谱"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3">雨夜远雷</a></b><br>24 秒无缝循环<br><sub>素材：四段不同的雨声、滴水、远处的雷，加上合成的风声</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3"><img src="assets/listen/rare-chest.jpg" alt="稀有宝箱的声音频谱"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3">稀有宝箱</a></b><br>像素宝箱加一段原创旋律，只用芯片音色，3 秒<br><sub>没有用录音，每个音都是合成的</sub></td>
</tr>
</table>

这些音效和项目文件都以 CC0 发布，放在 Release [examples-1](https://github.com/owoevan-dev/sfx-skill/releases/tag/examples-1)，并附上[每段录音的出处](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/CREDITS.md)。

## 快速开始

1. 安装 skill。在 Claude Code 中：

   ```
   /plugin marketplace add owoevan-dev/sfx-skill
   /plugin install sfx-skill@sfx-skill
   ```

   Codex 和其他 agent：`npx skills add owoevan-dev/sfx-skill`。
2. 用平常说话的方式提出需求，或把你有的声音交给它：

   > 给我的 Godot RPG 做音效：石板和草地的脚步声、挥剑和击中、厚重的门、金币、菜单音效，还有村庄环境音循环。

   > 这个文件夹里是我录的脚步声。去掉噪声，一步一步分开，变成巨人的脚步。

   > 把这些音效放进 game/sounds，要跟其他音效搭得起来。

3. 听听看。小音效已经在游戏的文件夹里。想比较的时候，让它做一页试听：任何文件夹里的音效都能播放，你做的标记可以贴回给 agent。设计整套音效时一定会附试听页，每个音效可以选“保留”“修改”或“舍弃”。听到喜欢的，就让 agent 标上星星，留给以后的游戏用。

## 从需求到一整套音效

如果 agent 已经在帮你做游戏，它就知道每个声音要配合什么：画面上发生什么、多常重复、同时还有什么在响。这个 skill 带着它走完这些步骤：

1. **先定风格。** 弄清游戏的世界和材质，哪些事件需要声音、哪些要循环，定出整组共用的风格和空间。
2. **一层一层设计。** 每层有自己的来源、长度、音高、滤波和音量变化。材质、大小和力道怎么表现，指南都写了规则和出处。43 个配方是可以改造的起点。
3. **整组调到一致。** 每个音效连同变体输出成 48 kHz 24-bit WAV，整组在真实峰值上限内调到同一响度。
4. **替 agent 检查。** agent 听不到声音，所以 skill 替它测量每个文件：爆音、被截断的结尾、循环的接缝、最响的时间点，还有各频带随时间的变化。
5. **由你来听。** 试听页是单一文件，能播每个变体、快速连发和循环，也能叠在游戏配乐上听。
6. **照你的意见修改。** 改过的音效，都能和上一版对照着听。
7. **放进游戏。** 为 Godot、Unity、Unreal、Roblox 和网页输出文件，附上建议设置的清单。Godot 和 Unity 的导出已实际导入引擎确认；Unreal 和 Roblox 的则依照官方文档制作，欢迎[反馈](https://github.com/owoevan-dev/sfx-skill/issues)使用结果。

**角色也能说话，不用任何真实语言。** 一句台词会变成虚构语言的音节，语调随标点和你指定的重音起伏，并对齐对话框逐字出现；也有一字一音的哔声、可套用任何文字的音节库，以及同一个角色自己的短促叫声。声音会配合角色做风格化处理，不模仿任何真人。

## 随时都能改

用平常说话的方式告诉 agent 哪里不对，它改掉那几层再渲染：

> 这扇门太亮，关门声又来得太晚。修这两点再渲染一次。

> 挥剑击中的声音给我三个版本：更重、更亮、更短。

同一扇铁门改了两次，听听看差别：[单纯关上](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3) → [重很多、不像铃铛](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3) → [慢慢推开再重重撞上](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3)。你原本就有的声音也能这样改：剪开、去噪声、变低变大、拉长、加上空间、接成循环，再和整组调到同一响度。

## 声音从哪里来

| 来源 | 适合做什么 | 需要什么 |
|---|---|---|
| 真实录音 | 现实里存在的声音：人、动物、门、脚步、金属、水 | 从 6,718 段 CC0 录音里只取这组音效用到的，agent 问过你才下载 |
| 合成 | 现实里没有的声音：界面、复古、科幻、魔法 | 装好就能用 |
| 你的文件 | 你录的、买的、下载的，或用其他工具做的声音 | 把文件、文件夹或 zip 交给 agent |
| Surge XT 和采样乐器 | 音色会自然变化、带有余音的音效，还有旋律 | 安装 [music-skill](https://github.com/owoevan-dev/music-skill) |

几种可以叠在一起用：一扇沉重的门，可以是一段真实的门声，底下再垫一层合成的低音。录音的目录随 skill 附上，agent 不联网就能查找；大多数录音下载不到 1 MB。

**也需要配乐？** [music-skill](https://github.com/owoevan-dev/music-skill) 能写出可编辑的原创器乐和游戏循环音乐。两个都装好后，agent 能读出配乐的速度、段落和和弦，把主题旋律引用进音效，你也能在试听页上把音效叠在配乐上听。用其他工具做的配乐，也能从 MIDI 文件引用。配置 music-skill 的运行环境时，默认会一并安装 [Surge XT](https://surge-synthesizer.github.io)，它的效果器可以应用到单个音层上。两个 skill 都能单独使用。

## 更多内容

<a id="install"></a>

<details>
<summary><b>安装</b></summary>

**在哪里运行。** 这个 skill 在你自己的电脑上跑，agent 要能在本机执行命令。需要 Python 3.10 以上和 NumPy。请在这个仓库的文件夹里安装（已安装的 skill 文件夹内也有 `requirements.txt`，`doctor` 会打印命令）：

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

或把 `skills/sound-effects` 复制到你的 agent 的 skills 文件夹。

**可选。** 装了 [FFmpeg](https://ffmpeg.org)，才能导出 Ogg、MP3、FLAC，以及导入非 WAV 的音效。装了 [music-production](https://github.com/owoevan-dev/music-skill) skill（来自 music-skill），才能用采样乐器和 Surge XT 做音层。

**它会运行、下载和发送什么。** skill 在你的电脑上运行自己的 Python 脚本，以及你已安装的 FFmpeg，全程离线渲染。只有在你同意下载录音时才会联网，来源是本项目的 Release 或数据集在 Zenodo 的页面，每个文件都会比对公开的校验码。它不会发送你的任何东西；和一般下载一样，对方网站看得到你的网络地址和请求了哪些文件。详见 [PRIVACY.md](PRIVACY.md) 和 [SECURITY.md](SECURITY.md)。

</details>

<details>
<summary><b>使用方法</b></summary>

还可以这样说：

> 给我的解谜游戏做菜单音效：光标移动、选择、返回和轻柔的错误提示，要温暖、小声一点。

> 我需要一扇沉重的铁门，先嘎吱打开再砰地关上，用在恐怖游戏里。

> 给我的太空射击游戏做激光、等离子炮和大爆炸，然后导出给 Unity。

> 做一段夜景用的无缝雨声循环，十二秒，立体声。

</details>

<details>
<summary><b>录音，以及录下它们的人</b></summary>

只用合成的话，不需要其他东西。现实里存在的声音从录音做起，录音有两种：

- **FSD50K。** 本项目的 Release 收录了 [FSD50K](https://doi.org/10.5281/zenodo.4060432) 的一部分。这是西班牙庞培法布拉大学音乐技术研究组公开的研究数据集。收录的 6,718 段录音，都是作者在 [Freesound](https://freesound.org) 上以 CC0 贡献到公有领域、并经过本 skill 质量筛选的录音；读过说明后，来源、使用条件或内容仍有疑虑的一律不收。用它们做出来的音效不需要标注来源。Release 里列出每段录音的标题和页面，以及作者名称（名称是 email 的除外）。
- **你已经有的音效。** 把文件、文件夹或 zip 交给 agent。要拿它们做新的音效时（“用这些脚步声”），它会先导入，并把随附的许可内容拿给你确认一次。之后用到它们的渲染、试听页和导出，都会写出许可的要求并列出作者。只是要放进游戏的话，它会告诉你里面附了哪些许可说明。包里附的版权或免责声明，分享成品时要由你一并附上：导入时留下的文件在音效库里，其他的在你原来的包里。

如果这里面有你的录音，或用到了你的作品，而你不希望被收录，请[开一个 issue](https://github.com/owoevan-dev/sfx-skill/issues/new?template=remove_recording.yml)，我们会尽快从发布版中去掉。不需要 Freesound 账号。

这些录音都是创作者无偿分享给大家的。如果这个 skill 对你有帮助，可以这样支持他们：

- Freesound 由音乐技术研究组创立并维护，接受[捐款](https://freesound.org/donations/donate/)。
- 如果你在研究中使用 FSD50K，请[引用论文](THIRD_PARTY_NOTICES.md#recordings)。
- 每次渲染都会列出用到的录音，想在游戏的制作名单里感谢作者时可以直接用。

**为什么不收录创作者自己发布的素材包。** FSD50K 是研究团队公开发布的数据集，我们只从中挑选。创作者自己发布的素材包不一样：许多独立音效设计师免费公开了很棒的素材包，其中不少是 CC0，而他们自己的页面正是大家认识和支持他们的地方。许可也许允许重新打包，但我们宁可把你带到他们那里。喜欢什么就向创作者下载，再交给 agent 使用。

</details>

<details>
<summary><b>怎么测试的</b></summary>

每次改动都会在 Linux（Python 3.10、3.13、3.14）、macOS 和 Windows 上跑测试：渲染每个配方、测量结果，并拿响度计和 FFmpeg 对照。CI 还会在各系统渲染同一个项目并逐采样比对，在 Chromium、Firefox 和 WebKit 打开试听页，并把 Godot 导出实际导入 Godot。

光看测试结果，判断不出音效好不好，得实际听过才知道。

</details>

<details>
<summary><b>常见问题</b></summary>

**音效可以用在商业游戏吗？** 可以。用合成、Surge XT、skill 允许的乐器音色库、CC0 或公有领域录音，或你自己的录音做出来的音效，都不需要标注来源，也能用于任何用途。引用旋律的音效仍保有那段旋律原本的权利，所以请只引用你自己的音乐或你有权使用的音乐。录音的 CC0 标示是各作者自己的声明，不附任何保证，本项目也无法承诺每一段都正确。如果叠上你导入的其他许可录音，该音效就要遵守那份许可的条件，渲染结果、试听页和每次导出都会写明。

**哪些 agent 能用？** 任何能加载 Agent Skills 并运行 Python 的 agent：Claude Code（插件）、Codex，以及通过 `npx skills` 安装的其他 agent。

**需要网络或 GPU 吗？** 只有下载录音时需要网络，每段只要下载一次。渲染全程在 CPU 上离线完成。

**可以用我自己的音效吗？** 可以，把 WAV、FLAC、Ogg、MP3、AIFF、M4A 或 Opus 文件，或是装着这些文件的文件夹、zip 交给 agent 就好。让它留着，就会收进这个 skill 在你电脑上的音效库，记下每个的长度、音量和许可，喜欢的还可以标星星。agent 替下一个游戏找音效时，合用的里面，标了星星的排最前面，接着是你其他的音效，再来才是别的。名称、作者或许可写错了，之后也能改。

**我的 agent 本来就能做音效，还需要它吗？** 要把手上的音效放进游戏、想把音效留着下个游戏再用、想用真实录音而且每段的许可都要交代清楚、想先听几个再挑，或是整套做好之后还会一直改，它都帮得上忙。只要一两个简单的声音，或是从零做一大批小音效，让 agent 自己做就可以了。

**一定要下载录音吗？** 不用。界面、复古、科幻和魔法音效都是合成的。现实里存在的声音（人、动物、门、脚步、金属、水）会从真实录音做起，agent 会先问你一次，说明要几段、一共多大。你说不要，它就改用合成，并告诉你是哪几个。

</details>

<details>
<summary><b>局限</b></summary>

- agent 听不到声音。检查能找出问题，但成品还是要由人来听，skill 也要求 agent 绝不能声称自己听过。
- 它不是波形编辑器：没有可以拖拽的时间轴。你用说的，由 agent 去改。
- 它做的是离线文件，不是游戏运行时的音频引擎，也不会在运行时加进你的游戏。
- FSD50K 由社区录制，质量参差，也不是商业拟音音效库。近距离细听，顶尖的付费音效库仍然更好。
- 合成的金属、引擎等复杂物理声音，不如真实录音有说服力。
- 它不做语音和音乐。音乐请看 [music-skill](https://github.com/owoevan-dev/music-skill)。

</details>

## 文档

| | |
|---|---|
| [SKILL.md](skills/sound-effects/SKILL.md) | agent 最先读的一页，有小活儿用的命令 |
| [designing.md](skills/sound-effects/references/designing.md) | agent 怎么一层一层设计整套音效，以及所有命令 |
| [library.md](skills/sound-effects/references/library.md) | 你自己的音效库：收进音效、标星星、更正名称、作者和许可 |
| [sound-design.md](skills/sound-effects/references/sound-design.md) | 如何根据需求设计一整套音效，包括整体风格、各个音效的音层和录音的用法 |
| [project-format.md](skills/sound-effects/references/project-format.md) | 项目文件格式 |
| [categories.md](skills/sound-effects/references/categories.md)、[ui-sounds.md](skills/sound-effects/references/ui-sounds.md) | 配方、它们遵循的规则和来源 |
| [checks.md](skills/sound-effects/references/checks.md) | 响度步骤和各项测量的意义 |
| [export.md](skills/sound-effects/references/export.md) | 每个引擎会拿到什么 |

## 参与贡献

欢迎开 [issue](https://github.com/owoevan-dev/sfx-skill/issues) 报告错误或提供试听意见。有疑问或想法，请到 [Discussions](https://github.com/owoevan-dev/sfx-skill/discussions) 讨论。目前不接受外部的 Pull Request，原因和替代做法请见 [CONTRIBUTING.md](CONTRIBUTING.md)。

## 许可

本项目的代码和文档采用 [MIT](LICENSE) 许可。第三方素材保留各自的条款，列于 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
