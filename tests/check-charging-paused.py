import os
from pathlib import Path
import subprocess
import tempfile


# Use Dolly's patch phase so the check also catches a missing patch in Nix.
source = subprocess.check_output([
    "nix", "build", "--no-link", "--print-out-paths", "--impure", "--expr", """
    let
      dolly = (builtins.getFlake (toString ./.)).nixosConfigurations.dolly;
    in dolly.config.programs.dux-shell.package.overrideAttrs {
      phases = [ "unpackPhase" "patchPhase" "installPhase" ];
      installPhase = "cp ../quickshell/Services/BatteryService.qml $out";
      postInstall = "";
    }
    """
], cwd=Path(__file__).resolve().parents[1], text=True).strip()
service = Path(source).read_text()

# Hold UPower at FullyCharged. Only the kernel charging switch changes.
status = service[service.index("    function translateBatteryState("):
                 service.index("    readonly property bool suggestPowerSaver")]
shell = """
import QtQuick
import Quickshell
import Quickshell.Io as Io
import Quickshell.Services.UPower
import qs.Common

ShellRoot {
    id: root
    property bool isPluggedIn: true
    property bool batteryAvailable: true
    property bool isBSD: false
    property bool isCharging: false
    property var stateKnownBatteries: [{ state: UPowerDeviceState.FullyCharged }]
    onBatteryStatusChanged: console.warn("STATUS", batteryStatus)
""" + status + """
}
"""

with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    (work / "Common").mkdir()
    (work / "Common/I18n.qml").write_text(
        "pragma Singleton\nimport QtQuick\nQtObject { function tr(s, context) { return s } }\n"
    )
    switch = work / "charge_behaviour"
    config = work / "shell.qml"
    config.write_text(shell.replace("/sys/class/power_supply/BAT0/charge_behaviour", str(switch)))
    switch.write_text("auto [inhibit-charge] force-discharge\n")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    env.pop("WAYLAND_DISPLAY", None)
    with subprocess.Popen(
        ["timeout", "10", "qs", "--no-color", "-p", str(config)],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    ) as process:
        def expect(label):
            for line in process.stdout:
                print(line, end="")
                if line.rstrip().endswith("STATUS " + label):
                    return
            raise AssertionError(f"Dux did not show {label!r}")

        try:
            expect("Charging paused")
            switch.write_text("[auto] inhibit-charge force-discharge\n")
            expect("Fully Charged")
            switch.write_text("auto [inhibit-charge] force-discharge\n")
            expect("Charging paused")
            switch.unlink()
            expect("Fully Charged")
        finally:
            process.terminate()
