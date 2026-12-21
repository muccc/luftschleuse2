# Pinbelegungen

Zusammenführung der Tabellen aus [README.md](README.md) (Wiki, Abschnitt
„Pinbelegungen“) mit der Firmware (`software/`). Stand: 2026-12-11.

Quellen pro Spalte:

- **Wiki**: Tabellen aus `docs/README.md`.
- **Firmware**: `#define`s in `software/mastercontroller/*.h`,
  `software/common/config.h`, `software/lockcontroller/*.h` und
  `door-config.h` der Tür.
- **Schaltplan V2**: `hardware/lockcontroller_V2.sch` (Eagle 6 XML, 2014),
  Netze maschinell bis zum MCU verfolgt.

Beide Controller: ATmega644P, 18,432 MHz (laut Makefiles; im Wiki steht für
den Lockcontroller ATmega324A, pinkompatibel).

## Lockcontroller-Revisionen

- **V1**: `hardware/lockcontroller.sch` / `.brd` (2012, überarbeitet
  2013-09). Altes binäres Eagle-Format (< 6), Netze hier nicht auslesbar.
  Bauteile laut Text im File: ATmega644, L6201 (H-Brücke), 2× Omron G2R,
  MAX481 (RS485), MAX705 (Reset/Watchdog), LM2594/LM2596, Phoenix-Klemmen.
- **V2**: `hardware/lockcontroller_V2.sch` (2014, zusammen mit
  `DOOR_MODEL_3` für die Demo-Tür). Gleiche Bauteile.

Die Wiki-Tabelle der Vordertür (vermutlich für V1 geschrieben) stimmt Pin
für Pin mit den V2-Klemmen überein. V1 und V2 haben also sehr
wahrscheinlich dieselbe Klemmenbelegung. Für V1 bestätigen: Eagle-Datei in
Eagle ≥ 6 öffnen (wandelt nach XML) oder Platine durchmessen.

## Lockcontroller: Klemmen ↔ MCU (Schaltplan V2)

| Klemme | Pin | MCU / Signal | Firmware | Wiki |
|---|---|---|---|---|
| X6 (12-pol., „I/O“) | 1 | PB3 (über 100 Ω) | `DOOR_LOCK_CONTACT` (Modell 2) | I/O 1 Hallsensor |
| | 2 | PA6 / ADC6 | Spannungsmessung | I/O 2 DC Test |
| | 3 | PA5 | Modell 2: Reed, Modell 1: Brücke | I/O 3 Reed |
| | 4 | PA4 | Modell 2: Brücke, Modell 1: Reed | I/O 4 Brücke |
| | 5 | PA3 | Modell 2: entriegelt, Modell 1: verriegelt | (Wiki: I/O 4, Tippfehler) |
| | 6 | PA2 | Modell 2: verriegelt, Modell 1: entriegelt | I/O 6 Riegel |
| | 7 | PA1 (Spannungsteiler R21/R22) | `DOOR_HANDLE_CONTACT` | I/O 7 Drücker |
| | 8 | PA0 (Spannungsteiler R23/R24) | `DOOR_DOOR_OPEN_CONTACT` | I/O 8 Steuerfalle |
| | 9 | PC0 | `LED_OPEN_PIN` | I/O 9 LED |
| | 10 | PC1 | `BUTTON_0` (aktiv low) | I/O 10 Taster |
| | 11 / 12 | +5 V / GND | | |
| X5 (6-pol., „Motor“) | 1 | +12 V | | Motor 1 |
| | 2 | L6201 OUT1 | H-Brücke | Motor 2 (Motor +) |
| | 3 | L6201 OUT2 | H-Brücke | Motor 3 (Motor −) |
| | 4 / 5 / 6 | +5 V / GND / GND | | |
| X2 (3-pol. 5,08) | P / S / O | Relais **K1** (G2R 12 V) ← Q2 ← R6 ← **PC6** | `DOOR_LOCK` (Modell 1/3) | |
| X3 (3-pol. 5,08) | P / S / O | Relais **K2** (G2R 12 V) ← Q3 ← R7 ← **PC7** | nicht benutzt | |
| X7 (4-pol., „Opto“) | 1–4 | Optokoppler OK1 (ILD2) → PD6 / PD7 | PD6 = `BUTTON_BELL` | Opto 2 Klingel |
| X8 (4-pol.) | 1–4 | +12 V, PD3 (TXD1), PD2 (RXD1), GND | UART1, z. B. Debug | |
| X4 (6-pol.) + J1/J2 (RJ45) | | Bus: V+, RS485, GND | | |

