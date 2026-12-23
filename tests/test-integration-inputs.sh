#!/usr/bin/env bash
set -euo pipefail

work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
git clone --quiet --shared . "$work/repo"
cd "$work/repo"
git config user.name "CI fixture"
git config user.email "ci@example.invalid"
git config commit.gpgSign false

expect_jobs() {
  git add -A
  git commit -qm fixture
  local actual
  actual=$(bash .github/ci/select-integrations.sh HEAD^)
  if [[ "$actual" != "$1" ]]; then
    echo "Expected $1, got $actual" >&2
    exit 1
  fi
}

git mv hosts/dolly/{configuration,original}.nix
cat > hosts/dolly/configuration.nix <<'NIX'
{ lib, pkgs, ... }:
{
  imports = [ ./original.nix ];
  programs.dux-shell.package = lib.mkForce (pkgs.dux-shell.overrideAttrs {
    pname = "dux-shell-shortcut-fixture";
  });
}
NIX
expect_jobs '[]'

printf '{}\n' > hosts/pony-services/fixture.nix
git mv hosts/pony-services/{configuration,original}.nix
cat > hosts/pony-services/configuration.nix <<'NIX'
{ lib, ... }:
{
  imports = [ ./original.nix ./fixture.nix ];
  systemd.services.pony-zulip = {
    requires = lib.mkForce [];
    unitConfig.Requires = "docker.service";
  };
}
NIX
expect_jobs '["zulip-compose"]'

cat > hosts/pony-services/fixture.nix <<'NIX'
{ systemd.services.nightly-ponyc.overrideStrategy = "asDropin"; }
NIX
expect_jobs '["nightly-workflows"]'
cat > hosts/pony-services/fixture.nix <<'NIX'
{
  systemd.services.nightly-ponyc.overrideStrategy = "asDropin";
  systemd.suppressedSystemUnits = [ "nightly-ponyc.timer" ];
}
NIX
expect_jobs '["nightly-workflows"]'

git mv hosts/pony-services/{fixture,nightly-fixture}.nix
cat > hosts/pony-services/fixture.nix <<'NIX'
{ config, ... }:
{
  imports = [ ./nightly-fixture.nix ];
  environment.etc."pony-zulip/compose.yaml".enable = false;
  environment.etc.aaa = {
    target = "pony-zulip/compose.yaml";
    source = config.environment.etc."pony-zulip/compose.yaml".source;
  };
}
NIX
expect_jobs '[]'

sed -i 's/10.77.0.1/10.78.0.1/' hosts/pony-warren/incus.nix
expect_jobs '["pony-warren"]'

printf '\n' >> .github/workflows/ci.yml
expect_jobs '["brave-migration","host-ssh","incus-localhost","nightly-workflows","pony-warren","trackpoint-scroll","zulip-compose","zulip-secrets"]'
