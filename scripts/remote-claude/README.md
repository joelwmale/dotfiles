# Remote Claude for macOS

Open a new Ghostty window in a trusted project and run `claude`. Confirm the
workspace prompt after reviewing the path. Use Command-Escape to detach, or close
the terminal. Run `claude` again to attach. A fresh prompt can be passed on
first launch. Use `claude-local` for native execution. Pipes, print mode,
version and ordinary account management commands stay local.

Sign in to Claude on the phone with the account used by the server. Look for
the cc- session in Code. Check /remote-control in the terminal if it is absent.
Approvals may pause work. Exiting Claude or rebooting the VPS ends execution.
Use `claude --continue` to resume history after exit. SSH disconnects and Mac
sleep do not stop a running process. Flush before powering down if you edited
files locally.

Short forms: `c` claude, `cl` claude-local, `ch` claude-here, `cs` claude-sync,
`cpv` claude-preview and `cdb` claude-dashboard.

## Mouse and reconnecting

In Ghostty 1.4 on macOS, drag and press Command-C to copy the tmux
selection over OSC 52. Shift-drag selects locally. Enter in tmux copy mode
also copies. Command-V pastes text through Ghostty. For a screenshot or a
copied image file it uploads one PNG (up to 16 MiB) to the SSH host and
pastes a bracketed path into Claude without submitting. The upload reuses the
terminal’s authenticated SSH connection through a private, per-session socket
that is removed on disconnect. Wait for the image
indicator. Pasting a literal Mac path or dragging a file is different.
The private cache is outside projects. An hourly timer removes files older
than 24 hours. Claude conversation history may retain submitted attachments.

The launcher uses Ghostty AppleScript to activate the cloudclaude key table
for the attached TTY only and removes it on exit. Allow Ghostty automation
if prompted. Reattach after reloading the Ghostty configuration.
Wheel scrolling moves one line per event in copy mode.
When SSH exits, the launcher restores the terminal. Run `claude` in the
same checkout to reconnect after a network interruption.

## Sync and recovery

- `claude-sync status` shows the checkout mapping, quarantined paths and Mutagen
  status. `claude-sync flush` waits for sync and checks conflicts.
- The first launch creates a workspace unique to the host, checkout path and Git
  branch. A linked worktree gets its own. A non-Git directory under ~/Code uses
  its top-level folder. The dotfiles checkout itself is protected.
- A GitHub checkout gets independent Git metadata on the server at the local
  commit. That commit must be available from GitHub. Existing uncommitted files
  stay in the current workspace. Git metadata never goes through Mutagen.
  Dependencies, databases, private environments and build products stay separate.
- The Mac agent watches for changes and periodically rescans. When the checkout
  switches branches the previous workspace waits for its branch to return.
  Mutagen remains active after detaching. Only launch from trusted projects.
- A private staging directory keeps the scanner in front of outbound transfers.
  See exclude for blocked names. Git-ignored untracked files, symlinks and files
  over 16 MiB are skipped. Gitleaks is a heuristic. Never embed live credentials
  or database contents in source files. Quarantined changes may leave an older
  copy on the other side.
- On conflict, save both versions first. Compare the checkout against the
  matching file in ~/Library/Application Support/remote-claude/<id>/source and
  the server's ~/.local/share/cloud-code/work/<id>. Merge deliberately and make
  the versions agree. Check `mutagen sync list -l <id>` and flush again.
  Local files replaced from the mirror are backed up under <id>/undo.
- To stop a project, move its <id>/active file outside the state directory,
  then pause its Mutagen session. Keep the mirror and worktree for recovery.

## Claude instructions on the server

The Mac's one-minute Git job also mirrors ~/.claude/CLAUDE.md, rules, agents, hooks
and your own skills to the server whenever they change. From settings.json it
sends only hooks, denied commands, attribution and auto mode soft_deny. Edit
them on the Mac. The push stops if Gitleaks finds a secret or if it would replace
a file made on the server. `claude-sync status` shows the reason.

guard.py runs as a hook in every server session. It refuses commands that change
the branch of a synced folder and reports switches made by scripts. It also hands
running sessions any instructions that changed after they started, so an edit
does not need a restart.

Run MySQL-backed tests with `cloud-test COMMAND`. It needs test-grants.sql applied
once as MySQL root: `ssh root@HOST 'mysql < /home/USER/.local/share/cloud-code/test-grants.sql'`.

## Private previews

Launching Claude in a Laravel checkout with a public/index.php and composer.lock
queues a background provisioning job. It survives SSH disconnects. Use only
trusted checkouts. This runs Composer, project scripts, database migrations
and npm builds on the server under the developer account. It never imports a
Mac database or environment file. Existing unmanaged .env files are refused.

From a new Mac shell in the repository, use these commands.

