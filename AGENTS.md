# AGENTS.md

This file provides guidance to AI coding assistants when working with code in this repository.

## Overview

luftschleuse2 is the door access system of muCCC. Background: http://wiki.muc.ccc.de/luftschleuse2:overview, simulation: http://wiki.muc.ccc.de/luftschleuse2:simulation. Active branch is `luftschleuse3`.

Three tiers (see `docs/LOCK-BUS-PROTOCOL.md` for the authoritative protocol spec):

- **Master** – embedded Linux box running `lockd` (Python, `software/lockd/`). Holds all policy.
- **Master Controller** – AVR (`software/mastercontroller/`), connected to the Master via USB/serial. Drives the control panel (buttons, LEDs, LCD) and bridges frames between the Master and the RS485 bus.
- **Lock Controllers** – AVR (`software/lockcontroller/`), one per door on the RS485 bus. Drive the physical lock.

## Protocol essentials (needed to touch either side)

- Framing: `\` + channel byte + data + `\` + `9`. Channel `'0'` = Master Controller, `'A'`/`'B'`... = lock controllers. Master Controller forwards frames not addressed to itself.
- Payload is a 16-byte packet, `<IB5s6s`: seq (u32 LE), cmd, 5 bytes params, magic `SESAME`. Lock controller packets are AES-128 encrypted per block (ECB, no chaining) with a per-door key; Master Controller packets are not encrypted.
- Replay protection: receivers persist a *min rx sequence number* plus a leap (`rx_sequence_leap`, ~2^15) to flash/file, so not every packet causes a write. A packet with too-low seq triggers a `SYNCME` sync packet carrying the minimum acceptable seq; the sender then jumps its tx seq.
- Master periodically sends the desired door state; lock controller answers with its input/door state. If commands stop arriving, the lock controller locks the door. Keep this fail-safe behaviour intact.

Any change to packet layout, magic values or sequence handling must be made consistently in `software/common/packet.c`, `software/lockcontroller/sequence_numbers.c` and `software/lockd/lockd/packet.py` / `door.py`.

## lockd (Python daemon)

Located in `software/lockd/`, managed with **uv** (Python ≥3.9; Nix flake pins 3.12). Formatted with **ruff**.

```sh
cd software/lockd
uv sync                                         # install deps incl. dev group
uv run python -m unittest lockd/test_*.py      # all tests (same as ./test_all)
uv run python -m unittest lockd.test_doorlogic  # one module
uv run python -m unittest lockd.test_doorlogic.DoorLogicTest.test_initial_state  # one test
uv run ruff format .
uv run ruff check .
uv run lockd lockd-udp.cfg                      # run against simulated bus
```

Note: the `lockd.test_door.DoorTest` tests currently fail (6 failures) on a clean checkout.

Nix alternative: `direnv`/`nix develop` from repo root gives an editable venv (flake reads `software/lockd/uv.lock` via uv2nix); `nix build` produces the runtime venv.

### Architecture

`lockd/lockd.py` (`Lockd`, `main`) builds everything from an INI config (`configparser`, path passed as argv[1]):

- Sections with `type = door` → `Door` objects keyed by bus address. `[Master Controller]` → `MasterController` + button/LED pin maps. `[Display]` selects display backend (`Nokia_1600` over serial, `simulation` pygame, `network`, `None`). `[Status Receiver]` → `Announcer` (UDP state broadcast, bound on IPv6 port 2080).
- `SerialInterface` speaks the framing; `serialdevice = udp` switches to a UDP socket so lockd can talk to the C simulators instead of hardware.
- Single-threaded main loop `Lockd.process()`: drain serial messages → dispatch by address to `Door.update` / `MasterController.update` → pop one event from the shared `input_queue` → `DoorLogic.policy(...)` → call `tick()` on every component.
- Inputs (door buttons, panel buttons, UDP commands on 127.0.0.1:2323 via `command.py`) are all pushed as dicts (`origin_name`, `origin_type`, `input_name`, `input_type`, `input_value`) into `input_queue`. `DoorLogic` (`doorlogic.py`) is the central state machine (DOWN/CLOSED/MEMBER/OPEN/PUBLIC) and notifies state listeners: `UserInterfaceLogic` (panel LEDs), `DisplayLogic` → `DisplayController` (rate-limited rendering), `Announcer`.
- `Door` keeps per-door tx/rx sequence numbers, persists the rx seq to `sequence_number_container_file`, and encrypts with the configured key.
- `open`/`close` shell scripts send `unlock`/`lock` via UDP to port 2323.

Config samples: `lockd.cfg` (hardware), `lockd-udp.cfg` (simulation), `lockd-dev-null.cfg`. Note the key name is spelled `inital_unlock` in configs and code.

## AVR firmware (C)

- `software/common/` – shared code (bus framing `bus_handler`, `packet`, AES wrapper, UART, ADC, timer).
- `software/lockcontroller/` – lock controller sources. Door hardware variants are selected at compile time via `DOOR_MODEL` (`door-1.c`/`door-2.c`/`door-3.c`, mock), plus `NODE_ADDRESS` and `AES_KEY` from `door-config.h`.
- Per-door build dirs `front-door/`, `back-door/`, `demo-door/` contain only a `door-config.h` and a WinAVR-style Makefile (ATmega644p, 18.432 MHz) that compiles `../lockcontroller` + `../common` sources. Build from the door dir: `make`, flash: `make program` (avrdude). `door-config.h` in the cwd is what makes the build door-specific; never commit real keys.
- `software/mastercontroller/` – master controller firmware (serial ↔ bus bridge, panel, LCD).
- `software/avr-crypto-lib/` – vendored third-party AES; don't modify.

## Simulation

Native (host) builds of the firmware with mocks for IO/EEPROM/ADC/LCD, linked against ncurses + OpenSSL:

- `software/lockcontroller_simulation/`, `front-door_simulation/`, `back-door_simulation/` → `lockcontroller_simulator`
- `software/mastercontroller_simulation/` → `mastercontroller_simulator`

Build with `make` in the respective dir (`-DNATIVE_TARGET`, `-Werror`). The simulated UART (`uart-network-bridge.c`) uses UDP multicast 239.0.0.1:6000, which is how lockd (`serialdevice = udp`) and the simulators share a virtual bus.

## Other

- `software/cb/rootfs/` – legacy overlay for the old OpenWrt-style Master root filesystem. Production now runs NixOS, see "Deployment" below.
- `hardware/` (Eagle), `laser/`, `docs/*.graphml` – PCB, enclosure and diagrams; not code.

## Deployment (production)

Deployed by `../nixos-deployment` (git.muc.ccc.de/infra/nixos-deployment), host `luftschleuse` (Raspberry Pi), files in `hosts/luftschleuse/`:

- lockd comes from the flake input `github:muccc/luftschleuse2/luftschleuse3`; a lockd change reaches the door only after push + `nix flake update luftschleuse2` in nixos-deployment + manual deploy (comin auto-deploy is disabled for this host).
- The systemd unit runs `lockd /root/lockd.cfg`. That file is unmanaged and holds the real keys. The `environment.etc."lockd.cfg"` in `door.nix` is a dead placeholder; don't trust its values. A copy of the production config with keys replaced by `XXXX` is in `docs/lockd.cfg` (serial `/dev/ttyUSB0`, door timeout 2 s, rx seq files in `/root/`, logging debug to UDP 23514, display `max_update_rate = .5`, status announcements to host `nixbus` UDP 2080). Never put real keys into the repo.
- SSH forced-command users `open` (→ `unlock` = **Back Door**), `openfront` (→ `unlockfront`), `close` (→ `lock`), `down`/`closed`/`member`/`public`, plus `trigger` (takes the command from `SSH_ORIGINAL_COMMAND`). They call `door-command` (`static/luftschleuse/door-command.py`), which talks to the UDP command interface below and keeps the session open 10 s so users can read the output. Keys are synced from a keyholder repo every 5 min.
- Journald is shipped to Loki via alloy; `door.nix` drops log lines that would reveal which SSH user opened the door. Keep it that way: lockd must not log who triggered a command.
- Power supply of the Pi is marginal (CPU governor set to powersave because of it).

## UDP command interface (127.0.0.1:2323, `command.py`)

- Request: one datagram with a command: `unlock`, `unlockfront`, `lock`, `down`, `closed`, `member`, `public`, `bell_code_front`, `bell_code_back`, or `status`.
- Rate limit: one command per 2 s; others are answered as busy (they used to be dropped silently). `status` is not rate limited.
- Replies (one JSON datagram to the sender): commands → `{"ok": bool, "messages": [{"level": "error"|"notice", "text": str}]}`, produced by `DoorLogic._network_command()` in the main loop (the queued input dict carries a `reply` callback). `status` → `Lockd.get_status()`: system state plus per-door flags and `Door.get_messages()`. Fire-and-forget senders (`nc -w 0`) still work.
- Note: the commit `cafdccd` has an older reply format (plain `accepted`/`busy`); the JSON version may still be uncommitted — see TODO.md "Work in progress".

## Logging and log analysis

- lockd logs only via `SysLogHandler` to UDP `127.0.0.1:23514` (`[Logging]` section, facility local3). Nothing listens there on the Pi, so these logs are lost unless captured. To watch live on the Pi:
  `nix run nixpkgs#socat -- -u UDP-RECV:23514,bind=127.0.0.1 STDOUT | tr '\0' '\n'` (each message ends with a NUL). `journalctl -u lockd` only has `print()` output and tracebacks. Logging to the journal is a TODO.
- `lockd-monitor` (`software/lockd/lockd/monitor.py`, stdlib only, curses TUI): live via `--listen` (binds UDP 23514), from a capture via `--file` (+ `--date`), or piped via `tcpdump -l -i lo -A udp port 23514 | python3 monitor.py --stdin`. Shows per-door TX/RX/bad frames/lost replies/latency, findings, events, and the `*_rx_seq.log`/`lockd.cfg` files in `--root` incl. backup subdirs (mtime of a seq file ≈ last contact with that door; keys only as short hashes, flags changed keys). `--report` prints text (handy for agents). Commands: `--command unlock|unlockfront|lock|down|closed|member|public|bell_code_front|bell_code_back` (exit 0 ok, 1 failed, 3 no reply), in the TUI key `x` (menu + y/N confirm). `--status` polls the UDP `status` query; don't use it against a lockd that doesn't support `status` (it would eat the 2 s command slot).
- Captures may come as `tcpdump -A` text (e.g. `lockd_dump_full-120s.log`): header line `HH:MM:SS.us IP localhost.X > localhost.23514: UDP, length N`, then payload with `<1NN>` syslog priority (`NN` = local3 + level: 56 warning, 58 info, 59 debug). Payload can contain newlines; split on the header regex, not line pairs.
- Useful debug lines: `X Door Msg to door: [...]` (plaintext packet; bytes 0–3 = tx seq LE), `Received data from address b'A' :[...]` (ciphertext), `Decoded message: [...]` (bytes 0–3 = door's tx seq; gaps = lost replies), `The received message is not 16 bytes long` (merged/broken frames).

## Known behaviour on the real bus (capture 2026-12-11)

- Front door (A) works; ~15 % of its replies are lost or merged. Back door (B) has never answered (0 replies, never sent a SYNCME, lockd's tx seq for B is still tiny) → wrong key, no power/wiring, or wrong address.
- Root causes found (details and fixes in TODO.md): `SerialInterface.writeMessage` doesn't escape `\` since the Python 3 port; door commands are sent 20 ms apart, so replies collide with the next forwarded command; `bus_readFrame` doesn't reset `fill` at frame end, so a lost start byte merges two frames.
- Lock controllers lock the door after 5 s without a command (`cmd_desiredDoorStateTimeout = 5000`); lockd sends the desired state every 1/3 s. Pausing the serial thread for < 1 s is safe.
- Master controller: watchdog disabled, LCD (Nokia 1600 / PCF8833, bit-banged) is initialized only at boot and when lockd sends `0xFE 0x04` (lockd now does this hourly). `lcd_init` blocks ~0.3 s, and serial input arriving then is lost.

## Working conventions in this repo

- The user often has unrelated staged/unstaged changes (docs, README). Commit only your own paths: `git add <new files>` then `git commit -- <paths>`. Committing with paths can drop the staging of other files; check `git status` afterwards and restage if needed.
- Commits end with `Assisted-by: LLM` (no Co-Authored-By). Branch names like `feat/…`, `fix/…`.
- `ruff check` reports existing errors (`== None`, bare `except`, …) in old code; don't mix fixing those into unrelated commits.
- In nixos-deployment, pre-commit runs treefmt (nixfmt) and ast-grep (prefers `lib.readFile` over `builtins.readFile`). Python built with `writers.writePython3Bin` must pass flake8 (79 columns).


## LLM Usage Policy

Using an LLM to help write code is fine. Reviewers just might want to know when it happened, so they can weigh the review accordingly — code that reads unusually verbose, follows an unfamiliar pattern, or touches a lot of files at once often has an LLM behind it, and reviewers benefit from knowing that up front.

**Rule:** if an LLM generated a substantial part of a commit (not just autocomplete or minor suggestions), add a trailer to the commit message:

```
Assisted-by: LLM
```

- Use the generic `LLM` value — don't name the specific product/vendor. The point is disclosure to reviewers, not advertising a tool.
- Trivial LLM use (autocomplete, one-line suggestions, boilerplate you'd have typed anyway) doesn't need a trailer.
- You're still fully responsible for the code you commit. Review, understand, and test it before committing, regardless of how it was produced.

### Example

```
fix: handle nil schedule in conference import

Assisted-by: LLM
```