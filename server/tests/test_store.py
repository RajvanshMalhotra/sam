import os

import pytest

from sam.modes import Mode
from sam.store import MemoryTripStore, PgTripStore

DSN = os.environ.get("SAM_DATABASE_URL", "postgresql://sam:sam@localhost:5433/sam")


@pytest.fixture(params=["memory", pytest.param("pg", marks=pytest.mark.pg)])
async def store(request):
    if request.param == "memory":
        yield MemoryTripStore()
        return
    pg = await PgTripStore.connect(DSN)
    async with pg.pool.acquire() as con:
        await con.execute("TRUNCATE trips, users RESTART IDENTITY CASCADE")
    yield pg
    await pg.close()


async def test_open_creates_trip(store):
    trip = await store.open_trip("u1", Mode.TRIP, "Hubli")
    assert (trip.user_id, trip.mode, trip.destination) == ("u1", Mode.TRIP, "Hubli")


async def test_reconnect_resumes_same_trip_and_keeps_destination(store):
    first = await store.open_trip("u1", Mode.SIMPLE, "Hubli")
    again = await store.open_trip("u1", Mode.DATE, None)
    assert again.id == first.id
    assert again.destination == "Hubli" and again.mode is Mode.DATE


async def test_new_trip_after_end(store):
    first = await store.open_trip("u1", Mode.SIMPLE, None)
    await store.end_trip(first.id)
    second = await store.open_trip("u1", Mode.SIMPLE, None)
    assert second.id != first.id and second.destination is None


async def test_mode_and_destination_updates_persist(store):
    trip = await store.open_trip("u1", Mode.SIMPLE, None)
    await store.set_mode(trip.id, Mode.TRIP)
    await store.set_destination(trip.id, "Mysuru")
    resumed = await store.open_trip("u1", Mode.TRIP, None)
    assert (resumed.mode, resumed.destination) == (Mode.TRIP, "Mysuru")


async def test_users_have_separate_trips(store):
    a = await store.open_trip("a", Mode.SIMPLE, None)
    b = await store.open_trip("b", Mode.SIMPLE, None)
    assert a.id != b.id
