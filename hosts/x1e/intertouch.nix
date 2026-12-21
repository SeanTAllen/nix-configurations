{ lib, ... }:
{
  # The Gen 3 profile disables InterTouch for physical clicks. The X1 supports
  # both one- and two-finger clicks with InterTouch and picks up shorter flicks.
  options.boot.kernelParams = lib.mkOption {
    apply = params: [ "psmouse.synaptics_intertouch=1" ]
      ++ builtins.filter (p: !(lib.hasPrefix "psmouse.synaptics_intertouch=" p)) params;
  };
}
