#!/usr/bin/env bash
set -euo pipefail
umask 077

dir=$(mktemp -d)
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$dir"' EXIT
mkdir -m 700 "$dir/home" "$dir/home/.ssh" "$dir/inputs"
export HOME="$dir/home" GIT_CONFIG_GLOBAL="$dir/home/.gitconfig"
playbook=$PWD/scripts/agent-slots/site.yml
ansible-playbook --syntax-check -i agent-host-4b, "$playbook"

printf '[tags]\nrun = all\nskip = always,skills\n' > "$dir/tags.cfg"
ANSIBLE_CONFIG="$dir/tags.cfg" PYTHONPATH="$PWD/scripts/agent-slots" python3 -B - <<'PY'
import os
import subprocess
import guest

guest.pin = lambda slot: "fixture"
guest.entry = lambda slot, key: ""
guest.revision = lambda source: "1" * 40
run = subprocess.run
os.environ.update(ANSIBLE_RUN_TAGS="skills", ANSIBLE_SKIP_TAGS="always,skills")


def list_tasks(command, **kwargs):
    assert command[0] == "ansible-playbook"
    result = run([*command, "--list-tasks"], text=True, stdout=subprocess.PIPE, **kwargs)
    print(result.stdout)
    assert "Verify the guest before sending credentials" in result.stdout
    assert "Install the declared skill revisions" in result.stdout
    for task in ("Install the two identities", "Activate the verified Zulip listener",
                 "Create the guest workspace"):
        assert (task in result.stdout) == full, task


guest.subprocess.run = list_tasks
for full, check in [(True, False), (True, True), (False, False)]:
    prepare = (lambda slot, key, *args: key) if full else None
    guest.run("agent-host-1a", prepare=prepare, check=check)
PY

for name in config pony-agent-known_hosts pony-agent-{github,homelab}{,.pub}; do
  echo "private-fixture-$name" > "$dir/inputs/$name"
done
cp -R scripts/agent-slots "$dir/slot"
# The NixOS test host has no /bin/bash. The real guest uses Debian.
sed -i "s|/bin/bash|$(command -v bash)|" "$dir/slot/site.yml" "$dir/slot/skills.yml"
for script in tools.sh git-config.sh; do
  echo 'exit 1' > "$dir/slot/$script"
done
echo 'echo rejected-guest >&2; exit 1' > "$dir/slot/verify.sh"
for slot in agent-host-1a agent-host-2a agent-host-2b agent-host-4a agent-host-4b agent-host-1b agent-host-2c; do
  if ansible-playbook -i "$slot," -c local "$dir/slot/site.yml" \
      -e "home=$dir/home controller_dir=$dir/inputs" > "$dir/rejected" 2>&1; then
    echo 'Accepted the wrong guest' >&2
    exit 1
  fi
  if [[ $slot == agent-host-1b || $slot == agent-host-2c ]]; then
    grep -q 'inventory_hostname in' "$dir/rejected"
    if grep -q 'rejected-guest' "$dir/rejected"; then
      echo 'Reached guest verification for an unknown slot' >&2
      exit 1
    fi
  else
    grep -q 'rejected-guest' "$dir/rejected"
  fi
  if grep -Eq 'Check the SSH directory|private-fixture|Install the two identities' "$dir/rejected"; then
    echo 'Reached credential setup before verifying the guest' >&2
    exit 1
  fi
  test -z "$(ls -A "$dir/home/.ssh")"
done
config=$dir/home/.config
test ! -e "$config"
ansible-playbook --list-tasks -i agent-host-4b, "$playbook" > "$dir/tasks"
awk '
  /Verify the guest before sending credentials/ { verify = NR }
  /Check the SSH directory/ { owner = NR }
  /Set permissions on the user configuration directory/ { config = NR }
  /Set the Pony Git identity/ { git = NR }
  /Create the guest workspace/ { workspace = NR }
  END { exit !(verify && verify < owner && owner < config && config < git && git < workspace) }
' "$dir/tasks"

