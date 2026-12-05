{ outputs, ... }:

{
  nixpkgs = {
    config.allowUnfree = true;

    # Every named overlay from overlays/default.nix. Named rather than
    # directory-scanned so that a single overlay stays addressable as
    # `outputs.overlays.<name>` by a consuming flake.
    overlays = builtins.attrValues outputs.overlays;
  };
}
