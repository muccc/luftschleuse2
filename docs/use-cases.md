# Anwendungsfälle und Bedienideen

> **Historische Entwurfsnotizen:** Die Szenarien stammen aus
> Planungstreffen von 2013. Sie dokumentieren damalige Anforderungen und
> Vorschläge, nicht zwingend das heutige Verhalten der Anlage. Für den
> aktuellen technischen Stand siehe den [Überblick](overview.md).

## Grundannahmen

- Die Anlage hat eine Vorder- und eine Hintertür mit elektronischen
  Türcontrollern.
- Eine Tür lässt sich von innen jederzeit öffnen.
- Die Steuerung soll anzeigen, ob alle Türen den gewünschten Zustand erreicht
  haben.

## Szenario: Keyholder kommt durch den Hinterhof

**Ausgangslage:** Die Anlage ist geschlossen und der Keyholder steht vor der
Hintertür.

1. Der Keyholder meldet sich per SSH mit dem Zugang `open` an.
2. Die Hintertür wird für einen einzelnen Zutritt freigegeben.
3. Nach dem Eintritt kann die Person an der zentralen Steuerung einen
   länger geöffneten Betriebszustand wählen. In den damaligen Notizen war
   außerdem vorgesehen, einzelne Türen lokal auf „Public“ zu stellen.
4. Die Steuerung soll darauf hinweisen, wenn die Versorgung abgeschaltet
   werden kann.

## Szenario: Eine Person kommt an die verschlossene Vordertür

Für diesen Fall war zunächst keine direkte Fernöffnung vorgesehen. Die
Planungsgruppe wollte die zusätzliche Funktion wegen der höheren Komplexität
vorerst nicht umsetzen. Besucher sollten klingeln oder klopfen und auf eine
Person im Club warten.

## Szenario: Der Club soll nach einer öffentlichen Öffnung schließen

1. Eine Person drückt an der zentralen Steuerung die Schließtaste.
2. Die Steuerung sendet den Schließbefehl an alle Türen.
3. Die Anzeige bestätigt, ob alle Türen geschlossen und verriegelt sind.
   Bei einem Fehler soll sie deutlich warnen; ein akustisches Signal wurde
   ebenfalls vorgeschlagen.
4. Wenn alle Türen sicher geschlossen sind, kann die Versorgung
   gegebenenfalls abgeschaltet werden.

## Weitere Bedien- und Zugangsideen

Die folgenden Punkte wurden als mögliche Bedienung diskutiert. Sie sind
keine Zusage, dass diese Funktionen in der aktuellen Anlage vorhanden sind:

- Taster an einzelnen Türen sollten zwischen „Offen“ und „Public“ wechseln.
- Eine zentrale Taste sollte alle Türen öffnen; eine weitere sollte alle
  Türen schließen.
- Eine rote Statusanzeige sollte auf Türen hinweisen, die einen Schließbefehl
  nicht ausgeführt haben.
- Zwei gleichzeitig gedrückte Taster könnten verhindern, dass „Public“
  versehentlich aktiviert wird.
- Für Mitglieder wurden RFID-Zugangsmedien erwogen. Die Verwaltung hätte
  beispielsweise über Karten-IDs erfolgen können. Ein konkretes
  Hardwarekonzept oder eine Implementierung ist in den Notizen nicht
  festgelegt.
- Ein IRC-Interface wurde erwähnt, aber nicht weiter spezifiziert.

## Workshop-Notiz vom 3. April 2013

Ein Vorschlag sah vor, den Anlagenzustand über Taster an der zentralen
Steuerung ausdrücklich festzulegen. Eine solche Änderung sollte auch an
Statusanzeigen oder ein Club-Topic weitergegeben werden. Für den
„Public“-Zustand wurde als zusätzliche Sicherung die gleichzeitige
Betätigung zweier Taster vorgeschlagen.
