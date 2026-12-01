{ coreutils, jq, niri, symlinkJoin, systemd, writeShellApplication, zoom-us }:
let
  launcher = writeShellApplication {
    name = "launch-zoom";
    runtimeInputs = [ coreutils jq niri systemd zoom-us ];
    text = builtins.readFile ./launch-zoom.sh;
  };
in
symlinkJoin {
  name = "zoom-with-tray-launcher";
  paths = [ zoom-us ];
  postBuild = ''
    entry=share/applications/Zoom.desktop
    rm "$out/$entry"
    substitute "${zoom-us}/$entry" "$out/$entry" \
      --replace-fail 'Exec=zoom %U' 'Exec=${launcher}/bin/launch-zoom %U'
  '';
}
