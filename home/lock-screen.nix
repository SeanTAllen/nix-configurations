{
  lockScreenWallpaperPath = ./dolly-lock.jpg;
  lockScreenWallpaperFillMode = "Fill";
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