Relaiskontakte: **P** = Mittelkontakt, **S** = Schließer (schließt, wenn das
Relais anzieht), **O** = Öffner.

H-Brücke L6201: ENABLE = PB0, IN1 = PB1, IN2 = PB4, SENSE (Motorstrom) =
PA7 / ADC7 über R5.

Für alle Lockcontroller gleich (Firmware): RS485 an UART0 (PD0 RXD0, PD1
TXD0), `BUS_TX` PD4 (high = Treiber an), `BUS_nRX` PD5 (high = Empfänger
aus).

## Vordertür (Adresse A, `DOOR_MODEL_2`, Schloss Dorma SVP2719)

| Schlosskontakt | Name | Originalkabel (Farbe / Klemme alt) | PCB-Klemme | MCU (Firmware) | Funktion |
|---|---|---|---|---|---|
| 1 | Brücke | rosa / 42 | GND | – | Kabelbrucherkennung, Gegenseite |
| 2 | Brücke | grau / 41 | I/O 4 | PA4 `DOOR_LOCK_BRIDGE` (Pull-up) | Kabelbrucherkennung |
| 3 | GND (gebrückt mit 11) | – | GND | – | Masse |
| 4 | Motor − | gelb / 45 | Motor 3 | H-Brücke | Motor |
| 5 | Riegel | rosa/grau / 43 | I/O 6 | PA2 `DOOR_LOCK_LOCKED_CONTACT` | Riegel ausgeschlossen |
| 6 | Motor + | grün / 46 | Motor 2 | H-Brücke | Motor |
| 7 | Drücker | blau / 26 | I/O 7 | PA1 `DOOR_HANDLE_CONTACT` | Klinke gedrückt |
| 8 | Entriegelung | rot/blau / 24 | **I/O 5** (Wiki: I/O 4) | PA3 `DOOR_LOCK_UNLOCKED_CONTACT` | Schloss entriegelt |
| 9 | GND | violett / 27 | GND | – | GND Entriegelung + Drücker |
| 10 | Steuerfalle | braun / 49 | I/O 8 | PA0 `DOOR_DOOR_OPEN_CONTACT` | Steuerfalle gedrückt |
| 11 | PE (gebrückt mit 3) | – | – | – | |
| 12 | Versorgung Hallsensor | weiß / 21 | Motor 1 | – | Wiki-PCB-Tabelle: 12 V, Originalkabel: **+5 V** |
| 13 | Hall Out | rot / 44 | I/O 1 | PB3 `DOOR_LOCK_CONTACT` | Motorposition |
| 14 | GND | schwarz / 23 | ? | – | in der PCB-Tabelle nicht aufgeführt |
| Reed | Türrahmen | | I/O 3 | PA5 `DOOR_REED_CONTACT` | Türkontakt |
| Taster | Tür öffnen | 2. Kontakt GND | I/O 10 | PC1 `BUTTON_0` | lokal öffnen |
| LED | Türstatus | Anode über Vorwiderstand | I/O 9 | PC0 `LED_OPEN_PIN` | |
| DC Test | | 10 kΩ an Motor 1, 1 kΩ nach GND | I/O 2 | PA6 / ADC6 | Spannung (Log: „Voltage=13.2 V“) |
| Klingel | Member ACC | 12 V und Masse | Opto 2 | PD6 `BUTTON_BELL` | Klingelcode |

## Hintertür (Adresse B, `DOOR_MODEL_1`)

Das Wiki hat nur die Kabelfarben (Schloss → Zwischenstecker → Schleuse,
letzte Spalte unbekannt). Klemmen aus Firmware (`door-1.h`) + Schaltplan V2:

| Funktion (Firmware) | MCU | Klemme |
|---|---|---|
| `DOOR_DOOR_OPEN_CONTACT` | PA0 | I/O 8 |
| `DOOR_HANDLE_CONTACT` | PA1 | I/O 7 |
| `DOOR_LOCK_UNLOCKED_CONTACT` | PA2 | I/O 6 |
| `DOOR_LOCK_LOCKED_CONTACT` | PA3 | I/O 5 |
| `DOOR_REED_CONTACT` | PA4 | I/O 4 |
| `DOOR_LOCK_BRIDGE` (Pull-up) | PA5 | I/O 3 |
| `DOOR_LOCK` (high = entriegeln) | PC6 | Relais K1 → X2 |
| Spannung | PA6 / ADC6 | I/O 2 |
| Taster, LED, Klingel | PC1, PC0, PD6 | I/O 10, I/O 9, Opto |

