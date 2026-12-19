# Entwicklungsanleitung (Anaconda + PyCharm Community)

Diese Anleitung richtet sich an Entwickler mit Java-/ABAP-OO-Hintergrund, die länger
kein Python geschrieben haben.

## 1. Umgebung einrichten

In der **Anaconda Prompt** (nicht der normalen Windows-Eingabeaufforderung):

```bat
cd /d G:\PycharmProjects\volkszaehler-api
conda env create -f environment.yml
conda activate volkszaehler-api
pytest
```

`environment.yml` erzeugt eine eigene Umgebung mit Python 3.13 und installiert das Projekt
im *editable mode* (`pip install -e .[dev]`). Code-Änderungen unter `src/` wirken sofort,
ohne Neuinstallation. Das ist vergleichbar mit einem Maven-Modul im Workspace statt einem
installierten JAR.

Später, wenn sich `pyproject.toml` ändert:

```bat
conda activate volkszaehler-api
pip install -e ".[dev]"
```

## 2. PyCharm konfigurieren

1. **Interpreter:** *File → Settings → Project → Python Interpreter → Add Interpreter →
   Add Local Interpreter → Conda Environment → Use existing → `volkszaehler-api`*.
2. **Quellordner:** Rechtsklick auf `src` → *Mark Directory as → Sources Root*,
   Rechtsklick auf `tests` → *Mark Directory as → Test Sources Root*.
3. **Test-Runner:** *Settings → Tools → Python Integrated Tools → Default test runner:
   pytest*. Danach erscheinen grüne Pfeile neben jedem Test.
4. **Ruff (optional):** Plugin „Ruff“ aus dem Marketplace installieren. Es formatiert und
   prüft beim Speichern.
5. Die von PyCharm angelegte `main.py` wird nicht benötigt und kann gelöscht werden.

## 3. Tägliche Befehle

| Zweck | Befehl | Java-Entsprechung |
|---|---|---|
| Tests | `pytest` | `mvn test` |
| Ein Test | `pytest tests/test_client.py::test_get_data` | einzelne JUnit-Methode |
| Stil/Lint | `ruff check .` (`--fix` repariert) | Checkstyle / SpotBugs |
| Formatieren | `ruff format .` | google-java-format |
| Typprüfung | `mypy` | `javac` (Python prüft Typen sonst nicht!) |

Die GitHub-Action (`.github/workflows/ci.yml`) führt genau diese Befehle bei jedem Push aus.

## 4. Projektaufbau

```
src/volkszaehler_api/
├── __init__.py     öffentliche API (was Nutzer importieren)
├── client.py       VolkszaehlerClient – alle HTTP-Aufrufe
├── models.py       unveränderliche Datenklassen + Parsing
├── exceptions.py   Fehlerhierarchie
├── const.py        Enums & Konstanten
├── protocol.py     Interface (Protocol) für Mocks / Typisierung
├── testing.py      MockMiddleware – Fake-Server für Tests
└── py.typed        Marker: "dieses Paket hat Typinformationen"
tests/
├── conftest.py     gemeinsame Fixtures
├── fixtures/*.json Beispielantworten der Middleware
├── test_models.py  reine Parsing-Tests
└── test_client.py  Client gegen Fake-Server
```

Das `src/`-Layout sorgt dafür, dass Tests immer das *installierte* Paket importieren und
nicht zufällig Dateien aus dem Arbeitsverzeichnis.

## 5. Python-Konzepte mit Java/ABAP-Brille

| Python | Java / ABAP | Wo im Projekt |
|---|---|---|
| `@dataclass(frozen=True, slots=True)` | `record` / unveränderliche Struktur | `models.py` |
| `@classmethod from_api(cls, data)` | statische Factory-Methode | `ChannelData.from_api` |
| `typing.Protocol` | `interface` (strukturell: keine `implements`-Angabe nötig) | `protocol.py` |
| `async def` / `await` | `CompletableFuture`, aber lesbar wie synchroner Code | `client.py` |
| `async with` | try-with-resources (`AutoCloseable`) | `async with VolkszaehlerClient(...)` |
| `StrEnum` | `enum` mit String-Wert | `const.py` |
| `X \| None` | `Optional<X>` / nullable | überall |
| pytest-Fixture | `@BeforeEach` + Dependency Injection per Parametername | `conftest.py` |
| `AsyncMock(spec=...)` | Mockito `mock(Foo.class)` | `test_consumer_code_can_use_a_mock` |
| `MockMiddleware` | WireMock | `testing.py` |

**Wichtig zu async:** Jede Methode des Clients ist eine Coroutine und muss mit `await`
aufgerufen werden. Home Assistant läuft vollständig asynchron in einer Event-Loop, deshalb
ist die Bibliothek von Anfang an async.

## 6. Designentscheidungen für Testbarkeit

1. **Session-Injektion:** Der Client erzeugt seine `aiohttp.ClientSession` nur, wenn keine
   übergeben wird. Home Assistant übergibt seine gemeinsame Session.
2. **Ein einziger Netzwerkpunkt:** Alle Aufrufe laufen über `VolkszaehlerClient._request`.
3. **Unveränderliche Modelle:** Antworten werden sofort in typisierte, eingefrorene
   Dataclasses umgewandelt. Unbekannte Felder landen in `properties`/`raw`, damit nichts
   verloren geht, wenn die Middleware neue Felder einführt.
4. **Fake-Server statt Monkey-Patching:** `MockMiddleware` startet einen echten lokalen
   HTTP-Server. Das ist robuster als Bibliotheken, die aiohttp-Interna patchen (aioresponses
   ist z. B. mit aiohttp 3.14 inkompatibel).
5. **Protocol:** Die HA-Integration typisiert gegen `VolkszaehlerApi` und kann in ihren
   eigenen Tests beliebige Fakes einsetzen.

## 7. Neue Funktion hinzufügen (Ablauf)

1. Beispielantwort der echten Middleware speichern, z. B. im Browser
   `http://<host>/middleware.php/<context>.json` öffnen → als JSON unter `tests/fixtures/`.
2. Falls nötig, ein Modell in `models.py` mit `from_api` anlegen und in `test_models.py`
   testen.
3. Methode in `client.py` ergänzen (über `self._request`).
4. Test in `test_client.py` mit `server.add(...)` schreiben und prüfen, welche Parameter
   gesendet wurden (`server.requests[0].params`).
5. `ruff check . && ruff format . && mypy && pytest`, dann committen.

## 8. Referenz Middleware-API

* Quellcode der Middleware: <https://github.com/volkszaehler/volkszaehler.org> (`lib/Controller`)
* Wiki: <https://wiki.volkszaehler.org/development/api/reference>
* Alte Bibliothek: <https://github.com/home-assistant-ecosystem/python-volkszaehler>
