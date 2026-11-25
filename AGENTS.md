# nix-configurations

`home/niri/config.kdl` and `home/ghostty/config` are plain config files that Home Manager installs as they are. Edit them directly; they are not generated from Nix options.

Development work does not happen on the host. It happens in Incus containers whose images are defined in the separate `wsl-environments` repo, and `scripts/incus-setup.sh` creates them. This repo does not manage what is inside a container.

## Commands

Run all three evaluations before proposing any change. They catch wrong option names and missing unfree entries without building anything. Flakes only see files git tracks, so `git add` a new file first or Nix reports it missing.

```
nix eval --raw .#nixosConfigurations.dolly.config.system.build.toplevel.drvPath
nix eval --raw .#nixosConfigurations.dolly.config.specialisation.travel.configuration.system.build.toplevel.drvPath
nix eval --raw .#nixosConfigurations.dolly.config.virtualisation.vmVariant.system.build.vm.drvPath
```

On a machine without Nix, run each in Docker:

```
docker run --rm -v "$PWD":/repo -w /repo -v nix-eval-store:/nix nixos/nix:latest \
  sh -c 'git config --global --add safe.directory /repo &&
         nix --extra-experimental-features "nix-command flakes" eval --raw \
           .#nixosConfigurations.dolly.config.system.build.toplevel.drvPath'
```

Run `bash tests/test-host-ssh.sh` on an x86_64 Linux Nix builder with KVM to test OpenSSH and firewall behavior in a disposable NixOS VM.

Run `bash tests/test-adopt-home-files.sh` to test backup handling.

Run the container browser tests with `python3 -m unittest discover -s tests` in a Python environment with `pydantic-core` installed.

Run the Brave migration checks in [scripts/brave-migration/README.md](scripts/brave-migration/README.md#test-the-migration) when changing the exporter or installer. The graphical check uses a disposable Brave profile directory.

Build the desktop VM with `nixos-rebuild build-vm --flake .#dolly`, then run `./result/bin/run-dolly-vm` from the same directory each time. The VM reuses `x1e-btrfs.qcow2` in that directory and creates it if absent. The QEMU window needs a graphical session with working OpenGL.

If QEMU on WSLg reports `eglGetDisplay failed`, use the flake’s Mesa driver.

```sh
mesa=$(nix build --no-link --print-out-paths .#nixosConfigurations.dolly.pkgs.mesa)
__EGL_VENDOR_LIBRARY_FILENAMES="$mesa/share/glvnd/egl_vendor.d/50_mesa.json" ./result/bin/run-dolly-vm
```

Check the niri config with `niri validate -c home/niri/config.kdl`. Where niri isn't installed, including the Docker image, run it through `nix shell nixpkgs#niri -c niri validate -c home/niri/config.kdl`.

## Conventions

- Never write a secret value into a Nix file. Anything in the config is copied into `/nix/store`, which every user on the machine can read. Declare the secret with sops-nix and refer to its path; the human enters the value. For the first host secret, create `secrets/`, have Sean run `sops secrets/secrets.yaml`, then stage the encrypted file and set `sops.defaultSopsFile = ../secrets/secrets.yaml;` in `modules/secrets.nix`.
- The pre-commit hook in `.githooks/` runs gitleaks. Each clone needs `git config core.hooksPath .githooks`, and gitleaks installed.

## Traps

- Dux (the desktop shell, formerly DankMaterialShell) and Dux Files have NixOS modules in nixpkgs (`programs.dux-shell`, `programs.dux-files`, `services.displayManager.dux-greeter`). Adding the upstream `AvengeMedia/DankMaterialShell` or `duxlabs-dev/dux-files` flakes as inputs as well fails evaluation with "option already declared". Use the nixpkgs modules.
- A niri bind that spans lines needs a `\` at the end of each continued line. Without it, each line is a separate action and `niri validate` fails with "only one action is allowed per keybind".
