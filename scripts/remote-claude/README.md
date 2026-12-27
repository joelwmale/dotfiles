# Remote Claude for macOS

Open a new Ghostty window in a trusted project and run `claude`. Confirm the
workspace prompt after reviewing the path. Use Ctrl-b then d to detach, or close
the terminal. Run `claude` again to attach. A fresh prompt can be passed on
first launch. Use `claude-local` for native execution. Pipes, print mode,
version and ordinary account management commands stay local.

Sign in to Claude on the phone with the account used by the server. Look for
the cc- session in Code. Check /remote-control in the terminal if it is absent.
Approvals may pause work. Exiting Claude or rebooting the VPS ends execution.
Use `claude --continue` to resume history after exit. SSH disconnects and Mac
sleep do not stop a running process. Flush before powering down if you edited
files locally.

## Sync and recovery

- `claude-sync status` shows the checkout mapping, quarantined paths and Mutagen
  status. `claude-sync flush` waits for sync and checks conflicts.
- The first launch creates a workspace unique to the host, checkout path and Git
  branch. A linked worktree gets its own. A non-Git directory under ~/Code uses
  its top-level folder. The dotfiles checkout itself is protected.
- Git stays on the Mac. Review diffs, commit and push locally. The server gets
  the current source including eligible uncommitted files. Node dependencies,
  databases, local environment files and native build products are separate.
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

## Private previews

Run `claude-preview` on the Mac or `cloud-preview` at the remote workspace root.
This is opt-in. The helper executes project dependencies, migrations and builds.
It expects a trusted PHP project with public/index.php and a preconfigured private
nginx wildcard using ~/.local/share/rt-preview. Check the URL from an authorised
VPN device. Laravel defaults to a fresh SQLite database. A configured project can
use an isolated MySQL schema with local socket authentication. Re-run for asset
builds and migrations. Never point this helper at production.

## Installation on another machine

Requires macOS zsh, Python 3.11+, Mutagen, Gitleaks and fswatch. Configure
key-based SSH with a verified host key. Put only the user@host destination in
the ignored host.local beside these scripts. Register the Mutagen login daemon
and run ./install-agent. Source shell.zsh last in interactive zsh.
On Linux install authenticated Claude Code, tmux and the application toolchain.
Copy session and preview to ~/.local/bin/cloud-session and ~/.local/bin/cloud-preview.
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
