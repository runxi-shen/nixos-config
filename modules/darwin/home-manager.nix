# Shared across every Mac. `user` comes from mkDarwin's specialArgs; per-host
# content (casks, dock entries, cloud links) lives in hosts/darwin/<host>.nix.
{ config, pkgs, lib, home-manager, user, inputs, ... }:

let
  sharedFiles = import ../shared/files.nix { inherit config pkgs; };
in
{
  imports = [
    ./dock
  ];

  users.users.${user} = {
    name     = "${user}";
    home     = "/Users/${user}";
    isHidden = false;
    shell    = pkgs.zsh;
  };

  homebrew = {
    # This is a module from nix-darwin
    # Homebrew is *installed* via the flake input nix-homebrew

    # These app IDs are from using the mas CLI app
    # mas = mac app store
    # https://github.com/mas-cli/mas
    #
    # $ nix shell nixpkgs#mas
    # $ mas search <app name>
    #
    # `casks` is per-host -- see hosts/darwin/<host>.nix.
    enable = true;

    # nix-homebrew installs the taps, but Bundle independently decides which
    # taps to keep. Omitting them here lets cleanup untap homebrew/cask and
    # cascade into uninstalling even apps explicitly declared in the Brewfile.
    taps = builtins.attrNames config.nix-homebrew.taps;

    # Both of these already default to false upstream; set explicitly so a
    # future default change can't silently start upgrading casks on rebuild.
    # VS Code in particular must stay pinned: Remote-SSH requires the remote
    # server to match the client's exact commit hash, and karkinos pulls that
    # 223MB server from Microsoft's CDN at ~150KB/s (~25 min per version bump).
    onActivation = {
      upgrade    = false;
      autoUpdate = false;
    };
    #masApps = {
    #  "hidden-bar"   = 1452453066;
    #  "wireguard"    = 1451685025;
    #};
  };

  home-manager = {
    useGlobalPkgs = true;
    backupFileExtension = "backup";
    # `rshenInputs` mirrors what homeModules.rshen-agents injects on the server
    # side, so homes/rshen/agents.nix resolves the same way on both. Namespaced
    # for the same reason afermg namespaces `amunozInputs`: a consuming flake's
    # generic `inputs` must not be able to shadow this flake's package pins.
    extraSpecialArgs = { inherit inputs; rshenInputs = inputs; };
    users.${user} = { pkgs, lib, ... }: {
      # The portable profile. nix-darwin has already set home.username and
      # home.homeDirectory from `users.users.${user}` above, and a plain
      # definition outranks the mkDefault inside homes/rshen/core.nix, so
      # this Mac stays `runxishen` while the servers stay `rshen`.
      imports = [ ../../homes/rshen ];

      home = {
        enableNixpkgsReleaseCheck = false;
        packages = pkgs.callPackage ./packages.nix {};
        file = sharedFiles;
        stateVersion = "23.11";
      };
      manual.manpages.enable = false;
    };
  };

  # Fully declarative dock. `entries` is per-host; see hosts/darwin/<host>.nix.
  #
  # The assertion is load-bearing. `entries` is declared `types.listOf` with no
  # `default`, but listOf supplies an `emptyValue` of [ ], so a host file that
  # simply forgets its dock block EVALUATES CLEANLY -- and then the activation
  # script runs `dockutil --remove all` and silently wipes the dock. Failing
  # loudly at eval is the only way a new machine finds out before the fact.
  # (The option is `readOnly`, so a default cannot be added without patching
  # the vendored dock module.)
  local.dock = {
    enable   = true;
    username = user;
  };

  assertions = [
    {
      assertion = config.homebrew.onActivation.cleanup == "none";
      message = "System activation must not remove Homebrew apps, formulae or taps. Keep homebrew.onActivation.cleanup = \"none\" and review removals manually.";
    }
    {
      assertion = lib.all
        (tap: builtins.elem tap (map (entry: entry.name) config.homebrew.taps))
        (builtins.attrNames config.nix-homebrew.taps);
      message = "Every nix-homebrew managed tap must be declared in homebrew.taps, or Bundle cleanup can remove its installed apps.";
    }
    {
      assertion = !config.local.dock.enable || config.local.dock.entries != [ ];
      message = ''
        local.dock.enable is true but local.dock.entries is empty, which would
        clear the dock entirely on activation.

        Declare the dock in hosts/darwin/<host>.nix -- copy the block from
        hosts/darwin/runxi-mbp.nix as a starting point -- or set
        `local.dock.enable = false;` in that host file if an unmanaged dock is
        what you actually want.
      '';
    }
  ];
}
