# KI-Radar

Tägliches deutsches Briefing zu KI, Software, Robotik, Chips, Maschinenbau, Elektrotechnik und Energie, als installierbare Web-App.

Die Zusammenfassungen schreibt eine KI aus Überschriften und Anrisstexten. Sie können Fehler enthalten; maßgeblich ist das verlinkte Original.

## Aufbau
- `collect.py`: sammelt Funde aus öffentlichen Quellen (nur Python-Standardbibliothek)
- `site/`: die App, eine Ausgabe pro Tag in `site/data/`
- eine zeitgesteuerte Claude-Aufgabe schreibt täglich die Ausgabe

## Selbst ausprobieren
    python3 collect.py
    python3 -m http.server -d site

## Auf dem Handy installieren
Seite öffnen, dann „Zum Home-Bildschirm“ (iPhone: Teilen-Menü, Android: Browser-Menü).
