# Run Scripts

Use `mac` for routine tasks. The underlying entry points are `setup.sh`,
`cleanup.sh`, `maintain.sh`, and `actions.sh`.

## Mac tools

Setup reads `run/links.prop` to install `~/.local/bin/mac`. The command and
dashboard use Python 3 and its standard library. The Calendar helper uses
Swift and EventKit. To install just the command on a fresh clone, run
`mkdir -p ~/.local/bin && ln -s ~/dotfiles/run/mac ~/.local/bin/mac`.

| Command | Behavior |
| --- | --- |
| `mac audit` | Run the strict read-only standards audit. Drift returns a nonzero exit code. |
| `mac clean` | Preview cleanup and save a report in `~/CleanupStaging`. Accepts `--include chrome,dev-caches`. Rejects `--apply`. |
| `mac update` | Run the managed updater. Use `--no-cleanup` to skip optional cleanup. |
| `mac health` | Sample CPU, memory, disk, battery, memory pressure and load. |
| `mac icons` | Refresh managed icons. Optional `--adobe` carries the patching risk described below. |
| `mac backup` | Check Time Machine. Missing disk access can leave the latest backup date unknown. |
| `mac network` | Sample the default interface and established TCP socket count. |
| `mac doctor` | Check standards, Johnny.Decimal, disk, links, caches, Git and background jobs. Use `--details` for logs. Issues return a nonzero exit code. |
| `mac organize` | Preview source paths, proposed names, duplicates and destinations. |
| `mac dashboard` | Start the dashboard if needed and open a private browser tab. |
| `mac calendar` | Read the next seven days of events. Use `--authorize` once for live access. |
| `mac services` | Check both per-user LaunchAgents. |

### Review new files

Run `mac services start organizer` to protect existing top-level files on
first use and enable a scan every two minutes. Approve Desktop and Downloads
access for Python if prompted. The agent checks new files twice for unchanged
size, identity and modification time, and waits at least 90 seconds after the
last write. It stages recognized screenshots, camera images, receipt images
and PDFs (including unclassified PDFs) in `~/CleanupStaging/JD Review`.
It skips nested folders, links, hidden files, dataless placeholders, empty
files, images with same-stem companions and unrelated images. Keep active
shoots in a subfolder. A paused download that already has its final name can
appear complete.

The organizer uses the existing lint and JD review logic, looks at names and
optionally reads PDF page one locally with Poppler. It normalizes names and
dates, checks for SHA-256 matches in the inboxes, review folder, suggested
destinations and previous approvals, and retains duplicates for review.
This is a targeted comparison, not a full-disk deduplication scan.

1. Run `mac organize` to see the exact paths. Use `mac organize --apply`
   only to include preexisting eligible files at least 90 seconds old in a
   one-off staging pass.
2. Verify the suggested purpose and ID in the JDex. The local register is
   partial. A folder missing from it is marked unverified. Approve a single
   staged file with a command like `mac organize --file '2026-01-05 Receipt.pdf' 21.12`.
   The destination must be a unique existing local ID. Reserved, header-like,
   linked, conflicting and structurally invalid destinations are excluded.
   No IDs are created. Approvals require a same-volume move and cannot
   overwrite an existing file.
3. Use `mac organize --history` to see moves and duplicate flags.
   `mac organize --undo` reverses the most recent active move if the contents
   still match and the source name is available. Repeat to undo both approval
   and staging. Restored inbox files are protected from automatic staging.

### Local dashboard and privacy

Use `mac dashboard` each time you need a new tab. It passes a random key in
the URL fragment, which the page clears and keeps in tab session storage.
The key changes on server restart. The service listens only on
`127.0.0.1:8765`. Its read-only API requires the key. Command buttons copy
text. They cannot run maintenance actions. The page uses local assets and
pauses polling when hidden.

Readings refresh independently. CPU and network are sampled about every
15 seconds while visible. Slower checks reuse results from one minute to
one hour. Refresh requests fresh readings. Hover over a summary for the
sample time. Sources include local `~/Personal` blocks by category, dotfiles
and direct Git repos in `~/Developer`, local Homebrew metadata, the strict
audit, Time Machine, the personal library in `~/Zotero/zotero.sqlite`, and
cataloged originals by import date in `~/Lightroom/Catalog.lrcat`.

On macOS 14 or later, `mac calendar --authorize` builds and signs a small
local app using Xcode Command Line Tools. macOS requires full calendar
permission to read events. The helper reads titles and times for the first
ten upcoming or ongoing events and reports the total. It makes no edits.
Revoke access under Privacy & Security → Calendars → Mac Calendar Feed.

### Service controls

Run `mac services start`, `mac services stop` or `mac services restart`.
Append `organizer` or `dashboard` to target just one. Stop unloads the job
and removes its login plist. Restarting preserves the original baseline, so
eligible files added during downtime may still be staged. The dashboard
command starts only its own job. On a fresh clone, background staging stays
off until explicitly started.

