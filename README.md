# MDView for macOS

Read and edit documents beside an AI conversation in a folder you choose. MDView keeps a file list, a document pane and a chat pane in one window. A general workspace can stay an ordinary directory. A research workspace adds Markdown templates, shared instructions and a project index.

[한국어 안내](README.ko.md) · [Privacy and storage](docs/PRIVACY.md) · [Release checks](docs/RELEASE.md) · [MIT license](LICENSE)

## Install and start

MDView Public targets macOS 14 or later. Choose the arm64 disk image for Apple silicon or the x86_64 image for Intel. Open a verified disk image and drag **MDView Public** to Applications. Development builds use a local ad hoc signature. They are for local testing, and macOS may block downloaded copies. Distribute only a Developer ID signed, notarized release.

1. Choose **Open Folder** for an existing directory, **New Workspace** for a fresh folder or **Clone Repository** for an HTTPS or SSH Git URL.
2. Select a file on the left. Choose **Edit** to change supported UTF-8 text files, or **File → New Document** to create one. Press ⌘S to save locally. A changed file prompts a conflict instead of being overwritten.
3. Drag the dividers to resize panels. Click a divider to collapse a panel. Open another window with ⌘N or another folder with ⌘O. The folder menu shows recent workspaces.
4. Use **Trust** only for folders whose contents and configuration you understand. Existing folders and clones open with AI execution and repository operations disabled. A new empty folder created by MDView starts trusted.

Documents work offline with the included Python runtime, Marked, KaTeX, fonts and DOMPurify. Reading and editing require no Git installation, AI account or MDView account. Markdown supports inline and display math. PDF uses WebKit. Images support **Copy Image** and **Save Image As**. HTML opens as source with a separate sandboxed preview. LaTeX source is editable. MDView does not compile TeX.

## Chat

Open **Settings → AI Assistants**. You may connect an existing CLI, choose its executable under **Advanced**, or approve a download from the publisher. **Sign In** opens the provider's official flow in Terminal. Complete any browser steps and check the status in Settings. Use **Connect** for an existing login or to retry. **Disconnect** leaves the CLI login intact. **Sign Out** affects the shared CLI account.

- Codex uses the [app-server protocol](https://developers.openai.com/codex/app-server/). New conversations default to Read Only. Model, effort, speed and permission controls use the CLI's capabilities. Full Access requires explicit confirmation and can affect files outside the workspace.
- Claude Code runs as the unmodified official CLI with Manual permissions by default. Users authenticate and pay their own provider directly. Review [Anthropic's terms for integrations](https://code.claude.com/docs/en/legal-and-compliance) before distributing an integration.
- Choose **+ Codex** or **+ Claude** in the current directory. Use Plan mode to discuss steps, answer question cards and review approvals. Drop files into the composer or paste an image. Usage estimates and the running horse reflect data available from the CLI.
- **Stop** interrupts the current reply. **End Process** ends the conversation's running process. Close a window with ⌘W and quit the app with ⌘⌥Q. Background assistant processes can outlive the window or app. End them before disconnecting or moving a workspace.
- Notifications route questions and approvals to the originating workspace. Use **Settings → Notifications** to test them or select a sound. A notification can open a new window or switch just the chat pane.

The first connection and live chats use the chosen service. Check the provider's account, subscription, permissions and data terms before sending anything sensitive.

## Choose a research structure

Select **New Workspace → Research**, or open **Projects** in a general workspace.

- **Standard research template** starts with shared instructions, handoffs, a projects folder, project goals and progress, manuscript, reports, scripts, data and outputs. New ignore files exclude data and outputs. Create projects when you are ready.
- **Design in Plan mode** and **Design in Chat** open an editable prompt. Send it when ready. The assistant first asks how you work. When it proposes a fenced JSON layout, choose **Review Structure** in the title bar. If you reopened the conversation, use **File → Review Research Structure in Chat**.
- **My saved structure** appears when you have saved your own default. Choose **Settings → Research** to edit folders, Git exclusions or shared guidance, design a new default with an assistant, or **Reset to Standard**. Changes to a default apply to future workspaces. The JSON tab also accepts extra Markdown or text templates.

Review the file list before applying. Existing files and folders are kept. A file where a folder is needed, or a symbolic link in the planned path, stops setup. Review existing ignore rules and templates yourself. Project creation, rename, activation and archival maintain a marked table in the root README. Archiving preserves the project folder. Edit the Markdown files in `templates/project/` to change the starting documents for subsequent projects.

## Source Control

Use **Settings → Git & GitHub** to check Git, start Apple's command line tools installer or connect GitHub CLI through [browser login](https://cli.github.com/manual/gh_auth_login). The **Git** button shows the branch and a change count when available.

- Initialize Git in a trusted workspace. **Configure** sets the local name and email, creates branches, sets origin or [creates a private GitHub repository](https://cli.github.com/manual/gh_repo_create). All research projects share this repository.
- Select files and inspect their diffs. Review the summary and sensitive-file warnings, then commit locally. Partially staged selections, unresolved conflicts and nested repositories need attention in a separate Git client. Unselected staging is preserved.
- **Fetch** updates remote information. **Pull** requires a clean checkout and a fast-forward. **Push** shows the destination, branch and complete outgoing commit list. A second confirmation sends the reviewed commits. MDView never schedules pushes or offers force-push.

## Build from source

Use macOS with a Swift 6 toolchain, the macOS SDK, Python 3.11 or newer and Git. The test suite also needs Node.js. The build fetches the pinned Python archive on first use and verifies its digest. Frontend assets are already included. There is no package manager step for app users.

```sh
python3 scripts/audit.py
python3 -B -m unittest discover -s tests -v
python3 scripts/build.py --arch arm64 --dmg
"dist/arm64/MDView Public.app/Contents/MacOS/MDView" --smoke-test
```

Replace `arm64` with `x86_64` for Intel. Build products live under `dist/<arch>/`. The smoke test creates isolated temporary workspaces and checks the bundled WebKit app without signing in or transmitting messages. See [release checks](docs/RELEASE.md) for clean-machine, account, signing and notarization requirements.

## Source map

- `macos/` contains the AppKit window coordinator, SwiftUI setup, settings, Git and Projects panels and the WebKit integration.
- `backend/command.py` is the native control interface. `backend/server/` serves one authenticated loopback origin per workspace. The workspace, document, Git, research and chat services share the same workspace identity checks.
- `frontend/` holds the viewer, editor, chat, split panes and offline assets. `templates/` holds the standard research structure.
- `scripts/` contains build, audit and release tools. `tests/` uses generated folders, mock assistants and local Git remotes.

See [third-party notices](THIRD_PARTY_NOTICES.md) for dependency licenses.
