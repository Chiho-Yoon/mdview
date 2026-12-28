# MDView 맥용 사용 안내

MDView는 왼쪽에서 파일을 찾고 가운데에서 문서를 읽거나 편집하면서 오른쪽에서 AI와 대화하는 로컬 중심의 앱입니다. 앱의 메뉴와 버튼은 영어로 표시합니다.

[English](README.md) · [개인정보와 저장 위치](docs/PRIVACY.md) · [출시 전 점검](docs/RELEASE.md) · [라이선스](LICENSE)

## 설치

macOS 14 이상을 대상으로 합니다. Apple Silicon은 arm64, Intel은 x86_64 디스크 이미지를 선택합니다. 검증된 DMG를 열고 **MDView Public**을 Applications로 드래그합니다. 로컬 개발용 빌드에는 임시 서명을 사용하므로 다운로드한 복사본은 macOS가 차단할 수 있습니다. 공개 배포에는 Developer ID 서명과 Apple 공증이 필요합니다.

앱에는 Python, Markdown 렌더러, KaTeX, 수식 글꼴이 포함됩니다. 문서를 읽고 편집할 때는 인터넷, Git, AI 계정이 필요 없습니다. 별도 MDView 회원가입도 없습니다.

## 처음 열기

- **Open Folder**로 기존 폴더를 엽니다. 폴더를 여는 것만으로 파일이나 연구용 구조가 생기지 않습니다.
- **New Workspace → General**은 빈 폴더로 시작합니다. **File → New Document**에서 문서를 추가합니다. 파일명에 확장자를 생략하면 Markdown을 사용합니다.
- **Clone Repository**는 HTTPS와 SSH 주소를 지원합니다. Git이 없으면 **Settings → Git & GitHub**에서 설치를 시작합니다.
- 기존 폴더와 복제한 저장소는 먼저 읽어 보고 직접 편집할 수 있습니다. AI와 Git은 **Trust**를 선택해야 작동합니다. 저장소 설정이나 도구가 명령을 실행할 수 있으므로 출처를 먼저 확인합니다. 앱에서 새로 만든 빈 폴더는 신뢰한 상태로 시작합니다.
- **Recent Workspaces**에서 폴더를 다시 열 수 있습니다. 우클릭한 다음 **Remove from Recents**를 선택해 목록에서 숨겨도 대화는 남습니다. 폴더를 옮겼다면 **Settings → Workspaces → Reconnect**에서 원래 폴더를 선택합니다. 다른 폴더를 잘못 연결하지 않도록 디렉터리 식별자를 확인합니다.

## 문서와 창

파일을 클릭해 Markdown 수식, PDF, 이미지, HTML과 소스 코드를 확인합니다. HTML은 기본적으로 소스로 열리며 **Preview**에서 격리된 화면으로 확인합니다. TeX 원본을 수정할 수 있으며 컴파일은 별도 도구를 사용합니다. 이미지 우클릭 메뉴에서 **Copy Image**와 **Save Image As**를 선택할 수 있습니다.

**Edit**로 열고 ⌘S로 원본 파일에 저장합니다. 편집 중 디스크 내용이 바뀌면 저장을 중단하므로 작성한 내용을 보관한 후 다시 엽니다. 편집기는 줄바꿈이 LF인 작은 UTF-8 텍스트 파일을 지원합니다. 패널 경계선을 끌어 크기를 바꾸거나 클릭해서 접을 수 있습니다.

| 단축키 | 기능 |
| --- | --- |
| ⌘O | 폴더 열기 |
| ⌘N | 같은 작업 공간을 새 창에서 열기 |
| ⇧⌘N | 새 문서 만들기 |
| ⌘, | 설정 열기 |
| ⌘W | 현재 창 닫기 |
| ⌥⌘Q | 앱과 로컬 문서 서버 종료 |

같은 폴더의 창은 서버와 대화 기록을 공유합니다. 다른 폴더에는 독립적인 서버와 저장 공간을 할당합니다. 마지막 창을 닫은 뒤에도 앱은 실행됩니다. 진행 중인 AI 작업은 앱을 종료한 뒤에도 계속될 수 있습니다. 응답을 멈추려면 **Stop**, 대화의 실행 프로세스를 종료하려면 **End Process**를 사용합니다.

## 연구 환경을 정하는 방법

**New Workspace → Research**를 선택합니다. 일반 폴더를 이미 열었다면 제목 표시줄의 **Projects**에서 같은 선택을 할 수 있습니다.

| 선택지 | 진행 방법 |
| --- | --- |
| Standard research template | 공통 지침과 인수인계 문서, 프로젝트별 목표와 진행 기록을 포함한 기본 구성을 검토합니다. |
| Design in Plan mode | 계획 모드에서 AI에게 연구 방식을 설명하고 구조를 함께 정합니다. |
| Design in Chat | 일반 대화에서 필요한 자료, 산출물, 지침을 이야기하며 구조를 정합니다. |
| My saved structure | 사용자 기본값을 저장한 경우에 표시합니다. |

