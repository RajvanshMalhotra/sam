from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

import asyncpg

from sam.modes import Mode

_SCHEMA = (Path(__file__).parent / "schema.sql").read_text()


@dataclass
class Trip:
    id: int
    user_id: str
    mode: Mode
    destination: str | None


class TripStore(Protocol):
    async def open_trip(self, user_id: str, mode: Mode, destination: str | None) -> Trip: ...
    async def set_mode(self, trip_id: int, mode: Mode) -> None: ...
    async def set_destination(self, trip_id: int, destination: str) -> None: ...
    async def end_trip(self, trip_id: int) -> None: ...


class MemoryTripStore:
    def __init__(self):
        self._trips: dict[int, Trip] = {}
        self._open: dict[str, int] = {}
        self._next_id = 1

    async def open_trip(self, user_id: str, mode: Mode, destination: str | None) -> Trip:
        if user_id in self._open:
            trip = self._trips[self._open[user_id]]
            trip.mode = mode
            trip.destination = destination or trip.destination
            return replace(trip)
        trip = Trip(self._next_id, user_id, mode, destination)
        self._next_id += 1
        self._trips[trip.id] = trip
        self._open[user_id] = trip.id
        return replace(trip)

    async def set_mode(self, trip_id: int, mode: Mode) -> None:
        self._trips[trip_id].mode = mode

    async def set_destination(self, trip_id: int, destination: str) -> None:
        self._trips[trip_id].destination = destination

    async def end_trip(self, trip_id: int) -> None:
        trip = self._trips[trip_id]
        self._open.pop(trip.user_id, None)


class PgTripStore:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    @classmethod
    async def connect(cls, dsn: str) -> "PgTripStore":
        pool = await asyncpg.create_pool(dsn, min_size=1, max_size=5)
        async with pool.acquire() as con:
            await con.execute(_SCHEMA)
        return cls(pool)

    async def close(self) -> None:
        await self.pool.close()

    async def open_trip(self, user_id: str, mode: Mode, destination: str | None) -> Trip:
        async with self.pool.acquire() as con, con.transaction():
            await con.execute("INSERT INTO users (id) VALUES ($1) ON CONFLICT DO NOTHING", user_id)
            row = await con.fetchrow(
                "SELECT id, destination FROM trips WHERE user_id = $1 AND ended_at IS NULL "
                "ORDER BY id DESC LIMIT 1 FOR UPDATE", user_id)
            if row:
                dest = destination or row["destination"]
                await con.execute("UPDATE trips SET mode = $2, destination = $3 WHERE id = $1",
                                  row["id"], mode.value, dest)
                return Trip(row["id"], user_id, mode, dest)
            trip_id = await con.fetchval(
                "INSERT INTO trips (user_id, mode, destination) VALUES ($1, $2, $3) RETURNING id",
                user_id, mode.value, destination)
            return Trip(trip_id, user_id, mode, destination)

    async def set_mode(self, trip_id: int, mode: Mode) -> None:
        await self.pool.execute("UPDATE trips SET mode = $2 WHERE id = $1", trip_id, mode.value)

    async def set_destination(self, trip_id: int, destination: str) -> None:
        await self.pool.execute("UPDATE trips SET destination = $2 WHERE id = $1", trip_id, destination)

    async def end_trip(self, trip_id: int) -> None:
        await self.pool.execute("UPDATE trips SET ended_at = now() WHERE id = $1", trip_id)
