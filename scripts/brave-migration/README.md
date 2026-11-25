# Move Brave profiles from Windows to NixOS

The transfer creates fresh profiles with their Windows names, bookmarks, manually pinned top sites, toolbar pin order and selected settings. These include vertical tabs, new-tab appearance, Shields defaults and browser-wide preferences. It excludes passwords, cookies, history, open tabs, autofill data and extension storage. You will need to sign in to sites again.

Bookmark and top-site links are limited to HTTP and HTTPS. The exporter drops some links, removes URL fragments, and drops the entire query when it contains an unrecognized parameter. Saved titles, hosts, paths and allowed query values can still reveal private information. Keep the encrypted export and the installer bundle outside the checkout.

## Export from WSL

Quit Brave on Windows. From the root of `nix-configurations`, run these commands with Python 3 and `age` on your path. Set `SOURCE` to Brave's **User Data** directory, which contains `Local State`. Choose a directory you own on the WSL Linux filesystem for both output files. Use new filenames. On the destination, run `age-keygen -y /path/to/age-identity` for a user-owned identity or `sudo age-keygen -y /var/lib/sops-nix/key.txt` for the host identity. Use the resulting public recipient in WSL.

```sh
SOURCE='/mnt/c/Users/WINDOWS_USER/AppData/Local/BraveSoftware/Brave-Browser/User Data'
OUTPUT='/path/outside/checkout'
AGE_PUBLIC_RECIPIENT='replace-with-destination-public-recipient'

python3 scripts/brave-migration/export.py "$SOURCE" "$OUTPUT/profiles.age" "$AGE_PUBLIC_RECIPIENT"
python3 scripts/brave-migration/pack.py "$OUTPUT/profiles.age" "$OUTPUT/brave-migration.pyz"
```

You can give the exporter additional public recipients after the first one. Copy the bundle you built to a directory you own on NixOS. The bundle contains the installer and encrypted profiles. Keep the matching private identity on the destination.

## Install on NixOS

Quit Brave completely. If the installer still reports an open browser after a crash, reopen Brave normally and quit through its menu so it can release the profile lock. From the root of the `nix-configurations` flake, run the installer as your normal user.

```sh
BUNDLE='/path/to/brave-migration.pyz'
nix shell nixpkgs#age nixpkgs#python3 -c python3 "$BUNDLE" install --identity /path/to/age-identity
```

If you encrypted to the host's sops-nix age recipient, omit `--identity`. The installer uses `sudo` to decrypt with `/var/lib/sops-nix/key.txt`.

The installer prepares the profiles in a staging directory. It applies supported regular and private search choices through Brave's settings and checks them after restarting Brave. Check any missing or unsupported selection manually in `brave://settings/search`. For a custom Kagi provider in regular windows, the installer uses the public search URL. Sign in again to use it. Private custom Kagi and other custom providers need manual setup.

The installer replaces the active Brave data directory as a whole. If it finds existing data, it swaps directories atomically and prints the backup path. Open Brave and check the profile names, bookmarks and pinned sites. Open each profile's extension and theme list with the same bundle.

```sh
nix shell nixpkgs#python3 -c python3 "$BUNDLE" extensions
```

Use each profile's store links to reinstall the extensions and theme you want. The page marks items that were disabled or pinned on Windows and lists saved links whose addresses were shortened.

## Roll back or resume

Quit Brave before either command. Use `rollback` to restore the previous data and keep the imported profiles in the backup location.

```sh
nix shell nixpkgs#python3 -c python3 "$BUNDLE" rollback
```

If Brave had no data before installation, rollback moves the imported directory aside. Use `resume` to reactivate the imported profiles after rollback. You can also resume an interrupted install if the staged import is in the backup location.

```sh
nix shell nixpkgs#python3 -c python3 "$BUNDLE" resume
```

If the machine shuts down during staging, a private `.dolly-stage-*` directory may remain next to `Brave-Browser`. Quit Brave, check that the interrupted installer has stopped, and remove only that abandoned staging directory. Restart the import. The named `.before-dolly-import` directory is used for rollback and resume.

## Test the migration

On Linux, run these commands from the repository root as a regular user with Python 3.10 or later, `age`, and `age-keygen` on your path.

```sh
python3 scripts/brave-migration/tests/transfer.py
python3 -m unittest discover -s scripts/brave-migration/tests
```

On NixOS, run the transfer test with a live Brave instance on a private display to check replacement of an existing directory and the search settings after a browser restart.

```sh
BRAVE_MIGRATION_GUI=1 python3 scripts/brave-migration/tests/transfer.py
```
