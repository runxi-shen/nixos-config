# Use OpenAI's complete Mac release so the CLI can keep up with model support
# independently of the system nixpkgs pin. Keep the helpers and resource layout
# together: the CLI resolves them relative to its installed package.
{ lib, stdenvNoCC, fetchurl, installShellFiles }:

let
  pin = (builtins.fromJSON (builtins.readFile ../../packages/agent-pins.json)).codex;
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "codex";
  inherit (pin) version;

  src = fetchurl { inherit (pin) url hash; };

  sourceRoot = ".";
  nativeBuildInputs = [ installShellFiles ];
  dontBuild = true;
  # Preserve the upstream binaries and their signatures.
  dontFixup = true;

  preInstall = ''
    export HOME="$TMPDIR/codex-check" CODEX_HOME="$TMPDIR/codex-check/.codex"
    mkdir -p "$CODEX_HOME"
  '';

  installPhase = ''
    runHook preInstall
    mkdir -p "$out"
    cp -R bin codex-package.json codex-path codex-resources "$out/"
    installShellCompletion --cmd codex \
      --bash <("$out/bin/codex" completion bash) \
      --fish <("$out/bin/codex" completion fish) \
      --zsh <("$out/bin/codex" completion zsh)
    runHook postInstall
  '';

  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    test "$("$out/bin/codex" --version)" = "codex-cli ${finalAttrs.version}"
    "$out/bin/codex-code-mode-host" --help > /dev/null
    "$out/bin/codex-exec-server" --help > /dev/null
    "$out/codex-path/rg" --version > /dev/null
    runHook postInstallCheck
  '';

  meta = {
    description = "OpenAI Codex CLI with its bundled runtime helpers";
    homepage = "https://github.com/openai/codex";
    license = lib.licenses.asl20;
    mainProgram = "codex";
    platforms = [ "aarch64-darwin" ];
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
})
