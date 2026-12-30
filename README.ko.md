<img src="macos/Resources/mdview.png" width="94" alt="mdview 앱 아이콘" align="right">

# mdview

**Mac용 Markdown 워크스페이스**입니다. 한 창에서 파일을 찾고 문서를 편집하며 Codex나 Claude Code와 대화하세요.

[English](README.md) · [사용 설명서](docs/GUIDE.ko.md) · [개인정보와 저장 위치](docs/PRIVACY.ko.md) · [소스에서 빌드하기](#소스에서-빌드하기)

![왼쪽의 파일 목록, 표와 수식이 있는 실험 기록, 측정값을 비교하는 오른쪽 대화창](docs/images/workspace-ko.png)

*예시 문서와 모의 답변을 사용한 워크스페이스 화면입니다.*

## 다음 대화에서도 이어서 작업하세요

Mac에 있는 폴더 하나로 시작할 수 있습니다. 작업을 마칠 때 오늘 내린 결정과 이유, 다음에 확인할 일을 Markdown 메모에 남겨 보세요. 새 대화에서는 그 메모를 먼저 읽어 달라고 하면 됩니다.

- **오프라인 문서 작업** — 수식이 있는 Markdown, PDF, 이미지, HTML과 소스 코드를 엽니다. **⌘F**로 문서와 대화에서 서로 다른 단어를 찾을 수 있습니다.
- **폴더별 대화 관리** — 여러 폴더를 각각 다른 창에 엽니다. 워크스페이스마다 대화, 초안, 첨부를 따로 보관합니다.
- **내 연구 방식에 맞는 구조** — 빈 폴더로 시작하거나 [표준 연구 템플릿](docs/GUIDE.ko.md#연구-방식에-맞는-구조-고르기)을 적용할 수 있습니다. 나만의 구조는 Plan 인터뷰로 설계하고 개별 프로젝트는 대화로 시작하세요.
- **변경 이력 관리** — 변경 내용을 확인하고 선택한 파일만 이 Mac에 커밋합니다. GitHub로 푸시하기 전에 목적지와 전송할 커밋 전체를 검토합니다.

## 처음 사용하기

**소스 시험판 · Apple Silicon · macOS 14 이상 · 한국어와 영어 지원**

공증된 설치본은 준비 중입니다. 지금은 [직접 빌드](#소스에서-빌드하기)해 사용할 수 있습니다. 완성된 앱에는 Python과 문서 렌더러가 들어 있습니다. 문서를 읽고 편집할 때는 로그인, Git 설치, 인터넷 연결이 필요 없습니다.

1. 언어를 고르고 AI를 연결하거나 계정 없이 계속하세요. **안내받기**로 폴더를 정하거나 **홈 → 폴더 열기…**로 바로 시작합니다.
2. **파일 → 새 문서…**에서 `Notes.md`를 만듭니다. 오늘 내린 결정을 한 줄 적고 **⌘S**로 저장하세요.
3. AI와 대화하려면 오른쪽 **대화 목록**에서 AI 옆의 **＋**를 누르세요. 설정이 열리면 해당 AI를 연결합니다. 폴더의 내용과 설정을 확인한 뒤 신뢰 여부를 결정하세요. 첫 메시지로 아래 문구를 써 보세요.

> Notes.md를 읽고 내가 내린 결정을 요약해 줘. 다음에 확인할 일도 한 가지 제안해 줘. 파일은 그대로 둬.

AI는 각 서비스의 공식 명령줄 도구와 본인 계정을 사용합니다. 메시지, 첨부, 도구가 읽은 파일 내용은 해당 서비스에 전송될 수 있습니다. [저장 위치와 권한 알아보기](docs/PRIVACY.ko.md)

[첫 실행](docs/GUIDE.ko.md#첫-실행) · [연구 환경](docs/GUIDE.ko.md#연구) · [Git과 GitHub](docs/GUIDE.ko.md#git과-github) · [문제 해결](docs/GUIDE.ko.md#문제-해결)

## 소스에서 빌드하기

Apple Silicon Mac에 Swift 6, macOS SDK, Python 3.11 이상과 Git이 필요합니다. 저장소의 root에서 아래 명령을 실행하세요. 첫 빌드에서 버전이 고정된 Python 런타임과 Sparkle을 내려받습니다.

```sh
python3 scripts/audit.py
python3 scripts/build.py --arch arm64
open dist/arm64/mdview.app
```

로컬 시험용 DMG도 만들려면 빌드 명령에 `--dmg`를 추가하세요. 같은 이름의 앱을 이미 사용한다면 다른 폴더에 두세요. [설치와 업데이트 안내](docs/GUIDE.ko.md#설치)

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

**Chiho Yoon**(<chiho.physics@gmail.com>)이 **Codex**를 사용해 만들었습니다.

[MIT 라이선스](LICENSE) · [서드파티 고지](THIRD_PARTY_NOTICES.md)
