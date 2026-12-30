<img src="macos/Resources/mdview.png" width="94" alt="mdview app icon" align="right">

# mdview

**A Markdown workspace for macOS.** Read your files, edit a document and talk to Codex or Claude Code in the same window.

[한국어](README.ko.md) · [User guide](docs/GUIDE.md) · [Privacy](docs/PRIVACY.md) · [Build from source](#build-from-source)

![Files, field notes with a table and a formula, and a chat about what to check before comparing sampling sites](docs/images/workspace.png)

*An example workspace with sample notes and a simulated reply.*

## Pick up where you left off

A workspace starts with a folder on your Mac. Keep your notes in ordinary Markdown files. At the end of a session, save the decision you made, why you made it and what comes next. When you start a new conversation, point the assistant to that note.

- **Read and edit offline.** Open Markdown with math, PDFs, images, HTML and source files. Search a document and a conversation independently with **⌘F**.
- **Keep work separate.** Open different folders in their own windows. Each workspace has its own chats, drafts and attachments.
- **Build a research routine.** Start empty, preview the [standard research template](docs/GUIDE.md#choose-a-structure) or design your own in a guided Plan interview. Start individual projects from chat.
- **Keep a history.** Review diffs and commit selected files locally. Check the destination and every outgoing commit before pushing to GitHub.

## Try it

**Source preview · Apple silicon · macOS 14 or later · English and Korean**

The notarized installer is pending. For now, [build a local copy](#build-from-source). The app includes Python and its document renderer. Reading and editing need no sign-in, Git installation or network connection.

1. Choose a language. Connect an assistant or continue without one. Choose **Guide Me** to set up a folder, or go to **Welcome → Open Folder…**.
2. Choose **File → New Document…**, name it `Notes.md`, write one decision you made today and press **⌘S**.
3. To try chat, click **＋** next to an assistant in **Chat List**. Connect it if prompted. Only trust a folder after checking its contents and configuration. Try this message.

> Read Notes.md. Summarize the decision I made and suggest one thing I should check next. Leave the files unchanged.

AI uses your own provider account through its official command-line tool. Messages, attachments and files the tool reads may go to that provider. [Learn how storage and permissions work](docs/PRIVACY.md).

[First launch](docs/GUIDE.md#first-launch) · [Research workflows](docs/GUIDE.md#research) · [Git and GitHub](docs/GUIDE.md#git-and-github) · [Troubleshooting](docs/GUIDE.md#troubleshooting)

## Build from source

On an Apple silicon Mac, use Swift 6, the macOS SDK, Python 3.11 or later and Git. Run these commands in the repository root. The first build downloads a pinned Python runtime and Sparkle.

```sh
python3 scripts/audit.py
python3 scripts/build.py --arch arm64
open dist/arm64/mdview.app
```

To create a local disk image, add `--dmg` to the build command. Keep the preview in its own folder if you already have an app with the same name. [Installation and updates](docs/GUIDE.md#install)

<details>
<summary>Testing and source layout</summary>

The test suite also needs Node.js. Run the smoke test in a graphical macOS session. It uses temporary folders and simulated conversations.

```sh
python3 -B -m unittest discover -s tests -v
dist/arm64/mdview.app/Contents/MacOS/mdview --smoke-test
```

- [macos/](macos/) contains the AppKit windows, SwiftUI setup and settings, and WebKit integration.
- [backend/](backend/) manages workspace storage, document servers, chat, research templates and Git operations.
- [frontend/](frontend/) contains the viewer, editor, chat and bundled web assets.
- [templates/](templates/) contains the English and Korean research layouts.
- [scripts/](scripts/) and [tests/](tests/) cover packaging, source checks and verification. See the [release checklist](docs/RELEASE.md).

</details>

## Author and license

Created by **Chiho Yoon** (<chiho.physics@gmail.com>) using **Codex**.

[MIT license](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md)
