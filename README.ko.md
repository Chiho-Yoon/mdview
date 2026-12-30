<img src="macos/Resources/mdview.png" width="92" alt="mdview 앱 아이콘" align="right">

# mdview

mdview는 **연구용 컨텍스트 엔지니어링을 쉽게 해 주는 Mac용 Markdown 워크스페이스**입니다. 한 창에서 자료를 읽고 편집하며 Codex나 Claude Code와 대화하세요. 연구 목표와 결정 이유, 다음 할 일을 문서에 남겨 두면 새 대화에서도 처음부터 설명할 필요 없이 연구를 이어갈 수 있습니다.

[English](README.md) · [설치하기](#설치하기) · [사용 설명서](docs/GUIDE.ko.md) · [개인정보와 저장 위치](docs/PRIVACY.ko.md)

![mdview에서 왼쪽 파일 목록의 Notes.md를 열고 가운데 실험 기록과 오른쪽 AI의 센서 비교 답변을 함께 보는 모습](docs/images/workspace-ko.png)

*예시 자료와 모의 대화를 띄운 mdview 화면입니다.*

| 패널 | 할 수 있는 일 |
| --- | --- |
| **왼쪽 · 파일** | 작업 폴더를 탐색하고 읽을 파일을 고릅니다. 위 화면에서는 실험 기록인 `Notes.md`를 열었습니다. |
| **가운데 · 문서** | 표와 수식이 있는 Markdown을 읽고 편집합니다. PDF, 이미지, HTML, 소스 코드도 볼 수 있습니다. |
| **오른쪽 · 대화** | Codex나 Claude Code에 파일을 지정해 질문합니다. 위 예시에서는 AI가 두 센서의 평균을 비교하고 측정 횟수가 다르다는 점을 짚어 줍니다. |

## mdview로 하는 컨텍스트 엔지니어링

새 대화에서 “어제 어디까지 했지?”라고 묻는다면 AI가 무엇을 읽어야 답할 수 있을까요? **컨텍스트 엔지니어링**은 AI가 작업에 필요한 자료와 판단 기준을 찾고, 지난 결정을 이어 갈 수 있도록 정보를 정리하는 일입니다.

위 실험에서 센서 B의 평균이 더 높습니다. 그런데 센서 A는 측정값이 세 개이고 B는 두 개입니다. 이때 다음 대화에 꼭 남겨야 할 정보는 **왜 결론을 보류했는지**입니다.

1. **근거를 확인합니다.** 가운데 `Notes.md`의 표와 오른쪽 답변을 대조합니다. 두 센서의 측정 시각이 일치하는지는 아직 모릅니다.
2. **결정과 이유를 남깁니다.** `STATUS.md`에 “측정 횟수가 달라 센서 B의 값이 더 높다고 결론 내리기는 이르다. 원본에서 두 센서가 동시에 기록한 시각을 찾아 다시 비교한다.”라고 적습니다.
3. **새 대화에서 이어갑니다.** 대화 목록에서 원하는 AI 옆의 **＋**를 누르고 이렇게 요청해 보세요.

> Notes.md와 STATUS.md를 먼저 읽어 줘. 결론을 보류한 이유를 요약하고, 원본에서 확인해야 할 항목을 알려 줘. 파일은 그대로 둬.

일반 폴더에서는 메모 한 장으로 시작해도 됩니다. 여러 프로젝트에서 같은 방식을 반복한다면 [표준 연구 템플릿](docs/GUIDE.ko.md#연구)을 써 보세요. 프로젝트별로 `PROJECT.md`에 목표를, `STATUS.md`에 진행 상황을 남깁니다. Codex와 Claude Code는 `docs/SHARED.md`의 공통 지침을 함께 참조합니다. **Plan 인터뷰**로 내 연구 방식에 맞게 구조를 설계할 수도 있습니다.

## 설치하기

**Apple Silicon Mac · macOS 14 이상 · 한국어와 영어 지원**

이번 버전은 소스로 배포합니다. Git, Swift 6, macOS SDK, Python 3.11 이상이 필요합니다. 첫 빌드에서 Python 런타임과 Sparkle을 내려받아 검증합니다.

**1. 터미널에서 아래 명령을 한 번에 실행하세요.** 현재 위치에 `mdview` 폴더를 만들고 GitHub에서 소스를 받아 앱을 빌드한 뒤 `~/Applications/mdview.app`에 설치합니다.

```sh
git clone https://github.com/Chiho-Yoon/mdview.git &&
cd mdview &&
python3 scripts/build.py --arch arm64 --install
```

**2. 앱을 여세요.** 터미널에 `Installed`가 표시되면 Finder에서 **⇧⌘G**를 누르고 `~/Applications`를 입력한 뒤 **mdview**를 더블 클릭하세요.

**3. 첫 폴더를 고르세요.** 언어를 고르고 **안내받기**로 시작하거나 **홈 → 폴더 열기**를 선택하세요. 문서를 읽고 편집할 때는 AI 계정이 필요 없습니다. AI를 연결하면 메시지와 첨부, 도구가 읽은 내용이 해당 서비스에 전송될 수 있습니다.

[다시 설치하거나 업데이트](docs/GUIDE.ko.md#업데이트)할 때는 기존 mdview를 교체할지 묻습니다. 앱을 종료한 뒤 `y`를 입력하면 교체하고, **Return**을 누르면 기존 앱을 유지합니다.

[도구 확인과 소스 ZIP 설치](docs/GUIDE.ko.md#설치) · [첫 실행](docs/GUIDE.ko.md#첫-실행) · [Git과 GitHub](docs/GUIDE.ko.md#git과-github) · [문제 해결](docs/GUIDE.ko.md#문제-해결)

<details>
<summary>테스트와 소스 구성</summary>

자동 테스트에는 Node.js도 필요합니다. macOS에 로그인한 상태에서 앱 실행 테스트를 진행하세요. 임시 폴더와 모의 대화를 사용합니다.

```sh
python3 -B -m unittest discover -s tests -v
dist/arm64/mdview.app/Contents/MacOS/mdview --smoke-test
```

- [macos/](macos/)에 AppKit 창, SwiftUI 마법사와 설정, WebKit 연동 코드가 있습니다.
- [backend/](backend/)에서 워크스페이스 저장소, 문서 서버, 대화, 연구 템플릿, Git 작업을 관리합니다.
- [frontend/](frontend/)에 문서 뷰어, 편집기, 대화 화면과 오프라인 웹 리소스가 있습니다.
- [templates/](templates/)에 한국어와 영어 연구 템플릿이 있습니다.
- [scripts/](scripts/)와 [tests/](tests/)에 패키징, 소스 검사, 테스트 도구가 있습니다. [출시 전 점검](docs/RELEASE.ko.md)도 참고하세요.

</details>

## 제작자와 라이선스

**Chiho Yoon** (<chiho.physics@gmail.com>)이 **Codex**를 사용해 만들었습니다.

[MIT 라이선스](LICENSE) · [서드파티 고지](THIRD_PARTY_NOTICES.md)
