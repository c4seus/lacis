import sqlite3
from collections.abc import Iterator
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import pytest

from lacis.storage.entities import CollectedEntity, company_identifier, person_identifier
from lacis.storage.graph_store import GraphStore
from lacis.storage.investigations import InvestigationLibrary
from lacis.storage.notices import (
    CollectedNotice,
    InvalidNoticeError,
    NoticeFamily,
    NoticeRole,
    NoticeStore,
    OfficeTransfer,
)
from lacis.storage.responses import (
    CollectedResponse,
    ResponseSource,
    ResponseStore,
    ResponseSummary,
)

FIRST_COLLECTION = datetime(2026, 11, 2, 23, 11, tzinfo=UTC)
SECOND_COLLECTION = datetime(2026, 11, 4, 9, 30, tzinfo=UTC)
EARLIER_COLLECTION = datetime(2026, 10, 1, 8, 0, tzinfo=UTC)
TOULOUSE_COURT = "GREFFE DU TRIBUNAL DE COMMERCE DE TOULOUSE"

REMOVAL = CollectedNotice(
    identifier="B202300150001",
    family=NoticeFamily.REMOVAL,
    published_on=date(2023, 1, 20),
    court=TOULOUSE_COURT,
    summary="Radiation du registre du commerce et des sociétés",
)
INSOLVENCY = CollectedNotice(
    identifier="A202202360042",
    family=NoticeFamily.INSOLVENCY,
    published_on=date(2022, 12, 5),
    court=TOULOUSE_COURT,
    summary="Jugement de clôture pour insuffisance d'actif.",
    judgment="Jugement prononçant la clôture de la procédure, jugement du 28/11/2022",
)


@pytest.fixture
def connection(tmp_path: Path) -> Iterator[sqlite3.Connection]:
    library = InvestigationLibrary(tmp_path)
    library.create("faux-plombiers-31", "")

    with library.open("faux-plombiers-31") as opened:
        yield opened.connection


@pytest.fixture
def notice_store(connection: sqlite3.Connection) -> NoticeStore:
    return NoticeStore(connection)


def bodacc_response(connection: sqlite3.Connection, collected_at: datetime) -> ResponseSummary:
    return ResponseStore(connection).save(
        CollectedResponse(
            ResponseSource.BODACC,
            "https://bodacc-datadila.opendatasoft.com/api/records",
            b"{}",
            collected_at,
            {"siren": "222222222"},
        )
    )