cat > "$dir/slot/workspace.sh" <<'BASH'
echo "$1" > "$HOME/workspace-mode"
if [[ ! -e $HOME/ready ]]; then echo changed; fi
BASH
echo 'keep=existing' > "$HOME/.bashrc"
sed -i "s|/usr/bin/zoxide|$dir/zoxide|g" "$dir/slot/site.yml"
workspace_play() {
  ansible-playbook -i agent-host-4b, -c local "$dir/slot/site.yml" \
    -e "home=$HOME" \
    --start-at-task 'Create the guest workspace' "$@" > "$dir/workspace.log"
}
workspace_play --check
test "$(cat "$HOME/workspace-mode")" = check
grep -q 'changed=2 ' "$dir/workspace.log"
test "$(cat "$HOME/.bashrc")" = keep=existing
workspace_play
test "$(cat "$HOME/workspace-mode")" = apply
grep -q 'changed=2 ' "$dir/workspace.log"
touch "$HOME/ready"
workspace_play
grep -q 'changed=0 ' "$dir/workspace.log"

terminal() {
  SHELL=$(command -v bash) TERM=xterm-256color INPUTRC=/dev/null \
    script -qec "$1" /dev/null
}
terminal 'bash -i' <<'BASH'
[[ $keep == existing && -z $(type -t z) ]] && bind -v | grep -qx 'set show-all-if-ambiguous on'
exit $?
BASH
cat > "$dir/zoxide" <<'BASH'
#!/usr/bin/env bash
[[ $* == 'init bash' ]] || exit 1
echo 'z() { :; }; zi() { :; }'
BASH
chmod +x "$dir/zoxide"
terminal 'bash -i' <<'BASH'
[[ $(type -t z) == function && $(type -t zi) == function && $(type -t cd) == builtin ]]
exit $?
BASH
cat > "$HOME/check" <<'BASH'
[[ $keep == existing ]] && ! declare -F z && ! declare -F zi
exit $?
BASH
terminal 'bash -ic "source ~/check"' </dev/null
terminal 'bash -i < ~/check' </dev/null
terminal 'bash -i > /dev/null' < "$HOME/check"
printf 'source ~/.bashrc\nsource ~/check\n' > "$HOME/noninteractive"
terminal 'bash ~/noninteractive' </dev/null
bash -c 'source ~/.bashrc; source ~/check'

cat > "$dir/config.yml" <<YAML
- hosts: localhost
  gather_facts: false
  connection: local
  vars:
    home: "$dir/home"
    ssh_dir:
      stat:
        uid: $(id -u)
  tasks:
    - ansible.builtin.import_tasks: $PWD/scripts/agent-slots/config.yml
YAML

config_play() (
  umask 002
  ansible-playbook -i localhost, "$dir/config.yml" "$@" > "$dir/config.log" 2>&1
)

reject_config() {
  if config_play "$@"; then
    echo 'Accepted an unsafe configuration directory' >&2
    exit 1
  fi
  grep -Fq '.config must be a real directory owned by the guest user.' "$dir/config.log"
}

config_play --check
grep -q 'changed=1 ' "$dir/config.log"
test ! -e "$config"
config_play
test "$(stat -c %a "$config")" = 700
config_play
grep -q 'changed=0 ' "$dir/config.log"
test "$(stat -c %a "$config")" = 700

echo keep > "$config/child"
chmod 664 "$config/child"
chmod 771 "$config"
config_play --check
grep -q 'changed=1 ' "$dir/config.log"
test "$(stat -c %a "$config")" = 771
config_play
test "$(stat -c %a "$config")" = 751
test "$(stat -c %a "$config/child")" = 664
test "$(cat "$config/child")" = keep
config_play
grep -q 'changed=0 ' "$dir/config.log"
chmod 777 "$config"
reject_config -e '{"ssh_dir":{"stat":{"uid":-1}}}'
test "$(stat -c %a "$config")" = 777
config_play
test "$(stat -c %a "$config")" = 755
mv "$config" "$dir/target"
chmod 777 "$dir/target"
ln -s "$dir/target" "$config"
reject_config
test -L "$config"
test "$(stat -c %a "$dir/target")" = 777
unlink "$config"
echo keep > "$config"
reject_config
test "$(cat "$config")" = keep
unlink "$config"

