let
  dolly = (builtins.getFlake (toString ../.)).nixosConfigurations.dolly;
  inherit (dolly) config pkgs;
  inherit (pkgs.qt6) qtbase qtdeclarative;
  inherit (qtbase) qtPluginPrefix qtQmlPrefix;
  greeter = config.services.displayManager.dux-greeter;
  files = config.home-manager.users.sean.xdg.configFile;
  lockSettings = files."dms/config.d/lock-screen.json".source;
  patched = package: file: package.overrideAttrs {
    phases = [ "unpackPhase" "patchPhase" "installPhase" ];
    installPhase = "cp ${file} $out";
    postInstall = "";
  };
  lock = patched config.programs.dux-shell.package
    "../quickshell/Modules/Lock/LockScreenBackground.qml";
  login = patched greeter.package "quickshell/Modules/Greetd/GreeterContent.qml";
in
pkgs.runCommand "dolly-lock" {
  LC_ALL = "C.UTF-8";
  FONTCONFIG_FILE = pkgs.makeFontsConf { fontDirectories = []; };
  QT_QPA_PLATFORM = "offscreen";
  QT_PLUGIN_PATH = "${qtbase}/${qtPluginPrefix}";
  QML_IMPORT_PATH = "${qtdeclarative}/${qtQmlPrefix}";
} ''
  export HOME=$TMPDIR
  for settings in ${lockSettings} ${builtins.head greeter.configFiles}; do
    ${pkgs.jq}/bin/jq -e --arg photo "${../home/dolly-lock.jpg}" '
      .lockScreenWallpaperPath == $photo and .lockScreenWallpaperFillMode == "Fill"
    ' "$settings"
  done

  for component in ${lock} ${login}; do
    echo "Checking $component"
    binding=$(grep '^[[:space:]]*blurEnabled:' "$component")
    cat > Probe.qml <<EOF
  import QtQuick
  import QtQuick.Effects
  Item {
      id: root
      property bool hasCustomWallpaper: true
      MultiEffect {
          id: effect
          $binding
      }
      Component.onCompleted: {
          const customBlur = effect.blurEnabled
          hasCustomWallpaper = false
          console.log("Custom blur", customBlur, "fallback", effect.blurEnabled)
          Qt.exit(!customBlur && effect.blurEnabled ? 0 : 1)
      }
  }
  EOF
    timeout 10 ${qtdeclarative}/bin/qml Probe.qml
  done
  touch "$out"
''
