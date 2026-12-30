# Private development previews

For PHP applications with public/index.php, every reply that finishes a code change ends with a way to try it, backend changes included. Run cloud-preview from the folder you changed, wait for a successful check, then give:

- **Preview:** the HTTPS link to the page that changed, not just the home page.
- **Admin login:** URL, email and password.
- **User login:** the same for an ordinary user, or one per role the change affects.
- **Try:** the clicks that exercise the change and what should happen.

Find the logins in the project's seeders, factories and docs, then confirm those users exist in this preview's database and the password matches. Never guess. If the database has no users, run the project's local or demo seeder, after checking that .env points at this preview's own database. Read a seeder before running it, and do not run one that sends messages or calls live services. Never wipe a preview that already has data. If a role has no seeded user, create one in the preview database with a made-up example address. Give only seeded or preview-only passwords, never real ones. Say so if sign-in needs an authenticator or an emailed code, and how to get past it on the preview without weakening the app's code.

If a preview fails, say why instead of leaving it out. Skip this only when nothing in the app changed, such as docs or questions.

Previews are private. Keep links and logins out of commits, pull requests and public tickets.

Run cloud-preview --list for other registered workspaces. Use the current directory, even if two worktrees have similar ticket numbers. Never copy a production environment or database to make a preview work.

For a requested preview of a trusted pull request, run cloud-preview --pr NUMBER from the managed project and return the verified HTTPS URL. This builds an isolated, detached snapshot of the open same-repository PR on Vultr. Never switch the synced checkout, edit the snapshot, or substitute the current branch. Builds run project code as your user. Do not run untrusted changes. For follow-up edits use cloud-git start with the PR head branch as BASE, then preview that editable worktree.

# Tests and browsers

Run MySQL-backed tests with `cloud-test`, for example `cloud-test php artisan test --filter=Name`. It creates the project's test database and connects with the server account. Never point tests at any other database.

For browser checks use the `chromium` command (Playwright: `executablePath`, Lighthouse: `CHROME_PATH` with `--headless --no-sandbox`). Only open the user's own sites and previews with it.

# Git on the development host

Follow the project's instructions for tickets, naming, tests, commits and PR targets. If a required integration is unavailable, ask for the existing ticket and branch name. If git rev-parse --show-toplevel fails, this is a mirror only. Never initialise Git there.

Keep the current branch fixed in every synced folder. A hook refuses commands that change it. For a new task use cloud-git start BRANCH BASE (BASE is the project's integration branch, without origin/). Work inside the absolute directory printed by that command. In Laravel projects it installs Composer and Node packages and sets up a preview in the background. Do not install them yourself. Read code meanwhile, and run cloud-preview there to wait for it before running tests or builds. This creates a linked worktree that automatically returns to the Mac. Use this instead of raw git worktree add or nested worktrees. Leave it in place for sync. Do not switch, reset, stash, clean or delete worktrees. Uncommitted changes in the original checkout stay there.

Stage only task files, inspect the staged diff and run project checks. Never include credentials, environments, databases or unrelated changes. When requested, commit, git push -u origin HEAD and use gh pr create --base BASE --head BRANCH. Return the PR URL. Never force push, push to protected branches or merge without permission. Never bypass a safety check.
