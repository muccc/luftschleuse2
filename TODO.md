# TODO

Findings from analysing a 2-minute lockd syslog capture (front door + back
door + master controller on real hardware, 2026-12-11) and the related
code, plus the deployment in `../nixos-deployment`. Ordered by priority
within each section. Background and how-tos are in [AGENTS.md](AGENTS.md).

## Work in progress (state as of 2026-12-11)

Two repos are involved; nothing below is pushed or deployed yet.

**luftschleuse2, branch `luftschleuse3`** (ahead of origin):

- `071a477` lockd: re-initialize the display every hour
- `cafdccd` lockd: answer UDP commands and add a status query (replies were
  plain `accepted`/`busy`)
- **Uncommitted, tested:** JSON replies with free-text messages
  (`{"ok", "messages": [{"level": "error"|"notice", "text"}]}`). Reply is
  sent by the main loop after `DoorLogic._network_command()`;
  `Door.get_messages()` provides per-door errors/notices; `status` includes
  them. Files: `command.py`, `door.py`, `doorlogic.py`, `lockd.py`,
  `test_command.py`, new `test_doorlogic_network.py`.
- **Open decision:** door errors (e.g. back door timed out) currently make
  every command `ok: false`, even when the state change itself worked
  (`member` → exit 1). Alternative: only command-related problems are
  errors, door problems become notices.

**nixos-deployment, branch `feat/luftschleuse-ssh-hold-open`** (based on
origin/main `ce30e41`):

- `15c1efb` keep door SSH sessions open for 10 s (some SSH clients close
  the window immediately)
- `0a623bd` `door-command` script (`static/luftschleuse/door-command.py`)
  used by all SSH forced commands; polls lockd `status` for up to 10 s
- **Uncommitted:** `door-command.py` updated to the JSON message protocol
  above. Must go together with the uncommitted lockd change.
- Unrelated local changes of the user in that repo (`.envrc`,
  `flake.nix`, `lib/humanoids.nix`) — do not commit them with this work.

**To ship:** commit both uncommitted parts → push `luftschleuse3` → in
nixos-deployment `nix flake update luftschleuse2`, commit on the branch →
push branch (`git push -u origin feat/luftschleuse-ssh-hold-open`, it
tracks origin/main by default) → merge → manual deploy (comin is off for
this host). Deploying the script without the new lockd makes it report
"lockd did not answer" although the command was executed.

## lockd

