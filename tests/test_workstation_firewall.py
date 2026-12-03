"""Control-plane tests at the CLI/system-command boundary; NOT live packet tests."""

import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

source = os.environ.get("WORKSTATION_FIREWALL_SOURCE", str(Path(__file__).parents[1] / "scripts/workstation-firewall.py"))
spec = importlib.util.spec_from_file_location("workstation_firewall", source)
firewall = importlib.util.module_from_spec(spec)
spec.loader.exec_module(firewall)


class Kernel:
    """Fake only OS commands. Does not pretend to implement PF packet evaluation."""

    def __init__(self):
        self.active = ""
        self.references = set()
        self.calls = []
        self.closed = True
        self.tunnel4 = self.tunnel6 = "utun4"
        self.boot = "boot-one"
        self.root = 'scrub-anchor "com.apple/*" all fragment reassemble\nanchor "com.apple/*" all\n'
        self.fail_open = False
        self.next_token = 40
        self.translation = ""
        self.missing_anchor_error = False
        self.ports = {"udp4": 54382, "udp6": 63427}
        self.qualified_children = False
        self.earlier_child = ""
        self.fail_unload = False
        self.info_override = None
        self.unknown_token_format = False
        self.addresses = "inet 100.114.90.31 --> 100.114.90.31\ninet6 fd7a:115c:a1e0::ae32:5a20 prefixlen 128\n"

    def __call__(self, args, **kwargs):
        args = list(args)
        self.calls.append(args)
        program, options = args[0], args[1:]
        output, error = "", ""
        if program == "/sbin/route":
            interface = self.tunnel6 if "-inet6" in options else self.tunnel4
            output = "interface: " + interface + "\n"
        elif program == "/sbin/ifconfig":
            output = "lo0 en0 utun4 utun7\n" if options == ["-l"] else self.addresses
        elif program == "/usr/sbin/netstat":
            output = "\n".join(f"{family} 0 0 *.{port} *.* .tailscaled-wrap:645" for family, port in self.ports.items())
        elif program == "/usr/sbin/sysctl":
            output = self.boot
        elif program == firewall.TAILSCALE:
            if "--shields-up=false" in options and self.fail_open:
                if self.fail_open == "timeout":
                    raise subprocess.TimeoutExpired(args, 10)
                raise subprocess.CalledProcessError(1, args)
            self.closed = "--shields-up=true" in options
        elif program == "/bin/launchctl":
            if options[:1] == ["bootout"] and self.fail_unload:
                return subprocess.CompletedProcess(args, 1, stdout="", stderr="busy")
            if options == ["print", "system/com.tailscale.tailscaled"]:
                output = "state = running\n pid = 645\n"
        elif program == "/sbin/pfctl":
            if options == ["-sr"]:
                output = self.root
            elif options == ["-a", "com.apple", "-s", "Anchors"]:
                names = (["000.runxi-workstation"] if self.active else []) + ["200.AirDrop", "250.ApplicationFirewall"]
                if self.earlier_child:
                    names.append(self.earlier_child)
                output = "\n".join(("com.apple/" if self.qualified_children else "") + name for name in names)
            elif options[-1:] == ["-sn"]:
                output = self.translation if options == ["-sn"] else ""
            elif options == ["-s", "Anchors"]:
                output = "com.apple\n"
            elif options[-2:] == ["-s", "Anchors"]:
                output = ""
            elif options == ["-s", "info"]:
                output = self.info_override or "Status: " + ("Enabled" if self.references else "Disabled") + "\ncurrent entries 0\n"
            elif options == ["-E"]:
                self.next_token += 1
                self.references.add(str(self.next_token))
                error = "unrecognized token format" if self.unknown_token_format else "Token : " + str(self.next_token)
            elif options[:1] == ["-X"]:
                self.references.remove(options[1])
            elif options[:2] == ["-a", firewall.ANCHOR]:
                if options[2:] in [["-sr"], ["-vvsr"]]:
                    if self.missing_anchor_error and not self.active:
                        raise subprocess.CalledProcessError(1, args)
                    output = self.active
                elif len(options) == 4 and options[2] == "-f":
                    self.active = Path(options[-1]).read_text()
                elif options[2:] == ["-F", "rules"]:
                    self.active = ""
                else:
                    raise AssertionError("Unexpected anchor operation: " + repr(args))
            elif options[:3] == ["-n", "-a", firewall.ANCHOR] and options[3] == "-f":
                pass
            else:
                raise AssertionError("Forbidden global PF operation: " + repr(args))
        else:
            raise AssertionError("Unexpected system command: " + repr(args))
        return subprocess.CompletedProcess(args, 0, stdout=output, stderr=error)