- `claude-preview` waits for the current checkout and opens the verified URL.
- `claude-preview --list` lists linked worktrees, suggested labels and known URLs.
- `claude-preview RET-617` opens that worktree without switching branches.
- `claude-preview --url RET-617` prints the URL without opening a browser.
- `claude-preview --live` lists registered server previews across projects.

Use a folder name or exact branch when ticket numbers collide. A worktree gets
its own sync session on first use. The first site to claim a hostname keeps it.
Subsequent claims get a unique suffix. A new worktree is never provisioned just
because it appeared in a listing. Folder removal does not delete server data.

For a trusted open PR in the same repository, ask Claude to preview PR #7 or
run `! cloud-preview --pr 7`. This executes project build scripts on Vultr.
A detached snapshot under ~/Code/cloud-previews is reused for the same head
commit. A new revision gets a separate URL and database. Snapshots stay on
Vultr. Use cloud-git start for editable worktrees that sync to the Mac.

Inside Claude, run `! cloud-preview` to wait for a verified URL, or ask Claude
for the preview link from the mobile app. `! cloud-preview --list` lists the
registered sites. For a Git worktree created on the VPS under ~/Code, run
cloud-preview from its root. The Mac and VPS have separate Git worktree lists.

The server watches registered frontends for source edits, including changes
made while the Mac is off. Refresh the page after a build. Build errors are
reported by --list. After fixing an error rerun cloud-preview. Private build
logs live in ~/.local/share/cloud-code/previews. Dependencies and migrations
are checked at provisioning or manual refresh. The default is a dedicated
SQLite database, or a per-workspace MySQL schema when phpunit.xml tests on MySQL.
`cloud-git start` queues the same setup for a new Laravel worktree. Failures reach
the Claude session through guard.py.
There is no automatic production data import or application-specific seeding.

## Git while the Mac is offline

Ask Claude to use `cloud-git start BRANCH BASE` on the server for each new task.
It creates a linked checkout from the latest origin base and prints its path.
Work there, test, stage specific files, commit, push with `git push -u origin HEAD`
and use `gh pr create --base BASE --head BRANCH` when requested. Keep the
worktree. Avoid checkout, switch and reset inside any synced directory.
A separate server signing key signs commits. Register its public half as a
GitHub signing key for verification. Hooks scan staged changes, reject excluded
paths and block protected branch pushes. Use GitHub rulesets for enforcement.

While logged in, the Mac checks every minute. Run `claude-sync git` for an
immediate check and paths. Managed branches appear in sibling vultr-* folders
with their own guarded Mutagen sessions. Existing local branches and directories
block creation. Other branches, including ordinary unmanaged worktrees, return
as committed refs under refs/remotes/vultr-<workspace>/. The Mac never publishes
or merges work into the base branch. Staging, divergence or differences in files
touched by a commit can defer a fast-forward. Check `claude-sync status` and
compare against the fetched ref before resolving. Uncommitted files sync
separately. Local commits are not automatically published back to the server.
Use one Git writer per branch. This is for trusted repositories only.

## Installation on another machine

Requires macOS zsh, Python 3.11+, Mutagen, Gitleaks and fswatch. Configure
key-based SSH with a verified host key. Put only the user@host destination in
the ignored host.local beside these scripts. Register the Mutagen login daemon
and run ./install-agent and ./install-git-agent. Source shell.zsh last in interactive zsh.
On Linux install authenticated Claude Code, tmux and the application toolchain.
Copy session and preview to ~/.local/bin/cloud-session and ~/.local/bin/cloud-preview.
Install cloud-image as ~/.local/bin/cloud-image and cloud-image-clean.service
and cloud-image-clean.timer under ~/.config/systemd/user. Create the directory
~/.cache/cloud-claude-images with mode 700 and enable the timer with
`systemctl --user enable --now cloud-image-clean.timer`. Use the cloudclaude
bindings from config/ghostty/config and keep ghostty.applescript, clipboard.js
and ghostty_io.py with the local launcher.
Copy cloud-config, cloud-test, preview_db.py, chromium, guard.py, cloud-mouse.conf, preview_names.py, cloud-git, bridge.py, exclude and scanner.toml alongside
both Python launchers. Install Gitleaks on Linux. Authenticate gh on both hosts,
run gh auth setup-git on Linux and create a dedicated Ed25519 signing key at
~/.ssh/cloud-sign on Linux. Keep the private key there. Install
cloud-preview-watch.service under ~/.config/systemd/user, enable it with
`systemctl --user enable --now cloud-preview-watch.service` and enable user
lingering. Install preview-instructions.md as ~/.local/share/cloud-code/CLAUDE.md
if that location is unused. The host requires a private HTTPS nginx wildcard
with a document root symlink per hostname label under ~/.local/share/rt-preview,
www-data ACLs, PHP-FPM and an existing, restricted private network listener.
For large Inertia response headers the private PHP location uses
`fastcgi_buffer_size 32k;`, `fastcgi_buffers 8 16k;` and
`fastcgi_busy_buffers_size 64k;`. Test with `nginx -t` before reloading.
Set the private wildcard suffix in ~/.local/share/cloud-code/domain and optionally
the lowercase MySQL project slug in mysql-project alongside it. No personal host,
keys or project data belong in this repository.