설계 대화는 초안으로 시작합니다. 내용을 확인하고 전송하면 AI가 작업 방식을 먼저 묻도록 구성했습니다. 최종 구조를 JSON 코드 블록으로 받으면 창 위쪽 **Review Structure**를 누릅니다. 나중에 다시 연 대화에서는 **File → Review Research Structure in Chat**을 사용합니다.

검토 창에서 폴더 추가와 제거, Git 제외 항목, 공통 지침을 편집합니다. **JSON** 탭에서는 추가 Markdown과 텍스트 파일의 초기 내용도 바꿀 수 있습니다. **Preview Changes**로 생성할 파일과 유지할 파일을 확인한 뒤 **Apply Structure**로 적용합니다. 기존 파일은 그대로 두므로 기존 `.gitignore`에 연구 데이터 제외 규칙이 빠져 있는지 확인합니다.

**Settings → Research**에서 언제든 기본 구조를 변경할 수 있습니다.

- **Edit My Structure**로 직접 수정합니다.
- **Design in Plan Mode** 또는 **Design in Chat**으로 다시 설계합니다. 이 경로의 검토 창은 새 작업 공간용 기본값만 저장합니다.
- **Reset to Standard**로 표준 구성을 복원합니다. 이전 작업 공간과 프로젝트는 그대로 유지됩니다.

**Projects**에서 프로젝트를 만들고 이름과 상태를 관리합니다. 목표는 `PROJECT.md`, 진행 상황은 `STATUS.md`에 기록합니다. 표준 구조에는 `manuscript/`, `reports/`, `scripts/`, `data/`, `outputs/`가 있습니다. 마지막 두 폴더는 새로 생성되는 Git 제외 목록에 들어갑니다. **Archive**는 폴더를 남긴 채 상태를 변경합니다. 프로젝트 작업을 하면 루트 README의 관리 표가 갱신됩니다. 다음에 만들 프로젝트의 문서는 `templates/project/`에서 수정합니다.

## AI 연결과 개인정보

**Settings → AI Assistants**에서 원하는 제공자만 연결합니다. 기존 CLI는 **Connect**, 설치가 필요하면 **Install**, 로그인이 필요하면 **Sign In**을 사용합니다. 공식 CLI가 여는 Terminal과 브라우저에서 인증합니다. 완료 후 상태가 바뀌지 않으면 **Connect**로 다시 확인합니다. 실행 경로는 **Advanced**에서 바꿉니다.

Codex는 **Read Only**, Claude Code는 **Manual**로 시작합니다. Codex의 **Full Access**를 허용하면 작업 폴더 밖의 파일도 바뀔 수 있습니다. 일반 대화에서 모델과 권한을 조절하고 승인 및 질문 카드를 확인합니다. 질문과 승인 알림, 소리는 **Settings → Notifications**에서 설정합니다.

**Disconnect**는 앱 연결을 해제합니다. **Sign Out**은 다른 앱이 사용하는 CLI 계정에도 영향을 줄 수 있습니다. 메시지, 첨부, 선택한 도구가 읽은 내용은 해당 서비스에 전송될 수 있습니다.

앱 데이터는 `~/Library/Application Support/MDView/` 아래에 저장합니다. 다른 앱이나 CLI의 기존 대화를 자동으로 가져오지 않습니다. **Chat List → Trash**에서 대화를 복원하거나 삭제할 수 있습니다. 휴지통에 넣은 앱 기록과 첨부는 30일 이후 정리됩니다. 외부 CLI의 원본 기록은 해당 CLI가 관리합니다.

## Git과 GitHub

**Git → Configure**에서 저장소별 이름과 이메일, 브랜치, origin 주소를 설정합니다. GitHub 연결은 **Settings → Git & GitHub**에서 진행합니다. 새 GitHub 저장소는 비공개로 생성합니다.

파일별 변경 내용을 보고 포함할 파일에만 체크한 뒤 **Commit Selected**를 누릅니다. 일부만 스테이징된 파일은 먼저 상태를 정리합니다. 커밋은 로컬에 남습니다. **Push**를 별도로 누르고 목적지와 브랜치, 과거 작업을 포함한 전체 전송 목록을 확인해야 원격으로 보냅니다. **Pull**은 작업 디렉터리가 깨끗하고 fast-forward가 가능한 경우만 진행합니다.

## 개발용 빌드

Swift 6, macOS SDK, Python 3.11 이상과 Git이 필요합니다. 자동 테스트에는 Node.js도 사용합니다. 최초 빌드 때 내장 Python을 내려받아 검증합니다.

```sh
python3 scripts/audit.py
python3 -B -m unittest discover -s tests -v
python3 scripts/build.py --arch arm64 --dmg
"dist/arm64/MDView Public.app/Contents/MacOS/MDView" --smoke-test
```

Intel용 빌드는 명령의 `arm64`를 `x86_64`로 변경합니다. 결과는 `dist/`에 생성됩니다.
