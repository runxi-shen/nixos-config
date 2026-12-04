"""Inspect built activation artifacts without running activation or Homebrew.

Usage: python3 tests/check-activation-safety.py /nix/store/...-darwin-system-...
The pre-fix generation must fail; the repaired generation must pass.
"""

import pathlib
import shlex
import sys


def check(system):
    activation = (system / "activate").read_text()
    commands = [
        shlex.split(line)
        for line in activation.splitlines()
        if " brew bundle " in line
    ]
    if len(commands) != 1:
        raise ValueError("Expected exactly one Homebrew Bundle activation command")

    command = commands[0]
    for argument in command:
        if argument.split("=", 1)[0] in {"--force-cleanup", "--cleanup", "--zap"}:
            raise ValueError(f"Activation contains destructive Homebrew flag: {argument}")

    if "--no-upgrade" not in command:
        raise ValueError("Activation must use --no-upgrade; GUI upgrades require a separate supervised step")

    brewfiles = [arg.removeprefix("--file=") for arg in command if arg.startswith("--file=")]
    if len(brewfiles) != 1:
        raise ValueError("Expected an explicit generated Brewfile")

    taps = set()
    required_taps = {"homebrew/bundle"}
    for line in pathlib.Path(brewfiles[0]).read_text().splitlines():
        fields = shlex.split(line, comments=True)
        if len(fields) < 2:
            continue
        name = fields[1].rstrip(",")
        if fields[0] == "tap":
            owner, repository = name.split("/", 1)
            taps.add(f"{owner}/{repository.removeprefix('homebrew-')}")
        elif fields[0] == "cask":
            parts = name.split("/")
            required_taps.add("/".join(parts[:2]) if len(parts) == 3 else "homebrew/cask")

    missing = required_taps - taps
    if missing:
        raise ValueError(f"Brewfile omits taps needed by Bundle/casks: {sorted(missing)}")

    print("PASS: no Homebrew cleanup or implicit upgrades; Bundle/cask taps are declared")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        check(pathlib.Path(sys.argv[1]))
    except (OSError, ValueError) as error:
        sys.exit(f"FAIL: {error}")
