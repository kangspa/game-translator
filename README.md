# game-translator

싱글플레이 게임을 골라 켜면, 게임 안의 텍스트를 한국어로 바꿔 주는 Windows 프로그램입니다. 영어, 일본어, 중국어(간체)로도 바꿀 수 있습니다.

- **게임 화면 안에서 바뀝니다.** 위에 덧씌우는 창이 아니라 게임의 글자를 번역문으로 바꿉니다.
- **정해 둔 게임만 되는 것이 아닙니다.** Steam으로 설치한 Unity, Unreal 게임이면 미리 등록하거나 설정하지 않고 번역해 볼 수 있습니다.
- **번역은 내 PC에서 합니다.** 게임의 글을 인터넷으로 보내지 않습니다. 인터넷은 필요한 파일을 받을 때만 씁니다.

## 어떤 게임을 번역하나

Steam으로 설치한 **Unity 게임과 Unreal 게임**, 그리고 Slay the Spire 2를 번역합니다. 아래 표는 테스트해 본 게임일 뿐이고, 표에 없는 게임도 같은 방식으로 번역합니다. 안 되는 것을 미리 알 수 있는 게임은 앱의 게임 목록에 이유가 나오고, 나머지는 번역을 시작해 보면 알 수 있습니다.

### 테스트한 게임

2026년 12월에 직접 켜서 확인한 게임입니다. Slay the Spire 2를 뺀 나머지는 되돌린 뒤 게임 폴더가 처음과 같은지도 비교했습니다.

| 게임 | 엔진 | 결과 |
| --- | --- | --- |
| Peglin | Unity (Mono) | 번역됨 |
| Hollow Knight: Silksong | Unity (Mono) | 번역됨. 메뉴와 대사 |
| SANABI | Unity 2019.4 (IL2CPP) | 글자가 바뀌는 것만 확인. 번역 모델 대신 시험용 글을 넣음 |
| BALL x PIT | Unity 6.0 (IL2CPP) | 번역됨 |
| 그 밖의 게임 1종 | Unity 6.3 (IL2CPP) | 번역됨 |
| Lies of P | Unreal 4.27 | 번역됨. 메뉴와 로딩 문구 |
| 그 밖의 게임 1종 | Unreal 5.8 | 번역됨. 메뉴와 대사 |
| Slay the Spire 2 | Godot | 번역됨. 설치한 모드의 글 포함 |
| Sifu | Unreal 4.26 (개발사가 고친 엔진) | 안 됨. 앱이 안 된다고 알려 줌 |

### 안 되는 게임

- Slay the Spire 2가 아닌 Godot 게임, 32비트 Unity (IL2CPP) 게임, 개발사가 파일을 잠가 둔 게임, 글자를 그리는 방식이 특이한 일부 Unity 게임, 다른 모드 도구(UE4SS)를 이미 넣어 둔 Unreal 게임, 그 밖의 엔진으로 만든 게임. 앱의 게임 목록에서 맨 아래 "아직 번역할 수 없는 게임"을 펼치면 이유가 나옵니다.
- Steam으로 설치하지 않은 게임. 앱의 목록에 나오지 않습니다.
- 개발사가 엔진을 많이 고친 Unreal 게임. 게임을 한 번 켜 봐야 알 수 있고, 안 되면 앱이 알려 줍니다.
- **안티 치트가 있거나 온라인으로 하는 게임.** 계정이 정지될 수 있어 번역하지 않습니다. 앱이 알아보지 못하는 온라인 게임도 있으니, 다른 사람과 함께 하는 게임에는 쓰지 마세요.

되는 게임에서도 그림이나 영상 속 글자는 바꾸지 않습니다. Unity와 Unreal 게임에서는 1000자가 넘는 글도 바꾸지 않습니다. Unreal 게임은 메뉴와 대사 같은 화면 글자(UMG의 TextBlock, RichTextBlock)만 바꾸고, 3D 공간에 놓인 글자와 게임이 매 순간 계산하는 글자는 바꾸지 않습니다.

## 설치

### 1. 필요한 프로그램 설치하기

처음 쓰는 PC라면 **Visual C++ 재배포 가능 패키지**부터 설치하세요. 이것이 없으면 번역 모델이 켜지지 않습니다. 나머지는 보통 이미 있습니다.

