from pathlib import Path
import hashlib
import json
import os
import pwd
import shlex
import shutil
import subprocess
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1] / "scripts/agent-slots"
MEERKAT = "agent-host-1"
SLOT = MEERKAT + "a"
X1 = "agent-host-2"
HOST = "agent-host-4"
A, B = HOST + "a", HOST + "b"


class Provision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = dict(HOME=tmp.name, PATH=f"{tmp.name}:{os.environ['PATH']}",
                        GIT_CONFIG_GLOBAL=str(self.home / ".gitconfig"),
                        GIT_CONFIG_NOSYSTEM="1", XDG_CONFIG_HOME=str(self.home / ".config"))
        self.known = self.home / ".ssh/known_hosts"
        self.known.parent.mkdir()
        vault = self.home / ".config/pony-agents/keys"
        vault.mkdir(parents=True)
        for name in ("github", "homelab"):
            path = vault / f"{name}.sops.json"
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", path],
                           check=True)
            Path(str(path) + ".pub").rename(vault / f"{name}.pub")
        self.key = (vault / "github.pub").read_text().split()[1]
        self.env["PIN"] = self.key
        self.hostkey = (vault / "homelab.pub").read_text().split()[1]
        self.known.write_text("".join(
            f"{h} ssh-ed25519 {self.hostkey if h == HOST else self.key}\n" for h in
            [A, HOST, "github.com", "pony-macos-air", "pony-windows",
             "pony-rpi4-32", "pony-rpi4-64", "perf-tester"]))
        self.host_keys = {}
        for host in (MEERKAT, X1):
            pair = self.home / host
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", pair], check=True)
            self.host_keys[host] = pair.with_suffix(".pub").read_text().split()[1]
            with self.known.open("a") as known:
                known.write(f"{host} ssh-ed25519 {self.host_keys[host]}\n")
        self.env["REAL_GIT"] = shutil.which("git")
        self.fake("git", r"""
            if [[ $1 == ls-remote && $2 == --exit-code ]]; then printf '%040d\trefs/heads/main\n' 1; exit; fi
            exec "$REAL_GIT" "$@"
        """)
        self.fake("hostname", 'echo "${PHYSICAL:-agent-host-4}"')
        self.fake("sudo", 'test -z "$DENY"; exec "$@"')
        self.fake("ssh", r"""
            printf 'Password: '
            printf '%s\n' "$@" > "$HOME/options"
            for option; do
                if [[ $option == -oUserKnownHostsFile=* ]]; then
                    cp "${option#*=}" "$HOME/host.pin"
                fi
            done
            bash -c "${!#}"
            if [[ -n $DUP ]]; then printf 'SLOT_KEY %s\r\n' "$PIN"; fi
        """)
        self.fake("incus", r"""
            echo "$4 $5" >> "$HOME/log"
            test "$INCUS_REMOTE" = local
            test "$1 $2 $3" = "--force-local --project default"
            shift 3
            case "$1" in
              profile) test "$*" = "profile device list default"; echo "$PROFILE_DEVICE" ;;
              list)
                test -z "$BAD_LIST"
                if [[ $5 == P ]]; then
                  if [[ $6 != "^$(cat "$HOME/target")$" ]]; then printf 'default\ndefault\n'; exit; fi
                  echo "${PROFILES:-default}"
                  exit
                fi
                if [[ $(hostname) == agent-host-4 ]]; then echo agent-host-4a; fi
                if [[ -f $HOME/new ]]; then cat "$HOME/new"; fi ;;
              launch)
                test "$*" = "launch images:debian/13/cloud ${LAUNCH:-agent-host-4b} -c security.privileged=false"
                echo "$3" > "$HOME/new" ;;
              config)
                if [[ $2 == get ]]; then
                  test "$4 $5" = "security.privileged --expanded"
                  echo "privilege $3" >> "$HOME/log"
                  test -z "$BAD_CONFIG"
                  echo "$PRIVILEGED"
                  exit
                fi
                test "$2" = device
                case "$3" in
                  list) test -z "$BAD_DEVICES"; if [[ -f $HOME/$4.kvm ]]; then echo kvm; fi ;;
                  add)
                    test -z "$BAD_ADD"
                    echo "$*" >> "$HOME/log"
                    printf '%s\n' "type=$6" "${@:7}" > "$HOME/$4.kvm" ;;
                  get) test "$5" = kvm; sed -n "s|^$6=||p" "$HOME/$4.kvm" ;;
                  *) exit 7 ;;
                esac ;;
              exec)
                if [[ -t 0 ]]; then echo "Incus inherited tty" >&2; exit 6; fi
                case "$5" in
                  cloud-init) test -z "$BAD_CLOUD"; echo "$2" > "$HOME/target" ;;
                  test)
                    test "$8" = /dev/kvm
                    case "$7" in
                      -e) test -z "$OCCUPIED" ;;
                      -L) test -z "$DANGLING" ;;
                      *) exit 9 ;;
                    esac ;;
                  /usr/sbin/runuser)
                    test "${*:6:7}" = "-u sean -- bash -eo pipefail -c"
                    echo probe >> "$HOME/log"
                    test -z "$BAD_PROBE" ;;
                  cat) echo "ssh-ed25519 ${NEW_PIN:-$PIN} guest" ;;
                  bash)
                    if [[ $6 == -c ]]; then
                      if [[ $7 == *'passwd -S sean'* ]]; then
                        echo guest-sudo >> "$HOME/log"
                        test -z "$BAD_SUDO"
                      else
                        echo packages >> "$HOME/log"
                        test -z "$BAD_PACKAGES"
                      fi
                    fi
                    test -z "$BAD_GUEST" ;;
                  *) exit 9 ;;
                esac ;;
              *) exit 8 ;;
            esac
        """)
        self.fake("sops", 'echo decrypt >> "$HOME/log"; cat "${!#}"')
        self.env.update(ANSIBLE_RUN_TAGS="skills", ANSIBLE_SKIP_TAGS="always",
                        ANSIBLE_INVENTORY_ENABLED="yaml", ANSIBLE_INVENTORY_UNPARSED_FAILED="False")
        self.fake("ansible-playbook", r"""
            test -z "$ANSIBLE_RUN_TAGS$ANSIBLE_SKIP_TAGS"
            test "$ANSIBLE_INVENTORY_ENABLED" = host_list
            test "$ANSIBLE_INVENTORY_UNPARSED_FAILED" = True
            [[ "$*" != *"skill_policy=repair"* && "$*" == *"--tags all"* ]]
            for option in $ANSIBLE_SSH_ARGS; do
                if [[ $option == -oUserKnownHostsFile=* ]]; then
                    cp "${option#*=}" "$HOME/guest.pin"
                fi
            done
            echo "play $2 ${!#}" >> "$HOME/log"
            printf '%s' "$ANSIBLE_SSH_ARGS" > "$HOME/ssh_args"
        """)

    def fake(self, tool, code):
        p = self.home / tool
        p.write_text("#!/usr/bin/env bash\nset -e\n" + code + "\n")
        p.chmod(0o755)

    def invoke(self, *args, ok=True, **env):
        (self.home / "guest.pin").unlink(missing_ok=True)
        log = self.home / "log"
        log.write_text("")
        p = subprocess.run([SCRIPTS / "provision", *args], env=self.env | env,
                           capture_output=True, text=True, timeout=15)
        self.assertEqual(p.returncode == 0, ok, p.stdout + p.stderr)
        self.assertNotIn("PRIVATE KEY", p.stdout + p.stderr)
        return log.read_text()

    def test_update_guest_selection_and_failures(self):
        guests = [SLOT, X1 + "a", X1 + "b", A, B]
        with self.known.open("a") as known:
            for guest in (SLOT, X1 + "b", B):
                known.write(f"{guest} ssh-ed25519 {self.key}\n")
        self.fake("git", r"""
            test "$1" = ls-remote
            test "$PWD" = /
            test "$GIT_CONFIG_GLOBAL" = /dev/null
            test "$GIT_CONFIG_NOSYSTEM" = 1
            test "$GIT_ALLOW_PROTOCOL" = https
            echo "$3" >> "$HOME/sources"
            if [[ $3 == */llm-skills.git ]]; then rev=1; else rev=2; fi
            printf '%040d\trefs/heads/main\n' "$rev"
        """)
        self.fake("ansible-playbook", r"""
            test -z "$ANSIBLE_RUN_TAGS$ANSIBLE_SKIP_TAGS"
            test "$ANSIBLE_INVENTORY_ENABLED" = host_list
            test "$ANSIBLE_INVENTORY_UNPARSED_FAILED" = True
            [[ "$*" == *"skill_policy=repair"* ]]
            slot=${2%,}
            echo "$slot" >> "$HOME/visited"
            for option in $ANSIBLE_SSH_ARGS; do
                if [[ $option == -oUserKnownHostsFile=* ]]; then
                    test "$(cat "${option#*=}")" = "$slot ssh-ed25519 $PIN"
                fi
            done
            [[ "$ANSIBLE_SSH_ARGS" == *-oUserKnownHostsFile=* ]]
            [[ "$ANSIBLE_SSH_ARGS" == *-oStrictHostKeyChecking=yes* ]]
            [[ "$ANSIBLE_SSH_ARGS" == *-oForwardAgent=no* && "$ANSIBLE_SSH_ARGS" == *-oBatchMode=yes* ]]
            [[ "$*" == *"--tags skills" ]]
            python3 - "$7" <<'PYTHON'
import json, sys
assert json.loads(sys.argv[1])["skill_revisions"] == {
    "ponylang/llm-skills": "1".zfill(40),
    "SeanTAllen/agent-skills": "2".zfill(40),
}
PYTHON
            if [[ $slot == agent-host-2b ]]; then exit 124; fi
            if [[ $slot == agent-host-4a ]]; then touch "${5#*=}/busy"; fi
            [[ $slot != agent-host-1a ]]
        """)
        command = SCRIPTS / "update-skills"
        for args in ([], [HOST], ["other"], [A, B]):
            result = subprocess.run([command, *args], env=self.env, capture_output=True)
            self.assertEqual(result.returncode, 2)
        sources = self.home / "sources"
        self.assertFalse(sources.exists())
        result = subprocess.run([command, "all"], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Retry when idle: agent-host-4a", result.stderr)
        self.assertIn("Failed guests: agent-host-1a, agent-host-2a, agent-host-2b", result.stderr)
        self.assertIn("agent-host-4b complete", result.stdout)
        self.assertEqual((self.home / "visited").read_text().splitlines(),
                         [name for name in guests if name != X1 + "a"])
        self.assertEqual(sources.read_text().splitlines(), [
            "https://github.com/ponylang/llm-skills.git",
            "https://github.com/SeanTAllen/agent-skills.git",
        ])
        self.assertFalse((self.home / "log").exists())
        self.fake("git", "echo invalid")
        (self.home / "visited").unlink()
        result = subprocess.run([command, A], env=self.env, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.home / "visited").exists())

    def test_require_both_skill_sources_in_order(self):
        scripts = self.home / "slot"
        shutil.copytree(SCRIPTS, scripts)
        path = scripts / "releases.json"
        release = json.loads(path.read_text())
        sources = release["skill_sources"]
        for wrong in (sources[1:], sources[::-1]):
            with self.subTest(sources=wrong):
                path.write_text(json.dumps(release | {"skill_sources": wrong}))
                result = subprocess.run([scripts / "update-skills", A], env=self.env,
                                        text=True, capture_output=True, timeout=5)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("Expected llm-skills followed by agent-skills", result.stderr)
                self.assertFalse((self.home / "log").exists())

    def test_fleet_requires_explicit_guest_mode(self):
        self.assertEqual(self.invoke("all", ok=False), "")
        self.assertIn(f"play {A},", self.invoke("--guest", "all", ok=False))
        with self.known.open("a") as known:
            for guest in (SLOT, X1 + "a", X1 + "b", B):
                known.write(f"{guest} ssh-ed25519 {self.key}\n")
        self.assertEqual(self.invoke("--check", "all").count(", --check"), 5)
        self.assertEqual(self.invoke("--guest", "all").count("play "), 5)
        self.assertFalse((self.home / "options").exists())

    def test_single_configured_target(self):
        for args in [(), ("*",), ("agent-host-1b",), ("agent-host-2c",),
                     ("agent-host-4c",), (A, B), (HOST,), ("",)]:
            with self.subTest(args=args):
                self.assertEqual(self.invoke(*args, ok=False), "")
        self.assertFalse((self.home / "options").exists())

    def test_meerkat_enrollment_and_repeat(self):
        self.check_enrollment(MEERKAT, SLOT)

    def test_x1_first_slot_enrollment_and_repeat(self):
        self.check_enrollment(X1, X1 + "a")

    def test_x1_second_slot_enrollment_and_repeat(self):
        self.check_enrollment(X1, X1 + "b")

    def check_enrollment(self, host, slot):
        self.env.update(PHYSICAL=host, LAUNCH=slot, INCUS_REMOTE="other")
        for mode in ("--guest", "--check"):
            self.assertEqual(self.invoke(slot, mode, ok=False), "")
        self.assertFalse((self.home / "options").exists())
        first = self.invoke(slot)
        self.assertIn("launch images:debian/13/cloud", first)
        self.assertIn("sean@" + host, (self.home / "options").read_text().splitlines())
        self.assertEqual((self.home / "host.pin").read_text(),
                         f"{host} ssh-ed25519 {self.host_keys[host]}\n")
        self.assertIn(f"play {slot},", first)
        pin = f"{slot} ssh-ed25519 {self.key}\n"
        self.assertEqual((self.home / "guest.pin").read_text(), pin)
        self.assertNotIn("launch", self.invoke(slot))
        self.assertEqual(self.known.read_text().count(f"{slot} ssh-ed25519 "), 1)
        (self.home / "options").unlink()
        for mode in ("--guest", "--check"):
            log = self.invoke(slot, mode)
            self.assertIn(f"play {slot},", log)
            self.assertEqual("--check" in log, mode == "--check")
            self.assertEqual((self.home / "guest.pin").read_text(), pin)
        self.assertFalse((self.home / "options").exists())
        (self.home / "new").unlink()
        missing = self.invoke(slot, ok=False)
        self.assertNotIn("launch", missing)
        self.assertNotIn("decrypt", missing)

    def test_host_rejects_crossed_slots_before_incus(self):
        for physical in (MEERKAT, X1, HOST):
            for slot in (SLOT, X1 + "a", X1 + "b", A, B):
                if physical == slot[:-1]:
                    continue
                with self.subTest(physical=physical, slot=slot):
                    self.assertEqual(self.invoke(slot, PHYSICAL=physical, ok=False), "")
                    self.assertIn("sean@" + slot[:-1],
                                  (self.home / "options").read_text().splitlines())

    def test_host_refuses_extra_slots(self):
        for host, slot in [(MEERKAT, "agent-host-1b"), (X1, "agent-host-2c")]:
            with self.subTest(slot=slot):
                result = subprocess.run(["bash", SCRIPTS / "host.sh", slot, "", "", "", ""],
                                        env=self.env | {"PHYSICAL": host}, capture_output=True)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(slot.encode(), result.stderr)
                self.assertIn(f"on {host}".encode(), result.stderr)
                self.assertFalse((self.home / "log").exists())

    def test_missing_host_or_original_guest_pin(self):
        self.known.write_text("".join(line for line in self.known.read_text().splitlines(True)
                                     if not line.startswith((MEERKAT + " ", X1 + " ", A + " "))))
        for slot in (SLOT, X1 + "a", X1 + "b", A):
            self.assertEqual(self.invoke(slot, ok=False), "")
        self.assertFalse((self.home / "options").exists())

    def test_resume_without_relaunch_and_pin_exact_slot(self):
        first = self.invoke(B, BAD_CLOUD="1", ok=False)
        self.assertIn("launch images:debian/13/cloud", first)
        self.assertNotIn("decrypt", first)
        for slot in (B, A):
            log = self.invoke(slot)
            self.assertNotIn("launch", log)
            self.assertIn(f"privilege {slot}\n", log)
            self.assertEqual((self.home / "host.pin").read_text(),
                             f"{HOST} ssh-ed25519 {self.hostkey}\n")
            self.assertEqual((self.home / "guest.pin").read_text(),
                             f"{slot} ssh-ed25519 {self.key}\n")
            self.assertIn(f"exec {slot}\n", log)
            self.assertIn(f"play {slot},", log)
            self.assertEqual(self.known.read_text().count(f"{slot} ssh-ed25519 "), 1)
        options = shlex.split((self.home / "ssh_args").read_text())
        result = subprocess.check_output(["ssh", "-G", *options, A], text=True,
                                         stderr=subprocess.DEVNULL)
        for line in ("controlmaster false", "forwardagent no", "stricthostkeychecking true",
                     "globalknownhostsfile /dev/null", "userknownhostsfile /dev/shm/"):
            self.assertIn(line, result)
        self.assertNotIn("controlpath ", result)

    def test_only_sudo_reads_the_controller_terminal(self):
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        self.fake("sudo", 'test -t 0; exec "$@"')
        result = subprocess.run([SCRIPTS / "provision", B], env=self.env,
                                stdin=slave, capture_output=True, timeout=15)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_fail_closed(self):
        before = self.known.read_bytes()
        for flag in ("DENY", "BAD_LIST", "BAD_GUEST", "DUP", "NEW_PIN"):
            with self.subTest(flag=flag):
                log = self.invoke(A, ok=False, **{flag: "bad"})
                self.assertNotIn("decrypt", log)
                self.assertNotIn("launch", log)
                self.assertEqual(self.known.read_bytes(), before)
        changed = self.invoke(A, ok=False, NEW_PIN=self.hostkey)
        self.assertNotIn("config device", changed)
        self.assertNotIn("packages", changed)
        self.assertNotIn("decrypt", changed)
        self.known.write_text(self.known.read_text().replace(HOST + " ", "missing "))
        self.assertEqual(self.invoke(B, ok=False), "")

    def test_requires_unprivileged_guest(self):
        for conflict in (dict(PRIVILEGED="true"), dict(PRIVILEGED="unknown"), dict(BAD_CONFIG="1")):
            with self.subTest(conflict=conflict):
                log = self.invoke(A, ok=False, **conflict)
                for step in ("packages", "config device add", "decrypt"):
                    self.assertNotIn(step, log)
        self.assertIn("packages", self.invoke(A, PRIVILEGED="false"))

    def test_kvm_device_per_slot(self):
        denied = self.invoke(B, ok=False, PROFILE_DEVICE="kvm")
        self.assertNotIn("launch", denied)
        for slot in (B, A):
            log = self.invoke(slot)
            self.assertIn(f"config device add {slot} kvm unix-char source=/dev/kvm "
                          "path=/dev/kvm uid=1000 mode=0600 required=false", log)
            repeat = self.invoke(slot)
            self.assertNotIn("config device add", repeat)
            self.assertIn("packages", repeat)

    def test_refuse_kvm_conflicts_before_packages(self):
        for flag in ("BAD_DEVICES", "OCCUPIED", "DANGLING"):
            with self.subTest(flag=flag):
                log = self.invoke(A, ok=False, **{flag: "1"})
                self.assertNotIn("packages", log)
                self.assertNotIn("decrypt", log)
        for conflict in (dict(PROFILES='"default\nother"'), dict(PROFILE_DEVICE="kvm")):
            with self.subTest(conflict=conflict):
                log = self.invoke(A, ok=False, **conflict)
                self.assertNotIn("config device add", log)
                self.assertNotIn("packages", log)
        for conflict in (dict(BAD_PACKAGES="1"), dict(BAD_ADD="1")):
            with self.subTest(conflict=conflict):
                log = self.invoke(A, ok=False, **conflict)
                self.assertNotIn("config device add", log)
                self.assertNotIn("probe", log)
                self.assertNotIn("decrypt", log)
        failed = self.invoke(A, ok=False, BAD_PROBE="1")
        self.assertNotIn("decrypt", failed)
        self.assertIn("probe", self.invoke(A))
        device = self.home / f"{A}.kvm"
        original = device.read_text()
        for setting in original.splitlines():
            with self.subTest(setting=setting):
                wrong = original.replace(setting, setting + "-other")
                device.write_text(wrong)
                log = self.invoke(A, ok=False)
                self.assertNotIn("packages", log)
                self.assertEqual(device.read_text(), wrong)

    def test_pinned_absent_guest_is_not_recreated(self):
        with self.known.open("a") as known:
            known.write(f"{B} ssh-ed25519 {self.key}\n")
        before = self.known.read_bytes()
        log = self.invoke(B, ok=False)
        self.assertNotIn("launch", log)
        self.assertNotIn("decrypt", log)
        self.assertEqual(self.known.read_bytes(), before)

    def test_preview_requires_pin_and_skips_bootstrap(self):
        self.assertEqual(self.invoke(B, "--check", ok=False), "")
        self.assertEqual(self.invoke(B, "--guest", ok=False), "")
        log = self.invoke(A, "--check")
        self.assertNotIn("exec", log)
        self.assertIn(f"play {A}, --check", log)
        guest = self.invoke(A, "--guest")
        self.assertIn(f"play {A}, ", guest)
        self.assertNotIn("exec", guest)
        self.assertFalse((self.home / "options").exists())

    def test_wrong_decrypted_identity_never_reaches_guest(self):
        vault = self.home / ".config/pony-agents/keys"
        (vault / "homelab.pub").write_bytes((vault / "github.pub").read_bytes())
        log = self.invoke(A, "--guest", ok=False)
        self.assertNotIn("play", log)

    def test_duplicate_and_admin_identities_never_reach_guest(self):
        vault = self.home / ".config/pony-agents/keys"
        scripts = self.home / "scripts/agent-slots"
        shutil.copytree(SCRIPTS, scripts)
        admin = self.home / "modules/agent-host/admin.pub"
        admin.parent.mkdir(parents=True)
        shutil.copyfile(vault / "github.pub", admin)
        for case in ("admin", "duplicate"):
            if case == "duplicate":
                shutil.copyfile(SCRIPTS.parents[1] / "modules/agent-host/admin.pub", admin)
                for ext in ("pub", "sops.json"):
                    shutil.copyfile(vault / f"github.{ext}", vault / f"homelab.{ext}")
            with self.subTest(case=case):
                result = subprocess.run([scripts / "provision", A, "--guest"],
                                        capture_output=True, env=self.env, timeout=15)
                self.assertNotEqual(result.returncode, 0)
                self.assertNotIn("play", (self.home / "log").read_text())

    def test_herdr_login_is_optional_and_distinct(self):
        scripts = self.home / "scripts/agent-slots"
        shutil.copytree(SCRIPTS, scripts)
        admin = self.home / "modules/agent-host/admin.pub"
        admin.parent.mkdir(parents=True)
        shutil.copyfile(SCRIPTS.parents[1] / "modules/agent-host/admin.pub", admin)
        self.fake("ansible-playbook", r"""
            for arg; do
                if [[ $arg == controller_dir=* ]]; then
                    cp "${arg#*=}/herdr.pub" "$HOME/staged"
                fi
            done
        """)
        login = scripts / "herdr.pub"
        staged = self.home / "staged"

        def new_key(name):
            pair = self.home / name
            subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", pair], check=True)
            return " ".join(pair.with_suffix(".pub").read_text().split()[:2])

        current, replacement = new_key("current"), new_key("replacement")
        login.write_text(f"{current}\n{replacement}\n")

        def run():
            return subprocess.run([scripts / "provision", A, "--guest"],
                                  capture_output=True, env=self.env, timeout=15)

        self.assertEqual(run().returncode, 0)
        self.assertEqual(staged.read_text().splitlines(),
                         [current + " sean-herdr", replacement + " sean-herdr"])
        staged.unlink()
        login.unlink()
        self.assertNotEqual(run().returncode, 0)
        vault = self.home / ".config/pony-agents/keys"
        for key in [admin, vault / "github.pub", vault / "homelab.pub"]:
            login.write_text(current + "\n" + " ".join(key.read_text().split()[:2]) + "\n")
            self.assertNotEqual(run().returncode, 0)
        for invalid in ("ssh-ed25519 invalid", "ssh-rsa invalid", current,
                        replacement + " comment", ""):
            login.write_text(f"{current}\n{invalid}\n")
            result = run()
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"herdr.pub:2", result.stderr)
            self.assertNotIn(current.encode(), result.stderr)
        self.assertFalse(staged.exists())
        login.write_text("")
        self.assertEqual(run().returncode, 0)
        self.assertEqual(staged.read_bytes(), b"")

    def test_git_preview_and_convergence(self):
        def settings(mode):
            return subprocess.check_output(["bash", SCRIPTS / "git-config.sh", mode],
                                           text=True, env=self.env, stderr=subprocess.PIPE)
        self.assertIn("changed", settings("check"))
        self.assertFalse((self.home / ".gitconfig").exists())
        settings("apply")
        config = (self.home / ".gitconfig").read_text()
        self.assertIn("Sean T. Allen", config)
        self.assertIn("sean@seantallen.com", config)
        self.assertIn("defaultBranch = main", config)
        self.assertEqual(settings("apply"), "")
        (self.home / "extra").write_text("[user]\nemail = other@example.com\n")
        with (self.home / ".gitconfig").open("a") as file:
            file.write("[include]\npath = extra\n")
        with self.assertRaises(subprocess.CalledProcessError):
            settings("check")

    def test_guest_workspace(self):
        source = self.home / "source"
        code = self.home / "code"
        scratch = self.home / "tmp"
        pony = code / "ponylang"
        compiler = pony / "ponyc"
        personal = code / "seantallen"
        env = dict(self.env, GIT_ALLOW_PROTOCOL="ssh", GIT_SSH_VARIANT="ssh",
                   GIT_SSH_COMMAND=str(self.home / "upload"))
        self.fake("upload", """
            echo "$*" >> "$HOME/requests"
            exec git-upload-pack "$HOME/source"
        """)

        def git(path, *args):
            return subprocess.check_output(["git", "-C", path, *args],
                                           env=env, text=True).strip()

        script = self.home / "workspace.sh"
        script.write_text((SCRIPTS / "workspace.sh").read_text().replace(
            "/usr/bin/zoxide", str(self.home / "zoxide")))
        marker = self.home / ".local/share/agent-sync/zoxide-seeded"
        marker.parent.mkdir(parents=True)

        def workspace(mode, ok=True):
            result = subprocess.run(["bash", script, mode], cwd=self.home,
                                    env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return result.stdout.splitlines() if ok else result.stderr

        source.mkdir()
        git(source, "init", "-q", "-b", "trunk")
        git(source, "config", "--global", "clone.defaultRemoteName", "upstream")
        requests = self.home / "requests"
        self.assertIn("changed", workspace("check"))
        for path in (scratch, code, requests):
            self.assertFalse(path.exists())

        code.symlink_to(source)
        for mode in ("check", "apply"):
            self.assertIn(str(code), workspace(mode, ok=False))
        self.assertFalse((source / "ponylang").exists())
        code.unlink()
        rewrite = "url.ssh://unexpected/.insteadOf"
        git(source, "config", "--global", rewrite, "git@github.com:")
        for mode in ("check", "apply"):
            self.assertIn("Unexpected Git URL rewrite", workspace(mode, ok=False))
        self.assertFalse(requests.exists())
        git(source, "config", "--global", "--unset", rewrite)
        self.assertIn("Expected HEAD to name a local commit", workspace("apply", ok=False))
        self.assertEqual(list(pony.iterdir()), [])
        (source / "example").write_text("initial")
        git(source, "add", "example")
        git(source, "-c", "user.name=Test", "-c", "user.email=test@example.org",
            "commit", "-qm", "initial")
        real_git = shutil.which("git")
        self.fake("git", f"""
            {shlex.quote(real_git)} "$@"
            if [[ $1 == clone ]]; then echo interrupted >&2; exit 1; fi
        """)
        self.assertIn("Could not clone git@github.com:ponylang/", workspace("apply", ok=False))
        self.assertEqual(list(pony.iterdir()), [])
        self.fake("git", f"""
            {shlex.quote(real_git)} "$@"
            if [[ $1 == clone ]]; then
                stage="${{!#}}"
                mkdir "${{stage%.clone.*}}"
            fi
        """)
        self.assertIn("Cannot install the checkout", workspace("apply", ok=False))
        conflict, = pony.iterdir()
        conflict.rmdir()
        (self.home / "git").unlink()
        self.assertIn("changed", workspace("apply"))
        self.assertTrue(scratch.is_dir())
        self.assertEqual(len(list(pony.iterdir())), 51)
        self.assertEqual(list(personal.iterdir()), [personal / "agent-skills"])
        for org, parent in (("ponylang", pony), ("SeanTAllen", personal)):
            for repo in parent.iterdir():
                self.assertEqual(git(repo, "remote", "get-url", "origin"),
                                 f"git@github.com:{org}/{repo.name}.git")
                self.assertEqual((repo / "example").read_text(), "initial")
        self.assertEqual(workspace("check"), [])
        self.fake("zoxide", 'echo "seed failed" >&2; exit 1')
        target = compiler / "absent"
        marker.symlink_to(target)
        for mode in ("check", "apply"):
            self.assertIn(str(marker), workspace(mode, ok=False))
            self.assertFalse(target.exists())
        marker.unlink()
        marker.mkdir()
        for mode in ("check", "apply"):
            self.assertIn(str(marker), workspace(mode, ok=False))
        marker.rmdir()
        self.assertEqual(workspace("check"), ["changed"])
        self.assertIn("seed failed", workspace("apply", ok=False))
        self.assertEqual(workspace("check"), ["changed"])
        self.fake("zoxide", """
            [[ $1 == add && $2 == -- ]]
            shift 2
            printf '%s\\n' "$@" >> "$HOME/seed"
        """)
        expected = [str(p) for p in (*pony.iterdir(), *personal.iterdir())]
        (pony / "unmanaged").mkdir()
        compiler.rename(self.home / "old-compiler")
        self.assertEqual(workspace("apply"), ["changed", "changed"])
        self.assertTrue(compiler.is_dir())
        seed = self.home / "seed"
        self.assertCountEqual(seed.read_text().splitlines(), expected)
        self.assertTrue(marker.is_file())
        seed.unlink()
        self.assertEqual(git(compiler, "branch", "--show-current"), "trunk")
        git(compiler, "switch", "-qc", "work")
        (compiler / "example").write_text("edited")
        (compiler / "untracked").touch()
        (scratch / "keep").touch()
        requests.unlink()
        for mode in ("check", "apply"):
            self.assertEqual(workspace(mode), [])
        self.assertFalse(requests.exists())
        self.assertFalse(seed.exists())
        skills = pony / "llm-skills"
        saved = self.home / "saved"
        metadata = skills / ".git"
        metadata.rename(saved)
        metadata.symlink_to(saved)
        for mode in ("check", "apply"):
            self.assertIn(str(skills), workspace(mode, ok=False))
            self.assertTrue(metadata.is_symlink())
        metadata.unlink()
        saved.rename(metadata)
        skills.rename(saved)
        for target in (saved, self.home / "absent"):
            skills.symlink_to(target)
            for mode in ("check", "apply"):
                self.assertIn(str(skills), workspace(mode, ok=False))
                self.assertTrue(skills.is_symlink())
            skills.unlink()
        skills.touch()
        self.assertIn(str(skills), workspace("check", ok=False))
        skills.unlink()
        self.assertIn("changed", workspace("check"))
        self.assertFalse(skills.exists())
        self.assertIn("changed", workspace("apply"))
        self.assertEqual(len(requests.read_text().splitlines()), 1)
        self.assertTrue((skills / "example").is_file())
        self.assertEqual(git(compiler, "branch", "--show-current"), "work")
        self.assertEqual((compiler / "example").read_text(), "edited")
        self.assertTrue((compiler / "untracked").exists())
        self.assertTrue((scratch / "keep").exists())
        scratch.rename(self.home / "old-tmp")
        self.assertIn("changed", workspace("apply"))
        self.assertTrue(scratch.is_dir())
        self.assertEqual(len(requests.read_text().splitlines()), 1)
        git(compiler, "config", "core.worktree", str(source))
        self.assertIn(f"Expected a standalone Git checkout at {compiler}",
                      workspace("apply", ok=False))
        git(compiler, "config", "--unset", "core.worktree")
        git(compiler, "config", "core.bare", "true")
        self.assertIn(str(compiler), workspace("check", ok=False))
        git(compiler, "config", "core.bare", "false")
        git(compiler, "config", rewrite, "git@github.com:")
        self.assertIn(str(compiler), workspace("check", ok=False))
        git(compiler, "config", "--unset", rewrite)
        git(compiler, "symbolic-ref", "HEAD", "refs/heads/unborn")
        self.assertIn(str(compiler), workspace("apply", ok=False))
        git(compiler, "config", "remote.origin.promisor", "true")
        (compiler / ".git/refs/heads/unborn").write_text("1" * 40 + "\n")
        self.assertIn(str(compiler), workspace("check", ok=False))
        self.assertEqual(len(requests.read_text().splitlines()), 1)
        git(compiler, "symbolic-ref", "HEAD", "refs/heads/work")
        url = "git@github.com:ponylang/ponyc.git"
        git(compiler, "remote", "set-url", "origin", "wrong")
        for mode in ("check", "apply"):
            error = workspace(mode, ok=False)
            self.assertIn(f"Expected origin {url} at {compiler}", error)
            self.assertNotIn("wrong", error)
        self.assertEqual(git(compiler, "remote", "get-url", "origin"), "wrong")
        git(compiler, "config", f"url.{url}.insteadOf", "wrong")
        self.assertEqual(git(compiler, "remote", "get-url", "origin"), url)
        for mode in ("check", "apply"):
            self.assertIn(str(compiler), workspace(mode, ok=False))
        self.assertEqual(git(compiler, "config", "remote.origin.url"), "wrong")

    def test_guest_identity_before_secrets(self):
        self.fake("hostname", "echo agent-host-4b")
        self.fake("systemd-detect-virt", "echo lxc")
        self.fake("id", 'if [[ $1 == -u ]]; then echo 1000; else echo sean; fi')
        self.fake("tailscale", """if [[ $1 == status ]]; then
          echo "{\\"BackendState\\":\\"Running\\",\\"Self\\":{\\"DNSName\\":\\"$NODE.example.\\",\\"Tags\\":[\\"$TAG\\"]}}"
        else echo "{\\"RunSSH\\":$RUN}"; fi""")
        body = (SCRIPTS / "verify.sh").read_text().replace(
            "source /etc/os-release", "ID=debian; VERSION_ID=13")
        for slot, node, tag, run, ok in [(B, B, "tag:pony-agent", "false", True),
                                   (A, B, "tag:pony-agent", "false", False),
                                   (B, A, "tag:pony-agent", "false", False),
                                   (B, B, "tag:pony-agent", "true", False),
                                   (B, B, "tag:wrong", "false", False)]:
            p = subprocess.run(["bash", "-c", body, "bash", slot], capture_output=True,
                               env=self.env | dict(HOME="/home/sean", NODE=node, TAG=tag, RUN=run))
            self.assertEqual(p.returncode == 0, ok, p.stderr)

    def test_skills_install_once_and_reject_dirty_mirrors(self):
        base = self.home / ".local/share/agent-sync"
        repos = ("ponylang/llm-skills", "SeanTAllen/agent-skills")
        for source in repos:
            repo = base / Path(source).name
            repo.mkdir(parents=True)
            (repo / "install.py").write_text("""
import pathlib, sys
name = pathlib.Path.cwd().name
args = ['--claude', '--codex', '--antigravity']
if name == 'agent-skills':
    args += ['--profile', 'pony']
log = pathlib.Path.home() / (name + '.log')
if '--dry-run' in sys.argv:
    print("DRY RUN (no changes will be made)")
    assert sys.argv[1:] == ['--dry-run', *args]
    if (log.parent / (name + '.edited')).exists():
        print((log.parent / (name + '.edited')).read_text())
    else:
        print('  up to date: x' if log.exists() else '  copy: x')
else:
    assert sys.argv[1:] == args
    (log.parent / (name + '.edited')).unlink(missing_ok=True)
    with log.open('a') as output:
        output.write('installed')
""")
            for command in [
                ["init", "-q", "-b", "main"],
                ["remote", "add", "origin", f"https://github.com/{source}.git"],
                ["add", "install.py"],
                ["-c", "user.name=Test", "-c", "user.email=t@example.invalid",
                 "commit", "-qm", "fixture"],
                ["update-ref", "refs/remotes/origin/main", "HEAD"],
            ]:
                subprocess.run(["git", *command], check=True, cwd=repo, env=self.env)
        self.fake("git", r"""
            if [[ $3 == fetch ]]; then
                exec "$REAL_GIT" -C "$2" fetch -q . main
            fi
            exec "$REAL_GIT" "$@"
        """)
        specs = [source + "=" + subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=base / Path(source).name,
            env=self.env, text=True).strip() for source in repos]

        def run(mode):
            return subprocess.run(["bash", SCRIPTS / "skills.sh", mode,
                                   "repair", specs[-1].split("=")[1], *specs], env=self.env,
                                  text=True, capture_output=True)
        preview = run("check")
        self.assertEqual(preview.returncode, 0, preview.stderr)
        self.assertIn("changed", preview.stdout)
        for name in ("llm-skills", "agent-skills"):
            self.assertFalse((self.home / f"{name}.log").exists())
            dirty = base / name / "other"
            dirty.touch()
            self.assertNotEqual(run("update").returncode, 0)
            dirty.unlink()
        absent = base / "llm-skills"
        absent.rename(base / "offline")
        self.assertEqual(run("check").returncode, 0)
        dirty.touch()
        self.assertNotEqual(run("check").returncode, 0)
        dirty.unlink()
        (base / "offline").rename(absent)
        first = run("update")
        self.assertEqual(first.returncode, 0, first.stderr)
        second = run("update")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertNotIn("changed", second.stdout)
        for name, message in (("llm-skills", "Claude Code: skip (blocked skills directory): x"),
                              ("agent-skills", "  skip (existing path): x")):
            edited = self.home / f"{name}.edited"
            edited.write_text(message)
            for mode in ("check", "update"):
                with self.subTest(message=message, mode=mode):
                    self.assertNotEqual(run(mode).returncode, 0)
                    self.assertEqual(edited.read_text(), message)
            edited.unlink()
            self.assertEqual((self.home / f"{name}.log").read_text(), "installed")

        edited = self.home / "agent-skills.edited"
        for message in ("  replace settings: x", "  replace managed preferences: x"):
            with self.subTest(message=message):
                edited.write_text(message)
                preview = run("check")
                self.assertEqual(preview.returncode, 0, preview.stderr)
                self.assertIn("changed", preview.stdout.splitlines())
                self.assertEqual(edited.read_text(), message)
                applied = run("update")
                self.assertEqual(applied.returncode, 0, applied.stderr)
                self.assertIn("changed", applied.stdout.splitlines())
                self.assertFalse(edited.exists())
                repeat = run("update")
                self.assertEqual(repeat.returncode, 0, repeat.stderr)
                self.assertNotIn("changed", repeat.stdout.splitlines())

    def test_revoked_key_stops_provisioning(self):
        with self.known.open("a") as known:
            known.write(f"@revoked * ssh-ed25519 {self.key}\n")
        self.assertEqual(self.invoke(A, ok=False), "")
        self.assertFalse((self.home / "options").exists())

    def test_managed_destinations_keep_fixed_pins(self):
        for name in ("github.com", "pony-macos-air", "pony-windows", "pony-rpi4-32",
                     "pony-rpi4-64", "perf-tester"):
            with self.subTest(name=name):
                options = subprocess.check_output(
                    ["ssh", "-G", "-F", SCRIPTS / "ssh_config", name],
                    stderr=subprocess.DEVNULL, text=True)
                key = "github" if name == "github.com" else "homelab"
                self.assertRegex(options, rf"(?m)^identityfile [^ ]*/\.ssh/pony-agent-{key}$")
                self.assertIn("identitiesonly yes", options)
                user = pwd.getpwuid(os.getuid()).pw_name
                if name == "github.com":
                    user = "git"
                elif name.startswith("pony-rpi"):
                    user = "pi"
                self.assertIn(f"user {user}\n", options)
                self.assertIn("updatehostkeys false", options)
                self.assertIn("stricthostkeychecking true", options)
                self.assertRegex(options, r"(?m)^userknownhostsfile [^ ]*/\.ssh/pony-agent-known_hosts$")

    def tool_paths(self):
        programs = ("codex", "codex-code-mode-host", "agy", "claude", "actionlint", "gitleaks")
        for base, tools in ((".local/bin", programs),
                            (".local/codex-resources", ("bwrap",)),
                            (".local/share/ponyup/bin", ("ponyup", "ponyc", "corral"))):
            folder = self.home / base
            folder.mkdir(parents=True, exist_ok=True)
            for name in tools:
                yield folder / name

    def test_tools_preserve_unexpected_files(self):
        tools = SCRIPTS / "tools.sh"
        self.fake("curl", 'echo download > "$HOME/fetch"; exit 1')
        for path in self.tool_paths():
            path.write_text("preserve")
            for mode in ("check", "apply"):
                p = subprocess.run(["bash", tools, mode], env=self.env, capture_output=True)
                self.assertNotEqual(p.returncode, 0)
                self.assertFalse((self.home / "fetch").exists())
                self.assertEqual(path.read_text(), "preserve")
            path.unlink()

    def test_tools_reject_bad_download_and_skip_installed(self):
        tools = SCRIPTS / "tools.sh"
        self.fake("curl", 'echo bad > "${!#}"; echo download >> "$HOME/fetch"')
        p = subprocess.run(["bash", tools, "apply"], env=self.env, capture_output=True)
        self.assertNotEqual(p.returncode, 0)
        self.assertIn(b"checksum", p.stderr)
        self.assertFalse((self.home / ".local/bin/codex").exists())
        for path in self.tool_paths():
            path.symlink_to("/bin/true")
        self.assertNotIn(b"changed", subprocess.check_output(["bash", tools, "apply"], env=self.env))
        self.assertEqual((self.home / "fetch").read_text(), "download\n")

    def test_claude_native_launcher(self):
        local = self.home / ".local"
        cli = local / "bin/claude"
        target = local / "share/claude/versions/2.1.354"
        for path in self.tool_paths():
            if path != cli:
                path.symlink_to("/bin/true")
        legacy = b"#!/bin/sh\n# legacy\n"
        native = b"#!/bin/sh\n# native\n"
        script = (SCRIPTS / "tools.sh").read_text()
        script = script.replace("b76dfbed1b73751a5485bb8d44ea15325854909ac82010a77143b6210c220d06",
                                hashlib.sha256(legacy).hexdigest())
        script = script.replace("90de4f327e39b750d9592f5c5254b398f43b5dbc6faa91dc688b7006966ed7e5",
                                hashlib.sha256(native).hexdigest())
        fetch = self.home / "fetch"
        self.fake("curl", r"""
            [[ $* == *claude-code-releases/*/linux-x64/claude* ]]
            echo fetched >> "$HOME/fetch"
            cp "$HOME/release" "${!#}"
        """)

        def run(mode="apply", ok=True):
            result = subprocess.run(["bash", "-c", script, "bash", mode],
                                    env=self.env, capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return result.stdout.splitlines()

        self.assertIn("changed", run("check"))
        self.assertFalse(target.parent.exists())
        self.assertFalse(fetch.exists())
        release = self.home / "release"
        release.write_bytes(native)
        self.assertIn("changed", run())
        self.assertEqual(cli.readlink(), target)
        self.assertEqual(target.read_bytes(), native)
        self.assertTrue(os.access(cli, os.X_OK))
        cli.unlink()
        cli.write_bytes(legacy)
        cli.chmod(0o755)
        self.assertIn("changed", run("check"))
        self.assertFalse(cli.is_symlink())
        self.assertIn("changed", run())
        self.assertEqual(cli.readlink(), target)
        self.assertNotIn("changed", run())
        cli.unlink()
        self.fake(cli, "exit 0")
        self.assertNotIn("changed", run())
        self.assertFalse(cli.is_symlink())
        self.assertEqual(fetch.read_text(), "fetched\n")

        shutil.copyfile(shutil.which("bash"), cli)
        cli.chmod(0o111)
        self.assertNotIn("changed", run())
        self.assertFalse(cli.is_symlink())
        cli.chmod(0o755)
        cli.write_bytes(legacy)
        target.write_bytes(b"unrecognized")
        for mode in ("check", "apply"):
            run(mode, ok=False)
        self.assertEqual(target.read_bytes(), b"unrecognized")
        target.unlink()
        release.chmod(0o755)
        target.symlink_to(release)
        for mode in ("check", "apply"):
            run(mode, ok=False)
            self.assertEqual(target.readlink(), release)
        target.unlink()
        target.parent.rmdir()
        target.parent.symlink_to(self.home)
        run(ok=False)
        target.parent.unlink()
        release.write_bytes(b"wrong")
        run(ok=False)
        self.assertFalse(target.exists())
        self.assertFalse(cli.is_symlink())
        self.assertEqual(cli.read_bytes(), legacy)

        self.fake("sha256sum", 'exit 1')
        run("check", ok=False)
        (self.home / "sha256sum").unlink()
        backup = self.home / "legacy"
        cli.rename(backup)
        cli.symlink_to(backup)
        self.assertNotIn("changed", run())
        self.assertEqual(cli.readlink(), backup)
        cli.unlink()
        backup.rename(cli)

        # A failed actionlint download must leave Claude intact.
        (local / "bin/actionlint").unlink()
        self.fake("curl", r"""
            if [[ $* == *actionlint* ]]; then echo bad > "${!#}"; exit; fi
            cp "$HOME/release" "${!#}"
        """)
        release.write_bytes(native)
        run(ok=False)
        self.assertEqual(cli.readlink(), target)
        self.assertEqual(target.read_bytes(), native)

        (local / "bin/actionlint").symlink_to("/bin/true")
        target.unlink()
        cli.unlink()
        cli.write_bytes(legacy)
        cli.chmod(0o755)
        self.fake("curl", r"""
            [[ $* == *claude-code-releases/*/linux-x64/claude* ]]
            echo custom > "$HOME/.local/bin/claude"
            cp "$HOME/release" "${!#}"
        """)
        run(ok=False)
        self.assertFalse(cli.is_symlink())
        self.assertEqual(cli.read_text(), "custom\n")
        self.assertEqual(target.read_bytes(), native)

    def test_codex_runtime(self):
        local = self.home / ".local"
        cli = local / "bin/codex"
        host = local / "bin/codex-code-mode-host"
        sandbox = local / "codex-resources/bwrap"
        package = self.home / "package"
        for path in self.tool_paths():
            if path in (cli, host, sandbox):
                member = package / path.relative_to(local)
                member.parent.mkdir(parents=True, exist_ok=True)
                self.fake(member, f'test "${{0##*/}}" = "{path.name}"\n' + r"""
                    echo "${0##*/} $*" >> "$HOME/versions"
                    test "${0##*/}" != "$BROKEN"
                """)
            else:
                path.symlink_to("/bin/true")
        subprocess.run(["tar", "czf", self.home / "package.tar.gz", "bin", "codex-resources"],
                       cwd=package, check=True)
        self.fake("curl", r"""
            echo "$*" >> "$HOME/fetch"
            [[ $* == *openai/codex/releases/*/codex-package-x86_64-unknown-linux-musl.tar.gz* ]]
            cp "$HOME/package.tar.gz" "${!#}"
        """)
        self.fake("sha256sum", r"""
            test "$1" = --check
            read -r digest path
            test "${#digest}" = 64
            test -z "$CORRUPT"
        """)

        def run(mode="apply", ok=True, **env):
            result = subprocess.run(["bash", SCRIPTS / "tools.sh", mode], env=self.env | env,
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return result.stdout.splitlines()

        fetch = self.home / "fetch"
        sandbox.parent.rmdir()
        self.assertIn("changed", run("check"))
        self.assertFalse(sandbox.parent.exists())
        self.assertFalse(fetch.exists())
        self.assertFalse(cli.exists())
        run(ok=False, CORRUPT="yes")
        for path in (cli, host, sandbox):
            self.assertFalse(path.exists())
        self.assertIn("changed", run())
        versions = (self.home / "versions").read_text().splitlines()
        for command in ("codex --version", "codex-code-mode-host --help", "bwrap --version"):
            self.assertIn(command, versions)
        fetch.unlink()
        for mode in ("check", "apply"):
            self.assertNotIn("changed", run(mode))
        run(ok=False, BROKEN=host.name)
        run(ok=False, BROKEN=sandbox.name)
        self.assertFalse(fetch.exists())

        original = cli.stat().st_ino
        for missing in ((host, sandbox), (host,), (sandbox,)):
            for path in missing:
                path.unlink()
            self.assertIn("changed", run("check"))
            self.assertFalse(fetch.exists())
            for path in missing:
                self.assertFalse(path.exists())
            self.assertIn("changed", run())
            self.assertEqual(cli.stat().st_ino, original)
            for path in missing:
                self.assertTrue(os.access(path, os.X_OK))
            fetch.unlink()

        cli.unlink()
        host.unlink()
        sandbox.unlink()
        self.fake(cli, "exit 0")
        before = cli.read_bytes()
        run(ok=False)
        self.assertEqual(cli.read_bytes(), before)
        self.assertFalse(host.exists())
        self.assertFalse(sandbox.exists())
        shutil.copyfile(package / "bin/codex", cli)
        self.fake(sandbox, "exit 0")
        run(ok=False)
        self.assertFalse(host.exists())

    def test_codex_rejects_unsafe_layouts_before_download(self):
        local = self.home / ".local"
        cli = local / "bin/codex"
        host = local / "bin/codex-code-mode-host"
        sandbox = local / "codex-resources/bwrap"
        cli.parent.mkdir(parents=True)
        sandbox.parent.mkdir()
        self.fake("curl", 'touch "$HOME/fetch"; exit 1')
        self.fake("binary", "exit 0")

        def reject(path):
            for mode in ("check", "apply"):
                result = subprocess.run(["bash", SCRIPTS / "tools.sh", mode], env=self.env,
                                        capture_output=True, text=True, timeout=5)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(str(path), result.stderr)
                self.assertFalse((self.home / "fetch").exists())

        for helper in (host, sandbox):
            self.fake(helper, "exit 0")
            reject(helper)
            helper.unlink()
        cli.symlink_to(self.home / "binary")
        reject(cli)
        self.assertTrue(cli.is_symlink())
        cli.unlink()
        self.fake(cli, "exit 0")
        for helper in (host, sandbox):
            helper.symlink_to(self.home / "binary")
            reject(helper)
            self.assertTrue(helper.is_symlink())
            helper.unlink()
        moved = cli.parent.rename(self.home / "other")
        cli.parent.symlink_to(moved)
        reject(cli.parent)
        self.assertEqual(list(moved.iterdir()), [moved / "codex"])
        self.assertEqual(cli.read_bytes(), (self.home / "binary").read_bytes())
        cli.parent.unlink()
        moved.rename(cli.parent)
        sandbox.parent.rmdir()
        sandbox.parent.touch()
        reject(sandbox.parent)
        sandbox.parent.unlink()
        sandbox.parent.symlink_to(self.home)
        reject(sandbox.parent)
        self.assertFalse((self.home / "bwrap").exists())

    def test_linter_downloads(self):
        tools = SCRIPTS / "tools.sh"
        for path in self.tool_paths():
            if path.name not in ("actionlint", "gitleaks"):
                path.symlink_to("/bin/true")
        self.fake("curl", r"""
            echo "$*" >> "$HOME/fetch"
            case "$*" in
              *rhysd/actionlint/*linux_amd64.tar.gz*) echo actionlint > "${!#}" ;;
              *gitleaks/gitleaks/*linux_x64.tar.gz*) echo gitleaks > "${!#}" ;;
              *) exit 1 ;;
            esac
        """)
        self.fake("sha256sum", r"""
            read -r digest path
            test "${#digest}" = 64
            test "$(cat "$path")" != "$CORRUPT"
        """)
        self.fake("tar", r"""
            test "$1 $3" = "xzf -C"
            test "$(cat "$2")" = "$5"
            cp "$HOME/binary" "$4/$5"
        """)
        self.fake("binary", r"""
            echo "${0##*/} $*" >> "$HOME/versions"
            if [[ $1 == git ]]; then test -z "$OLD_GITLEAKS"; fi
        """)

        def run(mode="apply", ok=True, **env):
            p = subprocess.run(["bash", tools, mode], env=self.env | env,
                               capture_output=True, text=True, timeout=5)
            self.assertEqual(p.returncode == 0, ok, p.stderr)
            return p.stdout.splitlines()

        self.assertIn("changed", run("check"))
        fetch = self.home / "fetch"
        self.assertFalse(fetch.exists())
        for name in ("actionlint", "gitleaks"):
            run(ok=False, CORRUPT=name)
            self.assertFalse((self.home / ".local/bin" / name).exists())
        self.assertIn("changed", run())
        versions = (self.home / "versions").read_text().splitlines()
        for command in ("actionlint -version", "gitleaks version", "gitleaks git --help"):
            self.assertIn(command, versions)
        downloads = fetch.read_text()
        for mode in ("check", "apply"):
            self.assertNotIn("changed", run(mode))
        run(ok=False, OLD_GITLEAKS="1")
        self.assertEqual(fetch.read_text(), downloads)

    def test_corral_install_and_retry(self):
        local = self.home / ".local/bin"
        pony = self.home / ".local/share/ponyup/bin"
        for path in self.tool_paths():
            if path.parent != pony:
                path.symlink_to("/bin/true")
        for tool in ("ponyup", "corral"):
            (local / tool).symlink_to("/bin/false")
        (pony / "ponyc").symlink_to("/bin/true")
        self.fake(str(pony / "ponyup"), r"""
            test "$2 $3 $4" = "corral release 0.9.2"
            dest="$HOME/.local/share/ponyup/corral-release-0.9.2-x86_64-linux/bin"
            link="$HOME/.local/share/ponyup/bin/corral"
            echo "$1" >> "$HOME/installs"
            case "$1" in
              update)
                if [[ -n $BAD_UPDATE ]]; then
                  ln -s "$HOME/binary" "$link"
                  exit 1
                fi
                if [[ -f $dest/corral ]]; then exit 0; fi
                mkdir -p "$dest"
                cp "$HOME/binary" "$dest/corral" ;;
              select) test -x "$dest/corral" ;;
              *) exit 1 ;;
            esac
            ln -s "$dest/corral" "$link"
        """)
        self.fake("binary", r"""
            test "$1" = version
            echo run >> "$HOME/runs"
            test -z "$BAD_VERSION"
            echo "version: ${VERSION:-0.9.2}"
        """)
        self.fake("sha256sum", r"""
            test "$1" = --check
            read -r digest path
            test "$digest" = 08f15182b28ff8267c5b8b184e2eb8fc5141099882373978902cf87c375caa2c
            test "$path" = "$HOME/.local/share/ponyup/bin/corral"
            test -z "$CORRUPT"
        """)

        def run(mode, ok=True, **env):
            result = subprocess.run(["bash", SCRIPTS / "tools.sh", mode], env=self.env | env,
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return result.stdout.splitlines()

        installs = self.home / "installs"
        runs = self.home / "runs"
        selected = pony / "corral"
        for mode in ("check", "apply"):
            run(mode, ok=False)
            self.assertEqual((local / "corral").readlink(), Path("/bin/false"))
        shadow = local / "corral"
        shadow.unlink()
        shadow.symlink_to(pony.parent / "corral-release-0.9.2-x86_64-linux/bin/corral")
        run("apply", ok=False)
        self.assertTrue(shadow.is_symlink())
        shadow.unlink()
        shadow.mkdir()
        self.assertIn("changed", run("check"))
        self.assertFalse(installs.exists())
        run("apply", ok=False, BAD_UPDATE="1")
        self.assertFalse(selected.is_symlink())
        selected.symlink_to(self.home / "binary")
        self.assertIn("changed", run("check"))
        self.assertEqual(selected.readlink(), self.home / "binary")
        self.assertFalse(runs.exists())
        for _ in range(2):
            run("apply", ok=False)
            self.assertFalse(runs.exists())
            self.assertTrue(selected.is_file())
        selected.unlink()
        run("apply", ok=False, CORRUPT="1")
        self.assertFalse(selected.is_symlink())
        self.assertIn("changed", run("check"))
        self.assertFalse(runs.exists())
        run("apply", ok=False, VERSION="0.9.1")
        self.assertFalse(selected.is_symlink())
        self.assertIn("changed", run("apply"))
        self.assertNotIn("changed", run("check"))
        self.assertNotIn("changed", run("apply"))
        run("apply", ok=False, CORRUPT="1")
        self.assertEqual(runs.read_text().splitlines(), ["run"] * 3)
        self.assertTrue(selected.is_file())
        selected.unlink()
        selected.symlink_to(self.home / "binary")
        self.assertNotIn("changed", run("apply", VERSION="0.9.1", CORRUPT="1"))
        self.assertEqual(runs.read_text().splitlines(), ["run"] * 4)
        run("apply", ok=False, BAD_VERSION="1")
        self.assertEqual(selected.readlink(), self.home / "binary")
        self.assertEqual(installs.read_text().splitlines(),
                         ["update", "update", "update", "select", "update", "select"])

    def test_bootstrap_access_and_vm_probe(self):
        script = (SCRIPTS / "host.sh").read_text()
        script = script.replace("/home/sean/.ssh/authorized_keys", '"$HOME/authorized_keys"')
        script = script.replace(". /etc/os-release", "ID=debian; VERSION_ID=13")
        script = script.replace("/proc/self/uid_map", '"$HOME/uid_map"')
        self.fake("hostname", 'echo "${GUEST:-agent-host-4}"')
        self.fake("id", 'echo 1000')
        self.fake("systemd-detect-virt", "echo lxc")
        self.fake("systemctl", "exit 0")
        self.fake("incus", r"""
            test "$INCUS_REMOTE" = local
            test "$1 $2 $3" = "--force-local --project default"
            shift 3
            case "$1" in
              list) if [[ $5 == P ]]; then test "$6" = "^agent-host-4a$"; echo default; else echo agent-host-4a; fi ;;
              profile) exit 0 ;;
              config) if [[ $2 == get ]]; then echo false; elif [[ $3 == add ]]; then echo added; else test "$3" = list; fi ;;
              exec)
                case "$5" in
                  cloud-init|test) exit 0 ;;
                  /usr/sbin/runuser) shift 5; exec runuser "$@" ;;
                  cat) echo "ssh-ed25519 $PIN" ;;
                  bash) export GUEST=$2; shift 4; exec "$@" ;;
                  *) exit 9 ;;
                esac ;;
              *) exit 8 ;;
            esac
        """)
        self.fake("runuser", r"""
            test "$1 $2 $3" = "-u sean --"
            shift 3
            export PROBE_USER=sean
            exec "$@"
        """)

        self.fake("docker", r"""
            test "$PROBE_USER" = sean
            test "$1 $2" = "--host unix:///var/run/docker.sock"
            case "$3" in
              info)
                test "$4" = --format
                test "$5" = "{{.Name}} {{.Driver}}"
                test -z "$NO_SOCKET"
                echo "${ENGINE:-agent-host-4a overlay2}" ;;
              buildx) test "$4" = version; test -z "$NO_BUILDX" ;;
              *) exit 1 ;;
            esac
        """)
        for tool in ("qemu-img", "expect", "xz", "bsdtar", "bunzip2", "rsync", "scp",
                     "curl", "genisoimage", "cloud-localds", "pnmtopng", "pgrep", "pkill", "ss"):
            self.fake(tool, "exit 1")
        self.fake("stat", r"""
            test "$*" = "-c %u:%a /dev/null"
            echo "${NODE_MODE:-1000:600}"
        """)
        self.env["TEST_PYTHON"] = shutil.which("python3")
        self.fake("python3", r"""
            test "$1 $2" = "-I -c"
            exec "$TEST_PYTHON" -I - "$3" <<'PYTHON'
import fcntl, os, sys

def ioctl(fd, request):
    assert request == 0xAE00
    assert os.path.samestat(os.fstat(fd), os.stat("/dev/null"))
    assert fcntl.fcntl(fd, fcntl.F_GETFL) & os.O_ACCMODE == os.O_RDWR
    return int(os.environ.get("KVM_API", "12"))

fcntl.ioctl = ioctl
exec(sys.argv[1])
PYTHON
        """)
        for vm in ("qemu-system-x86_64", "qemu-system-i386"):
            self.fake(vm, r"""
                test "$PROBE_USER" = sean
                test "$*" = "-accel kvm -S -nodefaults -display none -monitor stdio"
                read -r command
                test "$command" = quit
                echo "${0##*/}" >> "$HOME/probes"
                test "$FAIL_VM" != "${0##*/}"
            """)

        def run(source, ok=True, packages="echo packages", **env):
            result = subprocess.run(["bash", "-c", source, "bash", A, self.key,
                                     packages, self.key, "echo guest-sudo"], env=self.env | env,
                                    text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return result

        script = script.replace("/dev/kvm", "/dev/null")
        mapping = self.home / "uid_map"
        mapping.write_text("0 1000000 1000000000\n")
        keys = self.home / "authorized_keys"
        for prefix in ("# ", "ssh-ed25519 other "):
            keys.write_text(f"{prefix}ssh-ed25519 {self.key} admin\n")
            rejected = run(script, ok=False)
            self.assertNotIn("packages", rejected.stdout)
            self.assertNotIn("added", rejected.stdout)
        keys.write_text(f"ssh-ed25519 {self.key} admin\n")
        mapping.write_text("0 0 4294967295\n")
        self.assertNotIn("packages", run(script, ok=False).stdout)
        mapping.write_text("0 1000000 1000000000\n")
        self.assertNotIn("added", run(script, ok=False, packages="exit 1").stdout)
        missing = run(script.replace("pnmtopng", "absent-vm-tool"), ok=False)
        self.assertIn("Missing VM tool: absent-vm-tool", missing.stderr)
        wrong = run(script.replace("-c /dev/null", "-c " + str(keys)), ok=False)
        self.assertIn("owned by UID 1000", wrong.stderr)
        self.assertFalse((self.home / "probes").exists())
        for invalid in (dict(NODE_MODE="1000:666"), dict(NODE_MODE="0:600"),
                        dict(KVM_API="11"), dict(FAIL_VM="qemu-system-x86_64"),
                        dict(FAIL_VM="qemu-system-i386"), dict(NO_SOCKET="1"),
                        dict(ENGINE="agent-host-4b overlay2"), dict(ENGINE="agent-host-4a vfs"),
                        dict(NO_BUILDX="1")):
            with self.subTest(probe=invalid):
                result = run(script, ok=False, **invalid)
                if "FAIL_VM" in invalid:
                    self.assertIn(invalid["FAIL_VM"] + " probe failed with status 1", result.stderr)
        (self.home / "probes").write_text("")
        run(script)
        self.assertEqual((self.home / "probes").read_text().splitlines(),
                         ["qemu-system-x86_64", "qemu-system-i386"])

    def test_sudo_bootstrap_order(self):
        log = self.invoke(A)
        self.assertLess(log.index("packages"), log.index("guest-sudo"))
        self.assertLess(log.index("guest-sudo"), log.index("decrypt"))
        self.assertNotIn("guest-sudo", self.invoke(A, BAD_PACKAGES="1", ok=False))
        failed = self.invoke(A, BAD_SUDO="1", ok=False)
        self.assertIn("guest-sudo", failed)
        self.assertNotIn("decrypt", failed)
        for mode in ("--guest", "--check"):
            self.assertNotIn("guest-sudo", self.invoke(A, mode))

    def test_guest_sudo(self):
        ssh = self.home / "etc/ssh"
        conf = ssh / "sshd_config"
        drop = ssh / "sshd_config.d/00-agent-keys.conf"
        drop.parent.mkdir(parents=True)
        conf.write_text(f"Include {drop.parent}/*.conf\n")
        script = (SCRIPTS / "sudo.sh").read_text().replace("/etc/ssh", str(ssh))
        actions = self.home / "actions"
        self.fake("sshd", r"""
            case "$1" in
              -t) test -z "$BAD_SYNTAX" ;;
              -T)
                echo "passwordauthentication ${PASSWORD-no}"
                echo "kbdinteractiveauthentication ${KBD-no}"
                echo "pubkeyauthentication ${KEYS-yes}"
                echo "authenticationmethods ${METHODS-any}"
                echo "logingracetime ${GRACE-120}" ;;
              *) exit 1 ;;
            esac
        """)
        self.fake("systemctl", r"""
            test "$*" = "reload ssh"
            echo reload >> "$HOME/actions"
            test -z "$FAIL_RELOAD"
        """)
        self.fake("sleep", r"""
            echo "wait $1" >> "$HOME/actions"
            test -z "$FAIL_SLEEP"
            echo "wait complete" >&2
        """)
        self.fake("id", 'test "$*" = "-nG sean"; echo "sean docker ${GROUPS_LIST-sudo}"')
        self.fake("usermod", 'echo "$*" >> "$HOME/actions"; test -z "$FAIL_GROUP"')
        self.fake("passwd", r"""
            test "$*" = "-S sean"
            echo "sean ${STATUS-P} 12/01/2026 0 99999 7 -1"
        """)

        def run(ok=True, **env):
            actions.write_text("")
            result = subprocess.run(["bash", "-c", script, "bash", A], env=self.env | env,
                                    capture_output=True, text=True, timeout=5)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            return actions.read_text().splitlines(), result.stderr

        for invalid in (dict(BAD_SYNTAX="1"), dict(PASSWORD="yes"),
                        dict(KBD="yes"), dict(KEYS="no"), dict(METHODS="password")):
            self.assertEqual(run(ok=False, **invalid)[0], [])
            self.assertFalse(drop.exists())
        other = drop.with_name("custom.conf")
        other.write_text("Match User sean\n  PasswordAuthentication yes\n")
        self.assertEqual(run(ok=False)[0], [])
        self.assertTrue(other.exists())
        other.write_text("Include /custom.conf\n")
        self.assertEqual(run(ok=False)[0], [])
        other.write_text("PasswordAuthentication no\nKbdInteractiveAuthentication no\n")
        drop.symlink_to(other)
        self.assertEqual(run(ok=False)[0], [])
        self.assertEqual(drop.readlink(), other)
        self.assertEqual(other.read_text(), "PasswordAuthentication no\nKbdInteractiveAuthentication no\n")
        drop.unlink()
        other.unlink()
        drop.write_text("preserve\n")
        self.assertEqual(run(ok=False)[0], [])
        self.assertEqual(drop.read_text(), "preserve\n")
        drop.unlink()
        log, message = run(ok=False, FAIL_RELOAD="1", GROUPS_LIST="")
        self.assertEqual(log, ["reload"])
        self.assertNotIn("passwd sean", message)
        self.assertFalse(drop.exists())
        log, message = run(ok=False, STATUS="L", GRACE="0")
        self.assertEqual(log, ["reload"])
        self.assertNotIn("passwd sean", message)
        previous = drop.read_text()
        run(ok=False, BAD_SYNTAX="1")
        self.assertEqual(drop.read_text(), previous)
        log, message = run(ok=False, STATUS="L", FAIL_SLEEP="1")
        self.assertNotIn("passwd sean", message)
        for status in ("L", "NP"):
            log, message = run(ok=False, STATUS=status, GROUPS_LIST="")
            self.assertLess(message.index("wait complete"), message.index("passwd sean"))
            self.assertEqual(log, ["reload", "wait 120"])
            self.assertIn(f"exec {A} -- passwd sean", message)
        self.assertIn("PasswordAuthentication no\n", drop.read_text())
        self.assertIn("KbdInteractiveAuthentication no\n", drop.read_text())
        self.assertIn("-aG sudo sean", run(GROUPS_LIST="sudo-users")[0])
        run(ok=False, GROUPS_LIST="", FAIL_GROUP="1")
        self.assertNotIn("-aG sudo sean", run()[0])

    def test_package_setup_and_tailnet_states(self):
        script = (SCRIPTS / "packages.sh").read_text()
        script = script.replace("/usr/share/keyrings", "$HOME").replace(
            "/etc/apt/sources.list.d", "$HOME")
        target = self.home / "guest-tmp"
        script = script.replace("-d /tmp", '-d "$HOME/guest-tmp"').replace(
            "-L /tmp", '-L "$HOME/guest-tmp"')
        (self.home / "tailscale-archive-keyring.gpg").touch()
        self.fake("sha256sum", 'cat >/dev/null; test -z "$CORRUPT"')
        self.fake("systemctl", r"""
            case "$*" in
              "mask tmp.mount") test -z "$BAD_MASK"; echo mask >> "$HOME/mounts" ;;
              "show -p UnitFileState --value tmp.mount") echo "${UNIT_STATE:-masked}" ;;
              "show -p UnitFileState --value docker.service"|"show -p UnitFileState --value tailscaled.service")
                test "$5" != "$BAD_STATE.service"
                if [[ $5 == "$SERVICE.service" ]]; then echo "$ENABLED"; else echo enabled; fi ;;
              "is-active --quiet docker"|"is-active --quiet tailscaled") test "$3" != "$INACTIVE" ;;
              enable\ *|start\ *) echo "$*" >> "$HOME/actions"; test "$1" != "$FAIL" ;;
              *) exit 8 ;;
            esac
        """)
        self.fake("findmnt", 'test "$*" = "-n -o FSTYPE -T /tmp"; echo "${FS:-btrfs}"')
        self.fake("stat", r"""
            case "$*" in
              "-c %d /") echo 63 ;;
              "-c %d:%a /tmp") echo "${TMP_STAT:-63:1777}" ;;
              *) exit 8 ;;
            esac
        """)
        self.fake("id", r"""
            test "$*" = "-nG sean"
            test -z "$BAD_GROUPS"
            echo "sean ${GROUP_LIST-docker}"
        """)
        self.fake("usermod", 'echo "$*" >> "$HOME/actions"; test -z "$FAIL_GROUP"')
        self.fake("apt-get", 'echo "$1" >> "$HOME/actions"; echo "$@" >> "$HOME/packages"')
        self.fake("dpkg-query", 'test -z "$MISSING"; test "${!#}" != "$PARTIAL"; echo installed')
        self.fake("tailscale", r"""
            case "$1" in
              status)
                if [[ -f $HOME/approved ]]; then STATE=Running; fi
                echo "{\"BackendState\":\"$STATE\",\"Self\":{\"DNSName\":\"$NODE.example.\",\"Tags\":[\"$TAG\"]}}" ;;
              debug) echo "{\"RunSSH\":$RUN}" ;;
              up)
                test "$*" = "up --ssh=false --advertise-tags=tag:pony-agent"
                echo up >> "$HOME/actions"
                touch "$HOME/approved" ;;
              *) exit 9 ;;
            esac
        """)

        for missing in ("", "curl", "procps", "docker-cli", "sudo"):
            result = subprocess.run(["bash", "-c", script, "bash", "--check", B],
                                    env=self.env | dict(PARTIAL=missing), text=True,
                                    capture_output=True, timeout=5)
            self.assertEqual(result.returncode, int(bool(missing)), result.stderr)
            if missing:
                self.assertIn(f"on {B} for missing Debian packages: {missing}", result.stderr)
            self.assertFalse((self.home / "actions").exists())

        def run(state, ok=True, error=None, **env):
            log = self.home / "actions"
            log.write_text("")
            result = subprocess.run(["bash", "-c", script, "bash", B],
                                    env=self.env | dict(STATE=state, NODE=B, TAG="tag:pony-agent", RUN="false") | env,
                                    text=True, capture_output=True, timeout=5)
            self.assertEqual(result.returncode == 0, ok, result.stderr)
            if error:
                self.assertIn(error, result.stderr)
            return log.read_text().splitlines()

        target.touch()
        self.assertEqual(run("Running", ok=False, MISSING="1", error="Expected /tmp"), [])
        target.unlink()
        target.symlink_to(self.home)
        self.assertEqual(run("Running", ok=False, MISSING="1", error="Expected /tmp"), [])
        target.unlink()
        target.mkdir()
        masks = self.home / "mounts"
        restart = "sudo env INCUS_REMOTE=local incus --force-local --project default restart " + B
        self.assertEqual(run("Running", ok=False, MISSING="1", BAD_MASK="1", UNIT_STATE="enabled"), [])
        self.assertEqual(run("Running", ok=False, MISSING="1", UNIT_STATE="enabled", FS="tmpfs",
                             error=restart), [])
        self.assertEqual(masks.read_text().splitlines(), ["mask"])
        self.assertEqual(run("Running", ok=False, MISSING="1", FS="tmpfs",
                             error=restart), [])
        for value in ("63:777", "64:1777"):
            self.assertEqual(run("Running", ok=False, MISSING="1", TMP_STAT=value,
                                 error="Expected /tmp"), [])
        self.assertEqual(run("Running", UNIT_STATE="masked-runtime"), [])
        self.assertEqual(run("Running"), [])
        self.assertEqual(masks.read_text().splitlines(), ["mask", "mask"])
        self.assertEqual(run("Running", ok=False, CORRUPT="1"), [])
        self.assertEqual(run("Stopped", ok=False, GROUP_LIST=""), [])
        for invalid in (dict(NODE=A), dict(TAG="tag:wrong"), dict(RUN="true")):
            self.assertEqual(run("Running", ok=False, GROUP_LIST="", **invalid), [])
        self.assertEqual(run("Running", PARTIAL="clang"), ["update", "install"])
        packages = (self.home / "packages").read_text()
        self.assertIn("clang", packages)
        self.assertNotIn("tailscale", packages)
        self.assertEqual(run("NeedsLogin", MISSING="1"),
                         ["update", "install", "update", "install", "up"])
        for tool in ("sudo", "qemu-system-x86", "qemu-utils", "expect", "genisoimage",
                     "cloud-image-utils", "netpbm", "libarchive-tools", "bzip2",
                     "procps", "iproute2", "openssh-client", "docker.io", "docker-cli",
                     "docker-buildx", "python-is-python3", "python3-venv", "shellcheck",
                     "valgrind", "strace", "lsof", "htop", "man-db", "manpages", "time",
                     "bind9-dnsutils", "zip", "tree", "fd-find", "bash-completion", "zoxide", "fzf"):
            self.assertIn(tool, (self.home / "packages").read_text().split())
        for service in ("tailscaled", "docker"):
            self.assertEqual(run("Running", ok=False, BAD_STATE=service, GROUP_LIST=""), [])
            for state in ("disabled", "enabled-runtime"):
                self.assertEqual(run("Running", SERVICE=service, ENABLED=state),
                                 [f"enable {service}"])
            self.assertEqual(run("Running", INACTIVE=service), [f"start {service}"])
            for failure in ("enable", "start"):
                run("Running", ok=False, SERVICE=service, ENABLED="disabled",
                    INACTIVE=service, FAIL=failure)
        self.assertEqual(run("Running", SERVICE="docker", ENABLED="disabled",
                             INACTIVE="docker", GROUP_LIST="docker-users"),
                         ["enable docker", "start docker", "-aG docker sean"])
        run("Running", ok=False, GROUP_LIST="", FAIL_GROUP="1")
        self.assertEqual(run("Running", ok=False, GROUP_LIST="", BAD_GROUPS="1"), [])
        self.assertEqual(run("Running"), [])


class SkillMigration(unittest.TestCase):
    old_url = "https://github.com/SeanTAllen/claude.git"
    new_url = "https://github.com/SeanTAllen/agent-skills.git"

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.env = dict(HOME=tmp.name, PATH=os.environ["PATH"], GIT_CONFIG_NOSYSTEM="1")
        base = Path(tmp.name) / ".local/share/agent-sync"
        self.old = base / "claude"
        self.new = base / "agent-skills"
        self.old.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", self.old_url)
        self.git("commit", "--allow-empty", "-qm", "installed")
        self.git("update-ref", "refs/remotes/origin/main", "HEAD")

    def git(self, *args):
        return subprocess.check_output(
            ["git", "-c", "user.name=Test", "-c", "user.email=t@example.invalid", *args],
            cwd=self.old if self.old.exists() else self.new, env=self.env, text=True).strip()

    def migrate(self, mode, ok=True, error=None):
        p = subprocess.run(["bash", SCRIPTS / "migrate-skills.sh", mode],
                           env=self.env, capture_output=True, text=True)
        self.assertEqual(p.returncode == 0, ok, p.stderr)
        if error:
            self.assertIn(error, p.stderr)
        return p.stdout.splitlines()

    def test_missing_or_rewritten_origin(self):
        self.git("config", "url.https://example.invalid/.insteadOf", self.old_url)
        for mode in ("check", "apply"):
            self.migrate(mode, ok=False)
            self.assertTrue(self.old.is_dir())
            self.assertEqual(self.git("config", "--local", "remote.origin.url"), self.old_url)
        self.git("config", "--unset", "remote.origin.url")
        for mode in ("check", "apply"):
            self.migrate(mode, ok=False, error="remote.origin.url")
            self.assertTrue(self.old.is_dir())
            self.assertFalse(self.new.exists())

    def test_preview_apply_and_repeat(self):
        head = self.git("rev-parse", "HEAD")
        self.assertEqual(self.migrate("check"), ["changed"])
        self.assertTrue(self.old.is_dir())
        self.assertFalse(self.new.exists())
        self.assertEqual(self.git("remote", "get-url", "origin"), self.old_url)
        self.assertEqual(self.migrate("apply"), ["changed"])
        self.assertFalse(self.old.exists())
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("remote", "get-url", "origin"), self.new_url)
        for mode in ("check", "apply"):
            self.assertEqual(self.migrate(mode), [])

    def test_resume_after_origin_change(self):
        self.git("remote", "set-url", "origin", self.new_url)
        self.assertEqual(self.migrate("apply"), ["changed"])
        self.assertTrue(self.new.is_dir())
        self.assertFalse(self.old.exists())

    def test_preserve_conflicting_paths(self):
        self.new.mkdir()
        for mode in ("check", "apply"):
            self.migrate(mode, ok=False)
            self.assertEqual(list(self.new.iterdir()), [])
            self.assertEqual(self.git("remote", "get-url", "origin"), self.old_url)
        self.new.rmdir()
        self.new.symlink_to("missing")
        self.migrate("check", ok=False)
        self.migrate("apply", ok=False)
        self.assertTrue(self.new.is_symlink())
        self.assertEqual(self.git("remote", "get-url", "origin"), self.old_url)
        self.new.unlink()
        self.old.rename(self.old.with_name("other"))
        self.old.symlink_to("other")
        self.migrate("apply", ok=False)
        self.assertTrue(self.old.is_symlink())

    def test_reject_redirected_clone_paths(self):
        self.old.rename(self.old.with_name("other"))
        base = self.new.parent
        for path in (self.new, base / "llm-skills", base):
            with self.subTest(path=path):
                if path == base:
                    base.rename(base.with_name("backup"))
                path.symlink_to(Path(self.env["HOME"]))
                for mode in ("check", "apply"):
                    self.migrate(mode, ok=False, error="real managed directory")
                path.unlink()

    def test_reject_unexpected_checkout(self):
        def reject():
            url = self.git("remote", "get-url", "origin")
            for mode in ("check", "apply"):
                self.migrate(mode, ok=False)
                self.assertFalse(self.new.exists())
                self.assertEqual(self.git("remote", "get-url", "origin"), url)

        self.git("remote", "set-url", "origin", "https://example.invalid/other")
        reject()
        self.git("remote", "set-url", "origin", self.old_url)
        dirty = self.old / "untracked"
        dirty.touch()
        reject()
        dirty.unlink()
        self.git("switch", "-qc", "work")
        reject()
        self.git("switch", "-q", "main")
        self.git("commit", "--allow-empty", "-qm", "local commit")
        reject()


class SkillUpdate(unittest.TestCase):
    sources = ("ponylang/llm-skills", "SeanTAllen/agent-skills")

    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.base = self.home / ".local/share/agent-sync"
        self.base.mkdir(parents=True)
        self.env = dict(HOME=str(self.home), PATH=f"{self.home}:{os.environ['PATH']}",
                        GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1",
                        GIT_ALLOW_PROTOCOL="file", REAL_GIT=shutil.which("git"))
        path = self.home / "git"
        path.write_text("""#!/usr/bin/env bash
if [[ $3 == fetch ]]; then
    echo "$2" >> "$HOME/fetches"
    exec "$REAL_GIT" -c "url.file://$HOME/.insteadOf=https://github.com/" "$@"
fi
exec "$REAL_GIT" "$@"
""")
        path.chmod(0o755)
        for source in self.sources:
            origin = self.home / (source + ".git")
            origin.mkdir(parents=True)
            self.git(origin, "init", "-b", "main")
            self.commit(origin, """
import sys
assert "--dry-run" in sys.argv
print("DRY RUN (no changes will be made)")
print("  up to date: x")
""")
            repo = self.base / Path(source).name
            self.git(self.base, "clone", str(origin), repo.name)
            self.git(repo, "remote", "set-url", "origin", f"https://github.com/{source}.git")
            (origin / "new-file").write_text(source)
            self.git(origin, "add", "new-file")
            self.commit(origin, """
from pathlib import Path
import os, sys
repo = Path.cwd().name
args = ["--claude", "--codex", "--antigravity"]
if repo == "agent-skills":
    args.extend(["--profile", "pony"])
done = Path.home() / (repo + ".installed")
if "--dry-run" in sys.argv:
    assert sys.argv[1:] == ["--dry-run", *args]
    if os.environ.get("EMPTY") == repo:
        raise SystemExit(0)
    if os.environ.get("UNEXPECTED") == repo:
        print("unexpected output")
        print("  up to date: x")
        raise SystemExit(0)
    print("DRY RUN (no changes will be made)")
    if os.environ.get("BLOCKED") == repo:
        print("Claude Code: skip (blocked skills directory): .claude/skills")
        print("Codex and Antigravity: skip (blocked skills directory): .agents/skills")
    elif os.environ.get("SKIP") == repo:
        print("  skip (existing path): edited")
    else:
        clean = done.exists() and os.environ.get("EDIT") != repo
        print("  up to date: x" if clean else f"  copy: {repo} -> {done}")
else:
    assert sys.argv[1:] == args
    if os.environ.get("FAIL") == repo:
        raise SystemExit(3)
    with (Path.home() / "installs").open("a") as log:
        print(repo, file=log)
    if repo == "agent-skills" and os.environ.get("UNDO_FIRST"):
        (Path.home() / "llm-skills.installed").unlink()
    if os.environ.get("PENDING") != repo:
        done.touch()
""")
        self.first = self.base / "llm-skills"
        self.second = self.base / "agent-skills"
        self.log = self.home / "installs"

    def git(self, cwd, *args):
        return subprocess.run([self.env["REAL_GIT"], *args], cwd=cwd, check=True,
                              env=self.env, text=True, capture_output=True).stdout.strip()

    def commit(self, cwd, text):
        (cwd / "install.py").write_text(text)
        self.git(cwd, "add", "install.py")
        self.git(cwd, "-c", "user.name=Test", "-c", "user.email=t@example.invalid",
                 "commit", "-qm", "installer")

    def update(self, ok=True, mode="update", policy="repair", minimum=None, **env):
        targets = {src: self.git(self.home / (src + ".git"), "rev-parse", "HEAD")
                   for src in self.sources}
        if env.get("STALE"):
            targets[self.sources[-1]] = "1" * 40
        result = subprocess.run(["bash", SCRIPTS / "skills.sh", mode, policy,
                                 minimum or targets[self.sources[-1]],
                                 *(f"{src}={tip}" for src, tip in targets.items())],
                                env=self.env | env, text=True, capture_output=True, timeout=15)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_fast_forward_repeat_and_provision(self):
        before = [self.git(path, "rev-parse", "HEAD") for path in (self.first, self.second)]
        preview = self.update(mode="check", policy="protect")
        self.assertIn("changed", preview.splitlines())
        self.assertFalse((self.home / "fetches").exists())
        self.assertEqual([self.git(path, "rev-parse", "HEAD")
                          for path in (self.first, self.second)], before)
        self.update()
        self.update()
        self.assertNotEqual(self.git(self.first, "rev-parse", "HEAD"),
                            self.git(self.second, "rev-parse", "HEAD"))
        for source in self.sources:
            repo = self.base / Path(source).name
            tip = self.git(self.home / (source + ".git"), "rev-parse", "HEAD")
            self.assertEqual(self.git(repo, "rev-parse", "HEAD"), tip)
            self.assertEqual(self.git(repo, "rev-parse", "origin/main"), tip)
        for mode in ("check", "update"):
            self.assertNotIn("changed", self.update(mode=mode, policy="protect"))
        self.assertEqual(self.log.read_text().splitlines(), ["llm-skills", "agent-skills"])

    def test_preflight_precedes_fetch(self):
        import fcntl
        lock = os.open(self.base, os.O_RDONLY)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX)
            self.assertIn("Another skill update", self.update(False))
        finally:
            os.close(lock)
        self.git(self.second, "config", "status.showUntrackedFiles", "no")
        dirty = self.second / "edited"
        dirty.touch()
        self.assertIn("clean", self.update(False))
        dirty.unlink()
        self.git(self.second, "switch", "-c", "work")
        self.assertIn("clean", self.update(False))
        self.git(self.second, "switch", "main")
        self.git(self.second, "remote", "set-url", "origin", "wrong")
        self.assertIn("standalone", self.update(False))
        self.git(self.second, "remote", "set-url", "origin", "https://github.com/SeanTAllen/agent-skills.git")
        self.git(self.second, "config", "url.fake.insteadOf", "https://github.com/")
        self.assertIn("Expected origin", self.update(False))
        self.git(self.second, "config", "--unset", "url.fake.insteadOf")
        legacy = self.base / "claude"
        legacy.mkdir()
        self.assertIn("provisioning", self.update(False))
        legacy.rmdir()
        directory = self.base.rename(self.home / "redirect")
        self.base.symlink_to(directory)
        self.assertIn("provisioning", self.update(False))
        self.base.unlink()
        directory.rename(self.base)
        working = self.home / "code"
        shutil.copytree(self.second, working)
        head = self.git(working, "rev-parse", "HEAD")
        self.git(self.second, "config", "core.worktree", str(working))
        self.assertIn("standalone", self.update(False))
        self.git(self.second, "config", "--unset", "core.worktree")
        dotgit = self.second / ".git"
        gitdir = dotgit.rename(self.home / "gitdir")
        dotgit.symlink_to(working / ".git")
        self.assertIn("standalone", self.update(False))
        dotgit.unlink()
        gitdir.rename(dotgit)
        self.assertEqual(self.git(working, "rev-parse", "HEAD"), head)
        self.assertEqual(self.git(working, "status", "--porcelain"), "")
        moved = self.second.rename(self.home / "outside")
        self.assertIn("standalone", self.update(False))
        self.second.symlink_to(moved)
        self.assertIn("standalone", self.update(False))
        self.assertFalse((self.home / "fetches").exists())
        self.assertFalse(self.log.exists())

    def test_changed_target_or_divergence_leaves_both_heads(self):
        before = self.git(self.first, "rev-parse", "HEAD")
        self.assertIn("changed during", self.update(False, STALE="1"))
        self.assertEqual(self.git(self.first, "rev-parse", "HEAD"), before)
        for repo in (self.first, self.second):
            self.assertEqual(self.git(repo, "rev-parse", "origin/main"),
                             self.git(repo, "rev-parse", "HEAD"))
        self.commit(self.second, "local")
        local = self.git(self.second, "rev-parse", "HEAD")
        self.assertIn("match origin/main", self.update(False, mode="check", policy="protect"))
        self.assertIn("Cannot fast-forward", self.update(False))
        self.assertEqual(self.git(self.first, "rev-parse", "HEAD"), before)
        self.assertEqual(self.git(self.second, "rev-parse", "HEAD"), local)
        self.assertFalse(self.log.exists())

    def test_conflict_failure_and_retry(self):
        error = self.update(False, BLOCKED="llm-skills")
        self.assertIn(".claude/skills", error)
        self.assertIn(".agents/skills", error)
        self.assertIn("edited", self.update(False, SKIP="llm-skills"))
        self.assertFalse(self.log.exists())
        self.update(False, FAIL="agent-skills")
        self.assertEqual(self.log.read_text().splitlines(), ["llm-skills"])
        self.assertIn("pending changes", self.update(False, PENDING="agent-skills"))
        self.update()
        self.assertEqual(self.log.read_text().splitlines(),
                         ["llm-skills", "agent-skills", "agent-skills"])

    def test_incomplete_checkout(self):
        for flag in ("assume-unchanged", "skip-worktree"):
            self.git(self.second, "update-index", "--" + flag, "install.py")
            self.assertIn("complete checkout", self.update(False))
            self.git(self.second, "update-index", "--no-" + flag, "install.py")
        self.git(self.first, "sparse-checkout", "set", "--no-cone", "/install.py")
        self.assertEqual(self.git(self.first, "ls-files", "-v"), "H install.py")
        self.assertIn("complete checkout", self.update(False))
        self.git(self.first, "sparse-checkout", "set", "--no-cone", "/missing")
        self.assertFalse((self.first / "install.py").exists())
        self.assertIn("complete checkout", self.update(False))
        self.assertFalse((self.home / "fetches").exists())

    def test_ignored_collision(self):
        (self.first / ".git/info/exclude").write_text("new-file\n")
        ignored = self.first / "new-file"
        ignored.write_text("local")
        self.assertIn("new-file", self.update(False))
        self.assertEqual(ignored.read_text(), "local")
        self.assertFalse(self.log.exists())

    def test_missing_preview_or_filter_error(self):
        self.assertIn("Missing file report", self.update(False, EMPTY="llm-skills"))
        self.assertIn("Missing file report", self.update(False, mode="check", EMPTY="llm-skills"))
        self.assertIn("Missing file report", self.update(False, UNEXPECTED="llm-skills"))
        grep = self.home / "grep"
        grep.write_text("#!/usr/bin/env bash\nexit 2\n")
        grep.chmod(0o755)
        self.update(False)
        self.assertFalse(self.log.exists())

    def test_verify_after_both_installers(self):
        self.assertIn("llm-skills still has pending changes", self.update(False, UNDO_FIRST="1"))
        self.update()
        self.assertEqual(self.log.read_text().splitlines(),
                         ["llm-skills", "agent-skills", "llm-skills"])

    def listener_fixture(self, missing=None):
        import tarfile

        self.root = self.base.parent / "zulip-mention-listener"
        self.current = self.root / "current"
        self.version = "1.3.1"
        self.target = self.root / self.version
        (self.root / "0.3.0").mkdir(parents=True)
        self.current.symlink_to("0.3.0")
        release = self.home / "release"
        binary = release / "bin/zulip-mention-listener"
        binary.parent.mkdir(parents=True)
        binary.write_text("""#!/usr/bin/env bash
test "$1" = --help || exit 2
if [[ "$0" == */current/* ]]; then
    if [[ $SIGNAL ]]; then kill -s "$SIGNAL" "$PPID"; fi
    if [[ $FAIL_ACTIVE ]]; then exit 1; fi
fi
""")
        binary.chmod(0o755)
        for name in ("bin/zulip-codex", ".claude-plugin/plugin.json", "hooks/hooks.json",
                     "monitors/monitors.json"):
            if name != missing:
                path = release / name
                path.parent.mkdir(exist_ok=True)
                path.write_text("{}")
                if name == "bin/zulip-codex":
                    path.chmod(0o755)
        archive = self.home / "archive"
        with tarfile.open(archive, "w:gz") as tar:
            tar.add(release, arcname=self.root.name)
        self.digest = hashlib.sha256(archive.read_bytes()).hexdigest()
        tool = self.home / "curl"
        tool.write_text("""#!/usr/bin/env bash
set -e
[[ "${!#}" == https://github.com/SeanTAllen/zulip-mention-listener/releases/download/1.3.1/zulip-mention-listener-1.3.1-linux-x64-musl.tar.gz ]]
cp "$HOME/archive" "${@: -2:1}"
""")
        tool.chmod(0o755)

    def listener(self, action, arg, **env):
        return subprocess.run(["python3", SCRIPTS / "listener.py", action, self.version, arg],
                              env=self.env | env, text=True, capture_output=True, timeout=15)

    def rollout(self, ok=True, **env):
        result = self.listener("prepare", self.digest, **env)
        if result.returncode == 0:
            result = self.listener("activate", result.stdout.splitlines()[-1], **env)
        self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def test_listener_upgrade_and_repeat(self):
        self.listener_fixture()
        self.assertIn("changed", self.rollout())
        self.assertEqual(os.readlink(self.current), self.version)
        self.assertTrue((self.root / "0.3.0").is_dir())
        link = self.current.lstat()
        self.assertNotIn("changed", self.rollout())
        self.assertEqual(self.current.lstat().st_ctime_ns, link.st_ctime_ns)
        self.rollout(False, FAIL_ACTIVE="1")
        self.assertEqual(self.current.lstat().st_ctime_ns, link.st_ctime_ns)
        mode = self.target.stat().st_mode
        self.target.chmod(mode ^ 0o010)
        self.assertIn("differ", self.rollout(False))
        self.target.chmod(mode)
        binary = self.target / "bin/zulip-mention-listener"
        binary.chmod(0o644)
        self.assertIn("differ", self.rollout(False))
        binary.chmod(0o755)
        binary.write_text("edited")
        self.assertIn("differ", self.rollout(False))
        self.assertEqual(binary.read_text(), "edited")

    def test_listener_fresh_and_selection_change(self):
        self.listener_fixture()
        self.current.unlink()
        preview = self.listener("check", self.digest)
        self.assertEqual(preview.stdout.splitlines(), ["changed", "none"])
        self.assertFalse(self.target.exists())
        self.assertIn("Restored listener none", self.rollout(False, FAIL_ACTIVE="1"))
        self.assertFalse(self.current.is_symlink())
        self.rollout()
        self.assertIn("selection changed", self.listener("activate", "none").stderr)

    def test_listener_incomplete_release(self):
        self.listener_fixture(missing="hooks/hooks.json")
        self.assertIn("Missing Claude plugin", self.rollout(False))
        self.assertEqual(os.readlink(self.current), "0.3.0")
        self.assertFalse(self.target.exists())

    def test_listener_missing_codex(self):
        self.listener_fixture(missing="bin/zulip-codex")
        self.assertIn("Missing executable", self.rollout(False))
        self.assertFalse(self.target.exists())

    def test_listener_preflight(self):
        self.listener_fixture()
        self.target.symlink_to("0.3.0")
        self.assertIn("Unexpected link", self.rollout(False))
        self.target.unlink()
        self.current.unlink()
        (self.root / "2.0.0").mkdir()
        self.current.symlink_to("2.0.0")
        self.assertIn("Unexpected listener", self.rollout(False))
        self.current.unlink()
        self.current.symlink_to("0.3.0")
        old = self.root / "0.3.0"
        old.rename(self.root / "old")
        old.symlink_to("old")
        self.assertIn("Unexpected listener", self.rollout(False))
        old.unlink()
        (self.root / "old").rename(old)
        (self.home / "archive").write_text("invalid")
        self.assertIn("Wrong SHA-256", self.rollout(False))
        self.assertFalse(self.target.exists())
        self.assertFalse((self.second / "new-file").exists())
        self.assertFalse(self.log.exists())

    def test_minimum_skill_revision(self):
        self.assertIn("Cannot verify agent-skills", self.update(False, minimum="0" * 40))
        self.assertFalse(self.log.exists())
        minimum = self.git(self.second, "rev-parse", "HEAD")
        self.update(minimum=minimum, policy="protect")
        self.update(minimum=minimum, policy="protect")

    def test_protect_local_skill_edits(self):
        self.update()
        def heads():
            return [self.git(path, "rev-parse", "HEAD") for path in (self.first, self.second)]

        before = heads()
        for source in self.sources:
            repo = self.home / (source + ".git")
            self.commit(repo, (repo / "install.py").read_text() + "\n")
        local = self.home / "agent-skills.installed"
        local.write_text("edit")
        self.assertIn("Check local changes", self.update(False, policy="protect", EDIT="agent-skills"))
        self.assertEqual(local.read_text(), "edit")
        self.assertEqual(heads(), before)
        local.unlink()
        self.update(policy="protect")
        self.assertTrue(local.exists())

    def test_listener_rollback(self):
        self.listener_fixture()
        self.assertIn("Restored listener 0.3.0", self.rollout(False, FAIL_ACTIVE="1"))
        self.assertEqual(os.readlink(self.current), "0.3.0")
        self.assertIn("changed", self.rollout())
        self.assertEqual(os.readlink(self.current), self.version)

    def test_listener_interrupted_activation(self):
        self.listener_fixture()
        for name in ("TERM", "HUP"):
            with self.subTest(signal=name):
                report = self.rollout(False, SIGNAL=name)
                self.assertEqual(os.readlink(self.current), "0.3.0")
                self.assertIn("Restored listener", report)
