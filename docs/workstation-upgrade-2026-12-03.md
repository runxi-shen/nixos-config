# Reviewed workstation upgrade — 2026-12-03 selections

## Status: prepared, NOT activated

Approval covers the upgrade. Applying the system still requires administrator authentication
in this Mac's graphical terminal; the agent's `sudo -n` check requires a password. No app
replacement, system switch, network restart, firewall change, reboot, or peer-policy change
has been performed during this preparation.

Do **not** manually activate generation 42 or use an unguarded rollback: it still contains
`brew bundle --force-cleanup` and fails the activation-safety checker. A successful Nix build
alone is not proof of activation safety.

## Stage 1: exact expected state after the reviewed Nix activation

Built candidate:
`/nix/store/8i1xvlq23hx75id55f8km0fifxz6yf53-darwin-system-27.05.1722c66`

| Item | Before | After stage 1 |
|---|---|---|
| Pi | 0.85.1 | 1.8.0 |
| Codex | 0.153.4 | 0.173.0, complete vendor helper/resource layout |
| Claude Code | 2.1.280 | 2.1.336 |
| Antigravity CLI | absent | `agy` 1.5.23, self-update disabled |
| Antigravity app | absent | 2.37.0, build 6712985268387840 |
| DeepSeek | old web-service declaration | no default package or automatic web service; rc.5 available explicitly |
| Tailscale daemon | 1.102.3, running | **same derivation and byte-identical launchd plist** |
| Homebrew implementation | old locked implementation | locked 7.0.15 implementation |
| Existing Homebrew GUI apps | installed bundles listed below | **not replaced by this activation** |

The Tailscale 1.104.7 update is deliberately deferred to a separate console-supervised
maintenance window. `nixpkgs-network` pins the exact existing daemon derivation. Merely
rebuilding the old version with a new toolchain would not preserve its store path.
The live daemon PID was 645 during preflight; verify it stays unchanged after activation.

The only authorized incoming client remains `rshen-mbp`. OpenSSH restrictions, local PF
firewall, tailnet policy, peer machines, outbound lab connectivity, and always-awake settings
are not intentionally changed. The existing Tailscale health warning about `ts.net` remains
a known issue, not a reason to restart networking during this upgrade.

Homebrew activation remains `--no-upgrade`, with automatic updates disabled and no cleanup,
zap, untap, or forced removal. The generated Homebrew wrapper also permanently exports
`HOMEBREW_NO_INSTALL_CLEANUP=1`, suppressing automatic post-install/upgrade cleanup. The existing generated Brewfile passes an offline
`brew bundle check --no-upgrade`: no missing casks need installation during stage 1.

### What the desktop will look like

Dock, left to right:

1. Slack
2. Messages
3. Alacritty 0.17.0
4. Music
5. Google Chrome
6. Visual Studio Code
7. Claude
8. **Antigravity**
9. Discord

The two folder entries are `~/.local/share` and the real `~/Downloads`. The Dock restarts
when its declaration changes. Existing apps remain in `/Applications`; Nix GUI apps are
available through `~/Applications/Home Manager Apps`. Antigravity's Dock entry points
directly at the signed Nix-store bundle. Store-backed application links are not a promise
of immediate Spotlight indexing.

No mass application launch, forced quit, login reset, credential migration, or cloud-folder
rename is part of the plan. `~/.dsh`, agent sessions, credentials, vaults, and project data
are not deleted. New application versions may migrate their own user data when first opened;
an app-bundle backup is **not** a backup of that data.

## Stage 2: GUI upgrades, individually — NOT performed yet

Actual bundle versions were read from installed apps, not just stale Homebrew receipts.
Targets are the locked cask selections for this Apple Silicon Mac running macOS 26.
These are proposed outcomes, not a claim that the archives have all been staged or installed.

