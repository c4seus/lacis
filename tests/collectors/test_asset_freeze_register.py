import json
import sqlite3
from collections.abc import Callable, Iterator
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from pathlib import Path

import httpx
import pytest

from fake_time import FakeTime, FakeWallClock
from lacis.collectors.asset_freezes import (
    AssetFreezeRegister,
    UpdateOutcome,
    copy_age,
    publication_date_in,
    update_register,
)
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO
from lacis.collectors.fictional_records import FictionalFreeze, FictionalRegister
from lacis.collectors.http_client import CollectorHttpClient, CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.storage.asset_freezes import AssetFreezeStore, open_asset_freezes
from lacis.storage.collection_log import CollectionLog
from lacis.storage.responses import ResponseStore

Handler = Callable[[httpx.Request], httpx.Response]
ClientFactory = Callable[[Handler], CollectorHttpClient]
COLLECTED_AT = datetime(2026, 12, 15, 9, 0, tzinfo=UTC)
TODAY = date(2026, 12, 15)
FIRST_PUBLICATION = datetime(2026, 11, 28, 10, 15, tzinfo=UTC)
NEWER_REGISTER = FictionalRegister(
    "2026-12-14T13:37:56",
    (
        *(FAKE_PLUMBERS_SCENARIO.asset_freezes or FictionalRegister("", ())).freezes,
        FictionalFreeze(90008, "Personne morale", "NÉGOCE FICTIF DU LEVANT"),
    ),
)
DATE_PATH = "/ApiPublic/api/v1/publication/derniere-publication-date"
FILE_PATH = "/ApiPublic/api/v1/publication/derniere-publication-fichier-json"


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    with open_asset_freezes(tmp_path / "asset-freezes.sqlite") as opened:
        yield opened


@pytest.fixture
def client_of(
    connection: sqlite3.Connection,
) -> Iterator[ClientFactory]:
    clients: list[CollectorHttpClient] = []

    def create(handler: Handler) -> CollectorHttpClient:
        fake_time = FakeTime()
        client = CollectorHttpClient(
            ResponseStore(connection),
            CollectionLog(connection),
            httpx.MockTransport(handler),
            CollectorTiming(
                rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
                sleep=fake_time.sleep,
                now=FakeWallClock(COLLECTED_AT).now,
                monotonic=fake_time.clock,
            ),
        )
        clients.append(client)

        return client

    yield create

    for client in clients:
        client.close()


def updated(
    client_of: ClientFactory,
    connection: sqlite3.Connection,
    handler: Handler,
) -> UpdateOutcome:
    register = AssetFreezeRegister(client_of(handler))

    return update_register(register, AssetFreezeStore(connection), TODAY).outcome


def answering(date_body: bytes, file_body: bytes) -> Handler:
    def answer(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200, content=date_body if request.url.path == DATE_PATH else file_body
        )

    return answer


def test_a_first_update_downloads_the_register_without_sending_any_name(
    client_of: ClientFactory, connection: sqlite3.Connection
) -> None:
    # GIVEN
    fake_api = FakeApi(FAKE_PLUMBERS_SCENARIO)

    # WHEN
    outcome = updated(client_of, connection, fake_api)

    # THEN
    local_copy = AssetFreezeStore(connection).local_copy()
    assert outcome is UpdateOutcome.UPDATED
    assert local_copy is not None
    assert local_copy.published_at == FIRST_PUBLICATION
    assert local_copy.record_count == 7
    assert local_copy.response.url.endswith(FILE_PATH)
    assert [request.url.path for request in fake_api.requests] == [DATE_PATH, FILE_PATH]
    assert all(not request.url.query for request in fake_api.requests)


def test_an_unchanged_publication_is_not_downloaded_again(
    client_of: ClientFactory, connection: sqlite3.Connection
) -> None:
    # GIVEN
    updated(client_of, connection, FakeApi(FAKE_PLUMBERS_SCENARIO))
    fake_api = FakeApi(FAKE_PLUMBERS_SCENARIO)

    # WHEN
    outcome = updated(client_of, connection, fake_api)

    # THEN
    assert outcome is UpdateOutcome.UNCHANGED
    assert [request.url.path for request in fake_api.requests] == [DATE_PATH]


def test_a_newer_publication_replaces_the_local_copy(
    client_of: ClientFactory, connection: sqlite3.Connection
) -> None:
    # GIVEN
    updated(client_of, connection, FakeApi(FAKE_PLUMBERS_SCENARIO))
    newer = FakeApi(replace(FAKE_PLUMBERS_SCENARIO, asset_freezes=NEWER_REGISTER))

    # WHEN
    outcome = updated(client_of, connection, newer)

    # THEN
    local_copy = AssetFreezeStore(connection).local_copy()
    assert outcome is UpdateOutcome.UPDATED
    assert local_copy is not None
    assert local_copy.published_at == datetime(2026, 12, 14, 13, 37, 56, tzinfo=UTC)
    assert local_copy.record_count == 8


def test_an_unreadable_date_leads_to_the_date_written_in_the_register(
    client_of: ClientFactory, connection: sqlite3.Connection
) -> None:
    # GIVEN
    register = json.dumps(NEWER_REGISTER.record()).encode()

    # WHEN
    outcome = updated(client_of, connection, answering(b"<html>maintenance</html>", register))

    # THEN
    local_copy = AssetFreezeStore(connection).local_copy()
    assert outcome is UpdateOutcome.UPDATED
    assert local_copy is not None
    assert local_copy.published_at == datetime(2026, 12, 14, 13, 37, 56, tzinfo=UTC)


