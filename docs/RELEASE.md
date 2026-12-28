# Release checklist

An ad hoc build is useful for local testing. Keep the repository private and the release unpublished until the checks below are complete.

## Verify the source

- Review the exact files, commit author addresses and full history that will become public. Start distribution from this repository's own history. Exclude personal paths, remote-host configuration, model sessions, keys, private test fixtures, build products and research materials.
- Run `python3 scripts/audit.py` and inspect the source diff. The audit checks paths, file sizes, selected credential patterns and the vendor digest list. It cannot determine ownership or find every sensitive value.
- Review [third-party notices](../THIRD_PARTY_NOTICES.md), the original artwork, the bundled font licenses and CPython's included dependency notices. Review the license and redistribution rights for every new asset.
- Confirm the digest of the reviewed transparent master in `scripts/audit.py`. Verify the curl, antenna ball and bottom of the page in Finder at list and icon sizes, in the running Dock tile and in the language, Welcome and About views. Check both light and dark backgrounds. The bundled icon allows for the [macOS icon mask](https://developer.apple.com/design/human-interface-guidelines/app-icons/). The app and its [custom Dock view](https://developer.apple.com/documentation/appkit/nsdocktile) display the unmasked PNG.
- Keep declared versions and both architecture hashes together. Check upstream manifests for [Python](https://github.com/astral-sh/python-build-standalone/releases), [Codex](https://github.com/openai/codex/releases), [Claude Code](https://code.claude.com/docs/en/setup) and [GitHub CLI](https://github.com/cli/cli/releases). For frontend changes verify source packages and licenses before updating `scripts/vendor.sha256`.
- Recheck the current [Codex app-server interface](https://developers.openai.com/codex/app-server/), [Anthropic integration and authentication conditions](https://code.claude.com/docs/en/legal-and-compliance) and [GitHub CLI login behavior](https://cli.github.com/manual/gh_auth_login). Use the unmodified Claude Code CLI and each end user's own account. Confirm that distribution and intended use comply with the applicable agreements. No CLI executable belongs in a disk image.

The default source, disk image and signed release exclude local provider marks. Check that no preview assets, preview screenshots, private design build or earlier archive is included. A local ad hoc preview can use the separate `--preview-marks` option. The release script never passes that option. The build refuses it with a signing identity or release URL. Obtain the relevant permissions before distributing any branded artwork. Check [OpenAI's brand guidelines](https://openai.com/brand/) and [Anthropic's stated permissions](https://code.claude.com/docs/en/legal-and-compliance).

## Automated checks

Run on a Mac with Swift 6 and a current SDK, Git, Python 3.11 or newer, Node and network access for the initial runtime download. The app itself includes the runtime and frontend assets. Use a local test login session for WebKit.

```sh
python3 -B -m unittest discover -s tests -v
python3 scripts/build.py --arch arm64 --dmg
python3 scripts/build.py --arch x86_64 --dmg
"dist/arm64/MDView Public.app/Contents/MacOS/MDView" --smoke-test
"dist/x86_64/MDView Public.app/Contents/MacOS/MDView" --smoke-test
```

Run each smoke test on the corresponding CPU. Rosetta can provide extra coverage on Apple silicon. Use the optional `--render-previews` flag together with `--smoke-test` to render the setup views under `.build/previews/`. Review all images for personal information before sharing.

The unit tests use temporary directories, mock model processes, loopback services and local bare Git repositories. The native smoke test verifies offline Markdown, KaTeX, images, a PDF frame and response, HTML isolation, local editing, concurrent windows, draft and alert routing, structure review and project creation. It does not confirm real accounts, native PDF appearance or OS delivery of notifications.

## Separate acceptance environment

Record the OS, architecture, app commit, CLI versions, result and any follow-up for each check. Use temporary service accounts and a disposable private repository. Never put test credentials, machine-specific paths or account identifiers in release notes.

- On clean Intel and Apple silicon Macs without developer tools, Git or AI CLIs, mount a downloaded image. Install and launch from Applications. Review Gatekeeper, folder permission prompts and the absence of Python or toolchain prompts during document use.
- Verify the first screen offers English and Korean. In each language test Connect, skip to Welcome, the full wizard and all three templates. Go back before finishing and check that no files appear. Reopen Welcome with ⇧⌘N, confirm the direct creation route still works and reopen the last workspace from Settings.
- Test the Plan interview with both assistants. Compare the copied text with the editable draft. Pasting the full prompt must stay editable. No message may leave before Send. Recover the interview from Projects and verify preview, conflict handling and default reset. Changing languages must leave user documents, custom defaults and chats untouched.
- Confirm the account cards match the CLI, including a session without a display email. Switch accounts from Welcome. Exercise cancellation before and after logout and check that old drafts cannot silently send to the new account. Confirm that only connected tools are probed.
- Disconnect networking. Open Markdown and math, visually check PDF pages and embedded images, copy and save an image and try the HTML preview. Check both themes, small windows, text size and paths with spaces, punctuation, Korean and Chinese text.
- Open multiple folders and a second window in one folder. Check document changes, chat titles, drafts, notifications, closing, quitting, recent entries and reconnect after moving a folder. Verify that other installed copies and their histories stay unchanged.
- Check an untrusted clone, a symlink outside the workspace, a stale save, a changed folder identity and an existing research layout. Existing files must survive previews and default resets. Exercise the standard, Plan and Chat routes, project creation, rename and archival.
- Install both official assistants, cancel login, reconnect, expire a test credential, change paths and sign out. Check actual approval and question cards, model choice, effort animation, usage, attachments, background work, trash, relaunch and macOS notifications in the correct window.
- Install Git and GitHub CLI. Verify a private repository is created with no pushed files. Clone, set a local author, review diffs, commit a selection, preserve unselected staging, reject partial selections and verify the full outgoing list. Test fetch, fast-forward pull, divergence and authentication failure. Confirm that only the chosen branch reaches the reviewed destination.

## Sign and notarize

Use the [Apple notarization procedure](https://developer.apple.com/documentation/security/notarizing-macos-software-before-distribution). Configure a Developer ID Application certificate with its private key and a stored `notarytool` keychain profile. Keep these credentials off disk in this repository. Set `SIGN_IDENTITY` to the full identity and `NOTARY_PROFILE` to the profile name in the release shell. Update the bundle identifier and version if needed before tagging. Use a clean checkout of the reviewed commit.

The following command builds and signs the nested code and app with Hardened Runtime, signs the disk images, submits them to Apple, checks acceptance, staples the tickets and verifies the results. Replace OWNER and REPOSITORY with the intended GitHub target.

```sh
python3 scripts/release.py OWNER/REPOSITORY --submit-to-apple
```

Recheck installation of the signed images and verify the SHA-256 manifest. Make the reviewed source available under the MIT license only after approval. Create the matching version tag on the intended commit and prepare public release notes in a reviewed file outside this checkout. The next command verifies that tag and the local notarization receipt and uploads the images and checksums as a GitHub draft.

```sh
python3 scripts/release.py OWNER/REPOSITORY --github-draft --notes /path/to/release-notes.md
```

Review the GitHub-generated source archives, draft text, checksums and image names. Publish the draft manually when all checks are complete. The scripts never create a remote repository, change visibility, push commits or publish a release.