def test_a_notice_is_stored_with_its_details_and_source_response(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    response = bodacc_response(connection, FIRST_COLLECTION)

    # WHEN
    stored = notice_store.save_notice(INSOLVENCY, response)

    # THEN
    assert stored.identifier == "A202202360042"
    assert stored.family is NoticeFamily.INSOLVENCY
    assert stored.published_on == date(2022, 12, 5)
    assert stored.court == TOULOUSE_COURT
    assert stored.judgment.startswith("Jugement prononçant la clôture")
    assert stored.summary == "Jugement de clôture pour insuffisance d'actif."
    assert stored.response_identifier == response.identifier
    assert stored.first_collected_at == stored.last_collected_at == FIRST_COLLECTION
    assert notice_store.notice("A202202360042") == stored


@pytest.mark.parametrize("family", list(NoticeFamily))
def test_every_notice_family_is_stored(
    connection: sqlite3.Connection, notice_store: NoticeStore, family: NoticeFamily
) -> None:
    # GIVEN
    notice = CollectedNotice(f"NOTICE-{family}", family, date(2024, 1, 1), TOULOUSE_COURT, "")

    # WHEN
    stored = notice_store.save_notice(notice, bodacc_response(connection, FIRST_COLLECTION))

    # THEN
    assert stored.family is family
    assert stored.judgment == ""


def test_collecting_a_notice_again_updates_it_without_duplicating_it(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    notice_store.save_notice(REMOVAL, bodacc_response(connection, FIRST_COLLECTION))
    corrected = CollectedNotice(
        REMOVAL.identifier, REMOVAL.family, REMOVAL.published_on, TOULOUSE_COURT, "Radiation"
    )
    second_response = bodacc_response(connection, SECOND_COLLECTION)

    # WHEN
    updated = notice_store.save_notice(corrected, second_response)

    # THEN
    assert updated.summary == "Radiation"
    assert updated.response_identifier == second_response.identifier
    assert updated.first_collected_at == FIRST_COLLECTION
    assert updated.last_collected_at == SECOND_COLLECTION
    assert connection.execute("SELECT COUNT(*) FROM notice").fetchone() == (1,)


def test_an_older_collection_never_overwrites_a_newer_notice(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    newer_response = bodacc_response(connection, SECOND_COLLECTION)
    notice_store.save_notice(REMOVAL, newer_response)
    outdated = CollectedNotice(
        REMOVAL.identifier, REMOVAL.family, REMOVAL.published_on, TOULOUSE_COURT, "Ancien"
    )

    # WHEN
    updated = notice_store.save_notice(outdated, bodacc_response(connection, EARLIER_COLLECTION))

    # THEN
    assert updated.summary == REMOVAL.summary
    assert updated.response_identifier == newer_response.identifier
    assert updated.first_collected_at == EARLIER_COLLECTION
    assert updated.last_collected_at == SECOND_COLLECTION


def test_a_notice_cannot_cite_a_response_that_was_never_stored(
    notice_store: NoticeStore,
) -> None:
    # GIVEN
    unknown_response = ResponseSummary(
        404, ResponseSource.BODACC, "https://bodacc.example", {}, FIRST_COLLECTION, "0" * 64
    )

    # WHEN
    with pytest.raises(sqlite3.IntegrityError):
        notice_store.save_notice(REMOVAL, unknown_response)

    # THEN
    assert notice_store.notice(REMOVAL.identifier) is None


def test_a_missing_notice_is_none(notice_store: NoticeStore) -> None:
    # WHEN
    notice = notice_store.notice("UNKNOWN")

    # THEN
    assert notice is None


def test_a_missing_notice_cannot_be_required(notice_store: NoticeStore) -> None:
    # WHEN
    with pytest.raises(KeyError) as refusal:
        notice_store.require_notice("UNKNOWN")

    # THEN
    assert refusal.value.args == ("UNKNOWN",)


DUPONT_SERVICES = company_identifier("222222222")
ACME_PLOMBERIE = company_identifier("111111111")


@pytest.fixture
def companies(connection: sqlite3.Connection) -> None:
    graph_store = GraphStore(connection)
    response = bodacc_response(connection, FIRST_COLLECTION)
    graph_store.save_entity(CollectedEntity(DUPONT_SERVICES, "DUPONT SERVICES"), response)
    graph_store.save_entity(CollectedEntity(ACME_PLOMBERIE, "ACME PLOMBERIE"), response)


def notice_of(
    identifier: str,
    family: NoticeFamily,
    published_on: date,
    companies: dict[str, NoticeRole],
) -> CollectedNotice:
    return CollectedNotice(identifier, family, published_on, TOULOUSE_COURT, "", "", companies)


@pytest.mark.usefixtures("companies")
@pytest.mark.parametrize("role", list(NoticeRole))
def test_a_notice_is_linked_to_its_company_with_every_role(
    connection: sqlite3.Connection, notice_store: NoticeStore, role: NoticeRole
) -> None:
    # GIVEN
    notice = notice_of("B1", NoticeFamily.SALE, date(2022, 5, 1), {DUPONT_SERVICES: role})

    # WHEN
    notice_store.save_notice(notice, bodacc_response(connection, FIRST_COLLECTION))

    # THEN
    notices = notice_store.notices_of_company(DUPONT_SERVICES)
    assert [company_notice.role for company_notice in notices[NoticeFamily.SALE]] == [role]


@pytest.mark.usefixtures("companies")
def test_one_notice_can_concern_several_companies_with_different_roles(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    sale = notice_of(
        "B2",
        NoticeFamily.SALE,
        date(2022, 5, 1),
        {DUPONT_SERVICES: NoticeRole.PREVIOUS_OWNER, ACME_PLOMBERIE: NoticeRole.SUBJECT},
    )

    # WHEN
    notice_store.save_notice(sale, bodacc_response(connection, FIRST_COLLECTION))

    # THEN
    seller = notice_store.notices_of_company(DUPONT_SERVICES)[NoticeFamily.SALE][0]
    buyer = notice_store.notices_of_company(ACME_PLOMBERIE)[NoticeFamily.SALE][0]
    assert (seller.role, buyer.role) == (NoticeRole.PREVIOUS_OWNER, NoticeRole.SUBJECT)
    assert seller.notice == buyer.notice


@pytest.mark.usefixtures("companies")
def test_notices_are_grouped_by_family_from_the_most_recent_to_the_oldest(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    subject = {DUPONT_SERVICES: NoticeRole.SUBJECT}
    response = bodacc_response(connection, FIRST_COLLECTION)

    for notice in [
        notice_of("creation", NoticeFamily.CREATION, date(2021, 3, 1), subject),
        notice_of("opening", NoticeFamily.INSOLVENCY, date(2022, 6, 10), subject),
        notice_of("closing", NoticeFamily.INSOLVENCY, date(2022, 12, 5), subject),
        notice_of("removal", NoticeFamily.REMOVAL, date(2023, 1, 20), subject),
        notice_of(
            "other", NoticeFamily.REMOVAL, date(2024, 1, 1), {ACME_PLOMBERIE: NoticeRole.SUBJECT}
        ),
    ]:
        notice_store.save_notice(notice, response)

    # WHEN
    notices = notice_store.notices_of_company(DUPONT_SERVICES)

    # THEN
    assert list(notices) == [NoticeFamily.REMOVAL, NoticeFamily.INSOLVENCY, NoticeFamily.CREATION]
    assert [
        [company_notice.notice.identifier for company_notice in family_notices]
        for family_notices in notices.values()
    ] == [["removal"], ["closing", "opening"], ["creation"]]


def test_a_company_without_notices_has_no_family(notice_store: NoticeStore) -> None:
    # WHEN
    notices = notice_store.notices_of_company(DUPONT_SERVICES)

    # THEN
    assert notices == {}


@pytest.mark.usefixtures("companies")
def test_a_newer_collection_updates_the_role(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    save_with_role(connection, notice_store, NoticeRole.MENTIONED, FIRST_COLLECTION)

    # WHEN
    save_with_role(connection, notice_store, NoticeRole.PREVIOUS_OWNER, SECOND_COLLECTION)

    # THEN
    assert current_role(notice_store) is NoticeRole.PREVIOUS_OWNER


@pytest.mark.usefixtures("companies")
def test_an_older_collection_does_not_update_the_role(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    save_with_role(connection, notice_store, NoticeRole.MENTIONED, FIRST_COLLECTION)
    save_with_role(connection, notice_store, NoticeRole.PREVIOUS_OWNER, SECOND_COLLECTION)

    # WHEN
    save_with_role(connection, notice_store, NoticeRole.SUBJECT, EARLIER_COLLECTION)

    # THEN
    assert current_role(notice_store) is NoticeRole.PREVIOUS_OWNER


def save_with_role(
    connection: sqlite3.Connection,
    notice_store: NoticeStore,
    role: NoticeRole,
    collected_at: datetime,
) -> None:
    notice = notice_of("B3", NoticeFamily.SALE, date(2022, 5, 1), {DUPONT_SERVICES: role})
    notice_store.save_notice(notice, bodacc_response(connection, collected_at))


def current_role(notice_store: NoticeStore) -> NoticeRole:
    return notice_store.notices_of_company(DUPONT_SERVICES)[NoticeFamily.SALE][0].role


def test_a_notice_only_concerns_companies() -> None:
    # WHEN
    with pytest.raises(InvalidNoticeError) as refusal:
        notice_of(
            "B4",
            NoticeFamily.SALE,
            date(2022, 5, 1),
            {person_identifier("DUPONT", "Jean", "1980-05", "222222222"): NoticeRole.SUBJECT},
        )

    # THEN
    assert "concerns companies" in str(refusal.value)


def test_a_notice_cannot_concern_a_company_outside_the_investigation(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    notice = notice_of(
        "B5", NoticeFamily.SALE, date(2022, 5, 1), {DUPONT_SERVICES: NoticeRole.SUBJECT}
    )

    # WHEN
    with pytest.raises(sqlite3.IntegrityError):
        notice_store.save_notice(notice, bodacc_response(connection, FIRST_COLLECTION))

    # THEN
    assert notice_store.notice("B5") is None


SUBJECT = {DUPONT_SERVICES: NoticeRole.SUBJECT}
REFRESH = datetime(2026, 11, 5, 10, 0, tzinfo=UTC)
LATER_REFRESH = datetime(2026, 11, 6, 10, 0, tzinfo=UTC)


@pytest.fixture
def two_notices(
    connection: sqlite3.Connection, notice_store: NoticeStore, companies: None
) -> None:
    response = bodacc_response(connection, FIRST_COLLECTION)
    notice_store.save_notice(
        notice_of("kept", NoticeFamily.REMOVAL, date(2023, 1, 20), SUBJECT), response
    )
    notice_store.save_notice(
        notice_of("gone", NoticeFamily.INSOLVENCY, date(2022, 12, 5), SUBJECT), response
    )


@pytest.mark.usefixtures("two_notices")
def test_a_notice_no_longer_returned_is_marked_as_withdrawn(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    refresh = bodacc_response(connection, REFRESH)

    # WHEN
    withdrawn = notice_store.record_refresh(DUPONT_SERVICES, refresh, ["kept"])

    # THEN
    assert [notice.identifier for notice in withdrawn] == ["gone"]
    assert notice_store.require_notice("gone").is_withdrawn
    assert notice_store.require_notice("gone").withdrawn_at == REFRESH
    assert not notice_store.require_notice("kept").is_withdrawn


@pytest.mark.usefixtures("two_notices")
def test_a_withdrawn_notice_stays_in_the_investigation(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # WHEN
    notice_store.record_refresh(DUPONT_SERVICES, bodacc_response(connection, REFRESH), ["kept"])

    # THEN
    notices = notice_store.notices_of_company(DUPONT_SERVICES)
    gone = notices[NoticeFamily.INSOLVENCY][0].notice
    assert gone.identifier == "gone"
    assert gone.is_withdrawn


@pytest.mark.usefixtures("two_notices")
def test_a_notice_is_withdrawn_once_and_keeps_its_withdrawal_date(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    notice_store.record_refresh(DUPONT_SERVICES, bodacc_response(connection, REFRESH), ["kept"])

    # WHEN
    later = notice_store.record_refresh(
        DUPONT_SERVICES, bodacc_response(connection, LATER_REFRESH), ["kept"]
    )

    # THEN
    assert later == []
    assert notice_store.require_notice("gone").withdrawn_at == REFRESH


@pytest.mark.usefixtures("two_notices")
def test_a_withdrawn_notice_published_again_is_no_longer_withdrawn(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    notice_store.record_refresh(DUPONT_SERVICES, bodacc_response(connection, REFRESH), ["kept"])

    # WHEN
    notice_store.save_notice(
        notice_of("gone", NoticeFamily.INSOLVENCY, date(2022, 12, 5), SUBJECT),
        bodacc_response(connection, LATER_REFRESH),
    )

    # THEN
    assert not notice_store.require_notice("gone").is_withdrawn


@pytest.mark.usefixtures("two_notices")
def test_an_older_collection_does_not_bring_a_withdrawn_notice_back(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    notice_store.record_refresh(DUPONT_SERVICES, bodacc_response(connection, REFRESH), ["kept"])

    # WHEN
    notice_store.save_notice(
        notice_of("gone", NoticeFamily.INSOLVENCY, date(2022, 12, 5), SUBJECT),
        bodacc_response(connection, EARLIER_COLLECTION),
    )

    # THEN
    assert notice_store.require_notice("gone").is_withdrawn


@pytest.mark.usefixtures("companies")
def test_a_refresh_only_withdraws_notices_about_the_company_itself(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    notice_store.save_notice(
        notice_of(
            "sale",
            NoticeFamily.SALE,
            date(2022, 5, 1),
            {DUPONT_SERVICES: NoticeRole.MENTIONED, ACME_PLOMBERIE: NoticeRole.SUBJECT},
        ),
        bodacc_response(connection, FIRST_COLLECTION),
    )

    # WHEN
    withdrawn = notice_store.record_refresh(
        DUPONT_SERVICES, bodacc_response(connection, REFRESH), []
    )

    # THEN
    assert withdrawn == []
    assert not notice_store.require_notice("sale").is_withdrawn


@pytest.mark.usefixtures("two_notices")
def test_notices_collected_by_the_refresh_itself_are_not_withdrawn(
    connection: sqlite3.Connection, notice_store: NoticeStore
) -> None:
    # GIVEN
    refresh = bodacc_response(connection, REFRESH)
    notice_store.save_notice(
        notice_of("new", NoticeFamily.AMENDMENT, date(2024, 2, 1), SUBJECT), refresh
    )

    # WHEN
    withdrawn = notice_store.record_refresh(DUPONT_SERVICES, refresh, ["kept"])

    # THEN
    assert [notice.identifier for notice in withdrawn] == ["gone"]
    assert not notice_store.require_notice("new").is_withdrawn


def test_a_transfer_abroad_is_stored_with_its_notice(
    notice_store: NoticeStore, connection: sqlite3.Connection
) -> None:
    # GIVEN
    transfer = OfficeTransfer("Belgique", date(2025, 9, 1), effective_date_stated=True)

    # WHEN
    stored = notice_store.save_notice(
        replace(INSOLVENCY, office_transfer=transfer),
        bodacc_response(connection, FIRST_COLLECTION),
    )

    # THEN
    assert stored.office_transfer == transfer


def test_a_transfer_without_country_nor_stated_date_is_kept_as_such(
    notice_store: NoticeStore, connection: sqlite3.Connection
) -> None:
    # GIVEN
    transfer = OfficeTransfer(None, date(2025, 3, 4), effective_date_stated=False)

    # WHEN
    stored = notice_store.save_notice(
        replace(REMOVAL, office_transfer=transfer), bodacc_response(connection, FIRST_COLLECTION)
    )

    # THEN
    assert stored.office_transfer == transfer


def test_a_notice_without_transfer_has_none(
    notice_store: NoticeStore, connection: sqlite3.Connection
) -> None:
    # WHEN
    stored = notice_store.save_notice(REMOVAL, bodacc_response(connection, FIRST_COLLECTION))

    # THEN
    assert stored.office_transfer is None


def test_a_newer_collection_updates_the_transfer(
    notice_store: NoticeStore, connection: sqlite3.Connection
) -> None:
    # GIVEN
    first = OfficeTransfer(None, date(2025, 3, 4), effective_date_stated=False)
    corrected = OfficeTransfer("Suisse", date(2025, 3, 15), effective_date_stated=True)
    notice_store.save_notice(
        replace(REMOVAL, office_transfer=first), bodacc_response(connection, FIRST_COLLECTION)
    )

    # WHEN
    stored = notice_store.save_notice(
        replace(REMOVAL, office_transfer=corrected),
        bodacc_response(connection, SECOND_COLLECTION),
    )

    # THEN
    assert stored.office_transfer == corrected
