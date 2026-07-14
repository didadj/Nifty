# NIFTY V11.4 PRIVATE

Vor der App erscheint nur ein Passwortfeld.

## Lokal starten

1. ZIP vollständig entpacken.
2. `Start_NIFTY_V11_4_PRIVATE.bat` doppelt anklicken.
3. Beim ersten Start ein Passwort mit mindestens 8 Zeichen festlegen.
4. Das Passwort wird nicht im Klartext gespeichert.
5. Im Browser mit diesem Passwort anmelden.

Die Passwortdatei liegt unter `data/auth.json`. Lösche diese Datei nur,
wenn du beim nächsten Start ein neues Passwort festlegen möchtest.

## Auf Render

Setze in Render die geheime Umgebungsvariable:

`NIFTY_PASSWORD = dein starkes Passwort`

Ohne korrektes Passwort sind Oberfläche und API gesperrt.

## Sicherheit

- kein Benutzername
- keine öffentliche Registrierung
- Passwort wird lokal mit PBKDF2 gehasht
- HttpOnly-Sitzungscookie
- automatische Sitzungsdauer von 12 Stunden
- Sperre nach zu vielen falschen Anmeldeversuchen

Für einen späteren kommerziellen Betrieb sind dennoch zusätzliche
Sicherheits-, Datenschutz- und Penetrationstests erforderlich.
