set -euo pipefail

if (( $# )); then
  echo 'Usage: update-agent-config' >&2
  exit 2
fi

exec 9>"$XDG_RUNTIME_DIR/update-agent-config.lock"
if ! flock -n 9; then
  echo 'Another update-agent-config is running.' >&2
  exit 1
fi

skills="$HOME/code/ponylang/llm-skills"
personal="$HOME/code/seantallen/agent-skills"
legacy="$HOME/code/seantallen/claude"
if [[ -e "$legacy" || -L "$legacy" ]]; then
  if [[ -e "$personal" || -L "$personal" ]]; then
    echo "Keep only one personal checkout at $personal or $legacy." >&2
    exit 1
  fi
  personal="$legacy"
fi

for repo in "$skills" "$personal"; do
  if [[ ! -e "$repo/.git" ]]; then
    echo "Missing Git checkout: $repo" >&2
    exit 1
  fi
  branch=$(git -C "$repo" branch --show-current)
  changes=$(git -C "$repo" status --porcelain --untracked-files=all --ignore-submodules=none)
  if [[ $branch != main || -n $changes ]]; then
    echo "Update requires a clean main checkout: $repo" >&2
    exit 1
  fi
done

update() {
  cd "$1"
  shift
  git pull --ff-only origin main
  python3 install.py "$@"
}

update "$skills"
update "$personal" --profile pony
