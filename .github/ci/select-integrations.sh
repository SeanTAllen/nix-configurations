#!/usr/bin/env bash
set -euo pipefail

base=${1:?expected the base commit of the tested merge}
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
inputs=.github/ci/integration-inputs.nix
nix eval --impure --json --file "$inputs" > "$work/tested.json"

git diff --name-only "$base" HEAD -- .github/ci .github/workflows/ci.yml > "$work/ci-changes"
if [[ -s "$work/ci-changes" ]]; then
  jq -c 'keys' "$work/tested.json"
  exit
fi

git clone --quiet --shared --no-checkout . "$work/base"
git -C "$work/base" checkout --quiet --detach "$base"
if ! (cd "$work/base" && nix eval --impure --json --file "$inputs") > "$work/base.json"; then
  echo "Cannot evaluate the base inputs. Running all integration tests." >&2
  jq -c 'keys' "$work/tested.json"
  exit
fi

jq -c --slurpfile base "$work/base.json" \
  'to_entries | map(select(.value != $base[0][.key]) | .key)' "$work/tested.json"
