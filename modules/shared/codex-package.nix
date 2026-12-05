# Keep the complete upstream package layout: Codex resolves helpers relative to it.
{ lib, stdenvNoCC, fetchurl, installShellFiles, autoPatchelfHook }:

let
  releases = {
    aarch64-darwin = {
      target = "aarch64-apple-darwin";
      hash = "sha256-WMiAMuxEbnKSLZEdjwN3MQLaIMFqYFnPIfZ0S85X8hA=";
    };
    x86_64-linux = {
      target = "x86_64-unknown-linux-musl";
      hash = "sha256-g5HWd1dJa/0UiT7KbL8MlplL8mJ1Zv8fAY9wYAye9rM=";
    };
    aarch64-linux = {
      target = "aarch64-unknown-linux-musl";
      hash = "sha256-2MQ77mzxGwHrGLlfTXlhCSvEAigYCAiFnnDau3eEwck=";
    };
  };
  release = releases.${stdenvNoCC.hostPlatform.system};
in
stdenvNoCC.mkDerivation (finalAttrs: {
  pname = "codex";
  version = "0.171.0";

  src = fetchurl {
    url = "https://github.com/openai/codex/releases/download/rust-v${finalAttrs.version}/codex-package-${release.target}.tar.gz";
    inherit (release) hash;
  };

  sourceRoot = ".";
  nativeBuildInputs = [ installShellFiles ]
    ++ lib.optionals stdenvNoCC.hostPlatform.isLinux [ autoPatchelfHook ];
  dontBuild = true;
  # Preserve Mac signatures; Linux's voice host needs a Nix dynamic linker.
  dontFixup = stdenvNoCC.hostPlatform.isDarwin;
  dontStrip = true;

  # Completion generation and smoke checks must never use real account state.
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
    "$out/codex-path/rg" --version > /dev/null
    "$out/bin/codex-exec-server" --help > /dev/null
    # The voice daemon has no --help/--version interface.
    test -x "$out/codex-resources/voice/bin/codex-voice-host"
    ${lib.optionalString stdenvNoCC.hostPlatform.isLinux ''
      "$out/codex-resources/bwrap" --version > /dev/null
    ''}
    runHook postInstallCheck
  '';

  meta = {
    description = "OpenAI Codex CLI with its bundled runtime helpers";
    homepage = "https://github.com/openai/codex";
    license = lib.licenses.asl20;
    mainProgram = "codex";
    platforms = builtins.attrNames releases;
    sourceProvenance = [ lib.sourceTypes.binaryNativeCode ];
  };
})