| App | Actual installed version | Selected target / action |
|---|---|---|
| 1Password | 8.12.34 | 8.12.48 |
| AppCleaner | 3.6.8 | 3.7 |
| Bitwarden | 2026.8.0 | 2026.11.0 |
| ChatGPT | 26.901.20858 | 26.1123.101703 |
| Claude | 1.44121.1 | 18.35363.0 |
| Discord | 0.0.410 | 0.0.425 |
| Google Chrome | **158.0.8127.108** | already matches selection; leave running bundle alone |
| Inkscape | 1.4.4 | already matches; leave alone |
| Obsidian | 1.13.7 | 1.15.1 |
| OneDrive | 26.213.1101, build 26213.1101.0006 | 26.213.1101.0009 package; separate cloud-sync/installer window |
| OpenWhispr | 1.10.2 | 1.12.2; retain the signature-preserving custom installer |
| Raycast | 2.1.3.0 | 2.15.1.0 |
| Slack | 4.52.155 | 4.53.292 |
| Visual Studio Code | 1.136.0 | 1.149.0; next Remote-SSH use may need a matching per-user server download |
| VLC | 3.0.23 | 3.0.24 |
| WezTerm | receipt 20240203-110809,5046fc22 | same release; leave the active terminal alone |
| Zenkit To Do | 3.2.0 | recipe is mutable `latest`; do not blindly replace a known installed version |
| Zoom | 7.1.9 (88375) | 7.2.5.90525 package; separate installer window |
| Zotero | 10.0.1 | 10.0.9 |

### Required process for stage 2

- Use the newly activated, locked Homebrew/taps, with automatic updates and installation
  cleanup disabled. Do not enable permanent bulk activation upgrades.
- Download and verify each selected archive before replacing that app. Respect the cask's
  architecture and minimum macOS version. Mutable/no-check downloads require additional
  payload/version verification rather than trusting an old recipe label.
- Do not replace an app while its main process or helper is running. Save work and close
  the affected app first; do not force-kill it. Chrome, WezTerm, and a OneDrive helper were
  running during preflight and have not been quit.
- Apply one app at a time. Check its installed version, signature, and presence, then perform
  a user-visible launch/smoke test before continuing. Stop on the first discrepancy.
- Do not treat OneDrive/Zoom package installers as simple app-folder swaps. Their background
  components and system receipts need a separate supervised step and appropriate backup.
- Do not launch a global `brew upgrade`, force cleanup, uninstall, untap, zap, or automatic
  rollback. Unrelated applications and shared-server configurations stay untouched.

## Recovery and baseline findings

Recovery directory (outside Git and outside `/Applications`):

`~/Library/Application Support/nix-workstation-upgrades/recovery-kpg5qdol`

It contains all **19** installed cask app bundles, a payload-digest/signature manifest,
a before-version inventory, and the Dock preferences. All copied regular-file contents,
symlink targets, and file modes match the originals. Copies preserve resource forks,
extended attributes, and ACLs. Approximately 11 GB; 113 GB free after staging.
No account directories or client private keys were copied into this recovery set or Nix.

17 installed bundles and their copies passed strict deep signature verification immediately.
Chrome and Zoom already had extraneous Finder/resource-fork metadata warnings **before**
this upgrade. Separate scratch copies of both passed strict deep verification after removing
only those extraneous attributes; no code was re-signed and quarantine was retained. The
installed/running bundles and the faithful recovery copies were not modified by that probe.

Time Machine could not mount its backup destination. These app copies are **not** a full
system/user-data backup and do not make database migrations or package installers reversible.
Mount/verify the appropriate data backup before those higher-risk operations.

If an app replacement fails, stop and recover that specific app from its verified copy,
with the app closed and correct installer/ownership handling. Do not execute generation
42's unsafe system activation as an app recovery mechanism.

## Checks already completed

- Five pinned agent package builds and complete Darwin system build.
- Antigravity store app: strict deep signature check passed; Gatekeeper accepted it as
  `Notarized Developer ID`.