| 프로그램 | 설치해야 하는 PC | 받는 곳 |
| --- | --- | --- |
| Microsoft Visual C++ 재배포 가능 패키지 (x64) | **처음 쓰는 PC 모두.** 이미 있으면 설치 프로그램이 알려 줍니다. | [바로 받기](https://aka.ms/vc14/vc_redist.x64.exe) · [안내 페이지](https://learn.microsoft.com/ko-kr/cpp/windows/latest-supported-vc-redist) |
| 그래픽 드라이버 | 그래픽 카드 회사의 드라이버를 설치한 적이 없는 PC. 없어도 번역되지만 느립니다. 어느 회사 것인지는 작업 관리자의 "성능" 탭에서 GPU를 누르면 나옵니다. | [NVIDIA](https://www.nvidia.com/ko-kr/drivers/) · [AMD](https://www.amd.com/ko/support/download/drivers.html) · [Intel](https://www.intel.co.kr/content/www/kr/ko/download-center/home.html) |
| Microsoft Edge WebView2 런타임 | Windows 10에서 앱 창이 비어 있거나 깨져 보일 때. Windows 11에는 들어 있습니다. | [바로 받기](https://go.microsoft.com/fwlink/p/?LinkId=2124703) · [안내 페이지](https://developer.microsoft.com/ko-kr/microsoft-edge/webview2/) |
| .NET Framework 4.8 | 1903보다 오래된 Windows 10. 그 뒤의 Windows 10과 Windows 11에는 들어 있습니다. | [안내 페이지](https://dotnet.microsoft.com/ko-kr/download/dotnet-framework/net48) |
| Steam | 번역할 게임이 아직 없는 PC | [안내 페이지](https://store.steampowered.com/about/) |

PC는 이 정도면 됩니다.

- 64비트 Windows 10 또는 11
- 빈 공간 약 3GB. Gemma 모델까지 쓰면 약 8GB
- 그래픽 메모리는 게임이 쓰는 것 말고 1.8GB(Gemma는 3.1GB)가 더 있으면 좋습니다. NVIDIA 카드(RTX 5060 Ti)에서만 시험했습니다. 그래픽 카드를 쓰지 못하는 PC에서는 CPU로 번역합니다(Ryzen 5 9600X에서 세 줄을 옮겨 보니 한 줄에 0.3~1.3초).

Python, .NET SDK, 모드 도구는 설치하지 않아도 됩니다. 번역에 필요한 아래 파일은 앱이 알아서 받습니다.

| 앱이 받는 것 | 쓰는 곳 |
| --- | --- |
| [llama.cpp](https://github.com/ggml-org/llama.cpp) | 번역 모델을 돌리는 엔진 |
| [PLaMo 3 Translate 2B](https://huggingface.co/pfnet/plamo-3-translate-2b-GGUF) 또는 [Gemma 4 E4B](https://huggingface.co/unsloth/gemma-4-E4B-it-GGUF) | 번역 모델 |
| [BepInEx](https://github.com/BepInEx/BepInEx), [XUnity.AutoTranslator](https://github.com/bbepis/XUnity.AutoTranslator) | Unity 게임 |
| [UE4SS](https://github.com/UE4SS-RE/RE-UE4SS) | Unreal 게임 |

### 2. 앱 받기

[Releases](https://github.com/kangspa/game-translator/releases/latest)에서 `game-translator.exe`를 받아 원하는 폴더에 둡니다. 설치 과정은 없고, 이 파일 하나가 앱 전부입니다.

이전 버전을 쓰고 있다면 작업 표시줄의 책 아이콘을 오른쪽 클릭해 "끝내기"를 누른 뒤 새 파일로 바꿉니다. 그러지 않으면 새 파일을 켜도 이전 버전의 창이 열립니다. 게임은 되돌리지 않아도 됩니다.

Edge가 "일반적으로 다운로드되지 않습니다"라며 막으면 다운로드 목록에서 이 파일의 `…` 메뉴를 열고 "유지"를 고릅니다.

받은 파일이 원본인지 확인하려면 PowerShell에서 아래 명령을 실행해, 나온 값을 릴리즈 글의 SHA-256과 비교합니다. 다른 폴더에 받았으면 경로를 바꾸세요.

```powershell
Get-FileHash "$HOME\Downloads\game-translator.exe"
```

### 3. 처음 켜기

`game-translator.exe`를 두 번 누릅니다. 이 앱에는 개발자 서명이 없어서 Windows가 막을 수 있습니다.

- **"Windows의 PC 보호" 창이 나오면** "추가 정보"를 누르고 "실행"을 누릅니다.
- **스마트 앱 컨트롤이 막으면** 이 앱만 따로 허용할 방법이 없습니다. 스마트 앱 컨트롤을 꺼야 쓸 수 있는데, 그러면 다른 앱도 검사하지 않으니 [Microsoft의 설명](https://support.microsoft.com/ko-kr/windows/smart-app-control-faq-285ea03d-fa88-4d56-882e-6698afdb7003)을 읽고 정하세요.

## 사용법

1. 게임을 켜지 말고 앱부터 켭니다.
2. 창 아래쪽에서 번역할 언어와 번역 모델을 고릅니다. 그대로 두면 한국어와 PLaMo입니다.
3. 게임 옆의 "번역하며 켜기"를 누릅니다. 앱이 번역 기능을 넣은 뒤 게임을 켭니다.
   - 번역 모델마다 처음 한 번은 모델을 내려받습니다(기본 약 2GB, Gemma 약 5GB). 끊겨도 다시 시작하면 이어서 받습니다.
   - Unity (IL2CPP) 게임은 처음 한 번은 켜지는 데 1분쯤 걸리고, 인터넷이 필요합니다. 언어나 모델을 바꾼 뒤에도 한 번 그렇습니다.
   - Slay the Spire 2에서 모드를 처음 쓴다면, 앱은 준비만 하고 먼저 읽을 안내를 보여 줍니다. 읽고 Steam에서 게임을 켠 뒤, 모드를 불러올지 물으면 허용하고 한 번 더 켜세요.
4. 번역이 시작되면 창이 숨습니다. 작업 표시줄 오른쪽 끝의 책 아이콘을 누르면 다시 열립니다. 아이콘이 안 보이면 그 옆의 `^`를 누르세요.

**게임을 하는 동안 앱을 켜 두어야 번역됩니다.** 다음부터는 앱을 켜 둔 채 Steam에서 게임을 켜기만 해도 번역됩니다. 게임 목록이 보일 때 창을 닫으면 앱이 꺼지니, 닫지 말고 최소화해 두세요. 번역 중에는 창을 닫아도 앱이 켜져 있고, 끝내려면 책 아이콘을 오른쪽 클릭하고 "끝내기"를 누릅니다.

이미 켜져 있는 게임은 "번역 시작"을 누릅니다. 번역 기능은 게임이 켜질 때만 들어가므로, 처음이거나 Unity 게임을 앱보다 먼저 켰다면 게임을 꺼 달라는 안내가 나옵니다. 저장하고 끄면 앱이 다시 켭니다. 먼저 읽을 안내가 있는 Slay the Spire 2는 직접 켭니다.

언어나 모델을 나중에 바꾸려면 "멈추기"를 눌러 게임 목록으로 돌아가서 바꿉니다. 게임이 켜져 있으면 한 번 꺼야 합니다. 바꾼 뒤에는 게임마다 처음 한 번은 Steam이 아니라 앱에서 "번역하며 켜기"로 켜세요.

### 되돌리기와 지우기

게임을 원래대로 되돌리려면 게임을 끄고, 앱 창에서 "멈추기"를 눌러 게임 목록으로 돌아간 다음 "원래대로 되돌리기"를 누릅니다.

Slay the Spire 2는 모드를 쓸 때의 진행 상황을 따로 저장합니다. 다른 모드 없이 이 앱만 썼다면, 되돌린 뒤에는 번역하며 진행한 내용이 보이지 않습니다. 지워진 것은 아닙니다.

앱을 지우려면 이 순서로 합니다.

1. **번역한 게임을 모두 되돌립니다.**
2. 앱을 끝냅니다.
3. `game-translator.exe`를 지웁니다.
4. 모델, 번역 기록, 설정이 있는 폴더를 지웁니다. 파일 탐색기 주소창에 `%LOCALAPPDATA%\game-translator`를 붙여 넣으면 열립니다.

### 문제가 생기면

| 증상 | 할 일 |
| --- | --- |
| "번역 모델이 시작하다가 멈췄습니다" | 다시 시도해도 같으면 [Visual C++ 재배포 가능 패키지 (x64)](https://aka.ms/vc14/vc_redist.x64.exe)를 설치합니다. |
| "번역 모델이 켜지자마자 멈췄습니다" | 그래픽 메모리가 모자랄 수 있습니다. 게임의 그래픽 설정을 낮춥니다. |
| 번역을 시작했는데 게임 글이 그대로임 | 책 아이콘으로 창을 열어 봅니다. 원문과 번역이 쌓이지 않으면 게임을 껐다 켭니다. 그래도 같으면 이 앱으로는 안 되는 게임이니 원래대로 되돌립니다. |
| 게임이 켜지지 않거나 멈춤 | Steam에서 직접 켜 봅니다. 그래도 같으면 게임을 끄고 원래대로 되돌립니다. |
| 게임이 목록에 없음 | 목록 맨 아래 "아직 번역할 수 없는 게임"을 펼쳐 봅니다. 거기에도 없으면 Steam으로 설치한 게임인지 확인합니다. |
| 앱 창이 비어 있거나 깨져 보임 | 처음에는 목록이 나오는 데 몇 초 걸립니다. 그래도 같으면 [WebView2 런타임](https://go.microsoft.com/fwlink/p/?LinkId=2124703)을 설치합니다. |
| 백신이 파일을 막거나 지움 | 앱이 게임 폴더에 넣는 모드 도구(`winhttp.dll`, `dwmapi.dll`)를 백신이 잘못 볼 수 있습니다. 백신 기록에서 막은 것이 이 파일인지 확인하고, 허용했으면 다시 번역을 시작합니다. |

## 번역 모델

앱의 "번역 모델"에는 비교를 통과한 모델만 나옵니다. 모델을 바꾸면 켜져 있던 게임은 한 번 꺼야 하고, 번역 기록은 모델마다 따로 쌓입니다.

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

## 개발

### 소스에서 실행하기

앱만 쓸 때는 필요 없습니다. 먼저 [Git](https://git-scm.com/downloads/win)과 [uv](https://docs.astral.sh/uv/getting-started/installation/)를 설치하세요. Python은 uv가 알아서 받습니다.

```bash
git clone https://github.com/kangspa/game-translator.git
cd game-translator
uv sync
uv run game-translator
```

### 검사

```bash
uv run ruff format --check .
uv run ruff check .
uv run pytest
```

### exe 만들기

```bash
uv run pyinstaller --noconfirm game-translator.spec
```

`dist/game-translator.exe`가 생깁니다.

### `plugins` 폴더

**앱만 쓸 때는 이 폴더를 건드릴 필요가 없습니다.** 게임 안에서 글자를 바꾸는 C# 플러그인의 소스 코드입니다. 만들어 둔 결과가 exe에 들어 있고, 번역을 시작하면 앱이 게임에 맞는 것을 골라 넣습니다. 게임 폴더에 직접 복사하지 마세요. 앱이 넣은 것이 아니면 "원래대로 되돌리기"로 빠지지 않습니다.

| 소스 | 하는 일 | 만들 때 필요한 것 |
| --- | --- | --- |
| `plugins/sts2` | Slay the Spire 2와 설치한 모드의 글을 바꿉니다. 게임의 모드로 들어갑니다. | Slay the Spire 2 |
| `plugins/teamcherry` | Hollow Knight: Silksong의 글을 바꿉니다. | Silksong, [BepInEx 5](https://github.com/BepInEx/BepInEx/releases/tag/v5.4.23.6)의 `BepInEx_win_x64_5.4.23.6.zip`을 푼 폴더 |
| `plugins/il2cpp` | XUnity.AutoTranslator가 Windows 글꼴을 불러오지 못하는 일부 Unity (IL2CPP) 게임에서 글꼴을 대신 불러옵니다. | 이 앱으로 번역해 보고 아직 되돌리지 않은 64비트 Unity (IL2CPP) 게임 |
| `src/game_translator/plugins/unreal/main.lua` | Unreal 게임의 글을 바꿉니다. | 없음. Lua라서 빌드하지 않습니다. 고친 뒤 아래 4번만 합니다. |

Silksong이 아닌 Unity (Mono) 게임은 XUnity.AutoTranslator만으로 번역하므로 여기에 소스가 없습니다.

C# 코드를 고쳤다면 이렇게 다시 만듭니다.

1. [.NET 9 SDK](https://dotnet.microsoft.com/ko-kr/download/dotnet/9.0)를 설치합니다. 지원이 끝났다는 안내가 나오지만, 플러그인이 .NET 9용이라 이 버전이 필요합니다.
2. 고친 플러그인만 만듭니다. `<...>`는 내 PC의 폴더로 바꿉니다.

   ```bash
   dotnet build plugins/sts2 -c Release -p:GameDir="<Slay the Spire 2 폴더>"
   dotnet build plugins/teamcherry -c Release -p:GameDir="<Hollow Knight Silksong 폴더>" -p:BepInExDir="<압축을 푼 폴더 안의 BepInEx 폴더>"
   dotnet build plugins/il2cpp -c Release -p:BepInExDir="<게임 폴더 안의 BepInEx 폴더>"
   ```

   게임 폴더는 보통 `C:/Program Files (x86)/Steam/steamapps/common` 안에 있습니다. 결과 파일은 `src/game_translator/plugins/`에 들어갑니다.
3. 게임을 켜지 않고 플러그인을 테스트합니다. `plugins/il2cpp`에는 이런 테스트가 없습니다.

   ```bash
   uv run python plugins/sts2/tests/run.py "<dotnet.exe 경로>"
   uv run python plugins/teamcherry/tests/run.py "<dotnet.exe 경로>"
   uv run python plugins/teamcherry/tests/run_patches.py "<dotnet.exe 경로>" "<Hollow Knight Silksong 폴더>" "<압축을 푼 폴더 안의 BepInEx 폴더>"
   ```

   `dotnet.exe`는 보통 `C:/Program Files/dotnet/dotnet.exe`에 있습니다.
4. 켜져 있는 앱을 끝내고 `uv run game-translator`로 다시 켠 다음, 게임을 되돌렸다가 다시 번역을 시작하면 새 플러그인이 들어갑니다. exe에 넣으려면 exe를 다시 만듭니다.