def test_a_register_without_date_takes_the_announced_one_or_its_collection_date(
    client_of: ClientFactory, connection: sqlite3.Connection
) -> None:
    # GIVEN
    register = json.dumps({"Publications": {"PublicationDetail": []}}).encode()
    store = AssetFreezeStore(connection)

    # WHEN
    updated(client_of, connection, answering(b'"2026-12-01T08:00:00"', register))
    announced = store.local_copy()
    connection.execute("DELETE FROM asset_freeze_publication")
    updated(client_of, connection, answering(b"", register))
    collected = store.local_copy()

    # THEN
    assert announced is not None
    assert announced.published_at == datetime(2026, 12, 1, 8, 0, tzinfo=UTC)
    assert collected is not None
    assert collected.published_at == COLLECTED_AT


def test_a_register_no_newer_than_the_local_copy_is_not_kept(
    client_of: ClientFactory, connection: sqlite3.Connection
) -> None:
    # GIVEN
    updated(
        client_of,
        connection,
        FakeApi(replace(FAKE_PLUMBERS_SCENARIO, asset_freezes=NEWER_REGISTER)),
    )
    older = json.dumps((FAKE_PLUMBERS_SCENARIO.asset_freezes or NEWER_REGISTER).record())

    # WHEN
    outcome = updated(client_of, connection, answering(b"", older.encode()))

    # THEN
    local_copy = AssetFreezeStore(connection).local_copy()
    assert outcome is UpdateOutcome.UNCHANGED
    assert local_copy is not None
    assert local_copy.record_count == 8


@pytest.mark.parametrize(
    "body",
    [
        b"<html></html>",
        b"[]",
        b'{"Publications": []}',
        b'{"Publications": {"PublicationDetail": 3}}',
    ],
)
def test_an_unreadable_register_is_refused_with_a_french_message(
    client_of: ClientFactory,
    connection: sqlite3.Connection,
    body: bytes,
) -> None:
    # GIVEN
    register = AssetFreezeRegister(client_of(answering(b"", body)))

    # WHEN
    update = update_register(register, AssetFreezeStore(connection), TODAY)

    # THEN
    assert update.outcome is UpdateOutcome.FAILED
    assert update.failure == (
        "La réponse du service Registre national des gels est illisible. Réessayez plus tard. "
        "Aucune copie locale du registre n'est encore disponible."
    )
    assert AssetFreezeStore(connection).local_copy() is None


@pytest.mark.parametrize(
    ("body", "moment"),
    [
        (b'"2026-12-14T13:37:56"', datetime(2026, 12, 14, 13, 37, 56, tzinfo=UTC)),
        (b"2026-12-14T13:37:56", datetime(2026, 12, 14, 13, 37, 56, tzinfo=UTC)),
        (
            b'{"datePublication": "2026-12-14T13:37:56+01:00"}',
            datetime(2026, 12, 14, 13, 37, 56, tzinfo=timezone(timedelta(hours=1))),
        ),
        (b'{"etat": "ok", "date": 3}', None),
        (b"42", None),
        (b"bientot", None),
    ],
)
def test_the_publication_date_is_read_from_its_usual_forms(
    body: bytes, moment: datetime | None
) -> None:
    # WHEN
    found = publication_date_in(body)

    # THEN
    assert found == moment


def test_a_scenario_without_register_answers_that_it_is_unknown() -> None:
    # GIVEN
    fake_api = FakeApi(replace(FAKE_PLUMBERS_SCENARIO, asset_freezes=None))

    # WHEN
    response = fake_api(httpx.Request("GET", f"https://gels-avoirs.dgtresor.gouv.fr{DATE_PATH}"))

    # THEN
    assert response.status_code == 404


def unavailable(request: httpx.Request) -> httpx.Response:
    return httpx.Response(503, request=request)


def unreachable(request: httpx.Request) -> httpx.Response:
    raise httpx.ConnectTimeout("délai dépassé", request=request)


@pytest.mark.parametrize(
    ("handler", "reason"),
    [
        (
            unavailable,
            "Le service Registre national des gels est momentanément indisponible "
            "(erreur 503). Réessayez plus tard.",
        ),
        (
            unreachable,
            "Le service Registre national des gels ne répond pas. Vérifiez votre connexion "
            "à Internet, puis réessayez.",
        ),
    ],
    ids=["unavailable", "unreachable"],
)
def test_a_failed_update_keeps_the_local_copy_and_says_how_old_it_is(
    client_of: ClientFactory, connection: sqlite3.Connection, handler: Handler, reason: str
) -> None:
    # GIVEN
    updated(client_of, connection, FakeApi(FAKE_PLUMBERS_SCENARIO))
    store = AssetFreezeStore(connection)
    before = store.local_copy()

    # WHEN
    update = update_register(AssetFreezeRegister(client_of(handler)), store, TODAY)

    # THEN
    assert update.outcome is UpdateOutcome.FAILED
    assert update.local_copy == before == store.local_copy()
    assert update.failure == (
        f"{reason} La copie locale du registre est conservée\u00a0: publiée le 28/11/2026, "
        "il y a 17 jours."
    )


@pytest.mark.parametrize(
    ("today", "age"),
    [
        (date(2026, 11, 28), "publiée le 28/11/2026, aujourd'hui"),
        (date(2026, 11, 29), "publiée le 28/11/2026, il y a 1 jour"),
        (date(2026, 12, 28), "publiée le 28/11/2026, il y a 30 jours"),
    ],
)
def test_the_age_of_the_local_copy_counts_the_days_since_its_publication(
    client_of: ClientFactory, connection: sqlite3.Connection, today: date, age: str
) -> None:
    # GIVEN
    updated(client_of, connection, FakeApi(FAKE_PLUMBERS_SCENARIO))
    local_copy = AssetFreezeStore(connection).local_copy()
    assert local_copy is not None

    # WHEN
    text = copy_age(local_copy, today)

    # THEN
    assert text == age
