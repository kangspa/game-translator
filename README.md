# game-translator

실행 중인 싱글플레이 게임을 골라, 게임 안의 텍스트를 한국어 등 원하는 언어로 바꿔 주는 Windows 프로그램입니다.

Steam으로 설치한 게임 중 아래 게임을 번역합니다.

| 게임 | 방식 |
| --- | --- |
| Unity (Mono) | BepInEx 5 + XUnity.AutoTranslator |
| Unity (IL2CPP) | BepInEx 6 + XUnity.AutoTranslator |
| Hollow Knight: Silksong | Unity (Mono) 방식 + `plugins/teamcherry` |
| Slay the Spire 2 (설치한 모드 포함) | 게임의 모드 폴더에 넣는 `plugins/sts2` |
| Unreal (4.27, 5.8에서 확인) | UE4SS 4.0 + `src/game_translator/plugins/unreal` |

그 밖의 Godot 게임, 32비트 Unity (IL2CPP) 게임, 개발사가 파일을 잠가 둔 게임은 아직 지원하지 않습니다. 앱의 게임 목록에 이유가 나옵니다.

Unreal은 개발사가 엔진을 많이 고친 게임(예: Sifu)에서 동작하지 않습니다. 게임을 한 번 켜 봐야 알 수 있고, 안 되면 앱이 알려 줍니다. 메뉴와 대사 같은 화면 글자(UMG의 TextBlock, RichTextBlock)만 바꾸고, 그림이나 영상 속 글자, 3D 공간에 놓인 글자, 게임이 매 순간 계산하는 글자, 1000자가 넘는 글은 바꾸지 않습니다.

안티 치트가 있거나 온라인 대전 게임이면 번역하지 않습니다. 앱이 알아보지 못하는 온라인 게임도 있으니, 다른 사람과 함께 하는 게임에는 쓰지 마세요. 계정이 정지될 수 있습니다.

## 사용법

1. 앱을 켜고, 번역할 게임을 켭니다.
2. 앱에서 게임 옆의 "번역 시작"을 누릅니다. 이후에는 창에 나오는 안내를 따릅니다.
   - 게임마다 처음 한 번은 게임을 껐다가 켜야 합니다. Unity (IL2CPP) 게임은 그때 켜지는 데 1분쯤 걸립니다.
   - 게임을 앱보다 먼저 켰을 때도 다시 켜야 할 수 있습니다.
   - 번역 모델마다 처음 한 번은 모델을 내려받습니다(기본 약 2GB, Gemma 약 5GB).
3. 번역이 시작되면 창이 숨습니다. 작업 표시줄 오른쪽 끝의 책 아이콘을 누르면 다시 열립니다.

게임을 원래대로 되돌리려면 게임을 끄고 목록에서 "원래대로 되돌리기"를 누릅니다.

모델, 번역 기록, 설정은 `%LOCALAPPDATA%\game-translator`에 있습니다.

## 번역 모델

앱의 "번역 모델"에는 비교를 통과한 모델만 나옵니다. 모델을 바꾸면 게임을 한 번 껐다 켜야 하고, 번역 기록은 모델마다 따로 쌓입니다.

| 모델 (`Q4_K_M`) | 내려받기 | 그래픽 메모리 | 한 줄 (중간값) | 틀리거나 못 옮긴 줄 |
| --- | --- | --- | --- | --- |
| PLaMo 3 Translate 2B (기본) | 1.8GB | 1.8GB | 0.22초 | 9.4% |
| Gemma 4 E4B | 5.0GB | 3.1GB | 0.28초 | 9.3% |

