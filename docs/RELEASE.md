# Release checklist

An ad hoc build is useful for local testing. Keep the repository private and the release unpublished until the checks below are complete.

## Verify the source

- Review the exact files, commit author addresses and full history that will become public. Start distribution from this repository's own history. Exclude personal paths, remote-host configuration, model sessions, keys, private test fixtures, build products and research materials.
- Run `python3 scripts/audit.py` and inspect the source diff. The audit checks paths, file sizes, selected credential patterns and the vendor digest list. It cannot determine ownership or find every sensitive value.
- Review [third-party notices](../THIRD_PARTY_NOTICES.md), the original artwork, the bundled font licenses and CPython's included dependency notices. Review the license and redistribution rights for every new asset.
- Confirm the master PNG digest in `scripts/audit.py`. Check that the Finder icon fills the system mask at list and icon sizes. Inspect the unmasked artwork in the language, Welcome and About views. Compare the running and pinned [Dock tiles](https://developer.apple.com/documentation/appkit/nsdocktileplugin) on both light and dark backgrounds, with the hair and antenna above the tile and the page visible below. Verify the nested plug-in signature and its copy of `RunningIcon.png`. The smoke test loads the plug-in in the test app. On a clean Mac also pin the installed app, quit it and check the Dock after login.
- Keep declared versions and both architecture hashes together. Check upstream manifests for [Python](https://github.com/astral-sh/python-build-standalone/releases), [Codex](https://github.com/openai/codex/releases), [Claude Code](https://code.claude.com/docs/en/setup) and [GitHub CLI](https://github.com/cli/cli/releases). For frontend changes verify source packages and licenses before updating `scripts/vendor.sha256`.
- Recheck the current [Codex app-server interface](https://developers.openai.com/codex/app-server/), [Anthropic integration and authentication conditions](https://code.claude.com/docs/en/legal-and-compliance) and [GitHub CLI login behavior](https://cli.github.com/manual/gh_auth_login). Use the unmodified Claude Code CLI and each end user's own account. Confirm that distribution and intended use comply with the applicable agreements. No CLI executable belongs in a disk image.

Check both OpenAI Blossom assets against the pinned digests and [OpenAI’s brand guidelines](https://openai.com/brand/). Confirm usage and redistribution rights before any publication. Keep the optional private Claude mark, design previews and screenshots out of releases. The `--preview-marks` flag works only for local ad hoc builds without a release URL. Check [Anthropic’s stated permissions](https://code.claude.com/docs/en/legal-and-compliance).

## Automated checks

Run on a Mac with Swift 6 and a current SDK, Git, Python 3.11 or newer, Node and network access for the initial runtime download. The app itself includes the runtime and frontend assets. Use a local test login session for WebKit.

```sh
python3 -B -m unittest discover -s tests -v
python3 scripts/build.py --arch arm64 --dmg
"dist/arm64/MDView Public.app/Contents/MacOS/MDView" --smoke-test
```

The current release target is Apple silicon. Use the optional `--render-previews` flag together with `--smoke-test` to render the setup views under `.build/previews/`. Review all images for personal information before sharing.

The unit tests use temporary directories, mock model processes, loopback services and local bare Git repositories. The native smoke test verifies offline Markdown, KaTeX, images, a PDF frame and response, HTML isolation, local editing, concurrent windows, draft and alert routing, structure review and navigation to an empty project chat. It does not confirm real accounts, native PDF appearance or OS delivery of notifications.

## Separate acceptance environment

Record the OS, architecture, app commit, CLI versions, result and any follow-up for each check. Use temporary service accounts and a disposable private repository. Never put test credentials, machine-specific paths or account identifiers in release notes.

- On clean Apple silicon Macs without developer tools, Git or AI CLIs, mount a downloaded image. Install and launch from Applications. Review Gatekeeper, folder permission prompts and the absence of Python or toolchain prompts during document use.
- Verify the first screen offers English and Korean. In each language test Connect, skip to Welcome, the full wizard and all three templates. Go back before finishing and check that no files appear. Reopen Welcome with ⇧⌘N, confirm the direct creation route still works and reopen the last workspace from Settings.
- Test the Plan interview with both assistants. Verify model choice, Plan-only permissions and the absence of a token meter. Check the workflow survey, direct jump to review, back navigation, custom edits and internal scrolling in a small window and on a portrait display. Verify no send before Start Interview. Double-click Start Interview and check the reviewed text arrives once, edits survive a rejected send and replies or reopening do not resend the prompt. Recover the interview from File → Research Setup and verify preview, conflict handling and default reset. Changing languages must leave user documents, custom defaults and chats untouched.
- Confirm the account cards match the CLI, including a session without a display email. Switch accounts from Welcome. Exercise cancellation before and after logout and check that old drafts cannot silently send to the new account. Confirm that only connected tools are probed.
- Disconnect networking. Open Markdown and math, visually check PDF pages and embedded images, copy and save an image and try the HTML preview. Check both themes, small windows, text size and paths with spaces, punctuation, Korean and Chinese text.
- Open multiple folders and a second window in one folder. Check document changes, chat titles, drafts, notifications, closing, quitting, recent entries and reconnect after moving a folder. Verify that other installed copies and their histories stay unchanged.
- Check an untrusted clone, a symlink outside the workspace, a stale save, a changed folder identity and an existing research layout. Existing files must survive previews and default resets. Exercise the standard, Plan and Chat routes. Check that the README example follows the chosen layout and the highlighted + opens an empty chat. Ask the assistant to create a project, verify the proposed changes and inspect its README entry.
- Confirm design chats never appear in Chat List or Trash. Cancel a preview, resume, apply and verify only the temporary design data disappears. Check the desktop Codex Recents list and local session index before and after ordinary and design chats. Verify re-login and token renewal with the shared CLI account.
- Install both official assistants, cancel login, reconnect, expire a test credential, change paths and sign out. Check actual approval and question cards, model choice, effort animation, usage, attachments, background work, trash, relaunch and macOS notifications in the correct window.
- Install Git and GitHub CLI. Verify a private repository is created with no pushed files. Clone, set a local author, review diffs, commit a selection, preserve unselected staging, reject partial selections and verify the full outgoing list. Test fetch, fast-forward pull, divergence and authentication failure. Confirm that only the chosen branch reaches the reviewed destination.

## Sign and notarize

Use the [Apple notarization procedure](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution). Configure a Developer ID Application certificate with its private key and a stored `notarytool` keychain profile. Keep these credentials off disk in this repository. Set `SIGN_IDENTITY` to the full identity and `NOTARY_PROFILE` to the profile name in the release shell. Update the bundle identifier and version if needed before tagging. Use a clean checkout of the reviewed commit.

The following command builds and signs the nested code and app with Hardened Runtime, signs the disk image, submits it to Apple, checks acceptance, staples the ticket and verifies the result. Replace OWNER and REPOSITORY with the intended GitHub target.

```sh
python3 scripts/release.py OWNER/REPOSITORY --submit-to-apple
```

Recheck installation of the signed image and verify the SHA-256 manifest. Make the reviewed source available under the MIT license only after approval. Create the matching version tag on the intended commit and prepare public release notes in a reviewed file outside this checkout. The next command verifies that tag and the local notarization receipt and uploads the image and checksum manifest as a GitHub draft.

```sh
python3 scripts/release.py OWNER/REPOSITORY --github-draft --notes /path/to/release-notes.md
```

Review the GitHub-generated source archives, draft text, checksums and image names. Publish the draft manually when all checks are complete. The scripts never create a remote repository, change visibility, push commits or publish a release.
