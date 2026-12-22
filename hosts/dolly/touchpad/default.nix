{ libinput, niri, replaceDirectDependencies }:
let
  touchpadLibinput = libinput.overrideAttrs (old: {
    patches = (old.patches or [ ]) ++ [ ./timing.patch ];
    postBuild = (old.postBuild or "") + ''
      # The click handler is static, so the check needs its source.
      $CC -std=gnu17 -D_GNU_SOURCE -I. -I../src -I.. -Isrc \
        -ffunction-sections -fdata-sections -Wl,--gc-sections \
        $(pkg-config --cflags libevdev libwacom) ${./check.c} -o check-clicks
      ./check-clicks
    '';
  });
in
# Avoid recompiling niri when the touchpad patch changes.
(replaceDirectDependencies {
  drv = niri;
  replacements = [
    {
      oldDependency = libinput.out;
      newDependency = touchpadLibinput.out;
    }
  ];
}) // {
  inherit (niri) meta providedSessions;
  inherit touchpadLibinput;
}