- `nix flake check`, Statix, and Linux exported-profile evaluation.
- All 30 activation-safety/firewall tests, including a new negative fixture for implicit GUI upgrades.
- Rendered activation and Brewfile review: no forced cleanup or implicit upgrades.
- Actual installed vs proposed Tailscale plist comparison: byte-identical.
- Actual Home Manager collision checker: 19 managed paths, no conflicts; no dry activation.
- Existing Brewfile dependency check with upgrades disabled: satisfied.
- Ponytail's 30 tests and credential-free Pi 1.8 RPC extension-load check.
- Payload verification of the 19 recovery app bundles.
- Read-only Ponytail review and focused immutable-snapshot follow-up: ship, no remaining findings.

The normal `build-switch` now freezes the source before building, checks the rendered
activation, refuses a changed Tailscale daemon, and runs nix-darwin's administrator checks
before switching the profile. It rejects extra Nix arguments, including mutable input overrides.
Seven isolated command-flow checks passed with fake Nix/sudo tools; none executed real sudo.
A second probe ran the real Git snapshot, real Nix build and actual safety checks, then stopped
at an intercepted sudo boundary. It built the exact reviewed store path without activation.
The `rollback` helper also rejects unsafe target activations
and unapproved transport changes. No existing generation has been activated to test these.

Not yet checked: full administrator activation, user-visible launches of upgraded GUI apps,
new CLI account logins/model API calls, OneDrive/Zoom installer effects, or reboot behavior.
Existing authentication issues are not repaired by changing a package version; no login reset
or credential workaround is part of this procedure. No zero-risk guarantee is possible.

## Other installed applications

These are outside this configuration's app declarations and will remain untouched: Ad Block
One, Baidu Netdisk, Claude Science, Disk Cleaner, Duo Desktop, Foxit PDF Reader, Keynote,
Microsoft 365 Copilot, Excel, PowerPoint, Teams, Word, Numbers/Numbers Creator Studio,
Nutstore, Pages, Safari, TencentMeeting, Claude Code URL Handler, and Time Tracker. Their
versions are not silently upgraded by a Nix switch. macOS itself is not updated or rebooted.

## Selected Nix tools after stage 1

Beyond the agents, the selected home profile includes the following versions. This is a
selection inventory, not a claim that every application or project has been functionally
tested with every new toolchain.

| Tool | Selected version |
|---|---|
| Git / Git LFS | 2.56.1 / 3.8.1 |
| GitHub CLI / GitLab CLI | 2.106.0 / 1.133.0 |
| Go / gopls | 1.27.4 / 0.24.0 |
| Node.js / pnpm | 22.23.5 / 12.9.0 |
| Python / uv | 3.14.10 / 0.13.10 |
| GCC wrapper | 16.2.0 |
| direnv | 2.38.2 |
| Zed / Alacritty | 1.30.2 / 0.17.0 |
| Vim backend / Zsh | 9.2.1252 / 5.9.2 |
| tmux | 3.8 |
| OpenSSH client | 10.6p2; the macOS SSH service is not replaced by this client package |
| age / GnuPG | 1.3.2 / 2.4.9 |
| age-plugin-yubikey / libfido2 | 0.5.1 / 1.17.0 |
| curl / wget | 8.23.0 / 1.25.0 |
| ripgrep / fd / fzf | 16.0.0 / 10.5.2 / 0.75.0 |
| bat / difftastic / glow | 0.27.0 / 0.72.0 / 3.0.0 |
| btop / htop | 1.4.8 / 3.5.3 |
| coreutils / jq / tree | 9.12 / 1.8.2 / 2.3.2 |
| SQLite | 3.54.0 |
| ngrok | 3.39.13 |
| OCRmyPDF / Poppler / Tesseract | 17.13.0 / 26.11.0 / 5.5.4 |
| dust / ncdu | 1.2.8 / 2.13.0 |
| fswatch / dockutil | 1.22.0 / 3.1.3 |

Existing project environments, remote lab configurations, and private keys are not migrated
or removed. Keep the old Nix store generations; do not garbage-collect them during validation.
