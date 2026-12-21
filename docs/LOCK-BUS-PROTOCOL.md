# Lock Bus Protocol

This document describes the protocol used for communication between the
different Lock Controllers and the Master.

## System Overview

A complete luftschleuse system consists of at least three parts:

- **The Master:** An embedded Linux computer which manages the whole system. It
  provides a Wireless LAN to access the system from the outside.
- **The Master Controller:** A device to interface the Master to the physical
  world. It connects to the Master via USB or a serial line.
- **One or more Lock Controllers:** Devices which control door locks or other
  security relevant devices. The Lock Controllers are connected to the Master
  Controller via a bus system. This bus system provides them with power as
  well as shared data channel.

```
    \ | /
     \|/
      |
      | WIFI
      |
 +--------+
 | Master |
 +--------+
      |                               +-------------------+    +-------------+
      | USB or Serial        +--------| Lock Controller A |----| Door Lock A +
      | Power                |        +-------------------+    +-------------+
      |                      |
 +-------------------+       |        +-------------------+    +-------------+
 | Master Controller |-------+--------| Lock Controller B |----| Door Lock B +
 +-------------------+     Data       +-------------------+    +-------------+
      |                    Power
      | Power
      |
 +----------------------+
 | Power / Backup Power |
 +----------------------+
```

A typical system will have the Master and Master Controller in another physical
location as the Lock Controllers. The Master is expected to be in the same
(protected) physical housing as the Master Controller.

To protect the system against malicious individuals, security measures are in
place to secure the communication between the Lock Controllers and the Master.

## Electrical Characteristics

The whole system runs of a 12 V DC power supply. Battery backup is provided if
the main power source is not available.

Every component (Master, Master Controller, Lock Controllers) contains a local
switch mode power supply. It converts the voltage to 3.3 V for the Master
and 5 V for the Master Controller as well as the Lock Controllers.

The system can run off the battery backup system for TBD hours.

The Lock Controllers are connected to the Master Controller via standard
twisted pair rigid data cable. The bus system is based on the RS485 standard.
One wire pair is used for the half duplex bus between the Lock
Controllers and the Master Controller.

## Protocol Description

The serial connection between the Master and the Master Controller as well as
the Master Controller and the Lock Controllers is telegram based. The Master
is the bus master for the RS485 bus. The Master Controller and the Lock
Controllers are only allowed to use the bus if instructed by the Master to do
so.

