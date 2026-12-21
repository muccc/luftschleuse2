
# Technical Overview

## History

The luftschleuse2 project is the successor to our luftschleuse (air lock) project. The luftschleuse(1) project used a [Fonera](http://wiki.openwrt.org/toh/fon/fonera) wireless router, some external electronics and a motor to drive a key inside a lock (http://www.eq-3.de/produkt-detail-aktoren/items/hm-sec-key-o.html).

The system worked for a few years, but started to break down due to mechanical wear of the motor and hacked together electronics.

After moving to a new location, our hacker space needed a new system to keep control over the door. It had to fulfill the following requirements:

  * Electronic keys which can be activated and revoked as needed.
  * Support for more than one door.
  * Support for different modes of operation to change the state of multiple doors at the same time.
  * A way to determine the current state if the system to announce if the hacker space is open.
  * As part of the [CCC](https://ccc.de) we oppose the collection of user data. Therefore the system should not collect data about its users.
  * A more reliable system which can operate many years.
  * A better user interface to asses the state of the system.
  * The option to open it via SSH from the outside.

The luftschleuse2 project aims at meeting these requirements.

## Components

{{https://raw.github.com/muccc/luftschleuse2/develop/docs/overall-en.png}}

The system consists of the following components:
  * An embedded computer which runs Linux. This can be a Raspberry Pi or some OpenWRT capable router. The Master also provides the WiFi to control the system.
  * The Master Controller: An embedded device which interfaces the Master to the outside world. It connects to the Master via a serial link (or a USB to serial adapter). It also controls the user interface (Buttons, LEDs and an LCD).
  * One ore more Lock Controllers. The Lock Controllers actually drive the locks inside the doors.
  * Electrical door locks. These replace normal door locks completely. The contain a small electrical motor which can lock and unlock the door. An example is the Dorma SVP 2719 (http://www.terschluesen-shop.de/Dorma-SVP-2719).
  * An encrypted data bus which also supplies the Lock Controllers with a 12 V supply voltage.
  * A 12 V power supply with battery backup.

## Simulation
All components of the system can be simulated on a normal PC without any additional hardware. See the [simulation guide](simulation.md).

## Software
This section explains the basic concepts of the software which controls the system. The luftschleuse2 installation at our hacker space (the muccc) is sometimes used as an example configuration. It consists of a Master, a Master Controller and two Lock Controllers (for the front door and the back door).

The complete system is covered by the GPL 3 or similar licenses. The source code can be obtained at https://github.com/muccc/luftschleuse2. There is also an issue tracker with known bugs and feature requests at https://github.com/muccc/luftschleuse2/issues?state=open.

### lockd
lockd is a daemon which runs on the Master. It connects to the Master Controller via serial connection. It contains the complete logic of the system and decides when to open or close a door, which mode is announced and what the user interface displays.

It's sources can be found inside the repository at //software/lockd//

#### Overview
lockd connects to the master controller via serial interface. It listens on UDP port 2323 on the loopback interface for commands. The origin for these command can be any other process on the Master. These commands are then parsed and executed by lockd. It is therefore important to keep the system where lockd runs as secure as possible.

The daemon also sends out the current state of the system to another network device via UDP packets. The target and port of these packets can be chosen freely. It can be used to announce the state of the access system on a website or chat.

lockd also sends out extensive log data via syslog. This can be used to debug a running the system. The target IP and port can also be configured.

The user interface connected to the master is also controlled by lockd. Lockd renders the contents of the LCD, controls the LEDs and performs actions when buttons get pressed.

#### Installation
To run lockd, the following libraries have to be installed on the system: python-serial and PIL must be installed. You can either chose to create a virtualenv for this or just install the libraries in the system.

To run lockd, execute [`lockd.py`](../software/lockd/lockd/lockd.py) with a configuration file as an argument. Example configuration files are in the [`software/lockd/`](../software/lockd/) directory. If lockd crashes, it should be restarted. In our setup we added it to `/etc/inittab` with the following line:

```text
::respawn:/root/start-lockd
```

`/root/start-lockd` looks like this:

```sh
#!/bin/sh
sleep 5
. /root/lockd-env/bin/activate >> /tmp/crashlog
cd /root/lockd
python lockd.py /root/lockd.cfg 2>> /tmp/crashlog
```

It first activates a virtualenv with the correct libraries, goes to the root directory of lockd and launches it. If anything goes wrong before lockd can create a syslog client, the error message is recorded in /tmp/crashlog.

#### Configuration

lockd is configured by a configuration file. The configuration file of our installation looks like this:

```ini
[Front Door]
type = door
address = A
key = 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
inital_unlock = False
sequence_number_container_file = /root/lockd/front_door_rx_seq
rx_sequence_leap = 32768
timeout = 2

[Back Door]
type = door
address = B
key = 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0 0
inital_unlock = True
sequence_number_container_file = /root/lockd/back_door_rx_seq
rx_sequence_leap = 32768
timeout = 2

[Master Controller]
serialdevice = /dev/ttyS0
baudrate = 115200

[Master Controller Buttons]
down = 1
closed = 2
member = 4
public = 8

[Master Controller LEDs]
down = 0
closed = 1
member = 2

[Logging]
host = w.x.y.z
port = 23514

[Display]
# Can either be None, Nokia_1600, simulation or network
display_type = Nokia_1600
max_update_rate = .5

[Status Receiver]
host = localhost
port = 2081
```

It defines the following sections:
  - Each door has its own section. This configuration has two doors, a back door and a front door. It contains the following entries:
    * **type**: marks the section as a door section. The name of the section defines the name of the door.
    * **address**: The address of the corresponding Lock Controller on the bus. Must be an ASCII character and not '0','9' or '\'
    * **key**: The AES key which is used to communicate with the Lock Controller.
    * **initial_unlock**: Defines if the door should be opened when someone from the outside want to get in.
    * **sequence_number_container_file**: A file which stores the minimum accepted sequence number, which should be used after a restart of lockd.
    * **rx_sequence_leap**: The number of sequence numbers to skip when it reaches the persisted sequence number. See the [Lock Bus Protocol](LOCK-BUS-PROTOCOL.md) for details.
    * **timeout**: Time in seconds after which the Lock Controller is assumed to be unreachable if it does not react to commands. This is used to inform an administrator about a malfunction.
  - The connection to the **[Master Controller]**:
    * **serialdevice**: The serial device to be used
    * **baudrate**: The baud rate to be used. If this is changed, the Master Controller firmware must also be changed.
  - The **[Master Controller Buttons]**:
    * Each entry represents a mapping of a physical input (for buttons and switches) to a name which will be used inside lockd. The values in this example are tailored for our system. Your system might have the need for more or less inputs.
  - The **[Master Controller LEDs]**
    * Each entry represents a mapping of a physical output (for LEDs) to a name which will be used inside lockd. The values in this example are tailored for our system. Your system might have the need for more or less outputs.
  - The **[Logging]** section configures the target for the syslog of lockd:
    * **host**: The target host where to log to. (An IP is preferred to avoid lots of DNS lookups)
    * **port**: The port to which the UDP log messages are sent.
  - The **[Display]** section configures the display which is attached to the Master Controller:
    * **display_type**: Displays the type of the display. The only real display supported at the moment is the Nokia 1600.
    * **max_update_rate**: Rate at which the display is updated at maximum. Used to not congest the serial line.
  - The **[Status Receiver]** section configures the host and port where UDP packets with the current system status are sent.

#### Behavior Modification
The behavior of the system is defined in [`doorlogic.py`](../software/lockd/lockd/doorlogic.py), [`userinterfacelogic.py`](../software/lockd/lockd/userinterfacelogic.py), and [`displaylogic.py`](../software/lockd/lockd/displaylogic.py).

If you want to change the functionality of the system, you have to change the code inside these files. We might generalize the system in to future to use configuration files, but for now its easier to just change these files directly.

##### Door logic
[`doorlogic.py`](../software/lockd/lockd/doorlogic.py) defines how the system reacts to inputs. It also defines the different states of the system.

The code is centered around the following function:

```python
def policy(self, origin_name, origin_type, input_name, input_type, input_value):
```

It takes inputs from different named origins (like "Front Door" or "Back Door") which are classified by a type (currently defined: **DOOR**, **NETWORK**, **CONTROL_PANEL** and **INTERNAL**), contain data about a specific input (like "public" or "member" in the case of buttons) with a specific type (currently defined **BUTTON**, **COMMAND**, **SWITCH** and **SENSOR**) and the data of the input (e.g. True or False for a switch, or a string for a command which came in via UDP)

The current behavior of the system is as follows:
  * There are two external commands:
    * "unlock" unlocks the "Back Door" for a few seconds.
    * "lock" locks all doors and puts the system into the "DOWN" state.
  * There is support for two inputs from the Lock Controllers.
    * A simple button which when pressed performs the following action:
      * If the door is currently locked, it gets unlocked.
      * If the door is currently unlocked and the state is not "PUBLIC", the door gets locked.
      * If the door is currently unlocked and the state is "PUBLIC", all doors get locked and the state changes to "MEMBER".
      * In any other case, the door gets locked.
    * When the Lock Controller signals a correct bell code via the "bell_code" input:
      * If the door is locked and the state is 'MEMBER', the door gets unlocked for a few seconds.
  * If a button on the control panel (which consists of the buttons and the LEDs of the Master Controller) is pressed:
    * If the button is the "down" button, all doors get locked and the state changes to "DOWN".
    * If the button is the "closed" button, all doors get locked and the state changes to "CLOSED".
    * If the button is the "member" button, all doors get locked and the state changes to "MEMBER".
    * If the button is the "public" button, all doors get **unlocked** and the state changes to "PUBLIC".
  * If a button on the control panel is released:
    * If the button is the "public" button, all doors get **locked** and the state changes to **"MEMBER"**.
  * If the input is an internal command:
    * If the input value is "down", all doors get locked and the state changes to "DOWN".

This logic introduces four states:
  * DOWN
    * The "DOWN" state signals that no one is anymore at the hacker space and the electricity has been turned off.
  * CLOSED
    * The "CLOSED" state signals that someone might still be at the hacker space but might be sleeping.
  * MEMBER
    * The "MEMBER" state signals that people are awake and can have an eye on the doors. In this mode the bell codes of the doors are activated and anyone who known the bell code can enter the hacker space.
  * PUBLIC
    * The "PUBLIC" state signals that all doors are unlocked and everyone from the general public is invited to come to the hack space.

##### User interface logic

The interface logic defines what the LEDs of the master controller should do. It is based around [`update_state(self, state)`](../software/lockd/lockd/userinterfacelogic.py), which is called when the system state changes.

The current behavior is:
  * In "DOWN" mode:
    * Turn on the "down" LED if all doors are locked, turn off all other LEDs.
    * Blink the "down" LED if not all doors are locked, turn off all other LEDs.
  * In "CLOSED" mode:
    * Turn on the "closed" LED if all doors are locked, turn off all other LEDs.
    * Blink the "closed" LED if not all doors are locked, turn off all other LEDs.
  * In "MEMBER" mode:
    * Turn on the "member" LED if all doors are locked, turn off all other LEDs.
    * Blink the "member" LED if not all doors are locked, turn off all other LEDs.
  * In "PUBLIC" mode:
    * Turn on all LEDs **if not all doors are unlocked**.
    * Blink all LEDs  if all doors are unlocked.

##### displaylogic.py
The display logic defines what the LCD attached to the master controller displays:
  * The first line shows the current state in red and a large font.
  * The second and following lines show the names and states of the doors:
    * If the state of the door is known and good, it is displayed in green and a small font.
    * If the state of the door is unknown or bad, it is displayed in yellow and a small font. This can be caused by confusing sensor readings.
    * If the door is not responding, it is displayed in red and a small font.
  * If any door is not responding or shows errors in the bus communication, a large and red "ATTENTION" is rendered.

## System Settings

In our system two users are defined, "open" and "close". Everyone who gets access to the system has their public key entered into the `authorized_keys` file of the relevant user. We use git to manage the keys and a commit hook to push changes to the device. The users' login shells are replaced by scripts that send "lock" or "unlock" commands to lockd over UDP.

TODO: put exact configuration of the carambola board here.


## Master Controller
The Master Controller drives LEDs, an LCD and reads data from buttons, switches and other inputs.

To build the Master Controller, install `avr-gcc` and `avr-libc`, then go to the [`software/mastercontroller/`](../software/mastercontroller/) directory and run `make`:

```sh
cd software/mastercontroller
make
```

To change the number and pin configuration of buttons, edit [`buttons.h`](../software/mastercontroller/buttons.h) and [`buttons.c`](../software/mastercontroller/buttons.c). The [`buttons_button_t`](../software/mastercontroller/buttons.h) enum defines the order in which they can be accessed by the **[Master Controller Buttons]** section of the lockd configuration file.

To change the number and pin configuration of the LEDs, edit [`leds.h`](../software/mastercontroller/leds.h) and [`leds.c`](../software/mastercontroller/leds.c). The [`leds_set_pin(leds_led_t led, bool on)`](../software/mastercontroller/leds.c) function defines the order in which they can be accessed by the **[Master Controller LEDs]** section of the lockd configuration file.

No further configuration should be needed for the Master Controller.

## Lock Controller
The Lock Controller drives the actual door lock as well as a few LEDs and buttons (most pins of the micro controller will be used for communication and the door lock).

The Lock Controller code is in [`software/lockcontroller/`](../software/lockcontroller/). Build a door-specific controller from its configuration directory, such as [`software/front-door/`](../software/front-door/), which contains the front door configuration and a Makefile:

```sh
cd software/front-door
make
```

The configuration is in [`door-config.h`](../software/front-door/door-config.h):

```c
#define DOOR_MODEL  DOOR_MODEL_2
#define NODE_ADDRESS    'A' 
#define AES_KEY 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0, 0x0
```

This will build an image for a lock controller which controls an SVP<(Do we have the SVP2719 or the SVP3XXX in the Front Door?)> an listens to address A. The key must match the key inside the configuration fill of lockd.

The configuration of the buttons and LEDs is similar to the configuration of the Master Controller.

### Adding Support for a New Lock Type
As different doors can have different types of locks, the Lock Controller contains a driver which abstracts the handling of a specific lock and exposes a common interface to lockd. To add a lock type, define its model in [`config.h`](../software/common/config.h), select its driver in [`door.h`](../software/lockcontroller/door.h), implement a driver based on [`door-1.c`](../software/lockcontroller/door-1.c), and add the source file to the [`Makefile`](../software/lockcontroller/Makefile).

The driver exposes the lock through the following functions:
  * [`door_init(void)`](../software/lockcontroller/door-1.h#L67):
    * Initializes the driver.
  * [`door_tick(void)`](../software/lockcontroller/door-1.h#L68):
    * Called once every millisecond.
  * [`door_process(void)`](../software/lockcontroller/door-1.h#L69):
    * Called as often as possible.
  * [`uint8_t door_getState(void)`](../software/lockcontroller/door-1.h#L70):
    * Return a field of flags which summarize the state of the door. The following flags are specified:
      * [`DOOR_DOOR_CLOSED`](../software/lockcontroller/door-1.h#L26): The door is closed and can be safely locked or unlocked.
      * `DOOR_LOCK_LOCKED`: The door is locked.
      * `DOOR_LOCK_UNLOCKED`: The door is unlocked. (Optional)
      * `DOOR_LOCK_LOCKING`: The door is in the process of locking. (Optional)
      * `DOOR_LOCK_UNLOCKING`: The door is in the process of unlocking. (Optional)
      * `DOOR_HANDLE_PRESSED`: The door handle is pressed. (Optional)
      * `DOOR_LOCK_MANUAL_UNLOCKED`: The door got manually unlocked with a key or some other way. (Optional)
  * [`door_setDesiredState(uint8_t desiredState)`](../software/lockcontroller/door-1.h#L71):
    * Called periodically with the currently desired state. The following states are defined:
      * `DOOR_LOCK_LOCKED`: The door should be locked.
      * `DOOR_LOCK_UNLOCKED`: The door should be unlocked.

In general, the driver has to report the state of the door via [`door_getState(void)`](../software/lockcontroller/door-1.h#L70) and try to reach the state given by [`door_setDesiredState(uint8_t desiredState)`](../software/lockcontroller/door-1.h#L71).

If the Lock Controller does not receive a valid desired door state for five seconds, it defaults to locked. It also initializes in the locked state after a reboot; see [`command_process.c`](../software/lockcontroller/command_process.c).

#### Bell Code
The bell code can be defined in [`bell_process.c`](../software/lockcontroller/bell_process.c) by adjusting the length and values in [`times[]`](../software/lockcontroller/bell_process.c). Values are in milliseconds: negative values denote release durations, and positive values denote press durations. `MIN_PRESS`, `MAX_PRESS`, `MIN_BREAK`, and `MAX_BREAK` set the input limits.

#### LED
The Lock Controller controls a single LED based on the lock state. [`command_process.c`](../software/lockcontroller/command_process.c) selects the LED state, and [`leds.c`](../software/lockcontroller/leds.c) drives the pin:
  * If the door is locked and closed, flash the LED; otherwise, turn it on.

## Lock-Bus-Protocol
For details about communication between the different devices, see the [Lock Bus Protocol](LOCK-BUS-PROTOCOL.md).

