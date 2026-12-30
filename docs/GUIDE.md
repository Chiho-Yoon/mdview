# Using mdview

[README](../README.md) · [한국어 사용 설명서](GUIDE.ko.md) · [Privacy and storage](PRIVACY.md)

[Install](#install) · [First launch](#first-launch) · [Documents](#documents) · [Chat](#chat) · [Research](#research) · [Git and GitHub](#git-and-github) · [Updates](#updates) · [Troubleshooting](#troubleshooting)

## Install

You need an **Apple silicon Mac running macOS 14 or later**. The app includes Python, Markdown rendering, KaTeX and its fonts. Once installed, you can read and edit documents offline without an account.

### If you have the app ZIP

1. Open **Downloads** in Finder. Double-click the Apple silicon app ZIP if you don’t already see `mdview.app`. Finder may hide the `.app` extension. If you see a folder with a README and scripts, you have the [source ZIP](#if-you-have-the-source-code).
2. Press **⇧⌘H** to go to your home folder. Open **Applications** there, or create it with **⇧⌘N** in Finder if it’s missing. Drag `mdview.app` from Downloads into this folder. You can also use the [Terminal command](../README.md#install-the-app) to check and move the app.
3. Open **mdview** from `~/Applications`. The preview has an ad hoc signature. The check confirms the expected app identifier and signature integrity. It cannot establish who published the app. Apple has not notarized this build, so [macOS may block it](https://support.apple.com/en-us/102445). If that happens, use trusted source code to build locally or wait for a notarized release.

### If you have the source code

Follow [Build from source](../README.md#build-from-source). The `--install` option installs the app for your account. To try it without installing, omit that option and open `dist/arm64/mdview.app` directly.

### If the name is already taken

`~/Applications` belongs to your account. `/Applications` is shared across the Mac. Finder may treat names differing only in case as identical. Cancel any unexpected replacement prompt. If the Terminal command reports `not overwritten`, the new copy stays in Downloads. Review both apps before moving either one.

To replace an earlier preview, save your work, end active assistant processes and quit it with **⌥⌘Q**. Move only that earlier preview to a backup folder, then install the new copy. Versions before 0.8.0 need this manual installation once. The workspace app keeps its previous settings and chat storage.

## First launch

1. Choose **English** or **한국어**. You can switch later in **Settings → General**. Save edits and reopen workspace windows to refresh the language. Existing files and messages keep their original text.
2. Choose **Connect** for Claude Code or OpenAI Codex, or continue without either. Follow any installation prompt and complete sign-in in Terminal and your browser. You can connect both.
3. Choose **Guide Me**. A *workspace* is one folder on your Mac, plus the conversations mdview remembers for it. Pick a new folder name and location or select an existing folder. Opening a folder alone creates no files inside it.
4. Choose how to organize this folder. You can revisit research setup later.

| Choice | What happens after the GitHub step |
| --- | --- |
| Empty | **Finish & Open** keeps your layout. A new folder starts empty. |
| Standard research template | **Finish & Preview** shows the files and root README before you apply the structure. |
| Design your own research template | **Finish & Design** starts a guided conversation about the way you work across projects. |

5. Git keeps a history of changes on this Mac. We recommend a private GitHub repository for a second copy of the commits you choose to push. You can skip this step. Connecting an account alone uploads no files. For a new folder you can also initialize Git and create an empty private repository. For an existing folder, use **Git** after reviewing its contents.

**Already familiar with workspaces?** Choose **I know the basics. Go to Welcome**. From Welcome, choose **Open Folder**, **New Workspace**, **Clone Repository** or a recent folder. Use **New Workspace Wizard** to return to the guided route at any time. Press **⇧⌘N** to open Welcome from a workspace. To resume automatically, enable **Settings → General → Reopen the last workspace on startup**.

## Documents

Select a file on the left to read it in the center. Drag a divider to resize a pane or click it to collapse it. Windows for the same folder share a server and chat history. Different folders have separate storage and servers.

- **Write a note.** Choose **File → New Document…**, enter `Notes.md`, write a few lines and press **⌘S**. To change an existing file choose **Edit**. Saves write to the original file. If another program changes the file, copy your unsaved text and reopen the file to reconcile the two versions.
- **View other formats.** Markdown displays inline and block math. Read PDFs and images, or use **Copy Image** and **Save Image As…**. HTML opens as source with a separate sandboxed preview. You can edit small UTF-8 text files with LF line endings, including TeX source. Compile TeX with a separate tool.
- **Find a phrase.** Click a rendered document, an open chat or the chat list and press **⌘F**. Use **Return** for the next match, **Shift + Return** for the previous match and **Esc** to close. You can search both panes independently. Chat matches update with incoming replies. Find covers displayed text, loaded messages and visible list entries. It skips drafts, the editor, PDFs, visual HTML previews and the file sidebar.

| Shortcut | Action |
| --- | --- |
| ⌘O | Open another folder |
| ⌘N | Open another window for this workspace |
| ⇧⌘N | Show Welcome |
| ⌘, | Open Settings |
| ⌘W | Close this window |
| ⌥⌘Q | Quit mdview and stop its document servers |

## Chat

### Ask about a note

1. In `Notes.md`, write a goal, a decision and the next step. For example, “Draft the lab report. Leave missing measurements blank. Next, check the units in the original table.” Save the file.
2. In **Chat List**, click **＋** beside the assistant you want. If Settings opens, connect that assistant, return to the workspace and press **＋** again. For an existing folder or clone, check the contents and configuration before choosing **Trust Folder**. Repository hooks and tools can run commands. A new empty folder created by mdview starts trusted.
3. Ask a specific question. Name the file so the assistant knows where to look.

> Read Notes.md. Which checks should I do before I write the report? Leave my files unchanged.

4. When you finish, ask for a short summary of the decision, the evidence and the next step. Review it and save it in the note. In the next chat, ask the assistant to read that note first. This is a simple way to give each new conversation useful context.

### Control what the assistant can do

- Codex starts in **Read Only** and Claude Code in **Manual**. Choose an available model, discuss a change in Plan mode, answer question cards and review approvals. **Full Access** can affect files outside the workspace. Verify paths before granting write access.
- Drop files into the composer or paste an image. Messages, attachments and content the tool reads may go to the provider. Your provider account and subscription apply. Usage and effort indicators depend on what the CLI reports.
- **Stop** interrupts a reply. **End Process** stops that chat's running process. A process can continue after you close a window or quit. End it before moving a workspace or changing accounts. Configure question and approval alerts in **Settings → Notifications**.

### Accounts and history

Welcome shows the account details available from each official command-line tool. **Settings → AI Assistants → Disconnect** leaves that tool signed in. **Log Out** and **Switch Account** change its shared sign-in, which can affect other apps. Switching signs out first. Cancelling can leave you signed out. Save drafts, reopen the conversation and verify the new account before sending.

New Codex chats use a separate local home per workspace. Older chats made with the desktop profile are read-only. Start a new chat with **＋** to use separate storage. Existing entries in the desktop app remain unchanged. Local separation does not control the provider’s retention of messages.

Use **Chat List → Trash** to restore or remove chat records. mdview clears its own trashed records and attachments after 30 days. External CLI histories are managed separately. See [privacy and storage](PRIVACY.md) for data locations, network use and removal.

## Research

### Choose a structure

The **Standard research template** includes a project index, shared instructions and a template for new projects. Expand **Preview root README.md** to see the full guide. See a [day of research](../templates/docs/WORKFLOW.md) and the [handoff checklist](../templates/docs/HANDOFF.md) for an example of what to write down.

<details>
<summary>See the folder tree after adding your first project</summary>

```text
root/
├── README.md                This guide and project index
├── AGENTS.md                Entry point for Codex
├── CLAUDE.md                Entry point for Claude Code
├── .gitignore               Files and folders to leave out of Git
├── docs/
│   ├── SHARED.md            Common instructions for both assistants
│   ├── WORKFLOW.md          An example from question to report
│   └── HANDOFF.md           Checks before changing sessions
├── templates/
│   ├── structure.json       Initial workspace layout
│   └── project/             Documents copied to new projects
└── projects/
    └── <name>/
        ├── AGENTS.md        Project instructions for Codex
        ├── CLAUDE.md        Project instructions for Claude Code
        ├── PROJECT.md       Research question, references and validation criteria
        ├── STATUS.md        Checked evidence, open questions and next step
        ├── CONVENTIONS.md   Units, notation and working conventions
        ├── DECISIONS.md     Dated decisions and reasons
        ├── manuscript/      Drafts and bibliography
        ├── reports/         Dated reports and final figures
        ├── scripts/         Analysis, checks and plotting code
        ├── data/            Original inputs (Git ignored)
        └── outputs/         Intermediate and generated results (Git ignored)
```

</details>

**Design your own research template** opens an interview in the wizard. Focus on habits that recur across projects. For example, “I compare raw data with a report every week and often forget which rows I excluded.”

1. Choose Claude Code or OpenAI Codex and a model. The interview stays in Plan mode.
2. Select recurring difficulties, research methods, project organization and the roles you want AI to play. Skip a question, choose **I’m not sure**, or use **Go straight to AI design**.
3. Review the prepared prompt. **Start Interview** sends the edited text as the first message in this window. Your answers stay local until you start. Expand **Interview prompt** to see what was sent.
4. Answer follow-up questions. Ask for changes, then choose **Review Structure**. Inspect the proposed folders, shared instructions, Git exclusions and files. **Apply Structure** writes the new files. You can also save the design as your default.

Choose **Design Later** to leave. Use **File → Research Setup… → Template Interview** to resume. Design chats stay out of Chat List and Trash. Applying the structure or saving the default removes the temporary design records, including earlier attempts in the wizard. Copy anything you want to keep before finishing.

Existing files are preserved. A symbolic link or a file in place of a needed directory stops setup. Check any existing `.gitignore` yourself, particularly the rules for data and outputs.

### Start a project in chat

Open **Chat List**, choose **＋** next to your assistant and try this prompt.

> Start a project called Field comparison using the workspace template. I want to compare two observation methods. Show me the files you plan to create, then wait for my approval. Include the next step and an entry in the root README.

Check the paths before allowing edits. Codex needs **Workspace write** to create files. With Claude Code, review the requested changes in **Manual** mode. Keep goals in `PROJECT.md` and progress in `STATUS.md`. Ask the assistant to update the README index when a name or status changes. Edit `templates/project/` to change the documents used by subsequent projects in this workspace.

### Change your default

**Settings → Research** lets you edit the layout, design a new default with AI or choose **Reset to Standard**. The JSON tab accepts additional Markdown and text templates. Changing the default affects future workspaces. Existing projects stay intact.

**New Workspace → Research** and **File → Research Setup…** also offer **Design in Plan mode**, **Design in Chat** and any saved structure. Send the prepared prompt when ready. Review the proposed structure in the title bar, or use **File → Review Research Structure in Chat…** in a reopened conversation.

## Git and GitHub

1. In **Settings → Git & GitHub**, check Git, start the installer if needed and connect GitHub through the browser. From Welcome, **Clone Repository** accepts HTTPS and SSH addresses.
2. In a trusted workspace, choose **Git**. Initialize the repository if needed. **Configure** lets you set the author name and email for this repository, create or switch branches, set `origin` or create a private GitHub repository. The whole research workspace shares one repository.
3. Inspect each diff. Check for credentials, sensitive data and large files. Select the files you intend to record, enter a message and choose **Commit Selected**. This stores a local snapshot. Other staged files stay staged. Resolve partial staging, conflicts and nested repositories in a separate Git client.
4. **Fetch** refreshes remote information. **Pull** requires a clean working tree and a fast-forward. **Push** lists the destination, branch and **all outgoing commits**, including older ones. Confirm only after reviewing the list. There is no automatic or forced push.

## Updates

Use **mdview → Check for Updates…** or **Settings → About**. The release channel checks GitHub Releases through Sparkle. Automatic checks are off by default. Save your work and finish active chats before confirming installation and relaunch.

A local preview checks a signed folder instead. Select the folder containing `appcast.xml` and its matching DMG, typically `dist/arm64/`. The preview remembers the location. Change it in **Settings → About → Choose Update Folder…**. A build with a different update key requires manual installation.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| **＋** opens Settings or asks for trust | Connect that provider. Review the folder before trusting it. Return to **Chat List** and try **＋** again. |
| Sign-in is still waiting | Finish or cancel the prompts in Terminal. **Stop Waiting** ends only mdview's status checks. Reconnect to verify. Check the executable path under **Settings → Advanced**. |
| A folder moved | Use **Settings → Workspaces → Reconnect** to select its new location. Hiding a recent workspace keeps its conversations. |
| An old icon remains in the Dock | Remove the old shortcut from the Dock, open the new copy and use **Options → Keep in Dock**. |

For help, email [Chiho Yoon](mailto:chiho.physics@gmail.com) with the version from **mdview → About mdview**, your macOS version and steps using sample data. Omit private documents, account details and tokens.