The telegrams can have a variable length and contain a channel number. This
channel number is 8 bit large and can be anything expect the ASCII codes for
`\` (`0x5c`) and `9` (`0x39`).

A telegram has the following format:

| Escape Sequence    | Channel Number       | Data Section    | Escape Sequence    | End of Telegram Marker |
|--------------------|----------------------|-----------------|--------------------|------------------------|
| `0x5C` (ASCII `\`) | 8 Bit Channel Number | Variable Length | `0x5C` (ASCII `\`) | `0x39` (ASCII `9`)     |

Devices which receive such a telegram discard it, if it is longer than the
maximum length for such a telegram. The maximal length of a telegram is a
compile time option.

The following channels are currently used:

| Channel            | Device                    |
|--------------------|---------------------------|
| `0x30` (ASCII `0`) | The Master Controller     |
| `0x41` (ASCII `A`) | The first Lock Controller |
| `0x42` (ASCII `B`) | The second Lock Controller|

If the Master Controller receives a frame from the Master with a channel number
other than its own, it forwards the frame to the RS485 bus, without modifying
it.

If the Master Controller receives a frame from the RS485 bus with a channel
number other than its own, it forwards it to the Master. It discards frames
with its channel number.

## Packets

The telegrams between the Master and the Lock Controllers contain a packet
format. Each packet is 16 bytes large and contains the following fields:

```
0                 4         5           10                   16
+-----------------+---------+------------+--------------------+
| Sequence Number | Command | Parameters | Public Magic Value |
+-----------------+---------+------------+--------------------+
```

The different fields have the following meaning:

- **Sequence Number:** A number which gets increased by the sender of a packet
  for each packet that gets sent. This value is used by the receiver to check
  if the packet has already been seen before. If it was seen before, the
  packet gets discarded by the receiver.
- **Command:** A single byte, containing a command for the receiver.
- **Parameters:** 5 bytes of parameters which have a command dependent meaning.
- **Public Magic Value:** A 6 bytes long field, which contains a publicly known
  magic value. This field is used to ensure the integrity of the packet
  together with the encryption algorithm.

### Encryption

Each Lock Controller is equipped with a secret key. This key is also known by
the Master. The key is used to encrypt messages from and to the Lock
Controller. The used encryption algorithm is AES. As packets are exactly
16 bytes long, no AES mode is used. Instead, every packet is encrypted
individually.

The magic value in each packet is used by both sides to verify that the sender
of the packet knows the encryption key.

To prevent brute force attacks, the devices do not accept more than two packets
per second. They also do not accept new packets until a certain time after the
reset.

### Sequence Number Persistence

To prevent either the Master nor the Lock Controllers from accepting packets
with the same sequence number twice, they need do keep track of highest
sequence number that they have already seen.

Both devices run from flash memories which are either quite small or
have unknown endurance. Writing a new sequence number to the flash each time
a packet is received might have a major impact on the endurance of the flash
memories over time.

The devices therefore do not directly persist the last received sequence
number. Instead, they persist a sequence number which is always higher
than any sequence number they have already received.

If a received sequence number is higher as or reaches the persisted value,
a new and increased value gets persisted in the flash memory. The persisted
value is the last received sequence number plus a configurable increase for
the sequence number (usually in the region of 2^15).

This reduces the number of write cycles to the flash memory and still
guarantees that no sequence number is accepted twice. A drawback is that
each time a device resets, a substantial amount of sequence numbers get
"wasted", i.e. can not be used anymore by the other device.

If the sequence number would overflow when persisting a new one to the flash,
no new packets are accepted anymore and no new sequence number gets written to
the flash. This causes the system to stop working. The sequence number counters
must now be reset manually. When doing this, the keys must also be changed.
During normal operation, this should not happen until a few decades of
continuous operation.

### Sequence Number Synchronization

The above mentioned way to persist the sequence numbers leads to a problem when
a device resets. From this point on it will not accepts packets until their
sequence number reaches the sequence number which got persisted in the flash
memory. Depending on how many sequence numbers have been invalidated by the
reset, it may take the other device quite some time to send a packet with a
sequence number that gets accepted.

To prevent this, the devices reply with a special synchronization packet
when they receive a packet with a sequence number which is to low.

This packet contains the minimum sequence number which will be accepted and a
different magic value. If a device receives such a message, it increases the
sequence numbers of the packets it sends to the sequence number in the
synchronization packet.

The synchronization packet is encrypted with the same key as other packets for
a specific device. The devices recognize the synchronization packets by looking
at the magic value of the packet.

## Command Handling

The communication between the Master and the Lock Controllers is handled
through a single command.

The command is send in a regular interval to the Lock Controller. This command
sets the desired state of the door. It is the responsibility of the Lock
Controller to get the door into the desired state.

After receiving this command, the Lock Controller answers with the current
state of its input devices and the door. Input devices are buttons or other
digital inputs.

If the Lock Controller does not receive this command for some time, it tries to
lock the door. It does not unlock the door, until it receives a valid packet
from the Master which sets the desired door state to unlocked.

This means that if a Lock Controller gets reset, the Master
stops working or the communication with the Master gets disrupted, the
Lock Controller locks the door.

## Pseudo Code

Pseudo code for receiving a packet:

```
reset:
  sleep_seconds(2)
  persisted_min_rx_sequence_number = fetch_min_rx_sequence_number_from_flash()
  min_rx_sequence_number = persisted_rx_sequence_number

  while 1:
    sleep_seconds(.5)
    frame = receive_frame_from_rs485()
    if frame.destination == DEVICE_ADDRESS:
      packet = decrypt_frame(frame, DEVICE_KEY)
      if packet.magic == PACKET_MAGIC_VALUE:
        if packet.sequence_number >= min_rx_sequence_number:
          if persisted_min_rx_sequence_number <= packet.sequence_number:
            if overflows(packet.sequence_number, SEQUENCE_NUMBER_LEAP):
              exit
            persisted_rx_sequence_number = packet.sequence_number + SEQUENCE_NUMBER_LEAP
            persist_min_rx_sequence_number_to_flash(persisted_min_rx_sequence_number)
          min_rx_sequence_number = packet.sequence_number + 1
          execute_command(packet.command, packet.parameters)

        else:
          new_packet.sequence_number = min_rx_sequence_number
          new_packet.magic = SYNCHRONIZATION_PACKET_MAGIC_VALUE
          new_frame = encrypt_packet(new_packet, DEVICE_KEY)
          send_frame_to_rs485(OTHER_DEVICE_ADDRESS, new_packet)

      else if packet.magic == SYNCHRONIZATION_PACKET_MAGIC_VALUE:
        tx_sequence_number = packet.sequence_number
```

Pseudo code for sending a packet:

```
reset:
  tx_sequence_number = 0
  sleep_seconds(2)

send_packet(command, parameters):
  new_packet.magic = PACKET_MAGIC_VALUE:
  new_packet.sequence_number = tx_sequence_number
  new_packet.command = command
  new_packet.parameters = parameters
  new_frame = encrypt_packet(new_packet, DEVICE_KEY)
  send_frame_to_rs485(OTHER_DEVICE_ADDRESS, new_packet)
  tx_sequence_number += 1
```

## Alternatives

An alternative to using sequence numbers and magic values would be to use a
challenge/response scheme.

This requires a sender to prove that it actually is in possession of the
encryption key, before the receiver accepts a command.

This scheme could be implemented like this:

After receiving a packet, the receiver computes a hash of the received packet.
It then appends this hash with some random number and sends this back to the
sender. The sender must now verify the hash of the packet, sign the received
data with the key and send this back to the receiver. The receiver can now
check if the received signature is correct and execute the command.

As the author of this system is not familiar with challenge/response schemes,
the scheme described above probably contains major problems.

Adding to this, the scheme relies on a good source of random numbers. As the
Lock Controllers do not have a random number generator and the quality of the
random numbers of the Master is unknown, it was decided to not use a challenge
response scheme.

Nevertheless, such a scheme would be free of sequence numbers and the need to
persist them. It would also not require to add a magic value to the packets.

If a good source of random numbers can be created on both devices, it might be
a good idea to change the system to a challenge/response scheme.
