import json
from pathlib import Path
import sys
from unittest import TestCase, main

import yaml


name = sys.argv.pop(1)
bridge_address, disk_id = {
    "agent-host-1": ("10.77.0.1/24", "0025385581b06af1"),
    "agent-host-4": ("10.84.0.1/24", "0026b73843cd3a95"),
}[name]
host = json.load(sys.stdin)
admin = Path("modules/agent-host/admin.pub").read_text().strip()
preseed = host["preseed"]
profile = next(p for p in preseed["profiles"] if p["name"] == "default")


class AgentHost(TestCase):
    def test_machine(self):
        self.assertEqual(host["hostName"], name)
        self.assertEqual(host["device"], "/dev/disk/by-id/nvme-eui." + disk_id)

    def test_storage(self):
        root = profile["devices"]["root"]
        pool = next(p for p in preseed["storage_pools"] if p["name"] == root["pool"])
        self.assertEqual(root["path"], "/")
        self.assertEqual(root["size"], "400GiB")
        self.assertEqual(host["storageType"], "btrfs")
        self.assertEqual(pool["driver"], "btrfs")
        self.assertEqual(pool["config"]["source"], "/var/lib/incus/storage-pools/default")

    def test_profile(self):
        nic = profile["devices"]["eth0"]
        bridge = next(n for n in preseed["networks"] if n["name"] == nic["network"])
        self.assertEqual(bridge["name"], "incusbr0")
        self.assertEqual(bridge["type"], "bridge")
        self.assertEqual(bridge["config"]["ipv4.address"], bridge_address)
        self.assertEqual(bridge["config"]["ipv4.nat"], "true")
        self.assertEqual(nic["security.port_isolation"], "true")
        self.assertEqual(profile["config"]["boot.autostart"], "true")
        self.assertEqual(profile["config"]["limits.memory"], "24GiB")

    def test_cloud_init(self):
        data = profile["config"]["cloud-init.user-data"]
        self.assertEqual(data.splitlines()[0], "#cloud-config")
        cloud = yaml.safe_load(data)
        sean = next(user for user in cloud["users"] if user["name"] == "sean")
        self.assertEqual(sean["uid"], 1000)
        self.assertEqual(sean["ssh_authorized_keys"], [admin])
        self.assertIn("openssh-server", cloud["packages"])
        self.assertIn("python3", cloud["packages"])
        self.assertIn(["systemctl", "enable", "--now", "ssh"], cloud["runcmd"])


if __name__ == "__main__":
    main()
