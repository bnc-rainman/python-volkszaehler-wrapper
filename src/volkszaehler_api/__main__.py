"""Small read-only command line tool to probe an installation.

Usage::

    python -m volkszaehler_api "http://iot-box.example/volkszaehler.org/htdocs/frontend/?uuid[]=..."
    python -m volkszaehler_api iot-box.example --uuid 11111111-... --uuid 22222222-...

It never writes anything to the middleware.
"""

from __future__ import annotations

import argparse
import asyncio
import sys

from . import VolkszaehlerClient, VolkszaehlerError, parse_frontend_url


def _fmt(value: float | None, unit: str | None = None, digits: int = 1) -> str:
    if value is None:
        return "-"
    text = f"{value:,.{digits}f}".replace(",", "_").replace(".", ",").replace("_", ".")
    return f"{text} {unit}" if unit else text


async def _probe(url: str, uuids: list[str], lookback: str) -> int:
    link = parse_frontend_url(url)
    uuids = uuids or list(link.uuids)

    try:
        vz = await VolkszaehlerClient.discover(url)
    except VolkszaehlerError as err:
        print(f"FEHLER: {err}")
        return 1

    async with vz:
        caps = await vz.get_capabilities()
        definitions = await vz.get_capabilities("definitions")
        print(f"Middleware : {vz.base_url}")
        print(f"API-Version: {caps.version}")
        print(f"Kontexte   : {', '.join(caps.contexts)}")

        if not uuids:
            public = await vz.get_channels()
            print(f"Öffentliche Kanäle: {len(public)}")
            uuids = [c.uuid for c in public]
        if not uuids:
            print("Keine UUIDs angegeben und keine öffentlichen Kanäle gefunden.")
            return 0

        entities = await vz.get_entities(uuids)
        live = await vz.get_data_multiple(uuids, start=lookback, end="now")
        today = await vz.get_data_multiple(uuids, start="today", end="now", tuples=1)

        for entity in entities:
            definition = definitions.definition(entity.type)
            unit = definition.unit if definition else None
            cunit = definition.consumption_unit if definition else None
            now = live.get(entity.uuid)
            day = today.get(entity.uuid)
            print()
            print(f"== {entity.title} ({entity.type}) - {entity.uuid}")
            print(f"   Beschreibung    : {entity.description or '-'}")
            print(f"   Auflösung       : {_fmt(entity.resolution, digits=0)}")
            if now:
                last_ts = now.last_timestamp
                ts = last_ts.astimezone().strftime("%H:%M:%S") if last_ts else "-"
                print(f"   Aktuell         : {_fmt(now.last_value, unit)} (um {ts})")
                print(
                    f"   Ø / Min / Max   : {_fmt(now.average, unit)} / "
                    f"{_fmt(now.minimum.value if now.minimum else None, unit)} / "
                    f"{_fmt(now.maximum.value if now.maximum else None, unit)}"
                    f"  [{lookback}, {len(now.tuples)} Werte]"
                )
            if day:
                print(f"   Verbrauch heute : {_fmt(day.consumption, cunit)}")
                if entity.cost is not None and day.consumption is not None:
                    print(f"   Kosten heute    : {_fmt(day.consumption * entity.cost, '€', 2)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    """Entry point for ``python -m volkszaehler_api``."""
    parser = argparse.ArgumentParser(
        prog="python -m volkszaehler_api",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("url", help="Host, Basis-URL, Frontend-URL oder Middleware-URL")
    parser.add_argument("--uuid", action="append", default=[], help="Kanal-UUID (mehrfach)")
    parser.add_argument("--lookback", default="-5 min", help="Zeitraum für Live-Werte")
    args = parser.parse_args(argv)
    return asyncio.run(_probe(args.url, args.uuid, args.lookback))


if __name__ == "__main__":
    sys.exit(main())
