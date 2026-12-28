# Research workspace

Keep the goals, evidence and progress of related projects in one folder. Claude Code and OpenAI Codex can read the same files. Record a decision here today so a fresh conversation tomorrow can pick up where you stopped.

[Shared instructions](docs/SHARED.md) · [Daily workflow](docs/WORKFLOW.md) · [Handoff checklist](docs/HANDOFF.md) · [Project templates](templates/project/)

## Start your first project

1. In **Chat List**, click **+** beside Codex or Claude. If you haven’t connected an assistant yet, the button opens setup.
2. Try this message with your own project name and goal. If you are unsure of the goal, ask the assistant to help you clarify it first.

> Start a project called “Field comparison” to compare two observation methods. Use this workspace’s template, write down the next step and update the README index.

The assistant uses the [folder layout](templates/structure.json) and [project templates](templates/project/) to create `{{collection}}/Field comparison/`. It should ask first if that name is taken.

3. Creating files requires permission. If Codex is in **Read only**, review the proposed changes before selecting **Workspace write**. In Claude’s **Manual** mode, review each requested change before approving it.

## Project index

When names or progress change, ask your assistant to update the table below.

| Project | Status | Last Updated |
| --- | --- | --- |

## Folder structure

`root` is the folder you opened in MDView. The contents of `<name>` appear when you create a project.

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
└── {{collection}}/
    └── <name>/
        ├── AGENTS.md        Project instructions for Codex
        ├── CLAUDE.md        Project instructions for Claude Code
        ├── PROJECT.md       Research question, references and validation criteria
{{project_tree}}
```

## How it works

### Shared guidelines and project context

[AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md) direct both tools to [docs/SHARED.md](docs/SHARED.md). Edit it once to change the shared rules. Record project-specific assumptions and success criteria in `PROJECT.md` and verified progress in `STATUS.md`.

Each assistant has its own conversations and permissions. If you work in parallel, assign different files to each collaborator. Check the evidence behind a previous result before building on it.

### From sources to a report

1. **Start.** Open a chat inside the project folder. Try this request.
   > Read the shared guidelines and this project's PROJECT.md and STATUS.md. Separate confirmed results from open questions and propose one check to run next.
2. **Analyze.** Keep inputs separate from derived results. Record where the inputs came from, which method you used and the versions and conditions required to reproduce it.
3. **Report.** Write a dated note with the question, method, evidence, conclusion and limitations. Link each figure to the input and analysis files behind it.
4. **Share.** Review the changes in **Git**. Commit only the files you intend to share. Check the destination and outgoing commits before choosing Push separately.

{{ignore_note}} Ignore rules do not protect files Git already tracks. Check [.gitignore](.gitignore) before sharing. MDView stores chats and attachments separately in its local app data.

### Hand off to another session

Follow the [handoff checklist](docs/HANDOFF.md) and update `STATUS.md`. Include the date, goal, evidence inspected, remaining question and one concrete next action.

> Example — I matched the units and verified that both samples have the same size. I have not checked how missing values affect the result. Next, compare the original mean with the mean after dropping incomplete rows.

## Usage

| Task | Where to start | What to record |
| --- | --- | --- |
| Start a study | Click **+** and describe the name and goal in chat. | Write the question and success criteria in `PROJECT.md`. |
| Continue previous work | Start a new chat in the project folder. | Check the next action in `STATUS.md` and add what you verified. |
| Share a change | Select the relevant changes in **Git** and commit them. | State what changed and why in the commit message. |

## Environment

Reading and editing documents works without an AI account or Git. Connect an assistant in **Settings → AI Assistants**. If you use Git, keep one repository at the workspace root for all projects. Record tools, versions and run instructions in each project's `PROJECT.md`. Describe where the inputs live and which access permissions a collaborator will need to reproduce the work on another computer.

## Customize the workspace

Edit [templates/project/](templates/project/) to change documents copied to new projects. Review this folder in **Settings → Research → Workspace Structure**. Use **Settings → Research** to change or reset the default for future workspaces. Existing projects keep their files.