Each job has a `com.jsegal.mac-*.plist` under `~/Library/LaunchAgents`.
The private `~/Library/Application Support/mac-tools` directory holds the
Calendar helper, dashboard key, error logs and `organizer.json` move journal.
Keep the journal for undo. If a scan fails, check `organizer.log` and
System Settings → Privacy & Security → Files & Folders. After updating
the dashboard code, run `mac services restart dashboard` then `mac dashboard`.

Run `python3 -m unittest discover -s run` from the repository root to test.

## Primary Commands

### `setup.sh`

Repeatable bootstrap for a new or existing Mac. It is designed to be rerun:
components that already match the repo are skipped.

It installs Homebrew when missing, configures Homebrew in `~/.zprofile`, installs
missing Brewfile dependencies, links dotfiles, installs shell plugins, installs VS Code
extensions, installs or updates Lens Studio from Snap's official Apple Silicon
download, imports Terminal.app profiles, runs the Python package installer,
force-refreshes custom app icons, configures Pictogram's signed login helper to keep icons
reapplied and unmanaged installers blocked, and applies enforceable standards.

Plain `./run/setup.sh` is the full setup path. In interactive mode it asks
before applying macOS defaults from `macos/settings.sh`; pressing Enter accepts.
`--yes` applies those defaults without prompting.

Use `./run/setup.sh icons` to reapply custom app icons and reload the automatic
icon persistence helper without running the full setup. This is the quick repair path
after an app update restores its stock icon. Pictogram watches supported third-party app
bundles, including Visual Studio Code, and skips apps whose icons are still set. Adobe
apps remain on their stock icons because modifying their signed bundles can break Creative
Cloud patch updates with MoveFileCommand error 146.

Use `./run/setup.sh icons --adobe` to opt into a one-time Illustrator and Lightroom
icon refresh. Adobe icons are not registered with Pictogram, so run the command again
after a Creative Cloud update restores the stock icons.

When setup reaches a privileged step, it asks for the administrator password
once and keeps that sudo session alive until setup exits. A fully satisfied
rerun can skip privileged work and avoid a password prompt.

Use `--hard` as the repair path when a setup was interrupted or a managed config
looks partially applied. It assumes yes, replaces managed dotfile links instead
of backing them up, reruns `brew bundle`, reapplies macOS settings, reloads
managed LaunchAgents, forces VS Code extension installs, updates shell plugins,
repairs Python packages, and reapplies custom icons.

Setup applies enforceable standards unless `--no-standards` is passed: top-level
Git repos move into `~/Developer` except `~/dotfiles`, LaunchAgents marked
`disable` are disabled, and Homebrew items not listed in `brew/Brewfile` are
purged. It then
runs a strict audit as a report so remaining review items are visible without
blocking setup.

Common usage:

```bash
./run/setup.sh
./run/setup.sh --yes
./run/setup.sh --macos
./run/setup.sh --hard
./run/setup.sh icons
```

Lens Studio 5.15.4 is managed by the local Homebrew cask
`jsegal/local/lens-studio@5.15` for Spectacles (2024). The setup script syncs
the cask from `brew/Casks` before running `brew bundle`. The direct
`macos/lens-studio.sh` fallback is pinned to the same version.

Creative Cloud is installed through Homebrew. Setup also hides Adobe's helper,
diagnostics, installer, and uninstaller app bundles so app search stays focused
on the user-facing Creative Cloud app.

Tailscale is installed through Homebrew. Setup configures Tailscale at the app
preference level to hide its Dock icon, but it does not launch Tailscale or
enable start-at-login.

Standards commands are available through `setup.sh`:

- `standards audit`: full read-only strict audit.
- `standards apps`: compare Homebrew formulae, casks, VS Code extensions, and npm globals
  against `brew/Brewfile`.
- `standards settings`: compare live macOS defaults against the managed settings.
- `standards home --dry-run`: report top-level home folder drift.
- `standards home --apply`: move top-level git repositories into `~/Developer`, except
  the canonical dotfiles repo at `~/dotfiles`.
- `standards launchagents audit`: compare startup/background items to
  `macos/launchagents.tsv`.
- `standards launchagents apply`: disable entries marked `disable`.
- `standards purge-unwanted --dry-run`: preview removal of Homebrew items not
  listed in `brew/Brewfile`.
- `standards purge-unwanted`: remove Homebrew casks and formula leaves not
  listed in `brew/Brewfile`, then run `brew autoremove` and `brew cleanup`.

### `cleanup.sh`

Storage cleanup and organization utility. It is reversible by default because
`move` sends files to `~/CleanupStaging` unless `--mode trash` is selected.
Apply commands also run standards enforcement after cleanup finishes.

Subcommands:

- `audit`: read-only storage overview.
- `targets`: list cleanup target groups.
- `apps --dry-run`: preview Homebrew casks and visible `.app` bundles not on
  the managed app lists.