cat > "$dir/test.yml" <<YAML
- hosts: localhost
  gather_facts: false
  connection: local
  vars:
    home: "$dir/home"
    controller_dir: "$dir/inputs"
  tasks:
    - ansible.builtin.stat:
        path: "{{ home }}/.ssh"
      register: ssh_dir
    - ansible.builtin.import_tasks: $PWD/scripts/agent-slots/ssh.yml
YAML

run_play() {
  local status=0
  ansible-playbook -i localhost, --diff "$dir/test.yml" "$@" > "$dir/log" 2>&1 || status=$?
  if grep -q 'private-fixture' "$dir/log" || grep -Fq -f "$dir/public-blobs" "$dir/log"; then
    echo 'A credential appeared in Ansible output' >&2
    exit 1
  fi
  return "$status"
}

authorized=$dir/home/.ssh/authorized_keys
login=$dir/inputs/herdr.pub
for name in admin current unrelated; do
  ssh-keygen -q -t ed25519 -N '' -f "$dir/$name"
done
awk '{print $1, $2, "sean-herdr"}' "$dir/current.pub" > "$login"
# The synthetic key contains plus signs to test regexp escaping.
echo 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIPr6+vr6+vr6+vr6+vr6+vr6+vr6+vr6+vr6+vr6+vr6 sean-herdr' > "$dir/next-login"
awk '{print $2}' "$dir/admin.pub" "$dir/current.pub" "$dir/unrelated.pub" "$dir/next-login" > "$dir/public-blobs"
cp "$dir/admin.pub" "$dir/before"
printf '# caf\351\n' >> "$dir/before"
awk '{print "restrict", $1, $2, "sean-herdr"; print $1, $2, "sean-herdr-extra"}' "$dir/unrelated.pub" >> "$dir/before"
cp "$dir/before" "$authorized"
run_play --check
cmp "$dir/before" "$authorized"
test "$(ls -A "$dir/home/.ssh")" = authorized_keys
reject_unsafe_login() {
  local present=false
  if [[ -e $authorized ]]; then present=true; fi
  if run_play "$@"; then
    echo 'Accepted an unsafe authorized_keys file' >&2
    exit 1
  fi
  grep -q 'Check the guest login file' "$dir/log"
  test ! -e "$dir/home/.ssh/config"
  if "$present"; then cmp "$dir/before" "$authorized"; fi
}
printf '# note\rtext\n' >> "$authorized"
cp "$authorized" "$dir/unsafe"
if run_play; then exit 1; fi
grep -q 'Reject embedded carriage returns' "$dir/log"
cmp "$dir/unsafe" "$authorized"
test ! -e "$dir/home/.ssh/config"
cp "$dir/before" "$authorized"
reject_unsafe_login -e '{"ssh_dir":{"stat":{"uid":-1}}}'
ln "$authorized" "$dir/other"
reject_unsafe_login
unlink "$dir/other"
chmod 644 "$authorized"
reject_unsafe_login
chmod 600 "$authorized"
mv "$authorized" "$dir/other"
mv "$login" "$dir/saved"
: > "$login"
reject_unsafe_login
test ! -e "$authorized"
mv "$dir/saved" "$login"
ln -s "$dir/other" "$authorized"
reject_unsafe_login
unlink "$authorized"
mv "$dir/other" "$authorized"
sed '/^Host github.com pony-macos-air/,$d' scripts/agent-slots/ssh_config | sed '$d' > "$dir/home/.ssh/config"
echo unrelated > "$dir/home/.ssh/known_hosts"
run_play
grep -qx unrelated "$dir/home/.ssh/known_hosts"
cat "$dir/before" "$login" > "$dir/after"
cmp "$dir/after" "$authorized"
test "$(stat -c %a "$authorized")" = 600
test ! -e "$dir/home/.ssh/herdr.pub"
for input in "$dir"/inputs/*; do
  if [[ $input == "$login" ]]; then continue; fi
  output="$dir/home/.ssh/${input##*/}"
  cmp "$input" "$output"
  test "$(stat -c %a "$output")" = 600
