{ stdenvNoCC, fetchurl }:
let
  release = builtins.fromJSON (builtins.readFile ../scripts/agent-slots/releases.json);
  version = release.listener_version;
  pname = "zulip-mention-listener";
in
stdenvNoCC.mkDerivation {
  inherit pname version;

  src = fetchurl {
    url = "https://github.com/SeanTAllen/${pname}/releases/download/${version}/${pname}-${version}-linux-x64-musl.tar.gz";
    sha256 = release.listener_sha256;
  };

  installPhase = ''
    runHook preInstall
    mkdir -p "$out"
    cp -r . "$out/"
    runHook postInstall
  '';

  doInstallCheck = true;
  installCheckPhase = ''
    runHook preInstallCheck
    test -s "$out/.claude-plugin/plugin.json"
    "$out/bin/zulip-mention-listener" --help
    "$out/bin/zulip-enroll" --help
    "$out/bin/zulip-codex" --help
    runHook postInstallCheck
  '';

  meta.platforms = [ "x86_64-linux" ];
}