- `apps --apply`: uninstall unmanaged Homebrew casks and move unmanaged app
  bundles to `~/CleanupStaging`.
- `move --dry-run`: preview cleanup moves.
- `move --apply`: move selected cleanup targets.
- `reports`: generate duplicate/app/media review reports.
- `lint-personal`: lint `~/Personal` organization.
- `projects`: list Git repositories and flag any outside `~/Developer`.

The managed app lists are `brew/Brewfile`, MAS entries in that Brewfile, and
`macos/app-allowlist.txt` for package-installed apps whose bundles are not
reported by Homebrew cask metadata. Removable Apple apps such as iMovie, News,
Numbers, Pages, and Freeform are listed in `macos/removable-apple-apps.txt`.
The `garageband` group removes optional GarageBand/Logic sound-library content
from `/Library/Application Support` and `/Library/Audio`. The `apps` and
`garageband` groups are included by `move --include all`.

### `maintain.sh`

Shortcuts for keeping the current machine shape easy to preserve and recover.

- `check`: run fresh read-only health checks (`health`).
- `check --refresh`: compatibility alias for `check`; no longer required.
- `check --details`: run fresh checks and include full audit output (`health --details`).
- `update`: update Homebrew/casks, App Store, npm, pipx and VS Code extensions,
  clean unused Homebrew dependencies, list macOS updates, and refresh health.
  Failed steps are reported; the curated Brewfile is preserved. Self-updating
  casks are left to their vendor updaters, along with Adobe products, Cisco, and
  Unity editors. Bulk updates avoid `--greedy` because a stale Homebrew receipt
  can otherwise downgrade a newer self-updated app. Compare the app's actual
  version with the cask version before a targeted greedy upgrade.
  Add `--no-cleanup` to defer discretionary Homebrew cleanup and dependency removal
  for separate review. Normal upgrades still replace application/package files and
  may remove their own temporary staging files.
  The update also reinstalls the latest global npm after Homebrew's Node update,
  restoring npm/npx links if Node replaced them with its older bundled copy.
- `snapshot`: write a local state report under `~/CleanupStaging/state-snapshots`.
- `restore`: snapshot first, then run `setup.sh --yes --hard` and recheck.

Use `restore` when installed apps, preferences, icons, Dock items, or managed
dotfiles have drifted and you want to converge back to the repo baseline.

### `actions.sh`

Device and data actions that are useful but not part of setup or cleanup.
Currently it contains the Messages attachment exporter. The default is a dry-run,
flat, media-only export for photo review workflows.

Common usage:

```bash
./run/actions.sh messages --dry-run
./run/actions.sh messages --apply --dest ~/CleanupStaging/messages
```

### Background health and editor profiles

`install-health.sh` removes the old periodic LaunchAgent. The first interactive
terminal each local calendar day starts a detached, low-priority check. Later
terminals use the cache. A manual refresh completed that day also counts.
Startup announces newly appearing cached issues once. Explicit `health` commands
always recheck, waiting for any active check before collecting fresh results.
Independent audit categories, disk usage, and cache measurements run concurrently;
results are displayed in a stable order without reusing prior check results.
No terminal means no scheduled check. Checks cover standards, Johnny.Decimal,
disk space, broken managed links, caches, and local Git work. Git comparisons
use the last-known upstream without fetching; cloud upload completeness is not
inferred from file locations. Protected cache directories produce partial totals.

VS Code setup installs the profiles documented in [vscode/README.md](../vscode/README.md).

### JD inbox review

`jd-review` (or `python3 ~/dotfiles/run/jd-review.py`) produces a read-only report
for Downloads, Desktop, structural misplacements in Personal, and existing
`.01` inboxes. It reports duplicate IDs, possible duplicate inbox filenames,
and candidate destinations using explicit IDs or title hints. Suggestions always
require review of the item's purpose; no content is read, moved, renamed or deleted.
Linked/shared research trees are skipped. Hidden items are included except known
Finder/Drive metadata. ID contents are not recursively scanned.

The current local JDex is partial. IDs absent from it are marked unverified, not
confirmed missing. `--details` lists those entries. A complete authoritative
Markdown register (ID headings such as `## 17.11 Title`) can be supplied with
`--index /path/to/register.md --index-complete` to flag missing entries. This
report never assigns or reuses IDs. Use `--inbox /path` to override the external
inbox defaults, repeating it for multiple folders.

Chrome JD search can be added manually in Settings → Search engine → Manage
search engines and site search → Site search → Add:

- Name: `Johnny.Decimal — Drive`
- Shortcut: `jd`
- URL: `https://drive.google.com/drive/u/0/search?q=%s`

Type `jd`, press Tab, enter `30.00`, and press Enter. The URL uses the first
signed-in Google account; switch the account index if your Personal Drive uses
another account. This searches Drive text/names; it is not a folder-ID lookup.