done
run_play
grep -q 'changed=0' "$dir/log"
cat "$dir/next-login" >> "$login"
run_play --check
grep -q 'changed=1 ' "$dir/log"
cmp "$dir/after" "$authorized"
run_play
cat "$dir/before" "$login" > "$dir/overlap"
cmp "$dir/overlap" "$authorized"
run_play
grep -q 'changed=0 ' "$dir/log"
cp "$dir/next-login" "$login"
awk '{printf "%s %s\tsean-herdr  ", $1, $2}' "$dir/current.pub" >> "$authorized"
run_play
cat "$dir/before" "$login" > "$dir/rotated"
cmp "$dir/rotated" "$authorized"
: > "$login"
run_play
cmp "$dir/before" "$authorized"
run_play
grep -q 'changed=0' "$dir/log"
cp "$dir/next-login" "$login"
key="$dir/home/.ssh/pony-agent-github"
mv "$dir/home/.ssh/config" "$dir/original-config"
reject_unsafe_key() {
  if run_play; then
    echo 'Accepted an unsafe SSH key' >&2
    exit 1
  fi
  grep -q pony-agent-github "$dir/log"
  test ! -e "$dir/home/.ssh/config"
  cmp "$dir/before" "$authorized"
}
chmod 644 "$key"
reject_unsafe_key
chmod 600 "$key"
mv "$key" "$dir/original-key"
ln -s "$dir/original-key" "$key"
reject_unsafe_key
unlink "$key"
ln "$dir/original-key" "$key"
reject_unsafe_key
unlink "$key"
mv "$dir/original-key" "$key"
echo keep > "$key"
if run_play; then
  echo 'Overwrote an existing key' >&2
  exit 1
fi
grep -q pony-agent-github "$dir/log"
grep -qx keep "$dir/home/.ssh/pony-agent-github"

export GIT_ALLOW_PROTOCOL=file
trap 'cat "$dir/log" >&2' ERR
base=$HOME/.local/share/agent-sync
export REAL_GIT
REAL_GIT=$(command -v git)
mkdir "$dir/bin"
export PATH="$dir/bin:$PATH"
cat > "$dir/bin/git" <<'BASH'
#!/usr/bin/env bash
if [[ $1 == clone || $1 == ls-remote || $3 == fetch ]]; then
  exec "$REAL_GIT" -c "url.file://$HOME/.insteadOf=https://github.com/" "$@"
fi
exec "$REAL_GIT" "$@"
BASH
cat > "$dir/bin/ps" <<'BASH'
#!/usr/bin/env bash
[[ "$*" == '-u sean -o comm=' ]] || exit 1
echo probe >> "$HOME/probes"
if [[ $(wc -l < "$HOME/probes") == "${AT:-1}" ]]; then
  case $CLIENT in
    empty) exit 0 ;;
    failure) exit 1 ;;
    *) echo "${CLIENT:-bash}" ;;
  esac
else
  echo bash
