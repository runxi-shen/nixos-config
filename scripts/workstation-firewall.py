#!/usr/bin/python3
"""Host-only PF firewall. Run preview unprivileged; administrative commands need sudo.

Uses Apple's existing com.apple/* hook. Never reloads the main PF ruleset or
flushes global states. Tailscale ingress is opened only after explicit `open`,
and closes again after three minutes unless `confirm` succeeds.
"""

import argparse
import fcntl
import ipaddress
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import subprocess
import sys
import tempfile
import time

ANCHOR = "com.apple/000.runxi-workstation"
LABEL = "org.runxi.workstation-firewall"
HELPER = Path("/Library/PrivilegedHelperTools") / LABEL
PLIST = Path("/Library/LaunchDaemons") / (LABEL + ".plist")
STATE = Path("/var/db/runxi-workstation-firewall")
TAILSCALE = "/run/current-system/sw/bin/tailscale"
PEER4 = "100.127.249.64"
PEER6 = "fd7a:115c:a1e0::532:f941"
SELF4 = "100.114.90.31"
SELF6 = "fd7a:115c:a1e0::ae32:5a20"


def run(*args):
    return subprocess.run(args, check=True, text=True, capture_output=True, timeout=10).stdout


def route_interface(address):
    family = ("-inet6",) if ":" in address else ()
    result = run("/sbin/route", "-n", "get", *family, address)
    match = re.search(r"^\s*interface: (\w+)\s*$", result, re.MULTILINE)
    return match.group(1) if match else None


def interfaces():
    physical = sorted(name for name in run("/sbin/ifconfig", "-l").split()
                      if re.fullmatch(r"(?:en|bridge)\d+", name))
    try:
        tunnel = route_interface(PEER4)
        if not tunnel or not re.fullmatch(r"utun\d+", tunnel):
            return None, physical
        if route_interface(PEER6) != tunnel:
            return None, physical
        addresses = run("/sbin/ifconfig", tunnel)
        if not re.search(r"\binet " + re.escape(SELF4) + r"\s", addresses):
            return None, physical
        ipv6 = re.findall(r"\binet6 ([^\s%]+)", addresses)
        if ipaddress.ip_address(SELF6) not in map(ipaddress.ip_address, ipv6):
            return None, physical
        return tunnel, physical
    except subprocess.SubprocessError:
        return None, physical


def transport_ports():
    try:
        job = run("/bin/launchctl", "print", "system/com.tailscale.tailscaled")
        pid = re.search(r"^\s*pid = (\d+)\s*$", job, re.MULTILINE)
        if not pid:
            return {}
        listeners = {"udp4": set(), "udp6": set()}
        for line in run("/usr/sbin/netstat", "-anv", "-p", "udp").splitlines():
            fields = line.split()
            if len(fields) < 4 or fields[0] not in listeners:
                continue
            if not re.search(r":" + pid.group(1) + r"(?:\s|$)", line):
                continue
            address = re.fullmatch(r"\*\.(\d+)", fields[3])
            if address and 0 < int(address.group(1)) < 65536:
                listeners[fields[0]].add(int(address.group(1)))
        if any(len(ports) != 1 for ports in listeners.values()):
            return {}
        return {"inet": listeners["udp4"].pop(), "inet6": listeners["udp6"].pop()}
    except subprocess.SubprocessError:
        return {}


