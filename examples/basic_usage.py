"""Minimal example: read data from a real volkszaehler installation.

Run (inside the conda environment):
    python examples/basic_usage.py http://192.168.1.10/middleware.php <channel-uuid>
"""

from __future__ import annotations

import asyncio
import logging
import sys

from volkszaehler_api import Group, VolkszaehlerClient, VolkszaehlerError


async def main(url: str, uuid: str) -> None:
    async with VolkszaehlerClient(url) as vz:
        try:
            version = await vz.test_connection()
            print(f"Connected, API version {version}")

            channel = await vz.get_entity(uuid)
            print(f"Channel: {channel.title} ({channel.type})")

            print("Last value:", await vz.get_last_value(uuid))

            data = await vz.get_data(uuid, start="today", end="now", group=Group.HOUR)
            print(f"Today: {len(data.tuples)} hourly values, consumption={data.consumption}")
            for point in data.tuples:
                print(f"  {point.timestamp:%H:%M}  {point.value}")
        except VolkszaehlerError as err:
            print(f"Error: {err!r}")


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    asyncio.run(main(sys.argv[1], sys.argv[2]))
