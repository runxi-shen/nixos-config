# runxi-mbp: host-only firewall

Only **rshen-mbp**, using its authenticated Tailscale IPv4/IPv6 addresses, may
start new application connections to this Mac. Other tailnet and LAN devices
are denied. Loopback, outbound connections and their replies remain allowed.
Physical Ethernet/Wi-Fi interfaces also permit DHCP and IPv6 neighbour/router
discovery. Tailscale's encrypted UDP transport is admitted only at its discovered
IPv4/IPv6 ports, outside the verified Tailscale tunnel, and only while the
destination socket is root-owned; an ordinary app cannot reuse a stale port to
gain access. Those outer packets are authenticated
by tailscaled; the decrypted application traffic is still subject to the peer
allowlist. These infrastructure exceptions do not open other application services.
Bonjour/AirDrop discovery may stop working. Tailscale SSH stays disabled by design;
SSH uses the separately restricted, public-key-only OpenSSH server.

This uses the existing `com.apple/*` PF hook, in a dedicated first child anchor
`com.apple/000.runxi-workstation`. It never replaces `/etc/pf.conf`, reloads the
root PF ruleset, flushes global states, or edits shared tailnet policy. It owns a
PF enable reference, so rollback releases only its reference, not those owned by
other applications. The reference is tracked per boot.

The Tailscale interface is verified using both routes and this node's addresses;
it is not permanently hardcoded as `utun4`. A root LaunchDaemon checks it every
10 seconds and updates only our anchor. Without a verified tunnel and both
encrypted transport listeners, no peer allow rules are installed and Tailscale
ingress stays closed. Before the first refresh of each boot it closes the
persisted Tailscale gate, then reopens only after PF verification. A changed root
ruleset or an earlier anchor fails closed until the hook becomes valid again. Local root
can change any firewall; this is not protection against a compromised local OS.

The installer copies a root-owned helper and LaunchDaemon outside the checkout.
It intentionally does not run a full nix-darwin activation or Homebrew. Changes
to this script are not automatically installed: review them, roll back the old
installation, then reinstall. Installation initially requires PF disabled and
an empty PF state table. Do not use this on another host without reviewing it.

## 1. Preview and install — on runxi-mbp, locally

```sh
cd ~/Projects/software/nixos-config
/usr/bin/python3 -I scripts/workstation-firewall.py preview
sudo /usr/bin/python3 -I scripts/workstation-firewall.py install
```

The first command uses macOS's own PF parser but changes nothing. The second
installs the firewall **with Tailscale ingress still blocked**. If installation
fails after creating its state directory, it attempts to remove only its own
anchor, helper, daemon and enable reference. Failure still keeps Tailscale
shields up. Reference records are fsynced and replaced atomically. If PF returns
an unknown enable-token format, the ownership journal stops further acquisitions
and keeps recovery files; inspect `sudo /sbin/pfctl -s References` locally rather
than guessing ownership or retrying install. Inspect any error; never compensate
with a global PF flush/disable.

Check new outbound connections before proceeding:

```sh
curl -I --connect-timeout 5 --max-time 15 https://github.com
nc -G 5 -vz 100.107.101.71 22  # spirit
nc -G 5 -vz 100.93.122.65 22   # oppy
nc -G 5 -vz 100.117.220.62 22  # karkinos
sudo /usr/bin/python3 -I /Library/PrivilegedHelperTools/org.runxi.workstation-firewall status
```

Initial activation does not flush states or kill sockets. Outbound TCP permits
mid-stream packets so existing outbound sessions can acquire state. Test *new*
connections; this is not a tool for terminating pre-existing OS sockets.

## 2. Open a three-minute test window

Have the other Mac and an existing lab-server terminal ready first. On runxi-mbp:

```sh
sudo /usr/bin/python3 -I /Library/PrivilegedHelperTools/org.runxi.workstation-firewall open
```

This verifies the active hook/rules, enables normal Tailscale ingress, and starts
a deadline. The daemon closes Tailscale ingress again within about 10 seconds of
expiry unless you confirm. PF remains installed. A missing/failing daemon cannot
provide this deadline; keep local access and do not unload it during testing.

**From rshen-mbp**, both connections must work with the supplied existing key:

```sh
ssh -4 -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 runxishen@100.114.90.31
ssh -6 -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 -l runxishen fd7a:115c:a1e0::ae32:5a20
```

**Denied checks — do not skip:**

- On runxi-mbp, get its **current** LAN address with `/usr/sbin/ipconfig getifaddr en0`.
  From rshen-mbp, `nc -G 3 -vz THAT_ADDRESS 22` must time out: its LAN source
  address is deliberately not allowed. Do not reuse an earlier DHCP address.
- From an existing terminal on another tailnet device, e.g. your lab-server
  session, `nc -w 3 -vz 100.114.90.31 22` must fail. Do not reconfigure that host.
- Inspect `status` locally: `block-other-tailnet` must increase for the denied
  tailnet probe, and `block-other-inbound` for the LAN probe. A passing syntax/unit
  test does **not** prove PF sees packets
  injected by Tailscale on this macOS build. If the other tailnet device can
  connect, immediately `close`; do not confirm.
- Repeat new outbound connections and DNS lookups after opening the window.

Only after positive **and** negative checks pass, on runxi-mbp:

```sh
sudo /usr/bin/python3 -I /Library/PrivilegedHelperTools/org.runxi.workstation-firewall confirm
```

Confirmed policy persists across boots and tunnel renumbering. Before treating
this as an unattended workstation, test a reboot while physically present, with
FileVault unlock access. Boot-time LaunchDaemon ordering and VPN/system rules
must be tested; no claim of pre-login or zero-window boot isolation is made
without that check. Do not leave the machine unattended until it passes.

## Close or roll back — locally

```sh
# Keep PF, but block all Tailscale ingress again.
sudo /usr/bin/python3 -I /Library/PrivilegedHelperTools/org.runxi.workstation-firewall close

# Remove this firewall only; leave Tailscale ingress blocked.
sudo /usr/bin/python3 -I /Library/PrivilegedHelperTools/org.runxi.workstation-firewall rollback
```

The source script's `rollback` command also works if a partial installation left
no installed helper. Never use `pfctl -d`, `pfctl -F all`, or root `pfctl -f` as a
shortcut. No client private keys, passwords or tailnet API credentials are used.

## Checks and limitations

`nix flake check` runs control-plane unit tests with OS commands replaced by a
fake. They cover closed installation, deadline expiry, failed opens, route
mismatch/renumbering, anchor resets, boot-scoped references and isolated rollback.
They do not evaluate real packets. The preview validates syntax with macOS PF;
the positive/negative probes above are required to validate live enforcement.

Ponytail review caught the missing explicit WireGuard transport exception; this
now uses actual daemon-owned ports rather than assuming 41641 (this Mac uses
54382 for IPv4 and 63427 for IPv6 at review time). It also prompted earlier gate
closure and qualified-anchor-name handling. Its proposed change to anchor order
was rejected: this Mac's `pf.conf(5)` explicitly specifies alphabetical evaluation
of wildcard children, not load order. A regression test covers an alphabetically
earlier sibling even when the listing is unsorted. Follow-up review found no
remaining must-fix issue and prompted atomic reference bookkeeping with release
on write failure, a journal against repeated unknown-token acquisitions, and
accurate closed-gate messages. Root-only metadata and actual packet enforcement
still require the staged live checks above.
