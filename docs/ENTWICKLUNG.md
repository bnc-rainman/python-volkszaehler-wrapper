# Entwicklungsanleitung

> Deutsche Fassung von [DEVELOPMENT.md](DEVELOPMENT.md). Bei Abweichungen gilt die englische Version.

## 1. Umgebung einrichten

### Mit Anaconda

```bash
cd <Projektordner>
conda env create -f environment.yml
conda activate volkszaehler-api
pytest
```

### Mit venv

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e ".[dev]"
pytest
```

Das Projekt wird im *editable mode* installiert (`pip install -e`). Änderungen unter
`src/` wirken dadurch sofort, ohne dass man neu installieren muss. Nach Änderungen an
`pyproject.toml` (z. B. neue Abhängigkeiten) `pip install -e ".[dev]"` erneut ausführen.

## 2. IDE (PyCharm)

1. **Interpreter:** *Settings → Project → Python Interpreter → Add Interpreter*, dann die
   Conda-Umgebung `volkszaehler-api` oder `.venv` auswählen.
2. **Quellordner:** `src` als *Sources Root*, `tests` als *Test Sources Root* markieren.
3. **Test-Runner:** *Settings → Tools → Python Integrated Tools → Default test runner: pytest*.
4. **Ruff (optional):** das Plugin „Ruff“ prüft und formatiert beim Speichern.

## 3. Befehle

| Zweck | Befehl |
|---|---|
| Alle Tests | `pytest` |
| Einzelner Test | `pytest tests/test_client.py::test_get_data` |
| Testabdeckung | `pytest --cov --cov-report=term-missing` |
| Lint | `ruff check .` (`--fix` behebt automatisch) |
| Formatieren | `ruff format .` |
| Typprüfung | `mypy` |
| Alles vor einem Commit | `ruff check . && ruff format . && mypy && pytest` |

Die GitHub-Action (`.github/workflows/ci.yml`) führt Lint, Typprüfung und Tests für
Python 3.12 und 3.13 bei jedem Push und Pull Request aus.

Die Testabdeckung wird im Standardlauf nicht gemessen, weil der Test-Runner von PyCharm
(Community Edition) am Abdeckungsbericht aktueller `coverage`-Versionen abstürzt.

Optional richtet `pre-commit install` einen Git-Hook ein, der ruff vor jedem Commit ausführt.

## 4. Projektaufbau

```
src/volkszaehler_api/
├── __init__.py     öffentliche API
├── client.py       VolkszaehlerClient – alle HTTP-Aufrufe
├── discovery.py    Middleware-URL finden (Unterordner, Frontend-Links)
├── models.py       unveränderliche Datenklassen und Parsing
├── exceptions.py   Fehlerhierarchie
├── const.py        Enums und Konstanten
├── protocol.py     VolkszaehlerApi (typing.Protocol) für Typisierung und Mocks
├── testing.py      MockMiddleware – lokaler Fake-Server für Tests
├── __main__.py     Kommandozeilen-Werkzeug (python -m volkszaehler_api)
└── py.typed        PEP-561-Marker: Paket liefert Typinformationen
tests/
├── conftest.py              gemeinsame Fixtures
├── fixtures/*.json          konstruierte Beispielantworten
├── fixtures/real/*.json     aufgezeichnete, anonymisierte Antworten einer echten Installation
├── test_models.py           Parsing-Tests ohne HTTP
├── test_client.py           Client gegen MockMiddleware
├── test_discovery.py        URL-Erkennung
├── test_real_responses.py   Abspielen der echten Antworten
├── test_installations.py    lesende Prüfungen: aufgezeichnet + echte Installationen
├── live.example.toml        Beispielkonfiguration für echte Installationen
└── live.local.toml          deine Installationen (von Git ignoriert, selbst anlegen)
```

Das `src/`-Layout stellt sicher, dass Tests das installierte Paket importieren und nicht
versehentlich Dateien aus dem Arbeitsverzeichnis.

## 5. Designentscheidungen

1. **Asynchron:** Alle Methoden des Clients sind Coroutines (`async def`). Home Assistant
   arbeitet mit einer asyncio-Event-Loop, blockierende Aufrufe sind dort nicht erlaubt.
2. **Session-Injektion:** Der Client erzeugt seine `aiohttp.ClientSession` nur, wenn keine
   übergeben wird. Home Assistant übergibt seine gemeinsame Session
   (`async_get_clientsession(hass)`).
3. **Ein einziger Netzwerkpunkt:** Alle Aufrufe laufen über `VolkszaehlerClient._request`.
4. **Unveränderliche Modelle:** Antworten werden sofort in typisierte
   `@dataclass(frozen=True, slots=True)`-Objekte umgewandelt. Unbekannte Felder bleiben in
   `properties` bzw. `raw` erhalten, damit neue Felder der Middleware nicht verloren gehen.
5. **Fake-Server statt Monkey-Patching:** `MockMiddleware` startet einen echten lokalen
   HTTP-Server mit vorbereiteten Antworten und zeichnet alle Anfragen auf. Das ist robuster
   als Bibliotheken, die aiohttp-Interna patchen (aioresponses ist z. B. mit aiohttp 3.14
   inkompatibel). Mit `mount=` lassen sich Installationen in Unterordnern simulieren.
6. **Protocol:** Code, der die Bibliothek nutzt, typisiert gegen `VolkszaehlerApi` und kann
   in Tests beliebige Fakes oder `AsyncMock(spec=VolkszaehlerClient)` einsetzen.
7. **Kompatibilität:** Ältere Middleware-Versionen kennen `prognosis`/`iot` nicht und
   ignorieren `uuid[]` im Entity-Kontext. `get_entities(uuids)` fragt deshalb einzeln ab,
   verfügbare Kontexte lassen sich mit `Capabilities.supports()` prüfen.

## 6. Neue Funktion hinzufügen

1. Beispielantwort der Middleware abrufen, z. B. im Browser
   `<middleware-url>/<context>.json` öffnen, und als JSON unter `tests/fixtures/` ablegen.
   **Vor dem Einchecken anonymisieren:** Hostnamen, UUIDs, Kanalnamen und Preise durch
   Beispielwerte ersetzen.
2. Falls nötig, ein Modell mit `from_api` in `models.py` anlegen und in `test_models.py`
   testen.
3. Methode in `client.py` ergänzen (über `self._request`).
4. Test in `test_client.py` mit `server.add(...)` schreiben und die gesendeten Parameter
   prüfen (`server.requests[0].params`).
5. `ruff check . && ruff format . && mypy && pytest`, dann committen.

## 7. Gegen echte Installationen testen (nur lesend)

`tests/test_installations.py` enthält lesende Prüfungen (Middleware finden, Fähigkeiten,
Einheiten, Kanäle, aktuelle Werte, Tagesverbrauch, Fehlerbehandlung). Jede Prüfung läuft:

* **immer** gegen `recorded`: einen lokalen Fake-Server mit anonymisierten Antworten, die
  von einer echten Installation aufgezeichnet wurden. Das funktioniert ohne Hardware, auch
  in der CI.
* **zusätzlich** gegen jede echte Installation, die du einträgst. Diese Durchläufe tragen
  den Marker `live`. Ist eine Installation nicht erreichbar, wird sie **übersprungen**,
  nicht als Fehler gewertet. Der Testlauf bleibt also grün, wenn du nicht im Heimnetz bist.

**Installationen einmalig eintragen:** `tests/live.example.toml` nach
`tests/live.local.toml` kopieren und die Frontend-URLs aus der Adresszeile des Browsers
eintragen. Git ignoriert die Datei (`*.local.toml`), Hostnamen und UUIDs landen also nie
im Repository. Optionale Erwartungen je Installation: `middleware_path` und
`max_age_minutes` (der neueste Wert muss jünger sein).

```bash
pytest                     # aufgezeichnet + eingetragene Live-Installationen
pytest -m "not live"       # nur aufgezeichnet
pytest -m live -v          # nur Live-Installationen
pytest -rs                 # zusätzlich anzeigen, warum etwas übersprungen wurde
```

Alternativ zur Datei: `VZ_LIVE_CONFIG=<Pfad zur TOML>` oder `VZ_LIVE_URL=<url1>;<url2>`.

**Kommandozeile:** schneller Überblick über eine Installation:

```bash
volkszaehler-api "http://<host>/volkszaehler.org/htdocs/frontend/?uuid[]=<uuid1>"
```

## 8. Referenzen

* Middleware-Quellcode: <https://github.com/volkszaehler/volkszaehler.org> (`lib/Controller`)
* API-Referenz: <https://wiki.volkszaehler.org/development/api/reference>
* Vorgängerbibliothek: <https://github.com/home-assistant-ecosystem/python-volkszaehler>