Gegenüber der Vordertür sind Entriegelt/Verriegelt (PA2/PA3) und
Reed/Brücke (PA4/PA5) vertauscht. Die Hintertür nutzt die H-Brücke nicht,
sondern schaltet das Schloss über Relais K1 (X2). Relais K2 (X3, PC7) ist
frei; zum Tauschen oder parallel Schalten muss die Firmware PC7 ansteuern.

Kabelfarben laut Wiki:

| Schlosskontakt | Farbe Schlosskabel | Zwischensteckerkontakt | Farbe Zwischenkabel | Farbe Schleuse |
|---|---|---|---|---|
| 1 | rosa | 1 | rosa | ? |
| 2 | grau | 2 | grün | ? |
| 3 | Brücke | | gelb | ? |
| 4 | gelb | 3 | grau | ? |
| 5 | rosa/grau | 4 | rot/blau | ? |
| 6 | grün | 5 | blau | ? |
| 7 | blau | 6 | weiß | ? |
| 8 | rot/blau | 7 | rot | ? |
| 9 | violett | 8 | braun/grün | ? |
| 10 | braun | 9 | weiß/grün | ? |
| 11 | Brücke | | lila | ? |
| 12 | weiß | 10 | braun | ? |
| 13 | rot | 11 | grau/rosa | ? |
| 14 | schwarz | 12 | schwarz | ? |

## Mastercontroller

| Funktion | MCU (Firmware) | Frontpanel-Stecker (Wiki) | Kabelfarbe (Wiki) |
|---|---|---|---|
| LED 0 | PA0 | 1 LED Down | braun |
| LED 1 | PA1 | 2 LED Closed | orange |
| LED 2 | PA2 | 3 LED Member | grün |
| – | – | 4 NC | |
| GND | – | 5 GND | blau |
| Taster (Bit 8) | PA4 `BUTTON_3` | 6 Switch Public | blau-weiß |
| Taster (Bit 4) | PA3 `BUTTON_2` | 7 Button Member | grün-weiß |
| Taster (Bit 1) | PC0 `BUTTON_0` | 8 Button Closed | orange-weiß |
| Taster (Bit 2) | PC1 `BUTTON_1` | 9 Button Down | braun-weiß |
| Serielle Verbindung zum Pi | UART1: PD2 RXD1, PD3 TXD1 (115200 Baud) | | |
| RS485-Bus | UART0: PD0, PD1; PD4 `BUS_TX`, PD5 `BUS_nRX` | | |
| LCD (Nokia 1600, PCF8833) | PB1 CS, PB0 SCK, PB3 SDA, PB4 RST | | |
| Spannungsmessung | PA7 / ADC7 | | |

Die Zuordnung Taster → Funktion und LED → Funktion macht lockd über die
Config (`[Master Controller Buttons]` als Bitmaske, Bit 1 = `BUTTON_0`,
2 = `BUTTON_1`, 4 = `BUTTON_2`, 8 = `BUTTON_3`;
`[Master Controller LEDs]` als LED-Index). Werte aus der produktiven
Config ([lockd.cfg](lockd.cfg)): `down = 2`, `closed = 1`, `member = 4`,
`public = 8`; LEDs `down = 0`, `closed = 1`, `member = 2`.

## Unstimmigkeiten, zu prüfen

1. **Entriegelungskontakt Vordertür:** Wiki-Tabelle sagt I/O 4, dort steht
   aber schon die Brücke. Laut Schaltplan V2 und Firmware ist es **I/O 5**
   (PA3). Tippfehler im Wiki.
2. ~~Hallsensor Vordertür~~: geklärt. I/O 1 ist laut Schaltplan V2 PB3,
   wie in der Firmware.
3. **Versorgung Hallsensor:** Originalkabel „+5 V Hall“, PCB-Tabelle hängt
   Kontakt 12 an Motor 1 („DC 12V“). Spannung am Kontakt 12 messen, bevor
   ein Sensor getauscht wird.
4. **Schlosskontakt 14 (GND)** fehlt in der PCB-Tabelle der Vordertür.
5. **Taster Down/Closed:** geklärt durch die produktive Config
   ([lockd.cfg](lockd.cfg)): `down = 2` (PC1), `closed = 1` (PC0).
   `software/lockd/lockd-dev-null.cfg` hat es vertauscht (nur Simulation).
6. **Mastercontroller-Spannung:** lockd meldet 0,0 V. PA7/ADC7 ist in der
   Firmware vorgesehen, aber vermutlich nicht beschaltet.
7. **Lockcontroller-Revision:** Welche Revision in welcher Tür steckt, ist
   nicht dokumentiert (vermutlich V1). Die Klemmenbelegung ist nur für V2
   aus dem Schaltplan belegt, für V1 über die übereinstimmende Wiki-Tabelle.