## Mac conversation history

Install history_copy.py as ~/.local/bin/cloud-history on the server (mode 0700).
The first interactive launch per workspace takes a one-time, filtered copy
of Mac transcripts for the corresponding checkout. Pick a conversation using
/resume inside Claude. Source transcripts stay intact. New workspace-specific
IDs and exclusive file creation prevent collisions with ongoing sessions.
A local history-v1 marker prevents repeat transfers on reconnect.

Only eligible user and assistant text is copied. This skips tool records,
images, permissions, file snapshots, metadata and messages caught by sensitive
content checks. Sessions without a remaining user prompt are skipped.
The local text scan is heuristic. Resumed conversations can be incomplete and
contain old paths. Verify the current files before acting on previous context.
This imports history only. It does not copy settings, skills, API keys, git
history or tool connections, and it does not live-sync future conversations.

## Bringing a conversation back to the Mac

## Status line

The top line starts with the project and branch the agent is working in, which
changes when it edits files in, or changes into, another project. Synced projects
get a second line: links to the preview and pull request, then whether both sides
match and why not. sync_status.py finds these for config/claude/statusline.sh, and
is installed on the server as cloud-status. Server tabs are named after the project.

## Moving between the Mac and the server

`claude` and `claude-local` compare both computers before opening. Whichever has
the newest conversation is offered first, and files and commits are brought level.

- `claude-local` stops an idle server session, copies its conversation here and
  opens it with Chrome. It asks before stopping one that is working.
- `claude` sends a newer Mac conversation up and continues it on the server.
  Only message text is sent. Tool output, and lines that look private, stay here.
- If both have new messages it asks which to use. Neither copy is deleted.

Commits sync both ways every minute when one side is strictly ahead and the files
match. Unpushed Mac commits are scanned first and stay here if they hold excluded
files or possible secrets. Diverged branches are reported, never merged.

Run `claude-here` in a project or its vultr-* folder to continue the latest
server conversation on the Mac, with Claude in Chrome and the Mac's MCP servers.
`claude-here --list` shows the choices and `claude-here ID` picks one. In a
vultr-* folder this includes conversations from the project it was started from.
It copies the conversation, tool output included, with server paths rewritten.
Later messages do not go back. Work in one copy at a time, and treat the Mac as
the only Git writer for that branch until its commits are pushed.

## Reconnect and mobile access

Plain `claude` or `codex` tries the running project and branch first. The Mac's
background agents reconcile files and Git separately. Reattach can show a stale
server copy while offline. Check `claude-sync status` before editing if warned.
SSH retries only reattach and never resubmit prompts. Command-Escape detaches.
Use `codex-local` for native Codex. Codex arguments and pipes stay local.

Run `codex-phone` in a fresh Ghostty shell to sign in on the server and request
a short-lived mobile pairing code. This requires the Codex CLI on the host
and a managed daemon set up with `codex app-server daemon bootstrap`.
The experimental integration uses the server's Unix socket. Only work started
there can continue independently of the Mac. Claude and Codex share a checkout
for a given branch. Use separate worktrees for simultaneous edits.

## Private dashboard

`claude-dashboard` opens the private dashboard over the preview network. The
collector publishes only metadata. Agent states are best-effort, GitHub data
covers up to 75 open same-repository PRs per repo, and file lists omit sensitive
names and stop at 100 entries. Counts exclude untracked file contents.

Install dashboard/collect.py and launch.py under ~/.local/share/cloud-code/board.
Put index.html, app.js, style.css, manifest.json and the icons in its public directory with read access
for the web user. Install the cloud-board service and timer and cloud-launch
service in ~/.config/systemd/user, reload systemd and enable the timer and
launcher. Configure dashboard/board.nginx with the preview certificate,
domain, document root, launch.sock path and specific Tailscale IPs. Validate
with nginx -t before reloading. Keep the launcher socket outside the web root.
Stop the launcher service to disable new launches.

Start Claude opens a detached session in a listed Vultr Git checkout. It uses
the server copy, without waiting for the Mac. Review trust asks for a separate
decision for first use. Check the project and branch before confirming.
No commands or prompts are accepted by the endpoint. If setup stalls, attach
in Ghostty to review Claude's prompts. Running sessions retain Open Claude.

## Local-only checkouts