PLaMo는 [PLaMo Community License](https://plamo.preferredai.jp/info/plamo-community-license-en)를 따릅니다. 개인·비상업 용도는 무료입니다. 사업에 쓰려면(이 앱을 팔거나 상품에 넣는 것도 포함) 먼저 Preferred Networks에 등록하거나 Gemma를 고르세요. 매출이 10억 엔을 넘으면 등록 대신 따로 계약해야 합니다. 앱과 함께 배포할 때는 "Built with PLaMo" 표시와 라이선스 안내를 빼지 마세요. Built with PLaMo.

### 비교 방법과 뺀 모델

2026-12-31, RTX 5060 Ti 16GB에서 쟀습니다. 게임 6종과 Slay the Spire 2 모드의 글 88개를 영어, 일본어, 중국어에서 한국어로 옮겼습니다(모델마다 236줄). 모델 이름을 가린 채 AI 심사자 둘이 따로 채점했습니다. "틀리거나 못 옮긴 줄"은 뜻이 틀린 줄과 앱이 원문을 그대로 보여 준 줄의 합입니다. 이 비율이 Gemma 4 E4B보다 5%포인트 넘게 높거나, Gemma 4 E4B보다 느리면 뺐습니다. 위 표는 PLaMo 두 크기를 넣은 두 번째 채점의 값이고, 아래 모델들을 뺀 첫 채점에서 Gemma 4 E4B는 8.0%였습니다. 한국어가 아닌 언어로 옮기는 품질은 재지 않았습니다.

| 뺀 모델 | 이유 |
| --- | --- |
| Qwen3.5 2B | 58%를 틀리거나 못 옮김 |
| Qwen3.5 4B | 33%, 속도는 Gemma 4 E4B와 비슷함 |
| Qwen3.5 0.8B | 채점 전에 제외: 20%를 못 옮김 |
| Gemma 4 E2B | 21% |
| Hy-MT3 1.8B (Tencent) | `Q8_0` 14%, `Q4_K_M` 15%. 기준을 조금 넘음 |
| Hy-MT3 7B | 한 줄 0.54초, 그래픽 메모리 5.4GB |
| Index-Translate 2B | 18% |
| Nemotron E2B | 20% |
| PLaMo 3 Translate 0.8B | 25%. 한 줄 0.12초로 빠르지만 영어와 중국어를 자주 틀림 |
| Rosetta 4B | 한 줄 0.32초로 Gemma 4 E4B보다 느림 |
| Anyder 1B, Zhiyi 0.5B, LFM3 1.7B, Kanana-2 3B | 채점 전에 제외: 11~44%를 못 옮김 |
| Firefox 번역기, QuickMT (CPU) | 채점 전에 제외: 17~28%를 못 옮기고 글자가 깨짐 |

### 엔진

모델은 PyTorch(`.pth`)가 아니라 4비트로 줄인 GGUF 파일이고, C++로 만든 llama.cpp의 Vulkan 빌드로 돌립니다. 엔진은 직접 재지 않고 공개된 기록을 따랐습니다(2026-12-31 확인).

- ONNX Runtime: PyTorch보다는 빠르지만 llama.cpp보다 빠르다는 최근 기록은 없습니다. RTX 3080에서 Hy-MT3 1.8B는 [llama.cpp Vulkan이 초당 약 318토큰](https://huggingface.co/febilly/Hy-MT3-1.8B-StreamRevise-GGUF), [ONNX가 약 167~182토큰](https://huggingface.co/skywood/realtrans-hy-mt3-1.8b-onnx)입니다(잰 사람과 PC는 다름).
- TensorFlow: [2.10 뒤로 Windows에서 GPU를 쓰지 못합니다](https://www.tensorflow.org/install/pip). 후속인 LiteRT는 [llama.cpp를 이긴 기록](https://developers.googleblog.com/run-gemma-4-faster-on-desktop-with-new-litert-accelerators/)이 있지만, 아직 [Gemma 4 26B만 지원](https://developers.google.com/edge/litert/next/nvidia)합니다.
- llama.cpp의 CUDA 빌드: RTX 5060 Ti에서 쓰기 속도가 Vulkan과 같고, 내려받기는 31MB에서 657MB로 늘어납니다. AMD와 Intel 그래픽 카드에서는 돌지 않습니다.

## 실행

```bash
uv sync
uv run game-translator
```

## 검사

```bash
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

## exe 만들기

```bash
uv run pyinstaller --noconfirm game-translator.spec
```

`dist/game-translator.exe`가 생깁니다.

## 게임 플러그인 다시 만들기

`plugins/`의 C# 코드를 고쳤을 때만 필요합니다. .NET 9 SDK와 해당 게임이 있어야 합니다. 결과 파일은 `src/game_translator/plugins/`에 들어갑니다.

```bash
dotnet build plugins/sts2 -c Release -p:GameDir="<Slay the Spire 2 폴더>"
dotnet build plugins/teamcherry -c Release -p:GameDir="<Hollow Knight Silksong 폴더>" -p:BepInExDir="<압축을 푼 BepInEx 폴더>"
dotnet build plugins/il2cpp -c Release -p:BepInExDir="<이 앱으로 번역해 본 64비트 Unity (IL2CPP) 게임의 BepInEx 폴더>"
```
