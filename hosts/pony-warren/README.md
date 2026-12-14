# pony-warren

Warren is a System76 Meerkat (meer4) that hosts Incus guests for Pony development.

## Incus guests

| Environment | Incus instance name | Local image alias |
| --- | --- | --- |
| Ubuntu 26.04 | `pony-warren-ubuntu-26` | `pony-dev-ubuntu-26.04` |
| Alpine 3.24 | `pony-warren-alpine-3-24` | `pony-dev-alpine-3.24` |
| Fedora 45 | `pony-warren-fedora-45` | `pony-dev-fedora-45` |

The lifecycle manager creates each guest on demand as an unprivileged container in the default Incus project. It reuses the existing container on subsequent requests. Changing an image alias affects the next container created for that slot. The default profile attaches each guest to the `incusbr0` bridge and stores its root filesystem in the host’s Btrfs pool.

## Retire Warren's guests

Stop new guest requests. Save any work you need before disposal. Disposal deletes the guest filesystem.

1. Run `dispose-env SLOT GENERATION` through the `warren-env` SSH account for each guest. Use `sudo` to check that each slot record in `/var/lib/pony-warren/pony-warren-*.json` shows `phase` as `disposed`. If Tailscale removal fails after Incus deletes the guest, fix the error and repeat the command for that generation.
2. Check that `sudo env INCUS_REMOTE=local incus --force-local list --all-projects` shows no instances.
3. Resolve any pending Tailscale registrations (`/var/lib/pony-warren/*.pending`) before you switch roles. The agent host configuration omits `pony-warren-registration-cleanup.timer` and its credentials.

## Configuration files

| Configuration | What it controls |
| --- | --- |
| [configuration.nix](configuration.nix) | Host services, administrator access, and module imports |
| [disk.nix](disk.nix) and [hardware-configuration.nix](hardware-configuration.nix) | Disk layout and hardware settings |
| [incus.nix](incus.nix) | Guest bridge, network isolation, storage pool, and default guest profile |
| [guests.nix](guests.nix) | Restricted management account, guest lifecycle command, cleanup timers, and runtime secrets |
| [guests/lifecycle.py](guests/lifecycle.py) | Slot names, Incus image aliases, and guest creation and disposal |
| [guests/tailnet.py](guests/tailnet.py) | Guest enrollment and device registration |
| [guests/prune_images.py](guests/prune_images.py) | Image retention and cleanup |
| [admin.pub](admin.pub) and [guests/operators.pub](guests/operators.pub) | Host administrator key and guest operator keys, respectively |

The image recipes live in [wsl-environments](https://github.com/SeanTAllen/wsl-environments/tree/main/incus/pony). When changing an image alias, check the `IMAGES` mapping in `guests/lifecycle.py`.
