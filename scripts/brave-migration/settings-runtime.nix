{ pkgs ? (builtins.getFlake (toString ./.)).nixosConfigurations.dolly.pkgs }:
let
  python = pkgs.python3.withPackages (ps: [ ps.pyatspi ps.pygobject3 ]);
  inherit (pkgs) lib;
in pkgs.writeShellScriptBin "dolly-brave-settings" ''
  export PATH="${lib.makeBinPath [ pkgs.xorg-server pkgs.xauth pkgs.xdotool pkgs.dbus pkgs.systemd ]}:$PATH"
  export GI_TYPELIB_PATH="${pkgs.at-spi2-core}/lib/girepository-1.0:${pkgs.gobject-introspection}/lib/girepository-1.0:${pkgs.glib.out}/lib/girepository-1.0"
  export DOLLY_ATSPI="${pkgs.at-spi2-core}/libexec"
  export XDG_DATA_DIRS="${pkgs.at-spi2-core}/share:''${XDG_DATA_DIRS:-/run/current-system/sw/share}"
  exec ${python}/bin/python3 "$@"
''
