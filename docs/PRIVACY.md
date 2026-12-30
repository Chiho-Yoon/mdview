# Privacy and local storage

[한국어](PRIVACY.ko.md)

mdview has no account service, analytics collector or cloud sync service. The native app starts a Python service on IPv4 loopback at a randomly allocated port for each open workspace. A private process pipe carries the startup secret and notification payloads. Each workspace has a separate in-memory WebKit data store. The server checks the host, session cookie and registered folder identity. Write requests also require a page token. Git, installation, login and research creation run through a separate native control interface.

When mdview is pinned and closed, the Dock can load its bundled tile plug-in. This plug-in reads only its own image resource. It does not start the app, open a workspace or contact any service.

## On this Mac

mdview stores app state under `~/Library/Application Support/MDView/`. The directory keeps its original capitalization so earlier preview settings and chats remain available on case-sensitive volumes.

| Location | Contents |
| --- | --- |
| `settings.json` | Language, first-run completion, enabled tools, connection change timestamps, CLI paths, model and permission defaults, preferred research layout |
| `workspaces.json` | Workspace IDs, directory identities, paths, trust and recent-list choices |
| `workspaces/<id>/runs/` | Chat messages, process metadata, local images, tool responses, temporary approvals and diagnostic output |
| `workspaces/<id>/codex/` | Private Codex home for this workspace, including local session, index, log and database files |
| `workspaces/<id>/interviews.json` | Temporary design session identifiers and pending cleanup |
| `workspaces/<id>/uploads/` | Files attached to individual conversations |
| `workspaces/<id>/` | Local chat titles, trash dates, usage snapshots, workspace layout, panel sizes and UI preferences |
| `tools/` | Optional CLI installs, sign-in launchers and their completion status |

Appearance, sound, startup behavior and window settings also use macOS preferences under the app's bundle identifier. Drafts are kept in the active view. mdview checks for unsaved text when closing or quitting. Save documents before switching branches or moving folders.

Data is stored as local files with filesystem permissions. mdview does not add application-level encryption. Messages, attachments, previews or CLI errors can contain sensitive information. Protect the Mac and its backups. A local program running as the same user may be able to read these files.

Opening a folder leaves the folder contents alone. Manual document creation and saves, research actions, Git and authorized tools can modify workspace files. Existing hidden app-data folders are excluded from document navigation. mdview does not import earlier application histories or copy CLI authentication files.

The account cards use only display metadata returned by the official tools. The app keeps that metadata in memory and does not add the email or login to settings. It can look up the Finder icon for an installed desktop app using macOS. The icon lookup never starts the desktop app or its CLI. Welcome rechecks the tools you connected. A disconnected tool stays inactive until you choose to set it up.

Switching accounts logs out through the shared CLI and starts login only if logout succeeds. Cancelling the second step can leave you signed out. End active tasks first. Changing the account in mdview invalidates existing chat composers and filters older quota snapshots. It does not remove local workspace history or isolate transcripts by account. Other applications can also change the shared CLI login. Always confirm the intended account before sending sensitive content.

mdview launches new Codex chat processes with a workspace-specific [Codex home](https://developers.openai.com/codex/config-advanced/) and explicitly directs logs and SQLite state there. It links selected existing CLI login and policy paths, including the authentication file when present. It does not link the desktop session directories, index or databases. Older desktop-backed threads open read-only in mdview. No previous desktop entries are moved or erased. Local history separation does not prevent provider-side processing, other applications from accessing files under the same user or user-configured tools from exporting data.

Design chats use a temporary Codex home inside the individual run or the [Claude CLI’s no-session-persistence option](https://code.claude.com/docs/en/cli-reference). They stay out of Chat List and Trash. On a later reply after a Claude process restart, mdview includes recent design text so Claude can continue. Unfinished designs remain local until completion. Applying or saving the design removes its local messages, attachments and temporary Codex home once runners stop. The wizard also clears its earlier attempts. Backups, external transcripts from older builds and copies retained by the provider are outside this cleanup.

The wizard keeps the workflow questionnaire in memory and prepares an editable message locally. The message combines your selected answers, optional notes and a layout example from your default template. Review the entire message for sensitive information. Moving between steps and opening the preview keep your answers local. **Start Interview** sends the displayed text to the selected assistant as the first message. Later replies continue that conversation. After a Claude restart they also carry the recent design context described above. mdview keeps the interview ID locally while the design is unfinished. The wizard does not copy prompts to the system clipboard. The prompt asks the assistant to avoid file access and commands. Review the provider's actual permissions separately.

## Services and permissions

- Reading local documents needs no sign-in. External links open in your default browser when activated. Markdown scripts are disabled. The optional HTML preview uses an isolated frame that can run inline scripts with restricted loading and no same-origin access. Hidden paths and links through symlinks are excluded from document access.
- Existing workspaces and clones require trust before assistant execution or repository commands. A new empty workspace is trusted initially. Trust allows local instructions, hooks and external programs to affect the Mac. Workspace document boundaries do not confine an authorized CLI. Full Access removes Codex sandbox and approval restrictions. Review permissions and individual requests.
- Find runs inside each WebKit pane. Search terms stay in the page while it is open. They are never added to a chat message or sent to an AI provider.
- In release builds, a manual update check or an optional scheduled check requests the signed release feed from GitHub. GitHub and its download hosts receive ordinary HTTP request data including the IP address and app version. Sparkle system profiling and automatic checks are off by default. Updates require confirmation. No workspace paths, chat text, AI credentials or GitHub CLI credentials are included. Sparkle can store check preferences, the last check time and cached downloads locally.
- The local preview remembers a chosen update folder in macOS preferences. During a check, a temporary loopback endpoint exposes only the signed feed and versioned disk images in that folder at an unpredictable address. It shuts down at the end of the check or when the app exits.
- Install actions contact the publisher or Apple after confirmation. Connect and Sign In use each tool's official account facilities. Login runs in Terminal and the browser. The UI may display an account name or email during a status check. mdview does not request a password or OAuth token. Changing the CLI login or signing out can affect other programs.
- When connected, the official CLI can process instructions, context, prompts, attachments, tool outputs and usage queries under its own settings and terms. The Claude Code integration can run its usage command when opening a trusted workspace. Codex uses the local model catalog and thread usage events. Disconnecting or revoking trust blocks new user requests. End running tasks explicitly before disconnecting.
- Git clone, fetch, pull, push and GitHub actions contact the selected host. Reviewing a push checks the remote and may fetch objects. Git can invoke credential helpers, filters, signing tools or hooks. Check all changes and outgoing commits, even if no warning appears. Push is a separate confirmation.
- macOS notifications can show a workspace name, chat title, request type and a brief command description. Limit previews in System Settings or turn off notifications in mdview.

## Retention and removal

Use **Chat List → Trash** to restore records or permanently remove the app's copy. Expired records are cleaned after 30 days when the workspace service is active. Removing a recent entry only hides it. The corresponding conversations and trust setting are retained.

The Codex and Claude Code CLIs maintain separate histories and account data under their own policies. mdview reads history for its own conversation IDs and keeps its own records. If a Claude session can no longer be resumed, locally recorded messages can remain readable. Removing an mdview conversation leaves CLI originals, backups, remote repositories and provider-side data untouched.

For complete local removal, end all chat processes and quit using ⌘⌥Q. Review **Settings → Privacy & Storage** before removing the app's support folder, downloaded tools or preferences. Back up anything you want to keep. Removing the support folder deletes the workspace-to-chat mapping. Uninstalling the app alone leaves documents and stored preferences in place.
