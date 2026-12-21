#!/usr/bin/env bash
set -euo pipefail

root=$(git rev-parse --show-toplevel)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
git init -q -b main
git config user.name "CI fixture"
git config user.email "ci@example.invalid"
git config commit.gpgSign false
mkdir -p modules .github/ci .github/workflows hosts/dolly
selector=.github/ci/select-integrations.sh
cp "$root/$selector" "$selector"
printf 'false\n' > enabled.nix
printf '1\n' > shared.nix
printf '1\n' > timer.nix
cat > .github/ci/integration-inputs.nix <<'NIX'
{
  compose = import ../../shared.nix;
  migration = import ../../shared.nix;
  nightlies = if import ../../enabled.nix then import ../../timer.nix else 0;
}
NIX

commit() {
  git add -A
  git commit -qm fixture
}
expect() {
  local actual
  actual=$(bash "$selector" "$1")
  if [[ "$actual" != "$2" ]]; then
    echo "Expected $2, got $actual" >&2
    exit 1
  fi
}
commit
start=$(git rev-parse HEAD)
git switch -qc topic
printf '2\n' > timer.nix
commit
git switch -q main
printf 'true\n' > enabled.nix
printf '2\n' > shared.nix
commit
git merge -q --no-ff topic -m fixture
expect HEAD^1 '["nightlies"]'

touch hosts/dolly/configuration.nix modules/dux-shortcut-labels.patch
commit
expect HEAD^ '[]'
printf '3\n' > shared.nix
commit
expect HEAD^ '["compose","migration"]'

all='["compose","migration","nightlies"]'
touch .github/workflows/ci.yml
commit
expect HEAD^ "$all"
printf 'throw "bad input"\n' > shared.nix
commit
if bash "$selector" "$start" > selected.json; then
  echo "Broken candidate accepted when CI changed" >&2
  exit 1
fi
[[ ! -s selected.json ]]
printf '3\n' > shared.nix
commit
expect HEAD^ "$all"