def rules(tunnel, physical, transport=None):
    # TCP flags any admits outbound mid-stream packets from pre-firewall sessions.
    lines = [
        "pass quick on lo0 all no state",
        "pass out quick proto tcp all flags any keep state",
        "pass out quick all keep state",
    ]
    for family, version in [("inet", "v4"), ("inet6", "v6")]:
        if transport and family in transport:
            port = transport[family]
            if type(port) is not int or not 0 < port < 65536:
                raise ValueError("Invalid encrypted transport port")
            # Root socket ownership prevents an ordinary app reusing a stale port.
            underlay = " on ! " + tunnel if tunnel else ""
            lines.append(f'pass in quick{underlay} {family} proto udp from any to (self) port {port} user root keep state label "tailscale-transport-{version}"')
    if physical:
        if not all(re.fullmatch(r"(?:en|bridge)\d+", name) for name in physical):
            raise ValueError("Invalid physical interface")
        lan = "{ " + " ".join(physical) + " }"
        lines += [
            f"pass in quick on {lan} inet proto udp from any port 67 to {{ 255.255.255.255 (self) }} port 68 no state",
            f"pass in quick on {lan} inet6 proto udp from fe80::/10 port 547 to {{ fe80::/10 ff02::/16 (self) }} port 546 no state",
            f"pass in quick on {lan} inet6 proto ipv6-icmp from {{ fe80::/10 :: }} to {{ fe80::/10 ff02::/16 (self) }} icmp6-type {{ 133 134 135 136 }} no state",
        ]
    if tunnel:
        if not re.fullmatch(r"utun\d+", tunnel):
            raise ValueError("Invalid Tailscale interface")
        lines += [
            f'pass in quick on {tunnel} inet from {PEER4} to {SELF4} keep state label "rshen-mbp-v4"',
            f'pass in quick on {tunnel} inet6 from {PEER6} to {SELF6} keep state label "rshen-mbp-v6"',
            f'block drop in quick on {tunnel} all label "block-other-tailnet"',
        ]
    lines.append('block drop in quick all label "block-other-inbound"')
    return "\n".join(lines) + "\n"


def shield(closed):
    run(TAILSCALE, "set", "--ssh=false", "--shields-up=" + str(closed).lower())


def write_record(path, value):
    temporary = path.with_suffix(path.suffix + ".new")
    with temporary.open("w") as file:
        json.dump(value, file)
        file.flush()
        os.fsync(file.fileno())
    temporary.replace(path)


def write_state(config):
    write_record(STATE / "config.json", config)


def verify_hook():
    # A pass/quick before Apple's hook could bypass our anchor entirely.
    root_rules = run("/sbin/pfctl", "-sr").splitlines()
    for line in root_rules:
        if line == 'anchor "com.apple/*" all':
            break
        if not line.startswith("scrub-anchor "):
            raise RuntimeError("Unexpected rules before Apple's hook; refusing to open ingress")
    else:
        raise RuntimeError("Apple's com.apple/* filter hook is absent")
    children = anchor_children("com.apple")
    # pf.conf(5): wildcard anchors evaluate immediate children alphabetically.
    if not children or sorted(children)[0] != ANCHOR.split("/")[1]:
        raise RuntimeError("Our anchor is not first under Apple's hook: " + repr(children))
    # Translation rules with `pass` bypass all later filter rules, including ours.
    pending = [""]
    visited = 0
    while pending:
        path = pending.pop()
        visited += 1
        if visited > 64:
            raise RuntimeError("Unexpectedly large PF anchor tree; review it locally")
        scope = ("-a", path) if path else ()
        translations = run("/sbin/pfctl", *scope, "-sn")
        if re.search(r"^(?:nat|rdr|binat)\s+pass\b", translations, re.MULTILINE):
            raise RuntimeError("A translation/pass rule bypasses filtering; ingress stays closed")
        for child in anchor_children(path):
            pending.append(path + "/" + child if path else child)


def anchor_children(path):
    scope = ("-a", path) if path else ()
    return [name.rsplit("/", 1)[-1] for name in run("/sbin/pfctl", *scope, "-s", "Anchors").split()]


def enabled():
    status = re.search(r"^Status:\s+(Enabled|Disabled)\b", run("/sbin/pfctl", "-s", "info"), re.MULTILINE)
    if not status:
        raise RuntimeError("Cannot determine PF status; refusing to assume it is disabled")
    return status.group(1) == "Enabled"


def active_rules():
    try:
        return run("/sbin/pfctl", "-a", ANCHOR, "-sr")
    except subprocess.CalledProcessError:
        children = anchor_children("com.apple")
        if ANCHOR.split("/")[1] not in children:
            return ""  # The anchor has not been created, or was lost at reboot.
        raise


