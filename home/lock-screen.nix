{ pkgs }:
{
  lockScreenWallpaperPath = pkgs.writeText "dolly-login.svg" ''
    <svg xmlns="http://www.w3.org/2000/svg" width="1" height="1">
      <rect width="1" height="1" fill="#001217"/>
    </svg>
  '';
  lockScreenWidgetInstances = [
    {
      id = "lock_auth";
      widgetType = "lockAuth";
      enabled = true;
      config = {
        style = "expressive";
        profileVisibility = "always";
        passwordVisibility = "always";
      };
    }
  ];
}