class WorkstationFirewallTest(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.kernel = Kernel()
        self.clock = 1000
        patches = [
            patch.object(firewall, "STATE", root / "state"),
            patch.object(firewall, "HELPER", root / "helper"),
            patch.object(firewall, "PLIST", root / "helper.plist"),
            patch.object(firewall.subprocess, "run", self.kernel),
            patch.object(firewall.os, "geteuid", return_value=0),
            patch.object(firewall.time, "time", side_effect=lambda: self.clock),
        ]
        for replacement in patches:
            replacement.start()
            self.addCleanup(replacement.stop)
        previous_mask = os.umask(0o077)
        self.addCleanup(os.umask, previous_mask)

    def command(self, command):
        with patch.object(sys, "argv", ["firewall", command]), contextlib.redirect_stdout(io.StringIO()):
            firewall.entrypoint()

    def config(self):
        return json.loads((firewall.STATE / "config.json").read_text())

    def test_install_does_not_open_ingress_and_rollback_releases_only_our_reference(self):
        self.command("install")
        self.assertTrue(self.kernel.closed)
        self.assertTrue(self.kernel.references)
        self.assertTrue(firewall.PLIST.exists())
        self.kernel.references.add("another-application")
        self.command("rollback")
        self.assertEqual(self.kernel.references, {"another-application"})
        self.assertTrue(self.kernel.closed)
        self.assertEqual(self.kernel.active, "")
        self.assertFalse(firewall.STATE.exists())

    def test_failed_reference_commit_releases_acquired_reference_and_cleans_install(self):
        replace = Path.replace

        def fail_reference_commit(path, target):
            if Path(target).name == "enable.json":
                raise OSError("simulated full disk")
            return replace(path, target)

        with patch.object(Path, "replace", fail_reference_commit), self.assertRaises(SystemExit):
            self.command("install")
        self.assertFalse(self.kernel.references)
        self.assertFalse(firewall.STATE.exists())
        self.assertTrue(self.kernel.closed)

    def test_unknown_reference_format_stops_retrying_without_guessing_ownership(self):
        self.kernel.unknown_token_format = True
        with self.assertRaises(SystemExit):
            self.command("install")
        self.assertTrue(self.kernel.closed)
        self.assertTrue((firewall.STATE / "enable-attempt.json").exists())
        self.assertEqual(len(self.kernel.references), 1)
        with self.assertRaises(SystemExit):
            self.command("refresh")
        self.assertEqual(len(self.kernel.references), 1)

    def test_failed_unload_keeps_recovery_files_and_closes_persisted_policy(self):
        self.command("install")
        self.command("open")
        self.kernel.fail_unload = True
        with self.assertRaises(SystemExit):
            self.command("rollback")
        self.assertTrue(self.kernel.closed)
        self.assertFalse(self.config()["open"])
        self.assertTrue(firewall.HELPER.exists())
        self.assertTrue(self.kernel.references)

    def test_open_timeout_persists_closed_policy(self):
        self.command("install")
        self.kernel.fail_open = "timeout"
        with self.assertRaises(SystemExit):
            self.command("open")
        self.assertTrue(self.kernel.closed)
        self.assertFalse(self.config()["open"])

    def test_boot_display_timezone_does_not_leak_enable_references(self):
        self.kernel.boot = "{ sec = 123, usec = 0 } first timezone"
        self.command("install")
        self.kernel.boot = "{ sec = 123, usec = 0 } second timezone"
        self.command("refresh")
        self.assertEqual(len(self.kernel.references), 1)

    def test_open_expires_unless_confirmed(self):
        self.command("install")
        self.command("open")
        self.assertFalse(self.kernel.closed)
        self.clock += 181
        self.command("refresh")
        self.assertTrue(self.kernel.closed)
        self.assertEqual(self.config(), {"open": False, "deadline": 0})
        self.assertNotIn("100.127.249.64", self.kernel.active)

    def test_confirmation_persists_access_but_does_not_reuse_old_boot_token(self):
        self.command("install")
        self.command("open")
        self.command("confirm")
        self.clock += 500
        self.command("refresh")
        self.assertFalse(self.kernel.closed)
        self.kernel.boot = "boot-two"
        self.kernel.references = {"other-app-after-reboot"}
        self.kernel.active = ""
        self.command("refresh")
        self.assertFalse(self.kernel.closed)
        self.command("rollback")
        self.assertEqual(self.kernel.references, {"other-app-after-reboot"})

    def test_route_mismatch_cannot_open_and_missing_interface_has_no_peer_allow_rule(self):
        self.command("install")
        self.kernel.tunnel6 = "utun7"
        with self.assertRaises(SystemExit):
            self.command("open")
        self.assertTrue(self.kernel.closed)
        self.assertNotIn("100.127.249.64", self.kernel.active)
        self.assertNotIn("fd7a:115c:a1e0::532:f941", self.kernel.active)

    def test_tunnel_renumbering_updates_rules_without_global_pf_reload(self):
        self.command("install")
        self.command("open")
        self.kernel.tunnel4 = self.kernel.tunnel6 = "utun7"
        self.command("refresh")
        self.assertIn("on utun7 inet from 100.127.249.64", self.kernel.active)
        self.assertNotIn("on utun4", self.kernel.active)

    def test_system_anchor_reset_is_repaired_before_reopening(self):
        self.command("install")
        self.command("open")
        self.kernel.active = ""
        self.command("refresh")
        self.assertFalse(self.kernel.closed)
        self.assertIn('block drop in quick all label "block-other-inbound"', self.kernel.active)

    def test_earlier_root_pass_rule_causes_persistent_fail_closed(self):
        self.command("install")
        self.kernel.root = "pass quick all\n" + self.kernel.root
        with self.assertRaises(SystemExit):
            self.command("open")
        self.assertTrue(self.kernel.closed)
        self.assertFalse(self.config()["open"])

    def test_transport_exception_is_scoped_to_root_owned_udp_ports_and_tracks_changes(self):
        self.command("install")
        self.command("open")
        self.assertIn('pass in quick on ! utun4 inet proto udp from any to (self) port 54382 user root keep state label "tailscale-transport-v4"', self.kernel.active)
        self.assertIn('pass in quick on ! utun4 inet6 proto udp from any to (self) port 63427 user root keep state label "tailscale-transport-v6"', self.kernel.active)
        self.kernel.ports["udp4"] = 55555
        self.command("refresh")
        self.assertIn("port 55555 user root", self.kernel.active)
        self.assertNotIn("port 54382", self.kernel.active)

    def test_missing_transport_listener_cannot_open_ingress(self):
        self.command("install")
        del self.kernel.ports["udp6"]
        with self.assertRaises(SystemExit):
            self.command("open")
        self.assertTrue(self.kernel.closed)
        self.assertNotIn("100.127.249.64", self.kernel.active)

    def test_qualified_anchor_names_are_accepted_but_an_alphabetically_earlier_child_is_not(self):
        self.kernel.qualified_children = True
        self.command("install")
        self.kernel.earlier_child = "000.before-ours"
        with self.assertRaises(SystemExit):
            self.command("open")
        self.assertTrue(self.kernel.closed)

    def test_missing_anchor_ioctl_error_can_be_recovered_without_global_reload(self):
        self.kernel.missing_anchor_error = True
        self.command("install")
        self.command("open")
        self.kernel.active = ""
        self.command("refresh")
        self.assertFalse(self.kernel.closed)
        self.assertIn("100.127.249.64", self.kernel.active)

    def test_translation_pass_bypass_is_rejected(self):
        self.command("install")
        self.kernel.translation = "rdr pass on en0 proto tcp to any port 80 -> 127.0.0.1 port 8080\n"
        with self.assertRaises(SystemExit):
            self.command("open")
        self.assertTrue(self.kernel.closed)
        self.assertFalse(self.config()["open"])

    def test_boot_hook_delay_closes_ingress_then_restores_only_verified_confirmed_policy(self):
        self.command("install")
        self.command("open")
        self.command("confirm")
        root_rules = self.kernel.root
        self.kernel.root = ""
        with self.assertRaises(SystemExit):
            self.command("refresh")
        self.assertTrue(self.kernel.closed)
        self.assertTrue(self.config()["open"])
        self.kernel.root = root_rules
        self.command("refresh")
        self.assertFalse(self.kernel.closed)

    def test_failed_open_is_not_retried_as_an_open_policy_by_the_daemon(self):
        self.command("install")
        self.kernel.fail_open = True
        with self.assertRaises(SystemExit):
            self.command("open")
        self.assertTrue(self.kernel.closed)
        self.assertFalse(self.config()["open"])
        self.kernel.fail_open = False
        self.command("refresh")
        self.assertTrue(self.kernel.closed)

    def test_unknown_pf_status_cannot_be_treated_as_disabled(self):
        self.kernel.info_override = "unexpected platform output"
        with self.assertRaises(SystemExit):
            self.command("install")
        self.assertFalse(firewall.STATE.exists())
        self.assertTrue(all(call[0] != firewall.TAILSCALE for call in self.kernel.calls))

    def test_install_on_wrong_mac_has_no_side_effects(self):
        self.kernel.addresses = "inet 100.127.249.64 --> 100.127.249.64\n"
        with self.assertRaises(SystemExit):
            self.command("install")
        self.assertFalse(firewall.STATE.exists())
        self.assertFalse(self.kernel.references)
        self.assertTrue(all(call[0] != firewall.TAILSCALE for call in self.kernel.calls))

    def test_cannot_confirm_expired_window(self):
        self.command("install")
        self.command("open")
        self.clock += 181
        with self.assertRaises(SystemExit):
            self.command("confirm")
        self.assertTrue(self.kernel.closed)

    def test_allowlist_is_dual_stack_and_scoped_to_tunnel_not_lan(self):
        self.command("install")
        self.command("open")
        lines = self.kernel.active.splitlines()
        self.assertIn('pass in quick on utun4 inet from 100.127.249.64 to 100.114.90.31 keep state label "rshen-mbp-v4"', lines)
        self.assertIn('pass in quick on utun4 inet6 from fd7a:115c:a1e0::532:f941 to fd7a:115c:a1e0::ae32:5a20 keep state label "rshen-mbp-v6"', lines)
        self.assertEqual(lines[-1], 'block drop in quick all label "block-other-inbound"')
        self.assertEqual(lines[-2], 'block drop in quick on utun4 all label "block-other-tailnet"')
        physical = [line for line in lines if "pass in" in line and "on { en0 }" in line]
        self.assertEqual(len(physical), 3)  # DHCP4, DHCP6, IPv6 neighbour/router discovery only.
        self.assertTrue(all("no state" in line for line in physical))


if __name__ == "__main__":
    unittest.main()
