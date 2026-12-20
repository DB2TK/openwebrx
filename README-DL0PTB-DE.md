# DL0PTB-Erweiterungen für OpenWebRX+

[English](README-DL0PTB.md) | [Änderungshistorie](CHANGELOG-DL0PTB.md) | [Original-README](README.md)

Entwicklungsfork von DB2TK für den Amateurfunk-WebSDR der Clubstation DL0PTB. Dies ist eine eigenständige Integration und kein offizielles OpenWebRX+-Release.

- Upstream: [luarvique/openwebrx](https://github.com/luarvique/openwebrx), 1.2.134, Commit `ec5b4d81294b662042ed003da5d9eb6e9da0952f`
- Integration: **1.2.134+dl0ptb.2** (Update 2)
- Smart Receiver: **V5.5.0-alpha.1**
- SDRplay Remote: **V3.0**

Der Branch `master` bleibt dem Original vorbehalten. `dl0ptb` integriert die Erweiterungen in getrennten Commits. Die Originalquellen, Urheber- und [AGPLv3-Lizenzhinweise](LICENSE.txt) bleiben erhalten.

## Erweiterungen

- **Smart Receiver:** Kategorien, Bänder und Zuordnung nativer Profile, serverseitiger Schutz aktiver Empfänger, optionale Profilhoheit mit Inaktivitätszeit, Statusanzeige und native Administration.
- **SDRplay Remote V3:** eigener Gerätetyp `sdrplay_remote`, Registrierung in der Feature-Erkennung, festgelegter Remote-Treiber, Geräte-/Profiloptionen für Gain, AGC, Bias-T, Notch und IQ-Korrektur sowie native SDRplay-Abtastratenvalidierung. Der generische Typ `soapy_remote` bleibt unverändert. Funktionierende Connector-, SoapyRemote- und SDRplay-Treiber sind erforderlich; die Hardwaregrenzen und der für IF-Gain-Reduction benötigte modifizierte Treiber müssen praktisch geprüft werden.
- **APRS Compressed Overlay:** Korrektur komprimierter Positionspakete mit Symbol-Overlay und Koordinatenprüfung.

OnAir SDR, Antennenmanager, Device Status, Toolbox und weitere externe Plugins/Dienste sind nicht Teil dieser Integration.

## Konfiguration und Migration

Echte Stationskonfigurationen, Zugangsdaten, interne Adressen und Backups gehören nicht in dieses öffentliche Repository.

Bei einer vorhandenen Installation die Smart-Receiver-Konfiguration und Plugin-Loader erhalten. Nur auf einem frischen, isolierten System ohne frühere Konfiguration `examples/smart_receiver-v55.json` als leere Startkonfiguration im geschützten Modus verwenden. Datenverzeichnis normalerweise `/var/lib/openwebrx`; Dienstkonto und Dateimodus 0600 beachten. Anschließend Kategorien, Bänder und native Profile unter `/settings/smartreceiver` einrichten. Die Zeile aus `examples/init.js.fragment` in den vorhandenen Receiver-Plugin-Loader integrieren, diesen nicht ersetzen.

Generische SDRplay-Remote-Empfänger mit V2.1-Optionen auf den Typ `sdrplay_remote` migrieren; V3-Empfänger benötigen keine Typmigration. Die Offline-Hilfe an einer privaten Konfigurationskopie ausführen:

```bash
python3 tools/migrate_settings_v3.py /pfad/zur/privaten/settings.json
python3 tools/migrate_settings_v3.py /pfad/zur/privaten/settings.json /pfad/zur/privaten/settings-v3.json
```

Die Hilfe erhält IDs und Profile, weist mehrdeutige Selektoren ab und überschreibt die Eingabe nicht. Vor einem realen Paketwechsel Backup und Rückrollpaket bereithalten; V2.1 und V3 benötigen passende Gerätetypen.

## Tests

Python 3.11 unter Linux und Node.js empfohlen. Die Tests verwenden den aktuellen Checkout; die Python-Module müssen wegen ihrer simulierten nativen Abhängigkeiten jeweils in einem eigenen Prozess laufen.

```bash
for test in test_guard.py test_ownership.py test_aprs_overlay.py test_configuration.py test_migration_v3.py; do
  python3 -m unittest discover -s tests -p "$test" || exit 1
done
PYTHONPATH="$PWD" python3 tests/test_sdrplay_remote_v3.py --simulate-csdr
node tests/test_countdown.js
```

Der SDRplay-Test simuliert CSDR, startet keine Hardware und keinen HTTP-Server. Die Konfigurationstests prüfen POSIX-Dateirechte 0600; Windows kann diese chmod-Semantik nicht vollständig nachbilden. Bei neueren Python-Versionen kann setuptools das entfernte Modul distutils bereitstellen. Teste zusätzlich die Python-Version des Zielsystems.

Browser-Tests mit lokalem simuliertem Server:

```bash
python3 -m pip install playwright==1.51.0
python3 -m playwright install --with-deps chromium
for test in test_browser.py test_accessibility_browser.py test_admin_browser.py; do
  python3 "tests/$test" || exit 1
done
```

GitHub Actions trennt Software- und Browser-Tests. Die Software- und Chromium-Browser-Tests wurden auf GitHub erfolgreich ausgeführt.

## Debian-Paket nachbauen

Der versionsgebundene Builder nutzt das exakte Original-DEB und die verifizierten Quellen des Git-Checkouts. Er ist kein allgemeiner Paketbauer für spätere Releases.

```bash
python3 tools/build_dl0ptb_deb.py /pfad/openwebrx_1.2.134_all.deb ./openwebrx_1.2.134+dl0ptb.2_all.deb
```

Erforderliche SHA256 des Original-DEBs: `e6ed781efb2b3ec58d2012ada88b89453e2b06a6014f9d5ebfb58529828b5676`.

Der Builder prüft Original-DEB, Manifest und unveränderte gepackte Programmdateien, baut das Paket neu und prüft die extrahierten geänderten Dateien. Er installiert nichts und stoppt keine Dienste. Nur unter Linux außerhalb des Live-Systems ausführen.

Der manuell startbare GitHub-Actions-Workflow benötigt eine HTTPS-URL zu genau diesem öffentlichen Original-DEB. Er prüft die SHA256 und legt das Ergebnis als herunterladbares Build-Artefakt ab, ohne ein Release zu veröffentlichen. Der Debian-Paketbau wurde auf GitHub Actions erfolgreich ausgeführt. Für den manuellen Start muss die Workflow-Datei im Standardbranch liegen; `dl0ptb` als Standardbranch lässt den ursprünglichen `master` unverändert.

**Prüfstand:** 95 Python-Unit-Tests, simulierter SDRplay-V3-Test, JavaScript-Countdown und lokaler DEB-Nachbau unter Linux bestanden. GitHub Actions, Chromium-Browser-Tests und Debian-Paketbau wurden erfolgreich geprüft. Hardware- und Neuinstallationstests stehen noch aus.
