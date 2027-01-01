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
  <a href="README.ja.md">日本語</a> ·
  <strong>한국어</strong>
</p>

<p align="center">
  <a href="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml"><img src="https://github.com/owoevan-dev/sfx-skill/actions/workflows/tests.yml/badge.svg" alt="Tests"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-111111" alt="Licence: MIT"></a>
  <img src="https://img.shields.io/badge/python-3.10%2B-111111" alt="Python 3.10 or newer">
</p>

<p align="center"><strong>효과음 한 세트를 통째로 디자인하고, 언제든 고치세요.</strong></p>

sfx-skill은 AI 에이전트가 게임 효과음 한 세트를 통째로 디자인하게 해 주는 [Agent Skill](https://agentskills.io)입니다. 먼저 세트 전체의 스타일을 정하고, 소리 하나하나를 레이어(어택, 바디, 묵직함을 더하는 저음, 테일)로 쌓고, 변형과 루프를 만들고, 라우드니스를 맞춘 뒤, 사용 중인 게임 엔진에 맞게 내보냅니다.

재료는 합성음, 실제 현장 녹음, 이미 가지고 있는 소리 모두 괜찮습니다. 한 세트를 디자인할 때는 모든 소리가 프로젝트 파일 안의 읽을 수 있는 설정이 됩니다. 몇 주 뒤에 문소리를 더 묵직하게 하고 싶어지면 그 레이어만 바꾸면 되고, 처음부터 다시 만들 필요가 없습니다.

작은 일은 명령 하나로 끝납니다. 동전 소리 하나, 메뉴 소리 한 벌, 다른 도구로 만든 소리가 든 폴더 같은 것들입니다. 파일은 게임의 소리 폴더에 바로 들어가고, 음량은 그곳에 있는 소리에 맞춥니다. 형식도 같습니다(WAV, Ogg, MP3, FLAC. 폴더의 소리가 MP3라면 반복되는 소리만 WAV로 만듭니다. MP3는 이음매가 끊기기 때문입니다). 원래 있던 파일은 바꾸지 않습니다. 각 파일을 무엇으로 만들었는지는 폴더 옆에 기록되므로, 다음 주에 동전 소리를 조금 높이고 싶어져도 고칠 수 있습니다. 마음에 드는 소리에 별표를 해 두면, 다음 게임에서 소리를 찾을 때 맞는 것이 맨 앞에 나옵니다.

## 들어보기

오리지널 게임의 짧은 장면과 효과음 여섯 가지입니다. 각 소리는 에이전트가 이 스킬로 합성음과 CC0 현장 녹음을 사용해 편집 가능한 레이어로 만들었습니다. 처음 나온 결과물을 다듬어 만든 예시입니다. 사람이 직접 여러 버전을 들어 보고 골랐고, 효과음 하나는 수정을 요청했습니다. 장면에 소리를 배치하고 믹싱하는 작업에는 별도 스크립트를 썼습니다.

**소리를 켜 주세요.** 《비 내리는 신사》, 0:40: 빗속에서 철문을 지나면 어둠 속의 괴물. 봉인과 일격 끝에 유물을 손에 넣고 다시 빗속으로. [MP3](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/the-rain-shrine.mp3)

https://github.com/user-attachments/assets/23ff56ba-839f-43e6-ab21-d8557511ab95

<sub>이 영상과 아래 효과음은 2026년 11월에 버전 0.1로 만들었습니다. 영상에는 실제 녹음 40개를 쓰고 합성한 소리를 겹쳤습니다. 이후 버전에서는 캐릭터가 가상 언어로 말하는 등 할 수 있는 일이 더 많아졌습니다.</sub>

<table>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3"><img src="assets/listen/iron-gate.jpg" alt="무거운 철문의 소리 스펙트로그램"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">무거운 철문</a></b><br>같은 문의 세 가지 버전: <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3">평범하게 닫힘</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3">훨씬 무겁고 종처럼 울리지 않음</a> / <a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3">천천히 밀어 열고 쾅 닫힘</a><br><sub>첫 번째는 묘지 철문 녹음 하나만 썼습니다. 세 번째는 삐걱거리는 나무 문, 닫히는 금속 문, 떨어지는 쇠사슬을 더해 모두 음을 낮추고, 합성한 낮은 충격음을 겹쳤습니다</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3"><img src="assets/listen/chain-seal.jpg" alt="사슬 봉인의 소리 스펙트로그램"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/chain-seal.mp3">사슬 봉인</a></b><br>양쪽에서 사슬이 조여 오고 마지막에 쇠를 내리치는 일격, 4초<br><sub>재료: 떨어지는 쇠사슬, 닫히는 금속 문, 거꾸로 재생한 징, 약 한 옥타브 낮춘 크리스털 벨과 싱잉볼</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3"><img src="assets/listen/swift-slash.jpg" alt="질풍참의 소리 스펙트로그램"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/swift-slash.mp3">질풍참</a></b><br>세 번의 베기와 마무리 일격, 2초<br><sub>재료: 검을 휘두르는 소리, 휘두른 나뭇가지와 플라스틱 관, 서로 맞부딪친 칼 두 자루와 주방 뒤집개 두 개, 찢어지는 종이와 천, 거꾸로 재생한 유리 깨지는 소리</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3"><img src="assets/listen/abyss-growl.jpg" alt="심연의 으르렁거림의 소리 스펙트로그램"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/abyss-growl.mp3">심연의 으르렁거림</a></b><br>녹음한 으르렁거림을 낮추고 겹쳐 더 거대한 생물로, 4초<br><sub>재료: 개의 으르렁거림과 거꾸로 재생한 숨소리. 둘 다 음을 낮추고 합성한 저음을 겹쳤습니다</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3"><img src="assets/listen/rain-and-thunder.jpg" alt="비와 먼 천둥의 소리 스펙트로그램"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rain-and-thunder-loop.mp3">비와 먼 천둥</a></b><br>24초 끊김 없는 루프<br><sub>재료: 서로 다른 빗소리 네 가지, 물방울, 먼 천둥에 합성한 바람 소리</sub></td>
<td width="33%" valign="top"><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3"><img src="assets/listen/rare-chest.jpg" alt="희귀 보물상자의 소리 스펙트로그램"></a><br><b><a href="https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/rare-chest.mp3">희귀 보물상자</a></b><br>픽셀 보물상자와 직접 만든 짧은 선율, 칩 음색만 사용, 3초<br><sub>녹음 없이 모든 음을 합성했습니다</sub></td>
</tr>
</table>

이 소리와 프로젝트 파일은 CC0입니다. 릴리스 [examples-1](https://github.com/owoevan-dev/sfx-skill/releases/tag/examples-1)에 [사용한 녹음 목록](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/CREDITS.md)과 함께 있습니다.

## 빠른 시작

1. 스킬을 설치합니다. Claude Code에서:

   ```
   /plugin marketplace add owoevan-dev/sfx-skill
   /plugin install sfx-skill@sfx-skill
   ```

   Codex와 다른 에이전트에서: `npx skills add owoevan-dev/sfx-skill`
2. 평소 말하듯 요청하거나, 가지고 있는 소리를 건넵니다:

   > 내 Godot RPG에 쓸 효과음을 만들어 줘. 돌길과 풀밭의 발소리, 칼 휘두르기와 타격, 묵직한 문, 동전, 메뉴 소리, 마을 환경음 루프.

   > 이 폴더에 내가 녹음한 발소리가 있어. 잡음을 빼고 한 걸음씩 나눠서 거인의 발소리로 바꿔 줘.

   > 이 소리들을 다른 소리와 어울리게 game/sounds에 넣어 줘.

3. 들어 봅니다. 작은 소리는 이미 게임 폴더에 들어 있습니다. 비교해 보고 싶으면 페이지를 달라고 하세요. 어떤 폴더의 소리든 재생할 수 있고, 표시한 내용은 에이전트에게 붙여 넣으면 됩니다. 한 세트를 디자인할 때는 항상 시청 페이지가 함께 나오며, 소리마다 유지·수정·제외를 고를 수 있습니다. 마음에 드는 소리가 있으면, 앞으로 만들 게임을 위해 별표를 해 달라고 에이전트에게 말해 주세요.

## 요청에서 효과음 한 세트까지

에이전트가 이미 게임을 만들고 있다면 각 소리가 무엇과 어울려야 하는지 알고 있습니다. 화면에서 무슨 일이 일어나는지, 얼마나 자주 반복되는지, 동시에 무엇이 울리는지. 스킬은 다음 순서로 진행합니다.

1. **스타일을 정합니다.** 게임의 세계와 재질, 소리가 필요한 이벤트, 루프할 것을 정리해 세트 전체가 공유하는 스타일과 공간을 정합니다.
2. **레이어로 디자인합니다.** 레이어마다 음원, 길이, 음높이, 필터, 음량 변화가 있습니다. 재질, 크기, 힘을 표현하는 규칙은 출처와 함께 가이드에 있습니다. 43개의 레시피는 손봐서 쓰는 출발점입니다.
3. **세트를 맞춥니다.** 각 소리를 변형과 함께 48 kHz 24-bit WAV로 출력하고, 세트 전체를 트루 피크 상한 아래에서 같은 라우드니스로 맞춥니다.
4. **듣지 못하는 에이전트 대신 검사합니다.** 스킬이 각 파일을 측정합니다. 클릭, 잘린 끝부분, 루프 이음새, 가장 큰 순간, 대역별 시간 변화입니다.
5. **직접 듣습니다.** 시청 페이지는 파일 하나입니다. 각 변형, 빠른 연타, 루프를 재생하고, 게임 음악 위에 겹쳐서도 들을 수 있습니다.
6. **짚어 준 곳을 고칩니다.** 바뀐 소리는 이전 버전과 비교해 들을 수 있습니다.
7. **게임에 넣습니다.** Godot, Unity, Unreal, Roblox, 웹용 파일과 권장 설정이 담긴 매니페스트를 출력합니다. Godot와 Unity 내보내기는 실제로 엔진에 가져와 확인했습니다. Unreal과 Roblox 내보내기는 각 엔진의 문서를 따랐으며, 사용해 본 결과를 [알려 주시면](https://github.com/owoevan-dev/sfx-skill/issues) 큰 도움이 됩니다.

**캐릭터도 실제 말 없이 말할 수 있습니다.** 대사는 가상 언어의 음절이 되고, 문장 부호와 강조할 낱말에 맞춘 억양이 들어가며, 대화창에 글자가 나오는 때를 맞춘 타이밍 표가 붙습니다. 글자마다 울리는 블립, 어떤 글에도 쓰는 음절 뱅크, 그 캐릭터 자신의 짧은 외침도 있습니다. 목소리는 캐릭터에 맞게 양식화한 것으로, 실제 사람을 흉내 내지 않습니다.

## 언제든 고칠 수 있습니다

어디가 다른지 평소 말하듯 알려 주면, 에이전트가 그 레이어를 바꾸고 다시 렌더링합니다.

> 문이 너무 밝고 닫히는 소리가 늦어. 그 두 가지를 고쳐서 다시 렌더링해 줘.

> 칼 타격음을 더 무겁게, 더 밝게, 더 짧게, 세 가지 버전으로 줘.

같은 철문을 두 번 고친 결과입니다: [평범하게 닫힘](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-1.mp3) → [훨씬 무겁고 종처럼 울리지 않음](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-2.mp3) → [천천히 밀어 열고 쾅 닫힘](https://github.com/owoevan-dev/sfx-skill/releases/download/examples-1/iron-gate-3.mp3). 이미 가지고 있는 소리도 똑같이 고칠 수 있습니다. 나누고, 잡음을 빼고, 더 낮고 크게 만들고, 늘리고, 공간을 더하고, 루프로 만들고, 세트의 음량에 맞춥니다.

## 소리는 어디서 오나요

| 출처 | 잘 맞는 소리 | 필요한 것 |
|---|---|---|
| 현장 녹음 | 현실에 있는 소리: 사람, 동물, 문, 발소리, 금속, 물 | CC0 녹음 6,718개 가운데 세트에 필요한 것만, 에이전트가 물어본 뒤 내려받음 |
| 합성 | 현실에 없는 소리: UI, 레트로, SF, 마법 | 더 설치할 것 없음 |
| 내 파일 | 직접 녹음했거나, 샀거나, 내려받았거나, 다른 도구로 만든 소리 | 파일이나 폴더, zip을 에이전트에게 건네기 |
| Surge XT와 샘플 악기 | 음색이 저절로 변하고 여운이 남는 소리, 선율 | [music-skill](https://github.com/owoevan-dev/music-skill) 설치 |

서로 겹쳐 쓸 수도 있습니다. 묵직한 문이라면 실제 문 녹음 아래에 합성한 저음을 깔 수 있습니다. 녹음 목록은 스킬에 들어 있어 에이전트가 오프라인으로 찾을 수 있고, 대부분 내려받는 크기가 1 MB 미만입니다.

**음악도 필요하신가요?** [music-skill](https://github.com/owoevan-dev/music-skill)은 편집 가능한 음표로 독창적인 기악곡과 게임용 루프를 만듭니다. 둘 다 설치하면 에이전트가 음악의 템포, 구간, 화성을 읽고 주제 선율을 효과음에 인용할 수 있으며, 시청 페이지에서 효과음을 음악 위에 겹쳐 들을 수 있습니다. 다른 도구로 만든 음악도 MIDI 파일에서 인용할 수 있습니다. music-skill의 기본 설치에는 [Surge XT](https://surge-synthesizer.github.io)도 포함되며, 그 이펙트는 레이어 하나에 걸 수 있습니다. 두 스킬은 각각 따로 사용할 수 있습니다.

## 더 알아보기

<a id="install"></a>

<details>
<summary><b>설치</b></summary>

**어디서 실행되나요.** 여러분의 컴퓨터에서, 그곳에서 명령을 실행할 수 있는 에이전트를 통해 실행됩니다. Python 3.10 이상과 NumPy가 필요합니다. 이 저장소 폴더에서 설치하세요(설치된 스킬 폴더에도 `requirements.txt`가 있고, `doctor`가 명령을 알려 줍니다):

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

**다른 에이전트**

```
npx skills add owoevan-dev/sfx-skill
```

또는 `skills/sound-effects`를 에이전트의 skills 폴더에 복사합니다.

**선택 사항.** Ogg, MP3, FLAC 내보내기와 WAV가 아닌 소리 가져오기에는 [FFmpeg](https://ffmpeg.org)가 필요합니다. 샘플 악기와 Surge XT 레이어에는 [music-production](https://github.com/owoevan-dev/music-skill) 스킬(music-skill에 포함)이 필요합니다.

**무엇을 실행하고, 받고, 보내나요.** 스킬은 여러분의 컴퓨터에서 자체 Python 스크립트와 (있다면) FFmpeg를 실행하고 오프라인으로 렌더링합니다. 네트워크는 녹음 다운로드에 동의했을 때만 쓰며, 이 프로젝트의 릴리스나 Zenodo의 데이터셋 페이지에서 받습니다. 모든 파일은 공개된 체크섬과 대조합니다. 여러분의 것은 아무것도 보내지 않습니다. 일반 다운로드와 마찬가지로, 해당 사이트에는 네트워크 주소와 요청한 파일이 보입니다. 자세한 내용은 [PRIVACY.md](PRIVACY.md)와 [SECURITY.md](SECURITY.md)를 보세요.

</details>

<details>
<summary><b>사용법</b></summary>

이런 식으로도 요청할 수 있습니다:

> 내 퍼즐 게임의 메뉴 소리를 만들어 줘. 커서 이동, 선택, 뒤로, 부드러운 오류음. 따뜻하고 작게.

> 공포 게임에 쓸, 삐걱대며 열리고 쾅 닫히는 무거운 철문이 필요해.

> 우주 슈팅 게임의 레이저, 플라스마 포, 큰 폭발을 만들고 Unity용으로 내보내 줘.

> 밤 장면에 쓸 12초짜리 스테레오 빗소리 심리스 루프를 만들어 줘.

</details>

<details>
<summary><b>녹음, 그리고 그것을 녹음한 사람들</b></summary>

합성만 쓴다면 다른 것은 필요 없습니다. 현실에 있는 소리는 녹음에서 시작하며, 녹음은 두 가지입니다:

- **FSD50K.** 이 프로젝트의 릴리스에는 폼페우 파브라 대학교 Music Technology Group이 공개한 연구 데이터셋 [FSD50K](https://doi.org/10.5281/zenodo.4060432)의 일부가 들어 있습니다. 작성자가 [Freesound](https://freesound.org)에서 CC0로 퍼블릭 도메인에 기증했고 이 스킬이 품질을 검사한 녹음 6,718개이며, 설명을 읽었을 때 출처, 이용 조건, 내용에 의문이 남는 것은 제외했습니다. 이것으로 만든 소리에는 출처 표시가 필요 없습니다. 릴리스에는 각 녹음의 제목과 페이지, 그리고 작성자 이름(이름이 이메일 주소인 경우 제외) 목록이 있습니다.
- **이미 가지고 있는 소리.** 파일이나 폴더, zip을 에이전트에게 건네세요. 그것으로 새 소리를 만들 때("이 발소리를 써 줘")는 먼저 가져옵니다. 에이전트는 함께 온 라이선스 내용을 보여 주고 한 번 확인받습니다. 이후 그것을 쓴 렌더링 결과, 시청 페이지, 내보내기에는 라이선스의 조건과 크레딧이 적힙니다. 게임에 넣기만 할 때는 함께 온 라이선스 문서가 있으면 알려 줍니다. 팩에 들어 있던 저작권 표시나 면책 고지는 공유할 때 직접 함께 전달하세요. 가져올 때 남겨 둔 문서는 라이브러리에, 그 밖의 것은 원래 팩에 있습니다.

이 안에 여러분의 녹음이나 여러분의 작품이 들어간 소리가 있고 포함되기를 원하지 않는다면 [이슈를 열어 주세요](https://github.com/owoevan-dev/sfx-skill/issues/new?template=remove_recording.yml). 최대한 빨리 릴리스에서 빼겠습니다. Freesound 계정은 없어도 됩니다.

이 녹음들은 만든 분들이 무료로 나눠 주신 것입니다. 이 스킬이 도움이 되었다면 다음과 같은 방법으로 그분들을 응원할 수 있습니다:

- Freesound는 Music Technology Group이 시작하고 운영하며 [기부](https://freesound.org/donations/donate/)를 받습니다.
- 연구에 FSD50K를 쓴다면 [논문을 인용해 주세요](THIRD_PARTY_NOTICES.md#recordings).
- 렌더링할 때마다 사용한 녹음이 나열됩니다. 게임 크레딧에서 제작자에게 고마움을 전하고 싶을 때 그대로 쓸 수 있습니다.

**사운드 디자이너가 직접 낸 팩을 싣지 않는 이유.** FSD50K는 연구팀이 공개한 데이터셋이고, 우리는 그중에서 고를 뿐입니다. 디자이너가 직접 낸 팩은 다릅니다. 많은 독립 사운드 디자이너가 훌륭한 팩을 무료로, 종종 CC0로 공개합니다. 그리고 그들의 페이지야말로 사람들이 그들을 알고 응원하는 곳입니다. 라이선스가 재포장을 허용하더라도 우리는 여러분을 그들에게 안내하고 싶습니다. 마음에 드는 것은 제작자에게서 내려받아 에이전트에게 건네주세요.

</details>

<details>
<summary><b>테스트 방법</b></summary>

변경할 때마다 Linux(Python 3.10, 3.13, 3.14), macOS, Windows에서 테스트를 실행합니다. 모든 레시피를 렌더링해 측정하고, 라우드니스 미터를 FFmpeg와 대조합니다. CI는 또한 같은 프로젝트를 각 시스템에서 렌더링해 샘플 단위로 비교하고, 시청 페이지를 Chromium, Firefox, WebKit에서 열고, Godot 내보내기를 Godot에서 직접 가져옵니다.

이런 테스트로는 효과음이 좋은지 판단할 수 없습니다. 직접 들어 봐야 알 수 있습니다.

</details>

<details>
<summary><b>자주 묻는 질문</b></summary>

**상업용 게임에 써도 되나요?** 네. 합성, Surge XT, 스킬이 허용하는 악기 뱅크, CC0나 퍼블릭 도메인 녹음, 또는 본인의 녹음으로 만든 소리는 출처 표시 없이 어떤 용도로든 쓸 수 있습니다. 선율을 인용한 소리에는 그 선율의 권리가 그대로 남으므로, 본인의 음악이나 사용이 허락된 음악만 인용하세요. 녹음의 CC0 표시는 각 작성자 본인의 선언이고 보증이 따르지 않으므로, 이 프로젝트도 모두 옳다고 약속할 수는 없습니다. 다른 라이선스의 녹음을 가져와 겹치면 그 소리에 해당 라이선스의 조건이 적용되며, 렌더링 결과, 시청 페이지, 각 내보내기에 명시됩니다.

**어떤 에이전트에서 쓸 수 있나요?** Agent Skills를 불러오고 Python을 실행할 수 있는 에이전트입니다. Claude Code(플러그인), Codex, `npx skills`를 통한 다른 에이전트.

**인터넷이나 GPU가 필요한가요?** 인터넷은 녹음을 내려받을 때만 필요하고, 같은 녹음은 한 번이면 됩니다. 렌더링은 CPU로 오프라인에서 합니다.

**제 소리를 쓸 수 있나요?** 네. WAV, FLAC, Ogg, MP3, AIFF, M4A, Opus 파일이나 그 파일이 든 폴더, zip을 에이전트에게 건네세요. 보관해 달라고 하면 컴퓨터에 있는 이 스킬의 라이브러리에 들어가고 길이, 음량, 라이선스도 기록됩니다. 마음에 드는 소리에는 별표를 할 수 있습니다. 에이전트가 다음 게임에 필요한 소리를 찾을 때, 맞는 소리 가운데 별표한 것이 맨 앞에 오고 나머지 내 소리, 그 밖의 소리 순으로 나옵니다. 이름, 만든 사람, 라이선스가 잘못되었으면 나중에 고칠 수 있습니다.

**에이전트가 이미 효과음을 만들 수 있는데, 필요한가요?** 이미 가진 소리를 게임에 어울리게 넣을 때, 소리를 모아 두고 다음 게임에서도 쓰고 싶을 때, 실제 녹음을 쓰면서 하나하나의 라이선스를 분명히 하고 싶을 때, 몇 가지를 들어 보고 고르고 싶을 때, 한 세트를 만든 뒤에도 계속 고칠 때 도움이 됩니다. 간단한 소리 한두 개나, 짧은 효과음을 처음부터 한꺼번에 많이 만드는 일이라면 에이전트 혼자로도 충분합니다.

**녹음이 꼭 필요한가요?** 아니요. UI, 레트로, SF, 마법 소리는 합성합니다. 현실에 있는 소리(사람, 동물, 문, 발소리, 금속, 물)는 녹음에서 시작하며, 에이전트가 세트마다 한 번 몇 개이고 모두 얼마나 큰지 알려 주고 물어봅니다. 거절하면 그 소리도 합성하고 어떤 소리인지 알려 줍니다.

</details>

<details>
<summary><b>한계</b></summary>

- 에이전트는 소리를 듣지 못합니다. 검사는 문제의 위치를 알려 줄 뿐이고 결과는 사람이 들어야 하며, 스킬은 에이전트에게 들었다고 주장하지 말라고 지시합니다.
- 파형 편집기가 아닙니다. 끌어서 움직이는 타임라인이 없고, 고칠 곳을 말하면 에이전트가 바꿉니다.
- 오프라인 파일을 만듭니다. 런타임 오디오 엔진이 아니며 게임 실행 중에는 아무것도 더하지 않습니다.
- FSD50K는 커뮤니티가 녹음해서 품질이 고르지 않고, 상업용 폴리 라이브러리가 아닙니다. 가까이서 비교하면 최고의 유료 라이브러리가 여전히 앞섭니다.
- 합성한 금속, 엔진 같은 복잡한 물리적 소리는 녹음만큼 설득력이 없습니다.
- 음성이나 음악은 만들지 않습니다. 음악은 [music-skill](https://github.com/owoevan-dev/music-skill)을 보세요.

</details>

## 문서

| | |
|---|---|
| [SKILL.md](skills/sound-effects/SKILL.md) | 에이전트가 가장 먼저 읽는 한 페이지, 작은 일을 위한 명령 |
| [designing.md](skills/sound-effects/references/designing.md) | 한 세트를 레이어로 디자인하는 방법과 모든 명령 |
| [library.md](skills/sound-effects/references/library.md) | 내 라이브러리: 소리 보관하기, 별표하기, 이름과 만든 사람, 라이선스 고치기 |
| [sound-design.md](skills/sound-effects/references/sound-design.md) | 요청에 맞춰 효과음 한 세트를 만드는 방법: 전체 스타일, 효과음별 레이어 구성, 녹음 활용 |
| [project-format.md](skills/sound-effects/references/project-format.md) | 프로젝트 파일 |
| [categories.md](skills/sound-effects/references/categories.md), [ui-sounds.md](skills/sound-effects/references/ui-sounds.md) | 레시피와 그 규칙 및 출처 |
| [checks.md](skills/sound-effects/references/checks.md) | 레벨 단계와 각 측정의 의미 |
| [export.md](skills/sound-effects/references/export.md) | 각 엔진이 받는 것 |

## 기여

버그 보고와 청취 의견은 [이슈](https://github.com/owoevan-dev/sfx-skill/issues)로, 질문과 아이디어는 [Discussions](https://github.com/owoevan-dev/sfx-skill/discussions)로 부탁드립니다. 외부 Pull Request는 현재 받지 않습니다. 이유와 대안은 [CONTRIBUTING.md](CONTRIBUTING.md)에 있습니다.

## 라이선스

이 프로젝트의 코드와 문서는 [MIT](LICENSE)입니다. 제3자 자료는 각자의 조건을 따르며 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)에 나열되어 있습니다.
