{ pkgs }:
let
  widgets = [
    {
      id = "dolly_auth";
      widgetType = "lockAuth";
      enabled = true;
      config = {
        style = "minimal";
        profileVisibility = "never";
        passwordVisibility = "always";
      };
    }
  ];
in
{
  currentThemeName = "blue";
  lockScreenWidgetInstances = widgets;
  greeterWidgetInstances = widgets;
  # Dux shades this color with 40% black. The visible background is #001217.
  lockScreenWallpaperPath = pkgs.writeText "dolly-lock.ppm" ''
    P3
    1 1
    255
    0 30 38
  '';
}
