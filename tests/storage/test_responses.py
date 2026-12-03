import hashlib
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta, timezone

import pytest

from lacis.storage.errors import TamperedResponseError
from lacis.storage.responses import (
    CollectedResponse,
    ResponseSource,
    ResponseStore,
    fingerprint,
)

COLLECTED_AT = datetime(2026, 11, 2, 23, 11, tzinfo=UTC)
COMPANY_BODY = b'{"results": [{"siren": "222222222", "nom_complet": "DUPONT SERVICES"}]}'
SEARCH_RESPONSE = CollectedResponse(
    source=ResponseSource.COMPANY_REGISTER,
    url="https://recherche-entreprises.api.gouv.fr/search",
    parameters={"q": "222222222", "page": "1"},
    body=COMPANY_BODY,
    collected_at=COLLECTED_AT,
)


def test_the_fingerprint_is_the_sha256_of_the_body() -> None:
    # WHEN
    found = fingerprint(COMPANY_BODY)

    # THEN
    assert found == hashlib.sha256(COMPANY_BODY).hexdigest()
    assert len(found) == 64


def test_a_response_is_stored_with_its_source_url_parameters_date_and_fingerprint(
    response_store: ResponseStore,
) -> None:
    # WHEN
    summary = response_store.save(SEARCH_RESPONSE)

    # THEN
    assert summary.source is ResponseSource.COMPANY_REGISTER
    assert summary.url == "https://recherche-entreprises.api.gouv.fr/search"
    assert summary.parameters == {"q": "222222222", "page": "1"}
    assert summary.collected_at == COLLECTED_AT
    assert summary.fingerprint == hashlib.sha256(COMPANY_BODY).hexdigest()


def test_the_raw_body_is_kept_byte_for_byte(response_store: ResponseStore) -> None:
    # GIVEN
    body = "Société « DUPONT » é\n\x00".encode()
    summary = response_store.save(
        CollectedResponse(
            ResponseSource.BODACC, "https://bodacc.example/annonces", body, COLLECTED_AT
        )
    )

    # WHEN
    stored = response_store.read(summary.identifier)

    # THEN
    assert stored.body == body
    assert stored.summary == summary


def test_each_collection_is_kept_even_with_the_same_body(response_store: ResponseStore) -> None:
    # GIVEN
    first = response_store.save(SEARCH_RESPONSE)

    # WHEN
    second = response_store.save(SEARCH_RESPONSE)

    # THEN
    assert first.identifier != second.identifier
    assert first.fingerprint == second.fingerprint
    assert [summary.identifier for summary in response_store.summaries()] == [
        first.identifier,
        second.identifier,
    ]


def test_responses_are_listed_by_collection_date(response_store: ResponseStore) -> None:
    # GIVEN
    later = response_store.save(SEARCH_RESPONSE)

    # WHEN
    earlier = response_store.save(
        CollectedResponse(
            ResponseSource.BODACC,
            "https://bodacc.example/annonces",
            b"[]",
            datetime(2026, 11, 1, tzinfo=UTC),
        )
    )

    # THEN
    assert [summary.identifier for summary in response_store.summaries()] == [
        earlier.identifier,
        later.identifier,
    ]


def test_an_unknown_response_is_refused(response_store: ResponseStore) -> None:
    # WHEN
    with pytest.raises(KeyError) as refusal:
        response_store.read(404)

    # THEN
    assert refusal.value.args == (404,)


def tamper(connection: sqlite3.Connection, statement: str, identifier: int) -> None:
    with connection:
        connection.execute(statement, (identifier,))


def test_an_untouched_response_is_read_without_complaint(response_store: ResponseStore) -> None:
    # GIVEN
    summary = response_store.save(SEARCH_RESPONSE)

    # WHEN
    stored = response_store.read(summary.identifier)

    # THEN
    assert stored.body == COMPANY_BODY


def test_a_response_whose_body_was_modified_is_reported_when_read(
    investigation_connection: sqlite3.Connection, response_store: ResponseStore
) -> None:
    # GIVEN
    summary = response_store.save(SEARCH_RESPONSE)
    tamper(
        investigation_connection,
        "UPDATE response SET body = replace(body, 'DUPONT', 'DURAND') WHERE identifier = ?",
        summary.identifier,
    )

    # WHEN
    with pytest.raises(TamperedResponseError) as tampering:
        response_store.read(summary.identifier)

    # THEN
    assert str(tampering.value) == (
        f"La réponse n\u00a0{summary.identifier} a été modifiée depuis sa collecte\u00a0: "
        "son contenu ne correspond plus à l'empreinte enregistrée."
    )
    assert tampering.value.expected_fingerprint == summary.fingerprint
    assert tampering.value.actual_fingerprint == fingerprint(
        COMPANY_BODY.replace(b"DUPONT", b"DURAND")
    )