Put a single line `local_only: true` in .dev.yml at the checkout root. Add
`/.dev.yml` to the repository's local Git info/exclude for personal preferences.
The native Claude and Codex launchers keep the current directory and arguments.
Local-only checkout paths are skipped during file reconciliation and Git recovery.
Use one file per checkout. This intentionally small YAML subset accepts true
and false. Unknown or invalid settings keep execution local. Delete the file
or specify `local_only: false` to restore remote routing. Changing the file
does not erase earlier mirrors or stop already-running Vultr processes.

## Sleep, sessions and Mac actions

Use a fresh Ghostty tab after updating the launcher. Leave the attachment open
over sleep. SSH failures retry indefinitely with an eight-second maximum delay
between attempts. Ctrl-C during a retry delay stops the loop. Command-Escape
detaches deliberately. A missing session, changed project branch or VPS reboot
requires manual relaunch. No prompt is replayed on a retry.

Command-P at the Ghostty zsh prompt or in a new managed attachment opens the
searchable live-session picker in a separate tab. Type part of a project,
branch or agent name and press Return. The picker uses fzf and the latest
dashboard snapshot. The shell command is sessions-cloud. Esc cancels.
Selecting a session attaches directly to Vultr without changing local branches
or waiting for sync. Check cloud-health before editing a stale checkout.

Install install-companion on the Mac by running it from this directory. It
registers a per-user background job. The job keeps one outbound SSH channel
to cloud-mac listen and caches dashboard metadata under the existing local
state directory. Only the Mac can approve an action. In managed remote
directories use open . for Finder, code . for Visual Studio Code, open with
an HTTPS address for the browser, preview for the registered site, and
pbcopy for up to 64 KiB of UTF-8 text. The Mac must be awake and connected.
Actions expire rather than queue overnight. Never send secrets through this
bridge. For preview links the private network must also be available.

On the host install cloud-mac and cloud-event under ~/.local/bin. Link open,
code, pbcopy and preview to cloud-mac. Keep any legacy preview executable as
preview-original. Install agent-hooks.json under ~/.local/share/cloud-code
before updating cloud-session. New Claude sessions record the last completed
turn or permission request, without recording hook payloads. Existing sessions
and Codex use estimated activity from the dashboard. Notifications depend on
macOS settings. Brief activity can fall between polls. No actions run from
notification text. CI status reflects the dashboard's GitHub polling interval.

cloud-health reports disk space, commits outside local origin tracking refs,
quarantined files, edits, older workspaces without agents and Mutagen status.
The report never closes a session or removes a worktree. Verify remote refs
before deciding whether to push or clean up.

## Links in Ghostty

Hold Shift and Command while hovering over a visible URL, then click to
open it in the default Mac browser. Shift lets Ghostty handle the mouse
while tmux has capture enabled. For OSC 8 links with custom labels,
the dedicated tmux configuration advertises Ghostty hyperlink support.
Detach and reattach an existing client once to negotiate this capability.

## Mobile sessions

Open Claude links use the live pane's Claude Code session metadata. The PID,
process start time and workspace directory must all match. If Claude changes
its metadata format, the link stays hidden. Snapshot updates can take around
30 seconds. Keep this dashboard private. Conversation links require the
matching Claude account. No transcript is included.

The launcher uses the dashboard collector's --label mode for new Remote
Control names. Install dashboard/collect.py on the host before session.
To name a project differently from its Mac folder, run
`git config cloud.project NAME` in it before its first launch.

Optional project-labels.json in ~/.local/share/cloud-code maps project slugs
to display names. tmux identifiers and existing session titles stay unchanged.

## Combined local projects

Place a list in the parent's .dev.yml to keep the parent and all unlisted
folders local. Only named direct Git checkouts can use Vultr. A child's own
local_only flag can still opt out. For example, a parent can contain both
demo-web and demo-app and allow just the web checkout.

```yaml
projects:
  - demo-web
```

Run claude in the parent for native combined work, or enter demo-web and
run claude for Vultr. Keep checkout paths stable. They determine the sync
workspace and Claude history directory.

To split existing conversations, run `claude-sync flush` from the listed
checkout first. Run `claude-sync import-parent` only if the parent's mixed
conversation text can be shared with the server. It scans text, excludes
tool results and detected secrets, and writes separate copies in the child's
Mac and Vultr history. It leaves originals in place and skips existing copies.
This is a snapshot. It does not merge later turns into imported conversations.
Use `claude --resume` to choose history on a new launch, or /resume inside a
running session.

## Relocated checkouts

The Mac launcher can reuse a previously synced checkout after a move. In the
local remote-claude state directory, a relocations file named for the new
workspace ID contains the prior workspace ID. Its active path must point to
the new checkout. The launcher verifies the path, branch, SSH host and Git
origin before using the previous workspace. Each mapping covers one branch.
Keep relocation files outside source control.
