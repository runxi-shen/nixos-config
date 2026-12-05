# Keep fast-moving agents current without duplicating nixpkgs' build recipes.
{ pkgs }:

let
  pins = builtins.fromJSON (builtins.readFile ./agent-pins.json);
in
{
  pi = pkgs.pi-coding-agent.overrideAttrs (final: old: {
    inherit (pins.pi) version;
    src = old.src.override {
      tag = null;
      inherit (pins.pi) rev;
      hash = pins.pi.sourceHash;
    };
    npmDepsHash = pins.pi.npmDepsHash;
    npmDeps = pkgs.fetchNpmDeps {
      name = "pi-coding-agent-${final.version}-npm-deps";
      inherit (final) src;
      hash = pins.pi.npmDepsHash;
    };
    modelData = pkgs.fetchurl {
      url = "https://registry.npmjs.org/@earendil-works/pi-ai/-/pi-ai-${pins.pi.version}.tgz";
      hash = pins.pi.modelDataHash;
    };
  });

  deepseek-harness = pkgs.deepseek-harness.overrideAttrs (final: old: {
    inherit (pins.deepseek-harness) version;
    src = old.src.override {
      tag = null;
      inherit (pins.deepseek-harness) rev;
      hash = pins.deepseek-harness.sourceHash;
    };
    pnpmDeps = old.pnpmDeps.override {
      inherit (final) version src;
      hash = pins.deepseek-harness.pnpmDepsHash;
    };
    installCheckPhase = ''
      runHook preInstallCheck
      export HOME="$TMPDIR"
      test "$("$out/bin/dsh" --version)" = "${final.version}"
      runHook postInstallCheck
    '';
    # Upstream's recipe is Linux-only; this override is validated separately on Mac.
    meta = old.meta // { platforms = [ "aarch64-darwin" ]; };
  });

  codex = (pkgs.callPackage ../modules/shared/codex-package.nix { }).overrideAttrs (old: {
    inherit (pins.codex) version;
    src = pkgs.fetchurl { inherit (pins.codex) url hash; };
    meta = old.meta // { platforms = [ "aarch64-darwin" ]; };
  });

  agy = pkgs.antigravity-cli.overrideAttrs (old: {
    inherit (pins.agy) version;
    src = pkgs.fetchurl { inherit (pins.agy) url hash; };
    passthru = old.passthru // {
      sources = {
        inherit (pins.agy) version;
        platforms.aarch64-darwin.libSystem = { inherit (pins.agy) url hash; };
      };
    };
    nativeBuildInputs = old.nativeBuildInputs ++ [ pkgs.makeWrapper ];
    nativeInstallCheckInputs = old.nativeInstallCheckInputs ++ [ pkgs.writableTmpDirAsHomeHook ];
    # Preserve the vendor signature; never run its mutable bootstrap installer.
    dontFixup = true;
    postInstall = ''
      wrapProgram "$out/bin/agy" --set AGY_CLI_DISABLE_AUTO_UPDATE 1
    '';
    meta = old.meta // { platforms = [ "aarch64-darwin" ]; };
  });

  antigravity = pkgs.antigravity-hub.overrideAttrs (old: {
    inherit (pins.antigravity) version;
    src = pkgs.fetchurl { inherit (pins.antigravity) url hash; };
    passthru = old.passthru // { inherit (pins.antigravity) buildId; };
    doInstallCheck = true;
    installCheckPhase = ''
      runHook preInstallCheck
      app="$out/Applications/Antigravity.app"
      test "$(/usr/libexec/PlistBuddy -c 'Print :CFBundleShortVersionString' "$app/Contents/Info.plist")" = "${pins.antigravity.version}"
      /usr/bin/codesign --verify --deep --strict "$app"
      runHook postInstallCheck
    '';
  });
}
