set -euo pipefail

command_name=${0##*/}
if [[ $# != 1 ]] || [[ $1 != pony && $1 != antithesis ]]; then
  printf 'Usage: %s pony|antithesis\n' "$command_name" >&2
  exit 2
fi

instance="$1-dolly"
instance_state() {
  incus list "^$instance$" --columns=s --format=csv
}

if [[ $command_name == dev-stop ]]; then
  action=stop
  target=STOPPED
else
  action=start
  target=RUNNING
fi

state=$(instance_state)
if [[ -z $state ]]; then
  printf 'Incus instance %s does not exist\n' "$instance" >&2
  exit 1
fi
if [[ $state != "$target" ]] && ! error=$(incus "$action" "$instance" 2>&1); then
  if [[ $(instance_state) != "$target" ]]; then
    printf '%s\n' "$error" >&2
    exit 1
  fi
fi

if [[ $command_name == dev-container-shell ]]; then
  # The guests lack Ghostty's SSH integration, so ssh forwards their TERM.
  if [[ ${TERM:-} == xterm-ghostty ]]; then
    export TERM=xterm-256color
  fi
  exec incus exec "$instance" -- su -l sean
fi