fi
BASH
cat > "$dir/bin/curl" <<'BASH'
#!/usr/bin/env bash
[[ ${!#} == */1.2.3/zulip-mention-listener-1.2.3-linux-x64-musl.tar.gz ]] || exit 2
cp "$HOME/archive" "${@: -2:1}"
BASH
chmod +x "$dir/bin/"*
for source in ponylang/llm-skills SeanTAllen/agent-skills; do
  repo="$HOME/$source.git"
  git init -q -b main "$repo"
  cat > "$repo/install.py" <<'PY'
from pathlib import Path
import os, sys
name = Path.cwd().name
dest = Path.home() / (name + ".file")
if "--dry-run" in sys.argv:
    print("DRY RUN (no changes will be made)")
    clean = dest.exists() and dest.read_text() == "installed"
    print("  up to date: fixture" if clean else f"  copy: fixture -> {dest}")
elif os.getenv("FAIL") == name:
    sys.exit(1)
else:
    dest.write_text("installed")
    if name == "agent-skills" and os.getenv("UNDO_FIRST"):
        dest.with_name("llm-skills.file").unlink()
PY
  git -C "$repo" add install.py
  git -C "$repo" -c user.name=Test -c user.email=test@example.invalid commit -qm "$source"
done
llm=$(git -C "$HOME/ponylang/llm-skills.git" rev-parse HEAD)
agent=$(git -C "$HOME/SeanTAllen/agent-skills.git" rev-parse HEAD)
release=zulip-mention-listener
mkdir -p "$HOME/$release/bin"
# shellcheck disable=SC2016
printf '#!/usr/bin/env bash\ntest "$1" = --help\n' > "$HOME/$release/bin/$release"
chmod +x "$HOME/$release/bin/$release"
for tool in claude codex zulip-codex; do
  cat > "$dir/bin/$tool" <<'BASH'
#!/usr/bin/env bash
if [[ ${0##*/} == claude && $1 == --plugin-dir && -v CODEX_THREAD_ID ]]; then exit 1; fi
echo "${0##*/}${*:+ $*}" >> "$HOME/commands"
BASH
  chmod +x "$dir/bin/$tool"
done
mv "$dir/bin/zulip-codex" "$HOME/$release/bin/"
for file in .claude-plugin/plugin.json hooks/hooks.json monitors/monitors.json; do
  mkdir -p "$HOME/$release/${file%/*}"
  echo '{}' > "$HOME/$release/$file"
done
tar -czf "$HOME/archive" -C "$HOME" "$release"
digest=$(sha256sum "$HOME/archive")
cat > "$dir/vars.yml" <<YAML
home: "$HOME"
controller_dir: "$dir/inputs"
ansible_python_interpreter: "$(command -v python3)"
listener_version: "1.2.3"
listener_sha256: "${digest%% *}"
agent_skills_minimum: "$agent"
skill_revisions:
  ponylang/llm-skills: "$llm"
  SeanTAllen/agent-skills: "$agent"
YAML
sed -i "s/uid != 1000/uid != $(id -u)/g" "$dir/slot/site.yml"
for script in verify.sh git-config.sh packages.sh tools.sh; do
  echo 'exit 0' > "$dir/slot/$script"
done
cat > "$dir/slot/ssh.yml" <<'YAML'
- name: Reject credential tasks on a skills-only run
  ansible.builtin.fail:
    msg: Reached the credential import during a skills-only update
  when: skill_policy is defined
YAML
guest_play() {
  : > "$HOME/probes"
  ansible-playbook -i agent-host-4b, -c local "$dir/slot/site.yml" \
    -e "@$dir/vars.yml" "$@" > "$dir/log" 2>&1
}
echo 'echo rejected-guest >&2; exit 1' > "$dir/slot/verify.sh"
if guest_play -e skill_policy=repair --tags skills; then exit 1; fi
grep -q rejected-guest "$dir/log"
test ! -s "$HOME/probes"
echo 'exit 0' > "$dir/slot/verify.sh"
CLIENT=codex guest_play -e skill_policy=repair --tags skills
grep -qx agent-host-4b "$dir/inputs/busy"
unlink "$dir/inputs/busy"
for client in failure empty; do
  if CLIENT=$client guest_play; then exit 1; fi
  grep -q 'running agents' "$dir/log"
  test ! -e "$dir/inputs/busy"
done
for client in codex claude agy zulip-mention-l; do
  CLIENT=$client guest_play
  grep -qx agent-host-4b "$dir/inputs/busy"
  unlink "$dir/inputs/busy"
done
if guest_play -e skill_policy=repair --tags skills; then exit 1; fi
grep -q 'Install the declared skill' "$dir/log"
root=$HOME/.local/share/$release
test ! -e "$root"
test ! -e "$base/agent-skills"
guest_play --check
test ! -e "$root"
test ! -e "$base/agent-skills"
guest_play
test "$(readlink "$root/current")" = 1.2.3
test -e "$HOME/agent-skills.file"
launcher=$HOME/.config/zulip-listener.sh
cmp "$launcher" scripts/agent-slots/zulip-listener.bash
guest_play
grep -q 'changed=0 ' "$dir/log"

mkdir "$root/1.0.0"
ln -sfn 1.0.0 "$root/current"
mv "$base/agent-skills" "$base/claude"
git -C "$base/claude" remote set-url origin https://github.com/SeanTAllen/claude.git
unlink "$launcher"
cp scripts/agent-slots/zulip-listener.bash "$root/shell.bash"
sed -i '1csource ~/.local/share/zulip-mention-listener/shell.bash' "$HOME/.bashrc"
echo edited > "$root/shell.bash"
if guest_play --check; then exit 1; fi
grep -q 'Check the existing' "$dir/log"
grep -qx edited "$root/shell.bash"
cp scripts/agent-slots/zulip-listener.bash "$root/shell.bash"
guest_play --check
test ! -e "$base/agent-skills"
test "$(git -C "$base/claude" remote get-url origin)" = https://github.com/SeanTAllen/claude.git
test "$(readlink "$root/current")" = 1.0.0
test ! -e "$launcher"
unlink "$HOME/agent-skills.file"
CLIENT=claude AT=2 guest_play
test ! -e "$HOME/agent-skills.file"
unlink "$dir/inputs/busy"
if FAIL=agent-skills guest_play; then exit 1; fi
test "$(readlink "$root/current")" = 1.0.0
if UNDO_FIRST=1 guest_play; then exit 1; fi
grep -q 'pending changes' "$dir/log"
test "$(readlink "$root/current")" = 1.0.0
CLIENT=agy AT=3 guest_play
test -e "$HOME/llm-skills.file"
test "$(readlink "$root/current")" = 1.0.0
unlink "$dir/inputs/busy"
guest_play
test ! -e "$base/claude"
test "$(git -C "$base/agent-skills" remote get-url origin)" = https://github.com/SeanTAllen/agent-skills.git
test "$(readlink "$root/current")" = 1.2.3
test -f "$root/shell.bash"
test "$(grep -c zulip "$HOME/.bashrc")" = 1
# shellcheck disable=SC2016
for old in 'source "$HOME/.config/zulip-listener.sh"' \
    'if [ -r "$HOME/.config/zulip-listener.sh" ]; then . "$HOME/.config/zulip-listener.sh"; fi'; do
  sed -i '1d' "$HOME/.bashrc"
  echo "$old" >> "$HOME/.bashrc"
  guest_play
  test "$(grep -c zulip "$HOME/.bashrc")" = 1
  test "$(head -1 "$HOME/.bashrc")" = '. "$HOME/.config/zulip-listener.sh"'
done
echo edited > "$root/shell.bash"
sed -i '1c[[ $- == *i* ]] || return' "$HOME/.bashrc"
# shellcheck disable=SC2016
printf '%s\n' '. "$HOME/.config/zulip-listener.sh"' '. "$HOME/.config/zulip-listener.sh"' >> "$HOME/.bashrc"
guest_play
grep -qx edited "$root/shell.bash"
test "$(grep -c zulip "$HOME/.bashrc")" = 1
bash -c 'source ~/.bashrc; [[ $(command -v zulip-mention-listener) == "$HOME/.local/share/zulip-mention-listener/current/bin/zulip-mention-listener" ]]'
echo edited > "$HOME/llm-skills.file"
for mode in --check ''; do
  if guest_play ${mode:+"$mode"}; then exit 1; fi
  grep -q 'Check local changes' "$dir/log"
done
grep -qx edited "$HOME/llm-skills.file"
guest_play -e skill_policy=repair --tags skills
grep -qx installed "$HOME/llm-skills.file"
if grep -q 'Check the SSH directory' "$dir/log"; then exit 1; fi
echo changed > "$launcher"
if guest_play; then exit 1; fi
grep -qx changed "$launcher"
unlink "$launcher"
guest_play -e skill_policy=repair --tags skills
test ! -e "$launcher"
grep -q 'changed=0 ' "$dir/log"
guest_play
cmp "$launcher" scripts/agent-slots/zulip-listener.bash
guest_play
grep -q 'changed=0 ' "$dir/log"
terminal 'bash -i' <<'BASH'
export CODEX_THREAD_ID=fixture
codex
codex resume 12345678-1234-1234-1234-123456789abc
codex --help
claude --continue
claude --resume fixture-id
claude --help
exit $?
BASH
cat > "$dir/expected" <<EXPECTED
zulip-codex
zulip-codex resume 12345678-1234-1234-1234-123456789abc
codex --help
claude --plugin-dir $root/current --continue
claude --plugin-dir $root/current --resume fixture-id
claude --help
EXPECTED
cmp "$dir/expected" "$HOME/commands"
