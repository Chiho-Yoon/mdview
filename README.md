<img src="macos/Resources/mdview.png" width="92" alt="mdview app icon" align="right">

# mdview


mdview is **a Markdown workspace for Mac that makes context engineering easier for researchers**. Read and edit your notes while chatting with Codex or Claude Code in the same window. Keep your goals, the reasons behind your decisions and your next steps in Markdown so you can resume your research in a new chat without explaining it all again.

[한국어](README.ko.md) · [Install](#install) · [User guide](docs/GUIDE.md) · [Privacy and storage](docs/PRIVACY.md)

![mdview with Overview.md selected in the file list, field notes in the center and a conversation about comparing sampling sites on the right](docs/images/workspace.png)

*The mdview workspace with sample data and a simulated conversation.*

| Pane | What you can do |
| --- | --- |
| **Left · Files** | Browse your working folder and select a file. Here, `Overview.md` contains the field notes. |
| **Center · Document** | Read and edit Markdown with tables and math. View PDFs, images, HTML and source code in the same pane. |
| **Right · Chat** | Tell Codex or Claude Code which file to examine. Here, the assistant flags a question about the River samples before comparing the three sites. |

## Context engineering in mdview

If you started a new chat tomorrow and asked “Where did we leave off?”, what would the assistant need to read? **Context engineering** means organizing the evidence, working rules and decisions an assistant needs to pick up a task.

In the screenshot, the table lists 16 samples for River, but the site is marked *Planning*. Is 16 the number collected or the number planned? The detail worth carrying into the next chat is **why the comparison is on hold**.

1. **Check the evidence.** Compare the reply with the table in `Overview.md`. The notes don’t establish whether the team collected the River samples.
2. **Record the decision.** In `STATUS.md`, write “We paused the comparison because the River count may be a target. Check the field log for collection dates before including those samples.”
3. **Resume in a new chat.** Click **＋** beside either assistant in Chat List and try this prompt.

> Read Overview.md and STATUS.md first. Summarize why we paused the comparison and tell me what to check in the field log. Leave the files unchanged.

One note in an ordinary folder is enough to get started. If you repeat this workflow across projects, try the [standard research template](docs/GUIDE.md#research). Each project has a `PROJECT.md` for its goals and a `STATUS.md` for progress. Codex and Claude Code share instructions in `docs/SHARED.md`. You can also design a structure around your own research habits in a **Plan interview**.

## Install

**Apple silicon Mac · macOS 14 or later · English and Korean**

This version ships as source code. You’ll need Git, Swift 6, the macOS SDK and Python 3.11 or later. The first build downloads and verifies the Python runtime and Sparkle.

**1. Paste this command into Terminal.** It clones the GitHub repository into a new `mdview` folder, builds the app and installs it at `~/Applications/mdview.app`.

```sh
git clone https://github.com/Chiho-Yoon/mdview.git &&
cd mdview &&
python3 scripts/build.py --arch arm64 --install
```

**2. Open the app.** When Terminal prints `Installed`, press **⇧⌘G** in Finder, enter `~/Applications` and double-click **mdview**.

**3. Choose a folder.** Pick a language, then choose **Guide Me** or **Welcome → Open Folder**. Reading and editing work without an AI account. When you use an assistant, messages, attachments and content its tools read may go to that provider.

When [reinstalling or updating](docs/GUIDE.md#updates), the installer asks before replacing an existing copy of mdview. Quit the app and type `y` to replace it, or press **Return** to keep it.

[Check build tools or install from a source ZIP](docs/GUIDE.md#install) · [First launch](docs/GUIDE.md#first-launch) · [Git and GitHub](docs/GUIDE.md#git-and-github) · [Troubleshooting](docs/GUIDE.md#troubleshooting)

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
