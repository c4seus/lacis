import json
from dataclasses import dataclass
from datetime import UTC, date, datetime
from enum import StrEnum

from lacis.collectors.endpoints import PUBLICATION_DATE_URL, REGISTER_FILE_URL
from lacis.collectors.http_client import SOURCE_NAMES, CollectionError, CollectorHttpClient
from lacis.signals.facts import counted, french_date
from lacis.storage.asset_freezes import AssetFreezeStore, LocalCopy
from lacis.storage.responses import ResponseSource, ResponseSummary

SOURCE = ResponseSource.ASSET_FREEZES
PUBLICATIONS_KEY = "Publications"
PUBLICATION_DATE_KEY = "DatePublication"
RECORDS_KEY = "PublicationDetail"


def unreadable_register_message() -> str:
    return f"La réponse du service {SOURCE_NAMES[SOURCE]} est illisible. Réessayez plus tard."


def parsed_moment(text: str) -> datetime | None:
    try:
        moment = datetime.fromisoformat(text.strip().strip('"'))
    except ValueError:
        return None

    return moment if moment.tzinfo is not None else moment.replace(tzinfo=UTC)


def publication_date_in(body: bytes) -> datetime | None:
    text = body.decode("utf-8", errors="replace")

    try:
        value = json.loads(text)
    except ValueError:
        return parsed_moment(text)

    if isinstance(value, str):
        return parsed_moment(value)

    if isinstance(value, dict):
        moments = [parsed_moment(item) for item in value.values() if isinstance(item, str)]

        return next((moment for moment in moments if moment is not None), None)

    return None


def register_in(body: bytes) -> tuple[datetime | None, int]:
    try:
        publications = json.loads(body)[PUBLICATIONS_KEY]
        records = publications[RECORDS_KEY]
    except (KeyError, TypeError, ValueError) as unreadable:
        raise CollectionError(unreadable_register_message(), SOURCE, None) from unreadable

    if not isinstance(records, list):
        raise CollectionError(unreadable_register_message(), SOURCE, None)
    published_at = publications.get(PUBLICATION_DATE_KEY)

    return parsed_moment(published_at) if isinstance(published_at, str) else None, len(records)


@dataclass(frozen=True)
class DownloadedRegister:
    published_at: datetime
    record_count: int
    response: ResponseSummary


class AssetFreezeRegister:
    def __init__(self, http_client: CollectorHttpClient) -> None:
        self.http_client = http_client

    def latest_publication(self) -> datetime | None:
        stored = self.http_client.get(SOURCE, PUBLICATION_DATE_URL, {}, refresh=True)

        return publication_date_in(stored.body)

    def download(self, announced: datetime | None) -> DownloadedRegister:
        stored = self.http_client.get(SOURCE, REGISTER_FILE_URL, {}, refresh=True)
        published_at, record_count = register_in(stored.body)

        return DownloadedRegister(
            published_at or announced or stored.summary.collected_at,
            record_count,
            stored.summary,
        )


class UpdateOutcome(StrEnum):
    UPDATED = "updated"
    UNCHANGED = "unchanged"
    FAILED = "failed"


@dataclass(frozen=True)
class RegisterUpdate:
    outcome: UpdateOutcome
    local_copy: LocalCopy | None
    failure: str = ""


def copy_age(local_copy: LocalCopy, today: date) -> str:
    published_on = local_copy.published_at.astimezone().date()
    days = (today - published_on).days
    since = "aujourd'hui" if days <= 0 else f"il y a {counted(days, 'jour', 'jours')}"

    return f"publiée le {french_date(published_on)}, {since}"


def failure_message(failure: str, local_copy: LocalCopy | None, today: date) -> str:
    if local_copy is None:
        return f"{failure} Aucune copie locale du registre n'est encore disponible."

    age = copy_age(local_copy, today)

    return f"{failure} La copie locale du registre est conservée\u00a0: {age}."


def is_not_newer(published_at: datetime | None, local_copy: LocalCopy) -> bool:
    return published_at is not None and published_at <= local_copy.published_at


def update_register(
    register: AssetFreezeRegister, store: AssetFreezeStore, today: date
) -> RegisterUpdate:
    local_copy = store.local_copy()

    try:
        return checked_update(register, store, local_copy)
    except CollectionError as failure:
        message = failure_message(str(failure), local_copy, today)

        return RegisterUpdate(UpdateOutcome.FAILED, local_copy, message)


def checked_update(
    register: AssetFreezeRegister, store: AssetFreezeStore, local_copy: LocalCopy | None
) -> RegisterUpdate:
    announced = register.latest_publication()

    if local_copy is not None and is_not_newer(announced, local_copy):
        return RegisterUpdate(UpdateOutcome.UNCHANGED, local_copy)
    downloaded = register.download(announced)

    if local_copy is not None and is_not_newer(downloaded.published_at, local_copy):
        return RegisterUpdate(UpdateOutcome.UNCHANGED, local_copy)
    kept = store.keep(downloaded.published_at, downloaded.record_count, downloaded.response)

    return RegisterUpdate(UpdateOutcome.UPDATED, kept)