def refresh(config):
    if config.get("deadline") and time.time() >= config["deadline"]:
        config.update(open=False, deadline=0)
        write_state(config)
    boot = run("/usr/sbin/sysctl", "-n", "kern.boottime").split("}", 1)[0].strip()
    reference_file = STATE / "enable.json"
    reference = json.loads(reference_file.read_text()) if reference_file.exists() else {}
    if reference.get("boot") != boot:
        shield(True)  # Close persisted ingress before the first refresh of a boot.
    tunnel, physical = interfaces()
    transport = transport_ports()
    ready = tunnel and len(transport) == 2
    candidate = rules(tunnel if config["open"] and ready else None, physical, transport)
    rulefile = STATE / "rules.conf"
    previous = rulefile.read_text() if rulefile.exists() else None
    expected_file = STATE / "loaded.rules"
    active = active_rules()
    expected = expected_file.read_text() if expected_file.exists() else None
    if candidate != previous or active != expected:
        shield(True)
        newfile = STATE / "rules.new"
        newfile.write_text(candidate)
        run("/sbin/pfctl", "-n", "-a", ANCHOR, "-f", str(newfile))
        run("/sbin/pfctl", "-a", ANCHOR, "-f", str(newfile))
        newfile.replace(rulefile)
        (STATE / "loaded.rules").write_text(run("/sbin/pfctl", "-a", ANCHOR, "-sr"))
    verify_hook()
    # A persisted token belongs to one boot, not to the next kernel's PF.
    if reference.get("boot") != boot:
        attempt = STATE / "enable-attempt.json"
        if attempt.exists() and json.loads(attempt.read_text())["boot"] == boot:
            raise RuntimeError("Incomplete PF enable attempt; inspect pfctl -s References before retrying")
        write_record(attempt, {"boot": boot})
        # -E/-X owns a reference, unlike disabling PF globally with -d.
        result = subprocess.run(["/sbin/pfctl", "-E"], check=True, text=True, capture_output=True, timeout=10)
        token = re.search(r"Token\s*:\s*(\d+)", result.stdout + result.stderr)
        if not token:
            raise RuntimeError("PF enabled but returned no understood token; reference attempt kept for recovery")
        try:
            write_record(reference_file, {"boot": boot, "token": token.group(1)})
        except OSError:
            run("/sbin/pfctl", "-X", token.group(1))
            attempt.unlink()
            raise
        attempt.unlink()
    if not enabled():
        raise RuntimeError("PF unexpectedly disabled; ingress stays closed")
    loaded = run("/sbin/pfctl", "-a", ANCHOR, "-sr")
    if loaded != (STATE / "loaded.rules").read_text():
        raise RuntimeError("Active firewall differs from the installed rules")
    shield(not (config["open"] and ready))
    return ready


def install():
    if STATE.exists() or HELPER.exists() or PLIST.exists():
        raise RuntimeError("Already installed or partial install exists; inspect status/rollback first")
    if not interfaces()[0]:
        raise RuntimeError("Installer targets runxi-mbp's known Tailscale addresses; verified tunnel missing")
    if enabled():
        raise RuntimeError("Initial installation requires PF disabled; inspect existing firewall first")
    if not re.search(r"current entries\s+0\b", run("/sbin/pfctl", "-s", "info")):
        raise RuntimeError("Initial installation requires an empty PF state table")
    # Close tailnet ingress before touching PF, including on failed installation.
    shield(True)
    STATE.mkdir(mode=0o700)
    write_state({"open": False, "deadline": 0})
    shutil.copyfile(Path(__file__).resolve(), HELPER)
    HELPER.chmod(0o755)
    definition = {
        "Label": LABEL,
        "ProgramArguments": ["/usr/bin/python3", "-I", str(HELPER), "refresh"],
        "RunAtLoad": True,
        "StartInterval": 10,
        "StandardOutPath": str(STATE / "service.log"),
        "StandardErrorPath": str(STATE / "service.log"),
    }
    PLIST.write_bytes(plistlib.dumps(definition))
    PLIST.chmod(0o644)
    refresh({"open": False, "deadline": 0})
    run("/bin/launchctl", "bootstrap", "system", str(PLIST))
    print("Installed. Ingress remains closed. Check outbound connectivity, then use open.")


