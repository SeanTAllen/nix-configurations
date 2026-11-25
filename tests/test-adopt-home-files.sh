#!/usr/bin/env bash
set -euo pipefail
trap 'echo "Assertion or setup failed at line $LINENO" >&2' ERR

helper=$(cd -- "$(dirname -- "$0")/../modules" && pwd)/adopt-home-files.sh
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
export HOME="$scratch/home"
tree="$scratch/generated"
mkdir -p "$HOME" "$tree" "$scratch/outside"
ln -s "$tree" "$scratch/home-files"

adopt() {
  bash "$helper" "$scratch/home-files"
}

directory=$'two words\n'
relative="$directory/"$'file\nname'
mkdir "$HOME/$directory" "$tree/$directory"
printf managed > "$scratch/store-file"
ln -s "$scratch/store-file" "$tree/$relative"
target="$HOME/$relative"
printf original > "$target"
printf earlier > "$target.hm-backup"

mkdir "$tree/linked"
touch "$tree/linked/config" "$tree/foreign" "$tree/dangling"
printf external > "$scratch/outside/config"
ln -s "$scratch/outside" "$HOME/linked"
ln -s "$scratch/outside/config" "$HOME/foreign"
ln -s missing "$HOME/dangling"
printf unrelated > "$HOME/unrelated"
touch "$tree/fresh"
printf first > "$HOME/fresh"

adopt
[[ ! -e "$target" && ! -L "$target" ]]
cmp "$target.hm-backup" <(printf earlier)
cmp "$target.hm-backup.1" <(printf original)
[[ $(readlink "$HOME/linked") == "$scratch/outside" ]]
cmp "$scratch/outside/config" <(printf external)
[[ $(readlink "$HOME/foreign") == "$scratch/outside/config" ]]
[[ $(readlink "$HOME/dangling") == missing ]]
cmp "$HOME/unrelated" <(printf unrelated)
cmp "$HOME/fresh.hm-backup" <(printf first)
[[ ! -e "$HOME/fresh" && ! -L "$HOME/fresh" && ! -e "$HOME/fresh.hm-backup.1" ]]

cp "$scratch/store-file" "$target"
adopt
[[ ! -e "$target" && ! -L "$target" ]]
cmp "$target.hm-backup" <(printf earlier)
cmp "$target.hm-backup.1" <(printf original)
cmp "$target.hm-backup.2" "$scratch/store-file"

ln -s "$tree/$relative" "$target"
adopt
[[ -L "$target" && "$target" -ef "$scratch/store-file" ]]
cmp "$target.hm-backup" <(printf earlier)
cmp "$target.hm-backup.1" <(printf original)
cmp "$target.hm-backup.2" "$scratch/store-file"
[[ ! -e "$target.hm-backup.3" && ! -L "$target.hm-backup.3" ]]

touch "$tree/config"
printf original > "$HOME/config"
touch "$tree/config.hm-backup"
mkdir "$HOME/config.hm-backup.1"
ln -s missing "$HOME/config.hm-backup.2"
adopt
cmp "$HOME/config.hm-backup.3" <(printf original)
[[ ! -e "$HOME/config.hm-backup" && ! -L "$HOME/config.hm-backup" ]]
[[ -d "$HOME/config.hm-backup.1" ]]
[[ $(readlink "$HOME/config.hm-backup.2") == missing ]]

printf -v long_name '%0255d' 0
touch "$tree/$long_name"
printf irreplaceable > "$HOME/$long_name"
if adopt 2>"$scratch/error"; then
  echo 'Adoption succeeded with an overlong backup name' >&2
  exit 1
fi
cmp "$HOME/$long_name" <(printf irreplaceable)

if bash "$helper" "$scratch/missing-tree" 2>"$scratch/error"; then
  echo 'Adoption succeeded without a generated file tree' >&2
  exit 1
fi
