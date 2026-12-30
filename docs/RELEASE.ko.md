# 출시 전 점검

[English](RELEASE.md)

첫 시험판은 소스 코드만 배포합니다. 저장소를 공개하기 전에 소스와 이력을 검토하고 자동 검사를 실행한 뒤 새로 복제한 저장소에서 README의 명령을 검증하세요. 앱 번들, 실행 파일 ZIP, 디스크 이미지와 업데이트 목록은 이번 배포에서 제외합니다. 서명과 공증은 추후 설치본 배포 단계에서 진행합니다.

## GitHub 저장소

저장소와 앱 모두 소문자 `mdview`를 씁니다. GitHub의 About 설명에 아래 문구를 사용하세요.

> mdview is a local-first Markdown workspace for Mac that makes context engineering easier for researchers using Codex or Claude Code. Created by Chiho Yoon (chiho.physics@gmail.com) using Codex.

복제 명령의 GitHub 주소가 실제 저장소와 일치하는지, 한영 README와 사용 설명서의 링크가 정상인지 확인하세요. 첫 공증 릴리스를 게시한 뒤 두 언어로 검증한 설치본 링크와 체크섬 확인 방법을 추가하세요.

## 소스 검토

- 공개될 파일, 커밋 작성자의 이메일과 전체 이력을 검토하세요. 이 독립 저장소의 이력에서 배포를 시작합니다. 개인 경로, 원격 호스트 설정, 모델 세션, 키, 비공개 테스트 자료, 빌드 결과물, 연구 자료를 제외하세요.
- `python3 scripts/audit.py`를 실행하고 소스 변경 내용을 확인하세요. 검사는 경로, 파일 크기, 일부 인증 정보 패턴, 외부 라이브러리 해시 목록을 확인합니다. 소유권을 판단하거나 모든 민감한 값을 찾아낼 수는 없습니다.
- [서드파티 고지](../THIRD_PARTY_NOTICES.md), 원본 이미지, 포함된 글꼴 라이선스와 CPython의 의존성 고지를 확인하세요. 새 리소스마다 라이선스와 재배포 권한을 검토하세요.
- `scripts/audit.py`에서 원본 PNG 해시를 확인합니다. Finder 목록과 아이콘 보기에서 아이콘이 시스템 마스크를 채우는지 봅니다. 언어 선택, 홈, 앱 정보에서 마스크 없는 원본을 확인합니다. 밝은 배경과 어두운 배경에서 실행 중과 고정 상태의 [Dock 아이콘](https://developer.apple.com/documentation/appkit/nsdocktileplugin)을 비교하세요. 머리와 안테나는 위로 나오고 아래에는 페이지가 보여야 합니다. 플러그인 서명과 내부의 `RunningIcon.png`를 확인하세요. 기본 동작 시험은 시험 앱 안에서 플러그인을 불러옵니다. 깨끗한 Mac에서는 설치한 앱을 고정하고 종료한 뒤 다시 로그인해서 Dock을 확인하세요.
- 지원하는 빌드와 외부 도구마다 버전과 해시를 함께 관리하세요. [Python](https://github.com/astral-sh/python-build-standalone/releases), [Codex](https://github.com/openai/codex/releases), [Claude Code](https://code.claude.com/docs/en/setup), [GitHub CLI](https://github.com/cli/cli/releases)의 배포 목록을 확인하세요. 프런트엔드를 바꿀 때는 `scripts/vendor.sha256`을 갱신하기 전에 원본 패키지와 라이선스를 확인합니다.
- 최신 [Codex app-server 인터페이스](https://developers.openai.com/codex/app-server/), [Anthropic 통합 및 인증 조건](https://code.claude.com/docs/en/legal-and-compliance), [GitHub CLI 로그인 동작](https://cli.github.com/manual/gh_auth_login)을 다시 확인하세요. 변경하지 않은 Claude Code CLI와 각 사용자의 계정을 이용합니다. 배포 및 사용 방식이 적용 계약을 충족하는지 확인하세요. 외부 서비스 CLI 실행 파일은 디스크 이미지에 넣지 않습니다.

두 OpenAI Blossom 리소스의 고정 해시와 [OpenAI 브랜드 지침](https://openai.com/brand/)을 확인합니다. 공개 전에 사용과 재배포 권리를 확인하세요. 로컬 검토용 Claude 표장과 디자인 미리보기는 배포하지 마세요. 소스 문서에는 검토한 `docs/images/`의 화면 두 장만 포함하고 앱과 DMG에는 넣지 마세요. `--preview-marks`는 릴리스 URL이 없는 로컬 임시 서명 빌드에서만 사용할 수 있습니다. [Anthropic이 밝힌 허용 범위](https://code.claude.com/docs/en/legal-and-compliance)도 확인하세요.

## 자동 검사

Swift 6과 최신 SDK, Git, Python 3.11 이상, Node가 있는 Mac에서 실행하세요. Python, Sparkle과 디스크 이미지 제작 도구를 처음 내려받을 때는 인터넷 연결이 필요합니다. 앱에는 런타임과 프런트엔드 리소스가 포함됩니다. WebKit 시험은 로컬 시험용 로그인 세션에서 진행합니다.

```sh
python3 -B -m unittest discover -s tests -v
python3 scripts/build.py --arch arm64
"dist/arm64/mdview.app/Contents/MacOS/mdview" --smoke-test
```

현재 출시 대상은 Apple Silicon입니다. `--smoke-test`와 함께 `--render-previews`를 쓰면 `.build/previews/`에 설정 화면을 렌더링합니다. 공유하기 전에 모든 이미지에 개인정보가 없는지 확인하세요. 설명서용 이미지는 `--preview-marks` 없이 생성합니다. `guide.png`와 `guide-ko.png`에서 개인 경로, 계정 정보, 미승인 표장과 메타데이터를 확인한 뒤 해당 워크스페이스 이미지와 `scripts/audit.py`의 해시를 함께 바꾸세요.

단위 테스트는 임시 디렉터리, 모의 모델 프로세스, 루프백 서비스, 로컬 bare Git 저장소를 사용합니다. Mac 앱 기본 동작 시험은 오프라인 Markdown, KaTeX, 이미지, PDF 프레임과 응답, HTML 격리, 로컬 편집, 동시 창, 초안과 알림이 연결되는 창, 구조 검토와 빈 프로젝트 대화로의 이동을 검사합니다. 실제 계정, PDF의 실제 모양과 macOS의 알림 전달은 별도 확인이 필요합니다.

### 설치와 업데이트 시험

시험용 계정에서 `python3 scripts/build.py --arch arm64 --install`을 실행하세요. `~/Applications/mdview.app`을 열고 종료한 뒤 같은 명령을 다시 실행합니다. Return을 누르면 기존 앱이 유지되고 새 빌드가 `dist/arm64/`에 남는지 확인하세요. 다시 실행해 `y`로 교체한 뒤 새 앱을 열어 보세요. 같은 경로에 다른 앱이나 심볼릭 링크가 있을 때 보호되는지도 확인합니다. 소스 ZIP을 풀어서 같은 절차를 시험하세요.

이후 패키징과 업데이트 검사는 향후 설치본 배포를 위한 절차입니다. 디스크 이미지를 시험하려면 `python3 scripts/build.py --arch arm64 --dmg`를 실행하세요. 로컬 시험용 압축 파일은 공개하지 마세요.

빌드는 고정된 [Sparkle 바이너리](https://github.com/sparkle-project/Sparkle/releases/tag/2.11.1)와 `scripts/build.py`에 지정한 패키징용 wheel을 내려받습니다. 사용 전에 해시를 확인하며 arm64 프레임워크와 서명된 보조 프로그램만 앱에 포함합니다. 디스크 이미지는 한영 안내, Retina 배경, 화살표와 응용 프로그램 바로가기가 있는 아이콘 보기로 열립니다. Finder의 밝은 화면과 어두운 화면에서 링크 대상과 배치를 확인하세요.

첫 로컬 빌드는 소유자만 읽고 쓸 수 있는 시험용 비밀 키 `.build/preview-update.key`를 만듭니다. 로컬에서만 보관하고 배포 압축 파일에서 제외하세요. 키를 잃어버리면 다음 시험판은 직접 설치해야 합니다. `--dmg`로 빌드해 쓰기 가능한 임시 경로로 앱을 복사한 뒤 버전과 숫자 빌드 번호를 올리고 같은 키로 다음 DMG를 만듭니다. 이전 앱에서 **설정 → 앱 정보 → 업데이트 폴더 선택…**을 눌러 `dist/arm64`를 선택합니다. 버전 표시, 승인, 설치, 재실행을 확인하세요. 재확인, 취소, 변조된 업데이트 목록과 디스크 이미지, 다른 시험 키도 점검합니다. 재실행 전에 저장하지 않은 변경을 확인하세요. 로컬 시험판은 업데이트 확인을 위해 GitHub에 접속하지 않습니다.

워크스페이스 양쪽에서 ⌘F, Return, Shift + Return과 Esc를 시험하세요. 한글 조합, Markdown 서식을 가로지르는 문구, 필터링한 대화 목록, 새 답변, 접힌 항목 펼치기, 승인 대기 상태와 초안을 포함합니다. Esc로 검색창만 닫히는지 확인하세요.

## 별도의 인수 시험 환경

각 검사마다 OS, 아키텍처, 앱 커밋, CLI 버전, 결과와 후속 작업을 기록합니다. 시험용 계정과 일회용 비공개 저장소를 사용하세요. 시험 인증 정보, 특정 기기의 경로와 계정 식별자는 릴리스 노트에 적지 않습니다.

- 개발 도구, Git, AI CLI가 없는 깨끗한 Apple Silicon Mac에서 내려받은 이미지를 연결합니다. 응용 프로그램에 설치하고 거기에서 실행합니다. Gatekeeper, 폴더 권한 안내를 확인하고 문서 사용 중 Python이나 개발 도구 설치 안내가 뜨지 않는지 확인하세요.
- 첫 화면에서 영어와 한국어를 제공합니다. 두 언어로 각각 계정 연결, 홈으로 건너뛰기, 마법사 전체와 세 가지 템플릿을 시험합니다. 완료 전에 뒤로 갔을 때 파일이 생성되지 않았는지 확인하세요. ⇧⌘N으로 홈을 열고 직접 생성 경로와 설정에서 마지막 워크스페이스를 다시 여는 기능을 확인합니다.
- 두 AI로 Plan 인터뷰를 시험합니다. 모델 선택, Plan 전용 권한과 토큰 미터가 없음을 확인하세요. 작은 창과 세로 화면에서 연구 방식 설문, 바로 검토로 이동, 뒤로 가기, 직접 수정과 내부 스크롤을 확인합니다. **인터뷰 시작** 전에는 전송하지 않아야 합니다. 버튼을 두 번 눌러도 검토한 문구가 한 번만 도착하고 전송이 거절돼도 수정 내용이 보존되어야 합니다. 답변하거나 다시 열어도 첫 문구를 재전송하지 않아야 합니다. **파일 → 연구 환경 설정**에서 인터뷰를 복원하고 미리보기, 충돌 처리, 기본 구조 재설정을 확인합니다. 언어를 바꿔도 문서, 사용자 기본값과 대화는 그대로 유지되어야 합니다.
- 이메일이 표시되지 않는 경우까지 계정 카드와 CLI가 일치하는지 확인합니다. 홈에서 계정을 바꾸고 로그아웃 전후로 취소해 봅니다. 이전 초안이 새 계정으로 몰래 전송되지 않고 연결된 도구만 조회하는지 확인하세요.
- 네트워크를 끕니다. Markdown과 수식을 열고 PDF와 문서에 포함된 이미지를 눈으로 확인합니다. 이미지를 복사하고 저장한 뒤 HTML 미리보기도 시험합니다. 두 테마, 작은 창, 글자 크기와 공백, 문장 부호, 한글, 중국어가 들어간 경로를 점검합니다.
- 여러 폴더와 같은 폴더의 두 번째 창을 엽니다. 문서 변경, 대화 제목, 초안, 알림, 창 닫기, 앱 종료, 최근 항목과 폴더 이동 후 재연결을 확인합니다. 다른 설치본과 그 기록에 변경이 없는지 확인하세요.
- 신뢰하지 않은 복제 저장소, 외부로 나가는 심볼릭 링크, 외부에서 수정된 문서 저장, 폴더 식별 정보 변경, 기존 연구 구조를 시험합니다. 미리보기와 기본 구조 초기화가 기존 파일을 보존해야 합니다. 표준, Plan, Chat 경로를 시험합니다. README 예시가 선택한 구조를 따르는지, 강조된 ＋ 버튼이 빈 대화를 여는지 확인하세요. AI에 프로젝트 생성을 요청하고 변경 제안과 README 항목을 검토합니다.
- 설계 대화가 대화 목록과 휴지통에 표시되지 않는지 확인합니다. 미리보기 취소, 재개, 적용 후 임시 설계 데이터만 사라져야 합니다. 일반 대화와 설계 대화 전후로 Codex 데스크톱 앱의 최근 목록과 로컬 세션 색인을 비교하세요. 공유 CLI 계정의 재로그인과 토큰 갱신도 검증합니다.
- 공식 AI 도구를 모두 설치하고 로그인 취소, 재연결, 시험 인증 만료, 경로 변경, 로그아웃을 시험합니다. 실제 승인 및 질문 카드, 모델 선택, effort 애니메이션, 사용량, 첨부, 백그라운드 작업, 휴지통, 재실행과 올바른 창의 macOS 알림을 확인합니다.
- Git과 GitHub CLI를 설치합니다. 푸시된 파일 없이 비공개 저장소가 생성되는지 확인하세요. 복제, 로컬 작성자 설정, diff 검토, 선택 커밋, 미선택 스테이징 유지, 부분 선택 거절과 전체 전송 목록을 확인합니다. Fetch, fast-forward Pull, 기록 분기, 인증 실패를 시험합니다. 검토한 목적지에 선택한 브랜치만 도착했는지 확인하세요.

## 서명과 공증

[Apple 공증 절차](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution)를 따르세요. 비밀 키가 있는 Developer ID Application 인증서와 `notarytool` 키체인 프로필을 준비합니다. 이 저장소 안에 인증 정보를 파일로 두지 마세요. 출시 셸에서 `SIGN_IDENTITY`에 인증서 전체 이름을, `NOTARY_PROFILE`에 저장한 프로필 이름을 설정하세요. 태그를 붙이기 전에 필요하다면 번들 ID와 버전을 갱신합니다. 검토한 커밋의 깨끗한 체크아웃을 사용하세요.

정식 출시에는 별도의 [Sparkle EdDSA 키](https://sparkle-project.org/documentation/publishing/)를 사용합니다. 서명용 Mac에서 검증한 Sparkle 배포본의 `bin/generate_keys --account org.mdview.workspace`를 한 번 실행합니다. 해당 키체인 항목은 안전하게 백업합니다. 정식 빌드는 `-p`로 공개 키를 읽고 같은 계정으로 서명합니다. 시험용 키를 재사용하지 마세요. 앱 ID, 업데이트 키와 저장소는 릴리스 사이에 유지합니다. `scripts/build.py`의 `VERSION`과 `BUILD_NUMBER`를 모두 올립니다. Sparkle을 올릴 때는 고정한 바이너리, 라이선스 고지와 업데이트 경로를 확인하세요.

다음 명령은 내부 코드와 앱을 Hardened Runtime으로 빌드 및 서명한 뒤 디스크 이미지에 서명합니다. Apple에 제출하고 승인 상태를 확인해 공증 티켓을 붙인 뒤 결과를 검증합니다. 마지막으로 최종 이미지에 Sparkle 서명을 하고 번들 ID에 연결된 업데이트 목록에도 서명합니다. 앱은 `https://github.com/OWNER/REPOSITORY/releases/latest/download/appcast.xml`을 확인하며 목록에는 정확한 버전 태그에 해당하는 파일 URL을 넣습니다. 서명한 두 파일은 바이트 하나도 바꾸지 마세요. OWNER와 REPOSITORY를 실제 GitHub 대상으로 바꿉니다.

```sh
python3 scripts/release.py OWNER/REPOSITORY --submit-to-apple
```

서명된 이미지의 설치를 다시 확인하고 SHA-256 목록을 검증하세요. 해당 커밋에 버전 태그를 만들고 체크아웃 밖에서 공개 릴리스 노트를 준비하고 검토합니다. 다음 명령은 태그와 로컬 공증 기록을 확인한 뒤 이미지, 서명된 `appcast.xml`과 체크섬 목록을 GitHub 초안에 업로드합니다. 공증 기록은 두 파일을 모두 확인합니다.

```sh
python3 scripts/release.py OWNER/REPOSITORY --github-draft --notes /path/to/release-notes.md
```

GitHub가 생성한 소스 압축 파일, 초안, 체크섬과 이미지 이름을 검토합니다. 별도 시험 채널에서 업그레이드를 먼저 확인하세요. 모든 검사를 마친 뒤 최신 안정 릴리스로 직접 게시하고 로그인 없이 목록과 이미지를 받을 수 있는지 확인합니다. 스크립트는 원격 저장소 생성, 공개 범위 변경, 커밋 푸시, 릴리스 게시를 자동으로 수행하지 않습니다.