def rollback():
    shield(True)
    write_state({"open": False, "deadline": 0})  # Keep closed intent if a later cleanup step fails.
    attempt = STATE / "enable-attempt.json"
    reference_file = STATE / "enable.json"
    if attempt.exists():
        boot = run("/usr/sbin/sysctl", "-n", "kern.boottime").split("}", 1)[0].strip()
        reference = json.loads(reference_file.read_text()) if reference_file.exists() else {}
        if json.loads(attempt.read_text())["boot"] == boot and reference.get("boot") != boot:
            raise RuntimeError("PF enable ownership incomplete; inspect pfctl -s References; recovery files kept")
    stopped = subprocess.run(["/bin/launchctl", "bootout", "system/" + LABEL], capture_output=True, timeout=10)
    if stopped.returncode:
        try:
            run("/bin/launchctl", "print", "system/" + LABEL)
        except subprocess.CalledProcessError:
            pass  # No registered job, as with an install that failed before bootstrap.
        else:
            raise RuntimeError("Could not unload our daemon; ingress closed, files kept for recovery")
    if active_rules():
        run("/sbin/pfctl", "-a", ANCHOR, "-F", "rules")
    if reference_file.exists():
        reference = json.loads(reference_file.read_text())
        if reference["boot"] == run("/usr/sbin/sysctl", "-n", "kern.boottime").split("}", 1)[0].strip():
            run("/sbin/pfctl", "-X", reference["token"])
    PLIST.unlink(missing_ok=True)
    HELPER.unlink(missing_ok=True)
    shutil.rmtree(STATE)
    print("Removed only our anchor and PF enable reference. Tailscale ingress stays closed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["preview", "install", "refresh", "status", "open", "confirm", "close", "rollback"])
    command = parser.parse_args().command
    if command == "preview":
        tunnel, physical = interfaces()
        transport = transport_ports()
        content = rules(tunnel if len(transport) == 2 else None, physical, transport)
        with tempfile.NamedTemporaryFile(mode="w") as file:
            file.write(content)
            file.flush()
            run("/sbin/pfctl", "-n", "-a", ANCHOR, "-f", file.name)
        print(content, end="")
        print("Syntax valid. Tailscale interface: " + str(tunnel) + "; transport: " + repr(transport))
        return
    if os.geteuid() != 0:
        raise RuntimeError("Use sudo for administrative commands")
    os.umask(0o077)
    if command == "install":
        existed = STATE.exists()
        try:
            install()
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError):
            if not existed and STATE.exists():
                rollback()
            raise
        return
    if not STATE.exists():
        raise RuntimeError("Not installed")
    with (STATE / "lock").open("w") as lock:
        # launchd must not queue refresh jobs behind an interactive command.
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        config = json.loads((STATE / "config.json").read_text())
        if command == "rollback":
            rollback()
            return
        if command == "status":
            print(json.dumps(config))
            print(run("/sbin/pfctl", "-s", "info"))
            print(run("/sbin/pfctl", "-a", ANCHOR, "-vvsr"))
            return
        if command == "close":
            config = {"open": False, "deadline": 0}
            write_state(config)
        if command == "open":
            run("/bin/launchctl", "print", "system/" + LABEL)
            if not refresh(config):
                raise RuntimeError("Verified Tailscale interface/transport is unavailable")
            config = {"open": True, "deadline": time.time() + 180}
            write_state(config)
        if command == "confirm":
            run("/bin/launchctl", "print", "system/" + LABEL)
            if not interfaces()[0]:
                raise RuntimeError("Cannot confirm without the verified Tailscale interface")
            if not config["open"] or not config["deadline"] or time.time() >= config["deadline"]:
                raise RuntimeError("No active test window to confirm; use open again")
            if not refresh(config):
                raise RuntimeError("Cannot confirm without verified Tailscale transport")
            if not config["open"] or time.time() >= config["deadline"]:
                raise RuntimeError("Test window expired during confirmation; use open again")
            config["deadline"] = 0
            write_state(config)
        ready = refresh(config)
        if command != "refresh":
            message = "Ingress closed."
            if ready and config["open"]:
                message = "Ingress open; confirm within 180 seconds." if config["deadline"] else "Ingress open with verified rules."
            print(message)


def entrypoint():
    try:
        main()
    except BlockingIOError:
        sys.exit("Another firewall operation is running; retry shortly.")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        # Any administrative error leaves tailnet access fail-closed.
        command = sys.argv[1] if len(sys.argv) > 1 else ""
        if os.geteuid() == 0 and command not in {"preview", "status"} and (STATE / "config.json").exists():
            if command != "refresh":
                try:
                    write_state({"open": False, "deadline": 0})
                except OSError:
                    pass
            try:
                shield(True)
            except (OSError, subprocess.SubprocessError):
                pass
        sys.exit(str(error))


if __name__ == "__main__":
    entrypoint()
