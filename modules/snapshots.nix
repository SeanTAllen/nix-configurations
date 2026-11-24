{
  services.snapper.configs.home = {
    SUBVOLUME = "/home";
    ALLOW_USERS = [ "sean" ];
    TIMELINE_CREATE = true;
    TIMELINE_CLEANUP = true;
  };
}
