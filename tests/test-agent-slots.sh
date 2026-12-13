#!/usr/bin/env bash
set -euo pipefail
umask 077

dir=$(mktemp -d)
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1])" "$dir"' EXIT
mkdir -m 700 "$dir/home" "$dir/home/.ssh" "$dir/inputs"
export HOME="$dir/home" GIT_CONFIG_GLOBAL="$dir/home/.gitconfig"
playbook=$PWD/scripts/agent-slots/site.yml
ansible-playbook --syntax-check -i agent-host-4b, "$playbook"
for name in config pony-agent-known_hosts pony-agent-{github,homelab}{,.pub}; do
  echo "private-fixture-$name" > "$dir/inputs/$name"
done
cp -R scripts/agent-slots "$dir/slot"
# The NixOS test host has no /bin/bash. The real guest uses Debian.
sed -i "s|executable: /bin/bash|executable: $(command -v bash)|" "$dir/slot/site.yml" "$dir/slot/skills.yml"
for script in tools.sh git-config.sh; do
  echo 'exit 1' > "$dir/slot/$script"
done
echo 'echo rejected-guest >&2; exit 1' > "$dir/slot/verify.sh"
if ansible-playbook -i agent-host-4b, -c local "$dir/slot/site.yml" \
    -e "home=$dir/home controller_dir=$dir/inputs" > "$dir/rejected" 2>&1; then
  echo 'Accepted the wrong guest' >&2
  exit 1
fi
grep -q 'rejected-guest' "$dir/rejected"
if grep -Eq 'Check the SSH directory|private-fixture|Install the two identities' "$dir/rejected"; then
  echo 'Reached credential setup before verifying the guest' >&2
  exit 1
fi
test -z "$(ls -A "$dir/home/.ssh")"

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
  if grep -q 'private-fixture' "$dir/log"; then
    echo 'A credential appeared in Ansible output' >&2
    exit 1
  fi
  return "$status"
}

run_play --check
test -z "$(ls -A "$dir/home/.ssh")"
sed '/^Host github.com pony-macos-air/,$d' scripts/agent-slots/ssh_config | sed '$d' > "$dir/home/.ssh/config"
echo unrelated > "$dir/home/.ssh/known_hosts"
run_play
grep -qx unrelated "$dir/home/.ssh/known_hosts"
for input in "$dir"/inputs/*; do
  output="$dir/home/.ssh/${input##*/}"
  cmp "$input" "$output"
  test "$(stat -c %a "$output")" = 600
done
run_play
grep -q 'changed=0' "$dir/log"
key="$dir/home/.ssh/pony-agent-github"
mv "$dir/home/.ssh/config" "$dir/original-config"
reject_unsafe_key() {
  if run_play; then
    echo 'Accepted an unsafe SSH key' >&2
    exit 1
  fi
  grep -q pony-agent-github "$dir/log"
  test ! -e "$dir/home/.ssh/config"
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
for source in ponylang/llm-skills SeanTAllen/claude; do
  repo="$base/${source#*/}"
  git init -q -b main "$repo"
  git -C "$repo" remote add origin "https://github.com/$source.git"
  echo 'print("  up to date: fixture")' > "$repo/install.py"
  git -C "$repo" add install.py
  git -C "$repo" -c user.name=Test -c user.email=test@example.invalid commit -qm fixture
  git -C "$repo" update-ref refs/remotes/origin/main HEAD
done
cat > "$dir/test.yml" <<YAML
- hosts: localhost
  gather_facts: false
  connection: local
  vars:
    mirrors: "$base"
    skill_sources: "{{ (lookup('ansible.builtin.file', '$playbook') | from_yaml)[0].vars.skill_sources }}"
  tasks:
    - ansible.builtin.assert:
        that:
          - skill_sources == ['ponylang/llm-skills', 'SeanTAllen/agent-skills']
    - ansible.builtin.import_tasks: $dir/slot/skills.yml
YAML

run_play --check
grep -q 'changed=1 ' "$dir/log"
test ! -e "$base/agent-skills"
test "$(git -C "$base/claude" remote get-url origin)" = https://github.com/SeanTAllen/claude.git
run_play
test ! -e "$base/claude"
test "$(git -C "$base/agent-skills" remote get-url origin)" = https://github.com/SeanTAllen/agent-skills.git
run_play
grep -q 'changed=0 ' "$dir/log"
