# nix-configurations

NixOS configurations for my machines.

- `dolly`: ThinkPad X1 Extreme Gen 3. niri with Dux, Incus for development environments.

## Existing dotfiles

Before Home Manager activation, the service moves a regular file to a backup beside it when it occupies an exact destination listed in Home Manager’s generated `home-files` tree. For example, `~/.config/fish/config.fish` becomes `~/.config/fish/config.fish.hm-backup`. If that name is taken, the service tries `.hm-backup.1`, `.hm-backup.2`, and so on. It skips names already in use or needed by Home Manager and leaves earlier backups in place. It skips symlinks and files reached through symlinked directories.

If a move fails, activation stops. Files already moved stay at their backup paths. The next successful activation installs the managed links. For a new NixOS host, include `self.nixosModules.home-manager` in its `modules` list.

On Dolly, Home Manager links `~/.zuliprc` and `~/.zuliprc-seans-agent-bot` to the decrypted credentials. If either path already holds a different file or link, activation stops. Move the conflicting file or link before retrying.

## Find a Brave tab on Dolly

In Brave, install [TabCtl](https://chromewebstore.google.com/detail/tabctl/baomblllgemcgbignhpbipgiofmjdhpn) only in the `Sean` profile. Other applications running as `sean` can use `tabctl` to read and control tabs in that profile.

Press the Windows key to open Dux. Type `@` followed by part of the tab’s title or URL, for example `@github`. Choose the result and press Enter. If the Brave window stays in the background, the tab is already selected. Open Dux again and type `!` to choose its window.

## Open container links in Brave on Dolly

Applications that use `BROWSER` open HTTP and HTTPS links from `pony-dolly` in Dolly’s `Pony` Brave profile and links from `antithesis-dolly` in `Antithesis`. Create those profiles in Brave if they are missing. Use those exact names.

On Dolly, run `sudo nixos-rebuild switch --flake .#dolly` from this repository, then log out of niri and back in. On a fresh Incus installation, build and import the current development images and run `sh scripts/incus-setup.sh`. The script attaches the matching Incus profiles when it creates the containers.

For existing containers, run each command once on Dolly. Skip it if the container already has that profile.

```sh
incus profile add pony-dolly pony-browser
incus profile add antithesis-dolly antithesis-browser
```

Install the helper in the existing containers using the [wsl-environments instructions](https://github.com/SeanTAllen/wsl-environments/blob/main/incus/README.md).

Open a fresh fish shell as `sean` in each container and run `$BROWSER https://example.org`. Check that the page opens in the corresponding Brave profile on Dolly. If a CLI listens for a sign-in callback on the container’s localhost, that listener is reachable only inside the container. Brave resolves `localhost` on Dolly.
