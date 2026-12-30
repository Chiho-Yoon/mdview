<img src="macos/Resources/MDView.png" width="88" height="88" alt="" align="right">

# MDView for macOS

Read and edit documents beside an AI conversation in a folder you choose. MDView keeps a file list, a document pane and a chat pane in one window. A general workspace can stay an ordinary directory. A research workspace adds Markdown templates, shared instructions and a project index.

[한국어 안내](README.ko.md) · [Privacy and storage](docs/PRIVACY.md) · [Release checks](docs/RELEASE.md) · [MIT license](LICENSE)

## Install and start

This build targets Apple silicon (arm64) on macOS 14 or later. Open a verified disk image and drag **MDView Public** to Applications. Development builds use a local ad hoc signature. They are for local testing, and macOS may block downloaded copies. Distribute only a Developer ID signed, notarized release.

Once the copy finishes, eject the disk image and open **MDView Public** from Applications. For versions before 0.7.0, quit the old public app with ⌘⌥Q and install the new copy this way once.

### Check for updates

Choose **MDView → Check for Updates…** or **Settings → About → Check for Updates…**. Save your work and finish active chats before choosing **Install and Relaunch**. The release build checks GitHub Releases through [Sparkle](https://sparkle-project.org/documentation/). You can turn on **Automatically check for updates** in About. Automatic checks are off by default. Installation requires your confirmation.

Local previews check a signed update folder. Choose the folder containing both `appcast.xml` and the matching DMG, typically `dist/arm64/`. The preview remembers your selection. To change it, use **Settings → About → Choose Update Folder…**. A build signed with a different update key needs a manual install.

### Finder and Dock

Finder uses a full-bleed app icon. The Dock uses a separate transparent image so the hair and antenna extend past the background. With **Options → Keep in Dock**, the bundled Dock plug-in can draw the same image after you quit. If you still see an older icon, remove only the old MDView Public shortcut from the Dock, launch the new copy and pin it again.

### First launch

1. Choose **English** or **한국어**. Change the language later in **Settings → General**. Save your edits and reopen existing workspace windows to refresh all web controls. Existing files, messages and saved custom templates keep their original text.
2. Connect Claude Code, OpenAI Codex, both, or neither. MDView asks before installing anything or starting a new sign-in. Follow the official tool in Terminal and your browser. Choose **I know the basics. Go to Welcome** to skip the remaining steps, or choose **Guide Me**.
3. Pick a folder. A *workspace* is one folder and the chats MDView keeps for that folder. Choose a new folder name and location or browse to an existing one. Nothing is created in that workspace until you finish.
4. Choose **Empty** to keep your own layout, **Standard research template** for a preview of the included structure, or **Design your own research template** to plan in the wizard after the GitHub step.
5. Consider version history. A Git commit records selected changes locally. We strongly recommend connecting GitHub so you can keep a second copy of commits you explicitly push. You can skip this step. A new folder can optionally start with local Git and an empty private GitHub repository. Connecting GitHub alone never uploads a document. For an existing folder, open **Git** after you trust it.

**Try this on your first project.** Write one goal, one decision and the next step in a note. Ask a new chat to read that note before suggesting what to do. Revise the note at the end of the session and commit it with a short explanation. Choosing useful context for the next conversation is one way to practice context engineering.

### Welcome and documents

Press **⇧⌘N** to show Welcome without leaving your current workspace. Choose **New Workspace Wizard** to repeat the guided flow. **Open Folder**, **New Workspace** and **Clone Repository** are the direct routes. Choose a recent folder to return to it. A regular restart opens Welcome unless you enabled **Reopen the last workspace on startup**.

- Select a file on the left. Choose **Edit** to change supported UTF-8 text files or **File → New Document** to create one. Press ⌘S to save locally. A changed file prompts a conflict instead of being overwritten.
- Drag the dividers to resize panels. Click a divider to collapse a panel. Open another window with ⌘N or another folder with ⌘O.
- Use **Trust** only for folders whose contents and configuration you understand. Existing folders and clones open with AI execution and repository operations disabled. A new empty folder created by MDView starts trusted.

Documents work offline with the included Python runtime, Marked, KaTeX, fonts and DOMPurify. Reading and editing require no Git installation, AI account or MDView account. Markdown supports inline and display math. PDF uses WebKit. Images support **Copy Image** and **Save Image As**. HTML opens as source with a separate sandboxed preview. LaTeX source is editable. MDView does not compile TeX.

### Find in a document or chat

Click a rendered document, an open chat or the chat list, then press **⌘F** or choose **Edit → Find…**. Type a word or phrase. The counter shows your position in that pane. Press **Return** for the next match, **Shift + Return** for the previous one and **Esc** to close. You can keep different searches open on the two sides.

Find searches the displayed Markdown or text, loaded messages in the current chat, or visible entries in the chat list. Chat results refresh as replies arrive. Drafts, files in the sidebar, the editor, visual HTML previews and PDFs are outside this search.

## Chat

Welcome shows each assistant's connection status and the name or email its CLI makes available. **Connect** checks an existing sign-in and offers installation or login when needed. **Switch Account** signs out through the official tool before starting a new login. If you cancel, you may stay signed out. **Log Out** and **Switch Account** can affect other apps using the same CLI. End active sessions before changing accounts. Local transcripts remain in their workspace. Copy drafts and reopen the chat after switching accounts to confirm where you are sending them. **Settings → AI Assistants → Disconnect** leaves the CLI's login in place.

Open **Settings → Advanced** to choose a custom CLI. If a Terminal window is still open, finish the prompts there. **Stop Waiting** only stops MDView's status checks. Complete or cancel the actual login in Terminal. MDView never asks you to enter a password or token into a chat.

- MDView keeps new Codex threads in a separate local home for each workspace. Earlier threads created with the desktop profile remain readable in MDView. Start a new chat to continue with isolated storage. Existing entries in the desktop app are left untouched. This separation concerns local history. The provider still receives messages you send.
- Codex uses the [app-server protocol](https://developers.openai.com/codex/app-server/). New conversations default to Read Only. Model, effort, speed and permission controls use the CLI's capabilities. Full Access requires explicit confirmation and can affect files outside the workspace.
- Claude Code runs as the unmodified official CLI with Manual permissions by default. Users authenticate and pay their own provider directly. Review [Anthropic's terms for integrations](https://code.claude.com/docs/en/legal-and-compliance) before distributing an integration.
- Choose the **+** button with the OpenAI or Claude mark in the current directory. Use Plan mode to discuss steps, answer question cards and review approvals. Drop files into the composer or paste an image. Usage estimates and the running horse reflect data available from the CLI.
- **Stop** interrupts the current reply. **End Process** ends the conversation's running process. Close a window with ⌘W and quit the app with ⌘⌥Q. Background assistant processes can outlive the window or app. End them before disconnecting or moving a workspace.
- Notifications route questions and approvals to the originating workspace. Use **Settings → Notifications** to test them or select a sound. A notification can open a new window or switch just the chat pane.

The first connection and live chats use the chosen service. Check the provider's account, subscription, permissions and data terms before sending anything sensitive.

## Choose a research structure

**Standard research template** prepares a guide for your workspace. Expand **Preview root README.md** before applying. The guide describes the project index, folder tree, shared instructions, a sample day of research, verification and handoff. It links to `docs/SHARED.md`, `docs/WORKFLOW.md` and `docs/HANDOFF.md`.

**Design your own research template** opens an interview in the same wizard window after the GitHub step.

1. Choose Claude Code or OpenAI Codex and a model. The conversation stays in Plan mode.
2. Select recurring problems, the types of research you do, how you organize projects and the roles you want AI to play. For example, if you keep explaining the background in each chat, the assistant can help you decide what to record between sessions. Choose **I’m not sure**, skip a step or use **Go straight to AI design** to jump to the prompt.
3. Review and edit the full message. **Start Interview** sends exactly that text as the first chat message in this window. Nothing from the questionnaire is sent before you start. You can expand **Interview prompt** in the conversation to see what you sent.
4. Answer the follow-up questions one at a time. Ask for changes or choose **Review Structure** to check the proposed folders, shared instructions and files. **Apply Structure** writes the new files. You can also save the design as your default.

Use **Design Later** to open the workspace. **File → Research Setup → Template Interview** reopens an unfinished interview. Design conversations stay out of Chat List and Trash. Applying the structure or saving the design as a default removes the temporary design records, including earlier attempts in the same wizard. Copy any discussion you want to keep before finishing.

After setup, click **+** beside an assistant in Chat List. Try “Start a project called Field comparison using this workspace’s template. I want to compare two observation methods. Write down what to do next and add it to the README.” Review the files and permissions before allowing edits. Codex needs **Workspace write** to create files. You can also create the folders and documents by hand.

The direct **New Workspace → Research** route and **File → Research Setup** also offer the original choices.

- **Standard research template** starts with shared instructions, handoffs, a projects folder, project goals and progress, manuscript, reports, scripts, data and outputs. New ignore files exclude data and outputs. Create projects when you are ready.
- **Design in Plan mode** and **Design in Chat** open an editable prompt. Send it when ready. The assistant first asks how you work. When it proposes a fenced JSON layout, choose **Review Structure** in the title bar. If you reopened the conversation, use **File → Review Research Structure in Chat**.
- **My saved structure** appears when you have saved your own default. Choose **Settings → Research** to edit folders, Git exclusions or shared guidance, design a new default with an assistant, or **Reset to Standard**. Changes to a default apply to future workspaces. The JSON tab also accepts extra Markdown or text templates.

Review the file list before applying. Existing files and folders are kept. A file where a folder is needed, or a symbolic link in the planned path, stops setup. Review existing ignore rules and templates yourself. Ask your assistant to update the project index in the root README when a name or status changes. Edit the Markdown files in `templates/project/` to change the starting documents for subsequent projects.

## Source Control

Use **Settings → Git & GitHub** to check Git, start Apple's command line tools installer or connect GitHub CLI through [browser login](https://cli.github.com/manual/gh_auth_login). The **Git** button shows the branch and a change count when available.

- Initialize Git in a trusted workspace. **Configure** sets the local name and email, creates branches, sets origin or [creates a private GitHub repository](https://cli.github.com/manual/gh_repo_create). All research projects share this repository.
- Select files and inspect their diffs. Review the summary and sensitive-file warnings, then commit locally. Partially staged selections, unresolved conflicts and nested repositories need attention in a separate Git client. Unselected staging is preserved.
- **Fetch** updates remote information. **Pull** requires a clean checkout and a fast-forward. **Push** shows the destination, branch and complete outgoing commit list. A second confirmation sends the reviewed commits. MDView never schedules pushes or offers force-push.

## Build from source

Use macOS with a Swift 6 toolchain, the macOS SDK, Python 3.11 or newer and Git. The test suite also needs Node.js. The first build downloads Python, Sparkle and the disk image tools as needed and checks their pinned digests. Frontend assets are already included. There is no package manager step for app users.

```sh
python3 scripts/audit.py
python3 -B -m unittest discover -s tests -v
python3 scripts/build.py --arch arm64 --dmg
"dist/arm64/MDView Public.app/Contents/MacOS/MDView" --smoke-test
```

Build products live under `dist/arm64/`. The smoke test creates isolated temporary workspaces and checks the bundled WebKit app without signing in or transmitting messages. See [release checks](docs/RELEASE.md) for clean-machine, account, signing and notarization requirements.

## Source map

- `macos/` contains the AppKit window coordinator, SwiftUI setup, settings, Git and research setup panels and the WebKit integration.
- `backend/command.py` is the native control interface. `backend/server/` serves one authenticated loopback origin per workspace. The workspace, document, Git, research and chat services share the same workspace identity checks.
- `frontend/` holds the viewer, editor, chat, split panes and offline assets. `templates/` holds the standard research structure.
- `scripts/` contains build, audit and release tools. `tests/` uses generated folders, mock assistants and local Git remotes.

See [third-party notices](THIRD_PARTY_NOTICES.md) for dependency licenses.
