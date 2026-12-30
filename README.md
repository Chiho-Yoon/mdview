<img src="macos/Resources/mdview.png" width="94" alt="mdview app icon" align="right">

# mdview

**A Markdown workspace for macOS.** Read your files, edit a document and talk to Codex or Claude Code in the same window.

[한국어](README.ko.md) · [Install the app](#install-the-app) · [Build from source](#build-from-source) · [User guide](docs/GUIDE.md) · [Privacy](docs/PRIVACY.md)

![Files, field notes with a table and a formula, and a chat about what to check before comparing sampling sites](docs/images/workspace.png)

*An example workspace with sample notes and a simulated reply.*

## Pick up where you left off

A workspace starts with a folder on your Mac. Keep your notes in ordinary Markdown files. At the end of a session, save the decision you made, why you made it and what comes next. When you start a new conversation, point the assistant to that note.

- **Read and edit offline.** Open Markdown with math, PDFs, images, HTML and source files. Search a document and a conversation independently with **⌘F**.
- **Keep work separate.** Open different folders in their own windows. Each workspace has its own chats, drafts and attachments.
- **Build a research routine.** Start empty, preview the [standard research template](docs/GUIDE.md#choose-a-structure) or design your own in a guided Plan interview. Start individual projects from chat.
- **Keep a history.** Review diffs and commit selected files locally. Check the destination and every outgoing commit before pushing to GitHub.

## Install the app

**Preview · Apple silicon · macOS 14 or later · English and Korean**

If you have the **app ZIP** (`mdview-0.8.0-arm64.zip`), double-click it in Downloads. It contains just `mdview.app`, including Python and the document renderer. No developer tools are needed. GitHub’s **Code → Download ZIP** contains the [source code](#build-from-source) instead.

> This preview has an ad hoc signature and has not been notarized by Apple. macOS may [block a downloaded copy](https://support.apple.com/en-us/102445) even after you move it. Only use a build you trust.

You can [drag the app in Finder](docs/GUIDE.md#install) or use Terminal. For Terminal, check that `~/Downloads/mdview.app` is the copy you just extracted. Paste this block to verify the app identifier and signature and move the app to your own Applications folder.

```sh
(
  set -e
  app="$HOME/Downloads/mdview.app"
  dest="$HOME/Applications"
  if [ ! -d "$app" ] || [ -L "$app" ] || [ -L "$dest" ]; then
    echo "Check $app and $dest in Finder."
    exit 1
  fi
  /usr/bin/codesign --verify --deep --strict -R='identifier "org.mdview.workspace"' "$app"
  mkdir -p "$dest"
  /bin/mv -nv "$app" "$dest/"
)
```

If you see `not overwritten`, an [existing app](docs/GUIDE.md#if-the-name-is-already-taken) was left in place. After a successful move, press **⇧⌘G** in Finder, enter `~/Applications` and open **mdview**.

## Try it

You can read and edit documents offline without signing in or installing Git.

1. Choose a language. Connect an assistant or continue without one. Choose **Guide Me** to set up a folder, or go to **Welcome → Open Folder…**.
2. Choose **File → New Document…**, name it `Notes.md`, write one decision you made today and press **⌘S**.
3. To try chat, click **＋** next to an assistant in **Chat List**. Connect it if prompted. Only trust a folder after checking its contents and configuration. Try this message.

> Read Notes.md. Summarize the decision I made and suggest one thing I should check next. Leave the files unchanged.

AI uses your own provider account through its official command-line tool. Messages, attachments and files the tool reads may go to that provider. [Learn how storage and permissions work](docs/PRIVACY.md).

[First launch](docs/GUIDE.md#first-launch) · [Research workflows](docs/GUIDE.md#research) · [Git and GitHub](docs/GUIDE.md#git-and-github) · [Troubleshooting](docs/GUIDE.md#troubleshooting)

## Build from source

You need Swift 6, the macOS SDK, Python 3.11 or later and Git. In Terminal, open the folder containing this README and run the command below. The first build downloads a pinned Python runtime and Sparkle.

```sh
python3 scripts/build.py --arch arm64 --install
```

This checks the source, builds `dist/arm64/mdview.app` and installs a verified copy in `~/Applications`. If that name is taken, your new build stays in `dist/arm64/`. Omit `--install` to build only. Use `--zip` to package the app by itself or `--dmg` to test the disk image and updates.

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