- [ ] **Escape outgoing serial data.** `SerialInterface.writeMessage`
  ([serialinterface.py](software/lockd/lockd/serialinterface.py)) does not
  escape `\` (0x5C) since the Python 3 port: iterating `bytes` yields ints,
  so `b != b"\\"` is always true. Any 0x5C in an encrypted payload is sent
  raw and the receiver sees a frame start/end instead. Hits ~6 % of door
  commands (1 − (255/256)^16). Fix: `message.replace(b"\\", b"\\\\")`, plus
  a unit test.
- [ ] **Stop door traffic colliding on the bus.** lockd sends the next door's
  command a fixed 20 ms after the previous one (`delay=0.02` in
  [door.py](software/lockd/lockd/door.py)). Front door replies take
  14–100 ms (median 25 ms), so many collide with the master controller
  forwarding the back door command. Send the next command only after the
  reply arrived or a timeout (e.g. 100 ms) expired. See the "Hack to avoid
  collisions" comment in `SerialInterface.run`.
- [ ] **Log door timeouts.** `Door.timedout` changes are not logged at
  warning level, so an unresponsive door (see back door below) goes
  unnoticed. Warn when a door times out and when it comes back.
- [ ] **Typo in `DisplayLogic`:** `self.ttention = True`
  ([displaylogic.py](software/lockd/lockd/displaylogic.py)) — a `BAD KEY`
  door never triggers the ATTENTION blink.
- [ ] **Fix remaining ruff errors** in `display.py` (`!= None`) and
  `display_controller.py` (unused `from . import display` shadowed by
  a parameter).
- [ ] **Log into the journal.** lockd only logs via UDP syslog to
  127.0.0.1:23514, where nothing listens on the Pi; only `print()` output
  and tracebacks reach journald/Loki. Add a stderr handler with syslog
  priority prefixes (`<3>`, `<4>`, `<6>`, `<7>`; systemd parses them) and
  its own level option (e.g. `journal_level`, default `info`), always on,
  so the unmanaged `/root/lockd.cfg` does not need changes. Keep debug on
  UDP only (~25 lines/s).
- [ ] **Fix the failing `DoorTest` tests** (6 failures on a clean checkout).
- [x] Re-initialize the LCD every hour (071a477).
- [x] Stop redrawing the display without changes (75e0141): `changed` was
  never reset, so the full frame was re-sent every 2 s.
- [ ] **Real display shows no ATTENTION blink** although lockd renders it
  (back door TIMEOUT). Check what the LCD actually shows: bottom rows cut
  off, or frames not reaching the LCD (stale image → see "Display going
  dark").
- [x] UDP command replies + `status` query (cafdccd, follow-up uncommitted).

## Master controller firmware

- [ ] **Reset the bus receive buffer at frame end.** `bus_readFrame`
  ([bus_handler.c](software/common/bus_handler.c)) only resets `fill` on a
  frame start. If the start bytes are lost (collision, RX disabled while
  transmitting), the next frame is appended to the previous one. In the
  capture 36 of 263 front door replies arrived as "previous 16 bytes + new
  data" and were dropped by lockd. Reset `fill = 0` after `SERIAL_END`.
  Same pattern in `serial_readFrame`
  ([serial_handler.c](software/mastercontroller/serial_handler.c)).
  Shared with the lock controller, so both need reflashing.
- [ ] **Enable the watchdog.** It is explicitly disabled in
  [main.c](software/mastercontroller/main.c). A hung master controller
  currently stays hung (display, LEDs and buttons frozen).
- [ ] **LCD init timing.** The PCF8833 needs ~120 ms after Sleep Out (`0x11`)
  before the next command; `lcd_init` sends Display On (`0x29`)
  immediately ([lcd.c](software/mastercontroller/lcd.c)).
- [ ] **Display command `0x03` reads the wrong bytes.** It uses `data[0..4]`
  where `data[0]` is the command byte itself; should be `data[1..5]`
  ([display_process.c](software/mastercontroller/display_process.c)).
  Currently unused by lockd.
- [ ] **Master supply voltage reads 0.0 V.** Check whether the ADC input is
  wired or the measurement is just not implemented.

## Back door

- [ ] **Back door (address `B`) never answers.** Urgent: `ssh open@…`
  (command `unlock`) unlocks the *back* door, so keyholders using it
  cannot get in. 307 commands in 2 minutes,
  0 replies, not even a `SYNCME` (lockd's tx sequence for it is still at
  ~3962, the front door is at ~10^9). The lock controller only stays
  silent when it cannot decrypt the packet (wrong key → "bad magic") or
  never receives it. Check, in this order:
  1. AES key in `back-door/door-config.h` vs. `[Back Door] key` in the
     deployed lockd config.
  2. Power, RS485 wiring (A/B swapped?), LEDs.
  3. `NODE_ADDRESS` the controller was flashed with.
  4. Serial console on the controller: `Got packet` + `bad magic` means
     key; nothing at all means wiring/power/address.
- [ ] Remove the back door from the config if it is not supposed to be
  installed. Its permanent TIMEOUT also makes the display blink
  ATTENTION and redraw (~5.5 kB over serial) every ~2 s.

## Display going dark after a few hours

Hourly re-init is in place (see above). If the display still goes dark,
note when it happens:

- Do panel LEDs/buttons still react, and does lockd still log
  `Received data from address b'0'`? If not → master controller hang
  (see watchdog).
- Does restarting lockd bring the display back? If not → hardware
  (backlight, power, connector).

## Deployment (`../nixos-deployment/hosts/luftschleuse/`)

- [ ] **Dead config in nix.** `environment.etc."lockd.cfg"` (zero keys,
  `serialdevice = /dev/null`) is unused; the service runs
  `lockd /root/lockd.cfg`, which is unmanaged (keeps keys out of the nix
  store). Remove the `/etc` config or replace it with a comment.
- [ ] **Restart limits.** `Restart=always` without `RestartSec` hits the
  systemd start limit (5 in 10 s) and then stays down. Add
  `RestartSec=2`, `StartLimitIntervalSec=0`.
- [x] ~~Sequence number files in `/tmp`~~: only in the dead nix config. The
  production config ([docs/lockd.cfg](docs/lockd.cfg)) uses `/root/…`,
  which persists. (`/var/lib/lockd` would still be cleaner.)
- [ ] Drop `hostapd` from the lockd service `path` (integration in
  `announce.py` is commented out). Consider not running lockd as root.

## To check on the Pi

- `[Back Door] key` in `/root/lockd.cfg` vs. `software/back-door/door-config.h`
  on the machine the firmware was built on (never paste keys). Address and
  sequence file are already confirmed in [docs/lockd.cfg](docs/lockd.cfg).
- `vcgencmd get_throttled` — under-voltage (power supply is known to be
  marginal, CPU governor set to powersave because of it).
- `systemctl status lockd`, `journalctl -u lockd` — restarts, crashes.
