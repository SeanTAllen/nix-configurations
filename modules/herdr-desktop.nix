{
  lib,
  stdenv,
  bash,
  fetchurl,
  autoPatchelfHook,
  copyDesktopItems,
  makeBinaryWrapper,
  versionCheckHook,
  libxcb,
  libxkbcommon,
  libGL,
  vulkan-loader,
  wayland,
  herdr-desktop,
  herdr-core,
  xdg-utils,
}:
stdenv.mkDerivation (finalAttrs: {
  pname = "herdr-desktop";
  version = "0.1.18";

  src = fetchurl {
    url = "https://releases.herdr.dev/app/${finalAttrs.version}/herdr-app-linux-x86_64.tar.gz";
    hash = "sha256-ihHt153UCzSfcobPUZELYuIRNtr48DAFqf0sTcWDD4M=";
  };

  nativeBuildInputs = [
    autoPatchelfHook
    copyDesktopItems
    makeBinaryWrapper
  ];
  buildInputs = [
    libxcb
    libxkbcommon
    stdenv.cc.cc.lib
  ];
  runtimeDependencies = [
    libGL
    vulkan-loader
    wayland
    libxkbcommon
  ];
  inherit (herdr-desktop) desktopItems;

  installPhase = ''
    runHook preInstall
    install -Dm755 herdr-app -t "$out/bin"
    install -Dm644 herdr-app.svg -t "$out/share/icons/hicolor/scalable/apps"
    install -Dm644 LICENSE THIRD-PARTY-NOTICES -t "$out/share/licenses/herdr-desktop"
    install -Dm755 ${./herdr-paplay.sh} "$out/libexec/herdr-sound/paplay"
    substituteInPlace "$out/libexec/herdr-sound/paplay" \
      --replace-fail '/usr/bin/env bash' '${lib.getExe bash}' \
      --replace-fail '@out@' "$out"
    wrapProgram "$out/bin/herdr-app" \
      --prefix PATH : "$out/libexec/herdr-sound" \
      --suffix PATH : "${lib.makeBinPath [ herdr-core xdg-utils ]}"
    runHook postInstall
  '';

  doInstallCheck = true;
  nativeInstallCheckInputs = [ versionCheckHook ];
  meta = {
    inherit (herdr-desktop.meta) description homepage license mainProgram;
    platforms = [ "x86_64-linux" ];
  };
})
