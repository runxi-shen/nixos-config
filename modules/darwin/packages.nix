# Mac-only packages. The portable set lives in homes/rshen/{packages,dev,gui}.nix
# and is applied by importing that profile in ./home-manager.nix.
{ pkgs }:

with pkgs; [
  # Coding agents are NOT here -- see homes/rshen/agents.nix, which the Macs and
  # the lab servers share, pinned to this flake's own inputs.

  # D
  dockutil # Manage icons in the dock

  # F
  fswatch # File change monitor
  # rpi-imager # Raspberry PI SD card imager (commented out - broken in current nixpkgs, build fails trying to fetch git)
]
