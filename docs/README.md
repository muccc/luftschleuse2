---
wiki_url: https://wiki.muc.ccc.de/luftschleuse2:start
---

# Luftschleuse 2

Die Räume in der [Heßstraße 90](https://wiki.muc.ccc.de/He%C3%9Fstr:start) haben drei Außentüren: Haupteingang (Front), Hinterhof, Notausgang Keller.

Zu diesem Zweck war eine neue Architektur für die alte [Luftschleuse](https://wiki.muc.ccc.de/archiv:luftschleuse) notwendig, die wir Luftschleuse2 getauft haben.

## Zustände

- **DOWN** Kapsel zu, Strom aus. Niemand da.
- **CLOSED** Kapsel zu, Strom an, Jemand da, aber nur kurz, schläft oder gerade nur im Keller.
- **MEMBER** Kapsel besetzt, auch für Nicht-[Keyholder](https://wiki.muc.ccc.de/intern:Keyholder)-Mitglieder mit Klingelcode betretbar. Oder halt [klingeln](https://wiki.muc.ccc.de/klingel) oder klopfen und hoffen, dass jemand aufmacht.
- **PUBLIC** Kapsel besetzt. Auch Externe/Gäste etc. sollen kommen ([Public Tuesday](https://wiki.muc.ccc.de/public_tuesday), [Lockpicker](https://wiki.muc.ccc.de/lockpicking), [Vorträge](https://wiki.muc.ccc.de/vortraege)...). Tür vorne: daueroffen.

muCCC-Mitglieder bekommen den Klingelcode beim Beitritt mit der Willkommensmail von Mailman.

## Hackerspace API

Unter https://api.muc.ccc.de/spaceapi.json bietet wir einen [Space-API](https://spaceapi.net/)-Endpoint an. Status-Mapping:

- open: Status PUBLIC
- closed: Status MEMBER, CLOSED oder DOWN

Wir speichern <del>aktuell</del> nicht wie viele Leute gerade im Club sind.

## Benutzung für Keyholder

Stand 2/2025
Eintrag in .ssh/config:

```ssh
Host luftschleuse.club.muc.ccc.de
     HostName luftschleuse.club.muc.ccc.de
     User open
     IdentityFile .ssh/pathtosshkey
     HostKeyAlgorithms=+rsa-sha2-512,rsa-sha2-256,ssh-ed25519
```

Einloggen in WLAN muccc

```sh
ssh  open@luftschleuse.club.muc.ccc.de
```

Die Hintertür sollte sich dadurch öffnen. Die ursprüngliche Wiki-Notiz
vermutete, dass dies möglicherweise nur im Zustand `CLOSED` funktioniert.
Siehe auch die [historischen Anwendungsfälle](use-cases.md).

- **IP-Adresse:** 192.168.2.2 (im WLAN `luftschleuse`)
- **DNS-Name:** luftschleuse.club.muc.ccc.de

Seit 2022-03-27 wird ein aktuelles OpenSSH eingesetzt. Bitte etwaige SSH-Konfigurationshacks entfernen.

## Hardware und Aufbau

Zentraler Knotenpunkt ist ein ~~[Carambola](http://www.8devices.com/carambola)~~ RPi3, das über den Mastercontroller (MC) per RS485 mit den einzelnen Schlössern verbunden ist.
Die Schlösser haben eigene Elektronik (Lockcontroller bzw. im Diagram Controller X) und Benutzerschnittstelle in Form von einem Knopf.

Schematischer Aufbau:
![System diagram](overall.png)
[Graph source](overall.graphml)

Code und Hardware: https://github.com/muccc/luftschleuse2

Carambola, Maincontroller und Lockcontroller Hintertür:

![Back door closed](https://wiki.muc.ccc.de/lib/exe/fetch.php?media=luftschleuse2:luftschleuse2_zu.jpg)
![Back door open](https://wiki.muc.ccc.de/lib/exe/fetch.php?media=luftschleuse2:luftschleuse2_auf.jpg)

Lockcontroller Vordertür:

![Front door lock controller](https://wiki.muc.ccc.de/lib/exe/fetch.php?media=luftschleuse2:img_2521.jpg)
![Front door lock controller](https://wiki.muc.ccc.de/lib/exe/fetch.php?media=luftschleuse2:img_2520.jpg)

Taster Vordertür:

![Front door button](https://wiki.muc.ccc.de/lib/exe/fetch.php?media=luftschleuse2:luftschleuse2_klingel.jpg)
![Front door button](https://wiki.muc.ccc.de/lib/exe/fetch.php?media=luftschleuse2:img_2519.jpg)

### Historische Hardware- und Planungsnotizen

Die folgenden Angaben stammen aus älteren Wiki-Notizen. Sie beschreiben
teilweise Vorschläge und sind nicht als bestätigter aktueller Anlagenzustand
zu verstehen. Aktuelle offene Punkte stehen in der [TODO-Liste](../TODO.md).

- **Watchdog:** Der frühere Entwurf sah vor, dass das Carambola die
  Schlosscontroller zyklisch über den Mastercontroller kontaktiert und
  Watchdogs bei fehlender Busaktivität eingreifen. Alternativ wurde das
  Abschalten der Busversorgung durch den Hauptcontroller vorgeschlagen.
- **Verkabelung:** Zwei Aderpaare der Ethernetkabel waren für die
  12-V-Versorgung vorgesehen. Ein weiteres Paar sollte mithilfe von
  Widerständen helfen, abgesteckte Schlosscontroller zu erkennen.
- **Kommunikation:** Der Mastercontroller leitet die Daten weiter; zwischen
  Master und Schlosscontrollern wird verschlüsselt kommuniziert. Details
  stehen im [Busprotokoll](LOCK-BUS-PROTOCOL.md).
- **Stromversorgung:** Als Notstromversorgung war ein Bleiakku vorgesehen,
  der über das Netzteil des Hauptcontrollers geladen wird.
- **Absicherung:** Für die Busleitungen wurden 10-Ohm-Serienwiderstände
  und ein Brückengleichrichter mit parallel geschalteter Suppressor-Diode
  vorgeschlagen. Zwischen Netzteil und Akku war eine wechselbare
  Feinsicherung vorgesehen, zwischen Akku und Bus eine Polyfuse. Für den
  Lockcontroller war eine Feinsicherung in Reihe mit einer Polyfuse geplant.
- **Schlossinterface:** Vorgeschlagen wurde eine Kfz-H-Brücke mit
  Fehlerüberwachung für Kurzschluss oder Kabelbruch. Alternativ könnte die
  Messung des Motorstroms helfen, Motorposition und Bewegung abzuschätzen.

**Damals vorgeschlagene Komponenten:**

| Bauteil         | Damaliger Vorschlag                                                                               |
| --------------- | ------------------------------------------------------------------------------------------------- |
| Mikrocontroller | ATmega644A-AU oder ähnlich (5 V, erweiterter Temperaturbereich, zwei UARTs)                       |
| RS-485-Treiber  | MAX487EESA; alternativ ein galvanisch getrennter Treiber von LTC oder Maxim                       |
| Gehäuse         | Metall oder Kunststoff; Größe und Einbau von Display, Tastern, Netzteil und Akku waren noch offen |
| Anzeige         | Gut sichtbare farbige LEDs oder eine rote 7-Segment-Anzeige                                       |
| Taster          | Reichelt TASTER 1104 GN                                                                           |
| Netzteil        | Zum Beispiel Reichelt SNT MW25-12                                                                 |
| Akku            | Zum Beispiel Reichelt LCR-12V 2,2P (2,2 Ah); 5,7 Ah wurden als Alternative genannt                |

Ein Schaltplan war zu diesem Zeitpunkt in Arbeit. Für den Lockcontroller
wurden außerdem folgende Komponenten und Anschlüsse notiert:

- ATmega324A oder ATmega644A; die damaligen Notizen hielten beide für
  pinkompatibel.
- 5-V-Schaltregler LM2594 mit 0,5 A
- MAX705 als Reset- und Watchdog-Baustein; ein manueller Reset über die
  Schutzschleife war ebenfalls vorgesehen.
- MAX48x als RS-485-Treiber
- Optionale Spannungsreferenz im SOT-23-Gehäuse, zum Beispiel REF3040
- L6201 als H-Brücke für den Schlossmotor
- Zwei potentialfreie Relais mit Wechsler-Kontakten
- Zwei digitale Ausgänge und acht analoge oder digitale Eingänge an Port A
- Ein Display am Carambola; optional sollte ein zweiter serieller Anschluss
  für Display oder lokale Bedienung herausgeführt werden.

### Verwendete Einsteckschlösser

- 1x Dorma SVP2719
- 1x Dorma SVP3XXX
- 1x CES IES Beschlag Drücker Kupplung

### Weitere Zugangsideen

Der Club sollte weiterhin von designierten Keyholdern per SSH geöffnet werden.
Die Verwaltung der Schlüssel war per Git vorgesehen.

Zusätzlich wurden RFID-Zugangsmedien erwogen. Mitglieder könnten damit eine
Tür öffnen, nachdem ein Keyholder den Club freigegeben hat. Statt zusätzliche
Karten auszugeben, könnten vorhandene Ausweise oder NFC-Geräte verwendet
werden. Eine mögliche einfache Umsetzung wäre die Prüfung der Karten-UID;
Hardware, Schlüsselverwaltung und Umsetzung waren jedoch noch offen.

Als Alternative zu zusätzlicher Elektronik wurde auch eine einfache Klinke
an der Hintertür diskutiert. Andere Vorschläge sahen einen OpenPCD-Leser vor.

RFID wurde bisher nicht umgesetzt.

Weitere historische Szenarien und Ideen stehen in den
[Anwendungsfällen](use-cases.md).

### Pinbelegungen

Die Pinbelegungen wurden mit Firmware und Schaltplan abgeglichen und in
[pinout.md](pinout.md) zusammengeführt. Dort stehen die aktuellen Tabellen
und noch zu prüfenden Unstimmigkeiten.
