<img src="macos/Resources/mdview.png" width="94" alt="mdview app icon" align="right">

# mdview

**A Markdown workspace for macOS.** Read your files, edit a document and talk to Codex or Claude Code in the same window.

[한국어](README.ko.md) · [Build and install](#build-from-source) · [User guide](docs/GUIDE.md) · [Privacy](docs/PRIVACY.md)

## Build from source

**Apple silicon · macOS 14 or later · English and Korean**

This preview is distributed as source code. You’ll need Swift 6, the macOS SDK and Python 3.11 or later. The first build downloads and verifies the Python runtime and Sparkle.

Open Terminal in the folder containing this README and run **one command to build and install mdview**.

```sh
python3 scripts/build.py --arch arm64 --install
```

The script checks the source, builds the app and installs a verified copy at `~/Applications/mdview.app`. When Terminal prints `Installed`, press **⇧⌘G** in Finder, enter `~/Applications` and open **mdview**.

If you see `already exists`, your current app is untouched. The new build is in `dist/arm64/`. [How to update](docs/GUIDE.md#updates)

<details>
<summary>Starting from GitHub?</summary>

Once the repository is available on GitHub, choose **Code → Download ZIP**, extract the source and run the command above in the extracted folder. If you have Git, you can also clone, build and install in one step from a directory that doesn’t already contain `mdview`.

```sh
git clone https://github.com/Chiho-Yoon/mdview.git && cd mdview && python3 scripts/build.py --arch arm64 --install
```

</details>

![Files, field notes with a table and a formula, and a chat about what to check before comparing sampling sites](docs/images/workspace.png)

*An example workspace with sample notes and a simulated reply.*

## Pick up where you left off

A workspace starts with a folder on your Mac. Keep your notes in ordinary Markdown files. At the end of a session, save the decision you made, why you made it and what comes next. When you start a new conversation, point the assistant to that note.

- **Read and edit offline.** Open Markdown with math, PDFs, images, HTML and source files. Search a document and a conversation independently with **⌘F**.
- **Keep work separate.** Open different folders in their own windows. Each workspace has its own chats, drafts and attachments.
- **Build a research routine.** Start empty, preview the [standard research template](docs/GUIDE.md#choose-a-structure) or design your own in a guided Plan interview. Start individual projects from chat.
- **Keep a history.** Review diffs and commit selected files locally. Check the destination and every outgoing commit before pushing to GitHub.

## Try it

Once installed, mdview lets you read and edit documents offline without signing in or setting up Git.

1. Choose a language. Connect an assistant or continue without one. Choose **Guide Me** to set up a folder, or go to **Welcome → Open Folder…**.
2. Choose **File → New Document…**, name it `Notes.md`, write one decision you made today and press **⌘S**.
3. To try chat, click **＋** next to an assistant in **Chat List**. Connect it if prompted. Only trust a folder after checking its contents and configuration. Try this message.

> Read Notes.md. Summarize the decision I made and suggest one thing I should check next. Leave the files unchanged.

AI uses your own provider account through its official command-line tool. Messages, attachments and files the tool reads may go to that provider. [Learn how storage and permissions work](docs/PRIVACY.md).

[First launch](docs/GUIDE.md#first-launch) · [Research workflows](docs/GUIDE.md#research) · [Git and GitHub](docs/GUIDE.md#git-and-github) · [Troubleshooting](docs/GUIDE.md#troubleshooting)

## Development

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
