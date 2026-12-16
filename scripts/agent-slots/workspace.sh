#!/usr/bin/env bash
set -euo pipefail

mode=$1
[[ $mode == check || $mode == apply ]] || exit 1
sources=(
  ponylang/action-testing
  ponylang/appdirs
  ponylang/changelog-bot-action
  ponylang/changelog-tool
  ponylang/cloudsmith-uploader
  ponylang/corral
  ponylang/crdt
  ponylang/distributed-cycle-detection
  ponylang/flycheck-pony
  ponylang/fork_join
  ponylang/github_rest_api
  ponylang/glob
  ponylang/hobby
  ponylang/library-documentation-action
  ponylang/library-documentation-action-v2
  ponylang/livery
  ponylang/llm-skills
  ponylang/logger
  ponylang/mare
  ponylang/msgpack
  ponylang/multipart_mime
  ponylang/peg
  ponylang/pony-ctags
  ponylang/pony-lldb-extensions
  ponylang/pony-patterns
  ponylang/pony-playground
  ponylang/pony-snippets
  ponylang/pony-sync-helper
  ponylang/pony-tutorial
  ponylang/ponyc
  ponylang/ponylang-mode
  ponylang/ponylang-website
  ponylang/ponyup
  ponylang/postgres
  ponylang/pyrois
  ponylang/reactive_streams
  ponylang/redis
  ponylang/regex
  ponylang/release-bot-action
  ponylang/release-notes-bot-action
  ponylang/release-notes-reminder-bot-action
  ponylang/reports
  ponylang/rfcs
  ponylang/semver
  ponylang/shared-docker
  ponylang/stallion
  ponylang/sublime-pony
  ponylang/templates
  ponylang/valbytes
  ponylang/vscode-extension
  ponylang/web_link
  SeanTAllen/agent-skills
)

for dir in "$HOME/tmp" "$HOME/code" "$HOME/code/ponylang" "$HOME/code/seantallen"; do
  if [[ -L $dir || ( -e $dir && ! -d $dir ) ]]; then
    echo "Expected a directory at $dir." >&2
    exit 1
  fi
  if [[ ! -d $dir ]]; then
    echo changed
    if [[ $mode == apply ]]; then mkdir "$dir"; fi
  fi
done

check_checkout() {
  local path=$1 url=$2
  local -x GIT_ALLOW_PROTOCOL='' GIT_NO_LAZY_FETCH=1
  if [[ -L $path || ! -d $path/.git || -L $path/.git ||
      $(git -C "$path" rev-parse --show-toplevel) != "$path" ]]; then
    echo "Expected a standalone Git checkout at $path." >&2
    exit 1
  fi
  if [[ $(git -C "$path" config --local --get-all remote.origin.url) != "$url" ||
      $(git -C "$path" remote get-url --all origin) != "$url" ]]; then
    echo "Expected origin $url at $path." >&2
    exit 1
  fi
  if ! git -C "$path" rev-parse --verify -q 'HEAD^{commit}' >/dev/null; then
    echo "Expected HEAD to name a local commit at $path." >&2
    exit 1
  fi
}

clone_checkout() (
  local path=$1 url=$2 stage
  stage=$(mktemp -d "$path.clone.XXXXXXXX")
  trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$stage"' EXIT
  if ! git clone --quiet --origin origin "$url" "$stage"; then
    echo "Could not clone $url for $path." >&2
    exit 1
  fi
  check_checkout "$stage" "$url"
  if ! mv -Tn "$stage" "$path" || [[ -e $stage ]]; then
    echo "Cannot install the checkout at $path without replacing an existing path." >&2
    exit 1
  fi
  trap - EXIT
)

checkouts=()
for source in "${sources[@]}"; do
  owner=${source%/*}
  path=$HOME/code/${owner,,}/${source#*/}
  url=git@github.com:$source.git
  if [[ -e $path || -L $path ]]; then
    check_checkout "$path" "$url"
  else
    if [[ $(git ls-remote --get-url "$url") != "$url" ]]; then
      echo "Unexpected Git URL rewrite for $url." >&2
      exit 1
    fi
    echo changed
    if [[ $mode == apply ]]; then clone_checkout "$path" "$url"; fi
  fi
  checkouts+=("$path")
done

if [[ ! -x /usr/bin/zoxide ]]; then exit 0; fi

# Adding the same paths on every run would change the user's rankings.
seeded=$HOME/.local/share/agent-sync/zoxide-seeded
if [[ -L $seeded || ( -e $seeded && ! -f $seeded ) ]]; then
  echo "Expected a regular file at $seeded." >&2
  exit 1
fi
if [[ ! -e $seeded ]]; then
  echo changed
  if [[ $mode == apply ]]; then
    /usr/bin/zoxide add -- "${checkouts[@]}"
    (set -C; : > "$seeded")
  fi
fi
