# nixos-config

[![Statix Lint](https://github.com/runxi-shen/nixos-config/actions/workflows/lint.yml/badge.svg)](https://github.com/runxi-shen/nixos-config/actions/workflows/lint.yml)

Runxi Shen's Nix flake. It configures **Macs as full nix-darwin systems** and exports a
**portable home-manager profile** for Linux machines whose system config lives elsewhere.

## What this owns, and what it doesn't

```
runxi-shen/nixos-config  ──homeModules.rshen-agents──>  shntnu/neusis
   Macs (nix-darwin)                                    oppy · spirit · karkinos
   the home profile                                     shared lab servers, ~15 users
```

The Linux machines are **shared lab servers**. Their system configuration belongs to
`shntnu/neusis` and is not managed here — only the home half is, and only the narrow slice
that neusis's own nixpkgs pin cannot supply. Everything else about that account (git
identity and signing, editors, themes, browsers, tailscale) comes from neusis's shared
`homes/common/`.

There is deliberately **no NixOS system configuration** in this repo.

## Usage

```bash
nix run .#build          # build this Mac's system; does NOT switch
nix run .#build-switch   # build and activate
nix run .#rollback       # list generations and switch back
nix run .#clean          # garbage-collect old generations
nix flake check
```

The apps resolve the target host at runtime from `scutil --get LocalHostName`, since
`darwinConfigurations` is keyed by hostname rather than by system. Override explicitly with
`nix run .#build-switch -- <host>`.

## Software pins

The system base is an explicit nixpkgs commit in `flake.nix`; `flake.lock` pins the other
inputs and Homebrew taps. Fast-moving agents use `packages/agent-pins.json` and reuse the
nixpkgs recipes in `packages/agents.nix`.

| Agent | Selected version on runxi-mbp |
|---|---|
| Pi | 1.8.0 |
| Codex | 0.173.0 |
| Claude Code | 2.1.336 (locked flake input) |
| Antigravity CLI (`agy`) | 1.5.23 |
| Antigravity Mac app | 2.37.0, build 6712985268387840 |
| DeepSeek Harness (`dsh`) | 0.2.2-rc.5 |

Antigravity CLI and the Mac app are installed on `runxi-mbp` from hash-verified vendor
archives, not a mutable bootstrap installer. `agy` has its self-updater disabled. The Mac
app is store-backed and checked for its bundle version and code signature. Pi's source,
dependency cache, and bundled model catalog are pinned separately.

DeepSeek is installed on `runxi-mbp` as the ordinary `dsh` command after activation,
without a launchd service or custom launcher. From a project directory, run `dsh --help`
or `dsh headless "Summarize this project without changing files"`. A temporary `nix shell`
is not required. This release does not ship an interactive `tui` profile, despite the
custom-profile examples in its help. Existing `~/.dsh` data is left alone; authentication
and model calls have not been tested.

These are reproducible software selections, not a claim that installed software has been
upgraded before activation. Homebrew auto-update, activation upgrades, and cleanup remain
disabled. Updated tap pins select recipes for new installs; **existing casks require a
separately approved upgrade**. Chrome and Zenkit Todo also use mutable download URLs or
unchecked artifacts: pinning their recipes does not pin their app binaries. GUI self-updaters
and vendor installers can create mutable copies outside Nix. User settings, plugins, sessions, credentials, and hosted models are
also outside the pins. Do not use `pi update self` or vendor installers to bypass Nix.

The reviewed activation preview, app recovery copies, deferred networking update, and
per-app GUI upgrade plan are recorded in
[the workstation upgrade report](docs/workstation-upgrade-2026-12-03.md). Tailscale on
`runxi-mbp` is separately pinned to its existing derivation via `nixpkgs-network`, so a
software switch does not restart the transport carrying existing SSH sessions.

## Setting up a new Mac

1. **Install Nix.** Either [Determinate](https://determinate.systems/nix) or the upstream
   installer works — the choice decides `nix.enable` in step 3.

2. **Clone and name the machine.** `darwinConfigurations` is keyed by hostname, and the apps
   resolve it from `scutil --get LocalHostName`, so pick the key to match — or add an alias,
   as `flake.nix` does for `Runxis-MacBook-Pro`.

   ```bash
   git clone git@github.com:runxi-shen/nixos-config.git ~/nixos-config
   cd ~/nixos-config
   scutil --get LocalHostName
   ```

   **Expect a collision.** macOS derives `LocalHostName` from the ComputerName you type in
   Setup Assistant, so a second Mac set up by the same person reports the *same* default —
   both of these machines answered `Runxis-MacBook-Pro` out of the box, and that string is
   already aliased to `runxi-mbp`. A bare `build-switch` on the new Mac would then silently
   build the *other* machine's config, under the wrong username. Rename it once:

   ```bash
   sudo scutil --set LocalHostName rshen-mbp
   ```

   This changes only the Bonjour/network name; `ComputerName` is untouched.

   Then **pin it in step 3's host file** so it cannot drift back:

   ```nix
   networking.computerName = host;
   networking.localHostName = host;
   ```

   `hosts/darwin/rshen-mbp.nix` does this. nix-darwin runs `scutil --set` on every
   activation, so each switch reasserts the name; pinning `ComputerName` too matters
   because macOS re-derives `LocalHostName` from it. The manual command above is still
   required first — the host has to resolve before any config can run.

3. **Write `hosts/darwin/<host>.nix`.** Copy `hosts/darwin/runxi-mbp.nix` and keep only what
   applies. Two things are mandatory:

   - **`local.dock.entries`** — every Mac enables the dock, and omitting `entries` evaluates
     cleanly and then *wipes* the dock. An assertion catches this, but you still have to
     decide: copy the block, or set `local.dock.enable = false;`.
   - **`nix.enable`** — `false` for Determinate Nix (it manages its own daemon), `true` for
     the upstream installer. Not shared, because it is a property of the install.

   Optional: casks, dock, launchd agents, cloud-storage symlinks — all per-machine.

4. **Register it** in `flake.nix`, inside the `darwinConfigurations` `let`:

   ```nix
   rshen-mbp = mkDarwin { host = "rshen-mbp"; user = "rshen"; };
   ```

   and add it to the returned attrset (`inherit runxi-mbp rshen-mbp;`).

   `user` is threaded per-host, which is what lets this machine stay `runxishen` while every
   other machine in the fleet is `rshen`. Because the home profile never names a user, that
   argument is the only difference between two Macs.

5. **`git add` everything** — flakes cannot see untracked files, and a new host file that
   isn't staged fails in a way that looks unrelated.

6. **Build, then switch.**

   ```bash
   nix run .#build -- rshen-mbp        # no changes to the machine
   nix run .#build-switch -- rshen-mbp
   ```

Homebrew is installed declaratively by `nix-homebrew`; casks download on first activation,
so the first switch is slow. If a cask fails to fetch, the activation aborts with the system
profile already advanced — re-run `build-switch` and it completes. `dockutil` runs in that
same activation, so dock entries pointing at not-yet-installed casks are skipped on the
first pass and settle on the second.

**If you chose Determinate** (`nix.enable = false`), nix-darwin writes no `/etc/nix/nix.conf`
at all, which makes the `substituters`, `trusted-public-keys` and `trusted-users` in
`hosts/darwin/default.nix` inert on that host. Determinate's own `nix.conf` `!include`s
`/etc/nix/nix.custom.conf` and never overwrites it, so that file is where they go:

```
extra-substituters = https://nix-community.cachix.org
extra-trusted-public-keys = nix-community.cachix.org-1:mB9FSh9qf2dCimDSUo8Zy7bkq5CX+/rkCWyvRCYg3Fs=
trusted-users = root @admin <user>
```

Reload the daemon afterwards — `determinate-nixd` has no `restart` subcommand:

```bash
sudo launchctl kickstart -k system/systems.determinate.nix-daemon
```

## SSH after a Mac restart

Macs use `/usr/bin/ssh`, not Nix's OpenSSH: only Apple's client can retrieve
key passphrases from the login Keychain. The managed SSH config enables
`UseKeychain` and `AddKeysToAgent`, so the first connection after a restart
unlocks the key and loads it into the agent automatically.

For a new key, save its passphrase once (interactively):

```bash
/usr/bin/ssh-add --apple-use-keychain ~/.ssh/id_ed25519
```

If a running app still uses another SSH client, reload the existing Keychain
entries into the shared agent with `/usr/bin/ssh-add --apple-load-keychain`.
Keys stay in `~/.ssh`; neither private keys nor passphrases belong in this repo.
This requires an unlocked login Keychain, normally unlocked by macOS login.

## Layout

```
flake.nix              darwinConfigurations, homeModules, homeConfigurations,
                       overlays, apps, devShells
homes/rshen/           the portable home profile (core, packages, dev, agents, gui)
hosts/darwin/          default.nix = every Mac; <host>.nix = one machine
modules/darwin/        casks, dock, home-manager wiring, Mac-only packages, agenix
modules/shared/        nixpkgs config, static files, fonts
overlays/default.nix   named overlays, exported as outputs.overlays
apps/aarch64-darwin/   build, build-switch, rollback, clean, key management
```

`AGENTS.md` is the canonical set of working notes — invariants, footguns, and where a given
package belongs. Tool-specific entry points such as `CLAUDE.md` are symlinks to it so they
cannot drift. `docs/multi-machine-migration.md` records the 2026-09 restructure phase by
phase, including what verification found.

## Lineage

**This is a standalone repository.** It began as a fork of
[dustinlyons/nixos-config](https://github.com/dustinlyons/nixos-config), but the previous
owner's machines were removed in the 2026-09 restructure and the GitHub fork network was
left in 2026-09. There is no parent repo, no `upstream` remote, and no merge path from
anywhere — `origin` is the only remote.

Two repos are still read, as **reference only** — never merged, never added as a remote,
never a flake input:

- [afermg/nixos-config](https://github.com/afermg/nixos-config) — **primary.** The
  structural patterns here follow it: named overlays, per-host `mkDarwin`, and exporting a
  home profile for another flake to consume. It is also the pattern `neusis` already runs
  for another user, which is what makes it the right shape to copy.
- [dustinlyons/nixos-config](https://github.com/dustinlyons/nixos-config) — **secondary,**
  for new nix-on-macOS technique only: nix-darwin idioms, Homebrew and cask handling,
  activation tricks. Its organisational choices are superseded here.

Ideas get reimplemented in this repo's shape; commits do not get merged.

## License

BSD 3-Clause, © 2021 Dustin Lyons, retained in `LICENSE`. Leaving the fork network changed
nothing about this: roughly 890 lines of the live configuration are still upstream-authored
— `homes/rshen/config/p10k.zsh`, `modules/darwin/dock/`, `apps/*-keys`, and parts of
`flake.nix` and `hosts/darwin/default.nix`. The nix-darwin scaffolding, the declarative dock
module and the app-runner pattern all originated there.