def test_a_response_whose_fingerprint_was_modified_is_reported_when_read(
    investigation_connection: sqlite3.Connection, response_store: ResponseStore
) -> None:
    # GIVEN
    summary = response_store.save(SEARCH_RESPONSE)
    tamper(
        investigation_connection,
        "UPDATE response SET fingerprint = '" + "0" * 64 + "' WHERE identifier = ?",
        summary.identifier,
    )

    # WHEN
    with pytest.raises(TamperedResponseError) as refusal:
        response_store.read(summary.identifier)

    # THEN
    assert refusal.value.identifier == summary.identifier


def test_the_latest_response_collected_since_a_date_is_found(
    response_store: ResponseStore,
) -> None:
    # GIVEN
    response_store.save(replace(SEARCH_RESPONSE, collected_at=COLLECTED_AT - timedelta(hours=2)))
    latest = response_store.save(replace(SEARCH_RESPONSE, body=b'{"results": []}'))
    response_store.save(replace(SEARCH_RESPONSE, collected_at=COLLECTED_AT - timedelta(hours=1)))

    # WHEN
    found = response_store.latest_collected_since(
        SEARCH_RESPONSE.source,
        SEARCH_RESPONSE.url,
        {"page": "1", "q": "222222222"},
        COLLECTED_AT - timedelta(days=1),
    )

    # THEN
    assert found is not None
    assert found.summary == latest
    assert found.body == b'{"results": []}'


def test_responses_collected_at_the_same_time_are_told_apart_by_their_order(
    response_store: ResponseStore,
) -> None:
    # GIVEN
    response_store.save(SEARCH_RESPONSE)
    second = response_store.save(SEARCH_RESPONSE)

    # WHEN
    found = response_store.latest_collected_since(
        SEARCH_RESPONSE.source,
        SEARCH_RESPONSE.url,
        SEARCH_RESPONSE.parameters,
        COLLECTED_AT - timedelta(days=1),
    )

    # THEN
    assert found is not None
    assert found.summary == second


@pytest.mark.parametrize(
    ("since", "found"),
    [(COLLECTED_AT - timedelta(minutes=30), True), (COLLECTED_AT, False)],
    ids=["before the collection", "at the collection"],
)
def test_dates_in_another_time_zone_are_compared_as_instants(
    response_store: ResponseStore, since: datetime, found: bool
) -> None:
    # GIVEN
    paris_time = timezone(timedelta(hours=1))
    response_store.save(replace(SEARCH_RESPONSE, collected_at=COLLECTED_AT.astimezone(paris_time)))

    # WHEN
    latest = response_store.latest_collected_since(
        SEARCH_RESPONSE.source, SEARCH_RESPONSE.url, SEARCH_RESPONSE.parameters, since
    )

    # THEN
    assert (latest is not None) is found


@pytest.mark.parametrize(
    ("source", "url", "parameters"),
    [
        (ResponseSource.BODACC, SEARCH_RESPONSE.url, SEARCH_RESPONSE.parameters),
        (SEARCH_RESPONSE.source, "https://recherche-entreprises.api.gouv.fr/near_point", {}),
        (SEARCH_RESPONSE.source, SEARCH_RESPONSE.url, {"q": "222222222", "page": "2"}),
        (SEARCH_RESPONSE.source, SEARCH_RESPONSE.url, {"q": "222222222"}),
    ],
)
def test_only_a_response_to_the_same_request_is_found(
    response_store: ResponseStore, source: ResponseSource, url: str, parameters: dict[str, str]
) -> None:
    # GIVEN
    response_store.save(SEARCH_RESPONSE)

    # WHEN
    latest = response_store.latest_collected_since(
        source, url, parameters, COLLECTED_AT - timedelta(days=1)
    )

    # THEN
    assert latest is None


def test_a_response_collected_at_or_before_the_date_is_not_found(
    response_store: ResponseStore,
) -> None:
    # GIVEN
    response_store.save(SEARCH_RESPONSE)

    # WHEN
    latest = response_store.latest_collected_since(
        SEARCH_RESPONSE.source, SEARCH_RESPONSE.url, SEARCH_RESPONSE.parameters, COLLECTED_AT
    )

    # THEN
    assert latest is None
