import sqlite3
from collections.abc import Callable, Iterable
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Self

from lacis.collectors.bodacc import Bodacc, CompanyNotices
from lacis.collectors.company_register import (
    SIREN_LENGTH,
    Company,
    CompanyRegister,
    CompanySearchPage,
    NaturalPersonDirector,
    siren_of,
)
from lacis.collectors.http_client import CollectionCancelledError, CollectionError
from lacis.graph.mapping import (
    GraphFragment,
    combined,
    company_alone,
    company_fragment,
    director_fragment,
    establishment_fragment,
    shown,
    spaced_siren,
)
from lacis.storage.comparison_keys import person_name_key
from lacis.storage.entities import (
    Attributes,
    CollectedEntity,
    Entity,
    EntityKind,
    company_identifier,
    establishment_of_link,
    kind_of,
    registered_office_link,
)
from lacis.storage.expansion_log import ExpansionLog, ExpansionOperation, RecordedExpansion
from lacis.storage.finances import FinanceStore
from lacis.storage.graph_store import GraphStore
from lacis.storage.notices import NoticeStore
from lacis.storage.responses import ResponseSummary


@dataclass(frozen=True)
class GraphChanges:
    new_entities: tuple[str, ...] = ()
    new_links: tuple[str, ...] = ()
    new_notices: tuple[str, ...] = ()
    withdrawn_notices: tuple[str, ...] = ()


EXPANDED_AT_ATTRIBUTE = "expanded_at"
RESULTS_READ_ATTRIBUTE = "search_results_read"
RESULTS_FOUND_ATTRIBUTE = "search_results_found"
MAXIMUM_SEARCH_PAGES = 4
DEFAULT_MAXIMUM_NEW_ENTITIES = 500
ESTABLISHMENT_PREFIX = f"{EntityKind.ESTABLISHMENT}:"
MINIMUM_DEPTH = 1
MAXIMUM_DEPTH = 3
INVALID_DEPTH_MESSAGE = (
    f"La profondeur d'extension doit être comprise entre {MINIMUM_DEPTH} et {MAXIMUM_DEPTH}."
)
PIVOT_KINDS = frozenset({EntityKind.COMPANY, EntityKind.PERSON, EntityKind.ADDRESS})
UNKNOWN_ENTITY_MESSAGE = "Cette entité n'est pas dans l'enquête ou ne peut pas être étendue."


def combined_changes(changes: Iterable[GraphChanges]) -> GraphChanges:
    every_change = list(changes)

    return GraphChanges(
        *(
            tuple(
                dict.fromkeys(
                    identifier for change in every_change for identifier in getattr(change, name)
                )
            )
            for name in ("new_entities", "new_links", "new_notices", "withdrawn_notices")
        )
    )


@dataclass(frozen=True)
class SearchedName:
    last_name: str
    first_names: str
    birth_month: str | None

    @classmethod
    def of(cls, person: CollectedEntity) -> Self:
        birth_month = person.attributes.get("birth_month")

        return cls(
            str(person.attributes.get("last_name") or ""),
            str(person.attributes.get("first_names") or ""),
            birth_month if isinstance(birth_month, str) else None,
        )

    @property
    def key(self) -> tuple[str, str, str | None]:
        return (
            person_name_key(self.last_name),
            person_name_key(self.first_names),
            self.birth_month,
        )

    def bears(self, director: NaturalPersonDirector) -> bool:
        last_name = shown(director.last_name)

        if last_name is None or person_name_key(last_name) != person_name_key(self.last_name):
            return False
        first_name_words = set(person_name_key(shown(director.first_names) or "").split())

        if not set(person_name_key(self.first_names).split()) <= first_name_words:
            return False
        birth_month = shown(director.birth_month)

        return None in (birth_month, self.birth_month) or birth_month == self.birth_month

    def mandates_in(self, company: Company) -> GraphFragment:
        return combined(
            [
                company_alone(company),
                *(
                    director_fragment(company.siren, director)
                    for director in company.directors
                    if isinstance(director, NaturalPersonDirector) and self.bears(director)
                ),
            ]
        )


@dataclass(frozen=True)
class TruncatedSearch:
    label: str
    read: int
    found: int

    @property
    def reason(self) -> str:
        return f"Seuls les {self.read} premiers résultats sur {self.found} ont été lus"

    @property
    def attributes(self) -> Attributes:
        return {RESULTS_READ_ATTRIBUTE: self.read, RESULTS_FOUND_ATTRIBUTE: self.found}


COMPLETE_SEARCH_ATTRIBUTES: Attributes = {
    RESULTS_READ_ATTRIBUTE: None,
    RESULTS_FOUND_ATTRIBUTE: None,
}


def truncated_search_of(entity: Entity | CollectedEntity) -> TruncatedSearch | None:
    read = entity.attributes.get(RESULTS_READ_ATTRIBUTE)
    found = entity.attributes.get(RESULTS_FOUND_ATTRIBUTE)

    if isinstance(read, int) and isinstance(found, int):
        return TruncatedSearch(entity.label, read, found)

    return None


def truncated_search_in(
    entity: CollectedEntity, search_pages: list[CompanySearchPage]
) -> TruncatedSearch | None:
    if not search_pages[-1].has_next_page:
        return None
    read = sum(len(search_page.companies) for search_page in search_pages)

    return TruncatedSearch(entity.label, read, search_pages[-1].total_results)


class ExpansionError(Exception):
    pass


@dataclass(frozen=True)
class ExpansionReport:
    changes: GraphChanges
    failures: tuple[str, ...] = ()
    cap: int | None = None
    cancelled: bool = False
    truncated_searches: tuple[TruncatedSearch, ...] = ()

    @property
    def cap_reached(self) -> bool:
        return self.cap is not None

    @property
    def cap_message(self) -> str:
        if self.cap is None:
            return ""

        return (
            f"Extension arrêtée à {self.cap} nouvelles entités, la limite fixée. "
            "Étendez les pistes restantes pour continuer."
        )

    @property
    def truncation_message(self) -> str:
        if not self.truncated_searches:
            return ""
        first = self.truncated_searches[0]

        if len(self.truncated_searches) == 1:
            return f"{first.reason} pour {first.label}, qui reste parmi les pistes."

        return (
            f"Seuls les {first.read} premiers résultats ont été lus pour "
            f"{len(self.truncated_searches)} entités, qui restent parmi les pistes."
        )


def ignore_count(count: int) -> None:
    return None


def current_time() -> datetime:
    return datetime.now(UTC)


def unknown_company_message(siren: str) -> str:
    return f"Aucune entreprise ne porte le SIREN {spaced_siren(siren)} dans le registre national."


def registered_at(company: Company, address: str) -> GraphFragment:
    company_entity_identifier = company_identifier(company.siren)
    establishments = {
        establishment.siret: establishment
        for establishment in (*company.matching_establishments, company.head_office)
        if establishment is not None
    }
    fragments = [company_alone(company)]

    for establishment in establishments.values():
        fragment = establishment_fragment(company_entity_identifier, establishment)

        if any(entity.identifier == address for entity in fragment.entities):
            fragments.append(fragment)

            if establishment.is_head_office:
                office_link = registered_office_link(company_entity_identifier, address)
                fragments.append(GraphFragment(links=(office_link,)))

    return combined(fragments)


class GraphExpander:
    def __init__(
        self,
        connection: sqlite3.Connection,
        company_register: CompanyRegister,
        bodacc: Bodacc,
        now: Callable[[], datetime] = current_time,
        maximum_new_entities: int = DEFAULT_MAXIMUM_NEW_ENTITIES,
    ) -> None:
        self.graph_store = GraphStore(connection)
        self.notice_store = NoticeStore(connection)
        self.finance_store = FinanceStore(connection)
        self.expansion_log = ExpansionLog(connection)
        self.company_register = company_register
        self.bodacc = bodacc
        self.now = now
        self.maximum_new_entities = maximum_new_entities
        self.remaining_new_entities: int | None = None
        self.cap_reached = False
        self.entities_found: Callable[[int], None] = ignore_count
        self.recorded_changes: list[GraphChanges] = []
        self.truncated_searches: list[TruncatedSearch] = []
        self.namesakes: dict[str, tuple[str, ...]] = {}

    def expand_company(self, siren: str, *, refresh: bool = False) -> GraphChanges:
        digits = siren_of(siren)
        sourced_company = self.company_register.sourced_company(digits, refresh=refresh)

        if sourced_company is None:
            raise ExpansionError(unknown_company_message(digits))
        fragment = company_fragment(sourced_company.company)
        graph_changes = self.save_fragment(fragment, sourced_company.response)
        notice_changes = self.save_notices(self.bodacc.notices_of(digits, refresh=refresh))
        self.mark_expanded(fragment.entities[0], sourced_company.response)

        return replace(
            graph_changes,
            new_notices=notice_changes.new_notices,
            withdrawn_notices=notice_changes.withdrawn_notices,
        )

    def save_notices(self, company_notices: CompanyNotices) -> GraphChanges:
        new_notices = []

        for notice in company_notices.notices:
            if self.notice_store.notice(notice.identifier) is None:
                new_notices.append(notice.identifier)
            collected_notice = notice.collected_notice()
            known_companies = {
                company: role
                for company, role in collected_notice.companies.items()
                if self.graph_store.entity(company) is not None
            }
            self.notice_store.save_notice(
                replace(collected_notice, companies=known_companies), notice.response
            )
        withdrawn_notices: list[str] = []

        if company_notices.is_complete:
            withdrawn_notices = [
                withdrawn.identifier
                for withdrawn in self.notice_store.record_refresh(
                    company_identifier(company_notices.siren),
                    company_notices.pages[-1].response,
                    [notice.identifier for notice in company_notices.notices],
                )
            ]

        return self.recorded(
            GraphChanges(
                new_notices=tuple(new_notices), withdrawn_notices=tuple(withdrawn_notices)
            )
        )

    def mark_expanded(
        self,
        entity: CollectedEntity,
        response: ResponseSummary,
        attributes: Attributes | None = None,
    ) -> None:
        if not self.cap_reached:
            self.graph_store.save_entity(self.expanded(entity, attributes or {}), response)

    def mark_searched(
        self, entity: CollectedEntity, search_pages: list[CompanySearchPage]
    ) -> TruncatedSearch | None:
        truncated = truncated_search_in(entity, search_pages)
        attributes = COMPLETE_SEARCH_ATTRIBUTES if truncated is None else truncated.attributes
        self.mark_expanded(entity, search_pages[-1].response, attributes)

        if truncated is not None:
            self.truncated_searches.append(truncated)

        return truncated

    def expanded(self, entity: CollectedEntity, attributes: Attributes) -> CollectedEntity:
        expanded_attributes = {
            **entity.attributes,
            **attributes,
            EXPANDED_AT_ATTRIBUTE: self.now().isoformat(),
        }

        return replace(entity, attributes=expanded_attributes)

    def entity_to_expand(self, identifier: str, kind: EntityKind) -> CollectedEntity:
        entity = self.graph_store.entity(identifier)

        if entity is None or entity.kind is not kind:
            raise ExpansionError(UNKNOWN_ENTITY_MESSAGE)

        return CollectedEntity(entity.identifier, entity.label, entity.attributes)

    def expand_person(self, identifier: str, *, refresh: bool = False) -> GraphChanges:
        person = self.entity_to_expand(identifier, EntityKind.PERSON)
        searched_name = SearchedName.of(person)
        changes = []
        found: dict[str, tuple[CollectedEntity, ResponseSummary]] = {}
        search_pages = self.director_pages(searched_name, refresh)

        for search_page in search_pages:
            for company in search_page.companies:
                fragment = searched_name.mandates_in(company)

                if fragment.links:
                    changes.append(self.save_fragment(fragment, search_page.response))
                    found.update(
                        (entity.identifier, (entity, search_page.response))
                        for entity in fragment.entities
                        if entity.kind is EntityKind.PERSON and entity.identifier != identifier
                    )
        found = {
            namesake: found_entity
            for namesake, found_entity in found.items()
            if self.graph_store.entity(namesake) is not None
        }

        if self.mark_searched(person, search_pages) is None:
            for entity, response in found.values():
                self.mark_expanded(entity, response, COMPLETE_SEARCH_ATTRIBUTES)
        self.namesakes[identifier] = tuple(
            namesake
            for namesake, (entity, _) in found.items()
            if SearchedName.of(entity).key == searched_name.key
        )

        return combined_changes(changes)

    def director_pages(
        self, searched_name: SearchedName, refresh: bool
    ) -> list[CompanySearchPage]:
        return self.every_page(
            lambda page: self.company_register.search_director(
                searched_name.last_name, searched_name.first_names, page, refresh=refresh
            )
        )

    def every_page(
        self, search_page: Callable[[int], CompanySearchPage]
    ) -> list[CompanySearchPage]:
        search_pages = [search_page(1)]

        while search_pages[-1].has_next_page and len(search_pages) < MAXIMUM_SEARCH_PAGES:
            search_pages.append(search_page(search_pages[-1].page + 1))

        return search_pages

    def expand_address(self, identifier: str, *, refresh: bool = False) -> GraphChanges:
        address = self.entity_to_expand(identifier, EntityKind.ADDRESS)
        text = str(address.attributes.get("text") or address.label)
        search_pages = self.every_page(
            lambda page: self.company_register.search(text, page, refresh=refresh)
        )
        changes = []

        for search_page in search_pages:
            for company in search_page.companies:
                fragment = registered_at(company, identifier)

                if fragment.links:
                    changes.append(self.save_fragment(fragment, search_page.response))
        self.mark_searched(address, search_pages)

        return combined_changes(changes)

    def add_company(self, company: Company, response: ResponseSummary) -> GraphChanges:
        started_at = self.now()
        fragment = company_alone(company)
        entity = fragment.entities[0]
        changes = self.save_fragment(fragment, response)
        self.expansion_log.record(
            RecordedExpansion(
                started_at,
                ExpansionOperation.ADDED,
                entity.identifier,
                entity.label,
                0,
                len(changes.new_entities),
            )
        )

        return changes

    def save_fragment(self, fragment: GraphFragment, response: ResponseSummary) -> GraphChanges:
        new_entities: list[str] = []

        for entity in fragment.entities:
            is_new = self.graph_store.entity(entity.identifier) is None

            if is_new and not self.may_add_entity():
                continue
            self.graph_store.save_entity(entity, response)

            if is_new:
                new_entities.append(entity.identifier)

        if new_entities:
            self.entities_found(len(new_entities))
        new_links: list[str] = []

        for link in fragment.links:
            endpoints = (
                self.graph_store.entity(link.source),
                self.graph_store.entity(link.target),
            )

            if None in endpoints:
                continue

            if self.graph_store.link(link.identifier) is None:
                new_links.append(link.identifier)
            self.graph_store.save_link(link, response)

        for finances in fragment.finances:
            if self.graph_store.entity(finances.company_identifier) is not None:
                self.finance_store.save(finances, response)

        return self.recorded(GraphChanges(tuple(new_entities), tuple(new_links)))

    def recorded(self, changes: GraphChanges) -> GraphChanges:
        if self.is_expanding:
            self.recorded_changes.append(changes)

        return changes

    @property
    def is_expanding(self) -> bool:
        return self.remaining_new_entities is not None

    def may_add_entity(self) -> bool:
        if self.remaining_new_entities is None:
            return True

        if self.remaining_new_entities == 0:
            self.cap_reached = True

            return False
        self.remaining_new_entities -= 1

        return True

    def expand_establishment(self, identifier: str, *, refresh: bool = False) -> GraphChanges:
        establishment = self.entity_to_expand(identifier, EntityKind.ESTABLISHMENT)
        siren = identifier.removeprefix(ESTABLISHMENT_PREFIX)[:SIREN_LENGTH]
        company_changes = self.expand_company(siren, refresh=refresh)
        company_entity_identifier = company_identifier(siren)
        source = self.graph_store.sources_of_entity(company_entity_identifier)[-1]
        link = establishment_of_link(identifier, company_entity_identifier)
        link_changes = self.save_fragment(GraphFragment(links=(link,)), source)
        self.mark_expanded(establishment, source)

        return combined_changes([company_changes, link_changes])

    def expand(self, identifier: str, depth: int = 1, *, refresh: bool = False) -> ExpansionReport:
        if not MINIMUM_DEPTH <= depth <= MAXIMUM_DEPTH:
            raise ExpansionError(INVALID_DEPTH_MESSAGE)
        started_at = self.now()
        self.remaining_new_entities = self.maximum_new_entities
        self.cap_reached = False
        self.recorded_changes = []
        self.truncated_searches = []
        failures: list[str] = []
        cancelled = False

        try:
            self.expand_by_level(identifier, depth, refresh, failures)
        except CollectionCancelledError:
            cancelled = True
        finally:
            self.remaining_new_entities = None
        cap = self.maximum_new_entities if self.cap_reached else None
        changes = combined_changes(self.recorded_changes)
        operation = ExpansionOperation.REFRESHED if refresh else ExpansionOperation.EXPANDED
        self.expansion_log.record(
            RecordedExpansion(
                started_at,
                operation,
                identifier,
                self.label_of(identifier),
                depth,
                len(changes.new_entities),
                cap,
                cancelled,
                len(failures),
            )
        )

        return ExpansionReport(
            changes, tuple(failures), cap, cancelled, tuple(self.truncated_searches)
        )

    def expand_by_level(
        self, identifier: str, depth: int, refresh: bool, failures: list[str]
    ) -> None:
        frontier = [identifier]
        visited: set[str] = set()

        for level in range(depth):
            visited.update(frontier)
            next_frontier: list[str] = []

            for current in frontier:
                if self.cap_reached:
                    return

                try:
                    self.expand_one(current, refresh=refresh)
                except (ExpansionError, CollectionError) as failure:
                    if level == 0:
                        raise
                    failures.append(f"{self.label_of(current)}\u00a0: {failure}")
                    continue

                for reached in (current, *self.namesakes.pop(current, ())):
                    next_frontier.extend(self.unexpanded_neighbours(reached, visited))
            frontier = list(dict.fromkeys(next_frontier))

    def refresh_notices(self, identifier: str) -> ExpansionReport:
        self.entity_to_expand(identifier, EntityKind.COMPANY)
        digits = siren_of(identifier.split(":", 1)[1])

        return ExpansionReport(self.save_notices(self.bodacc.notices_of(digits, refresh=True)))

    def expand_one(self, identifier: str, *, refresh: bool) -> GraphChanges:
        kind = kind_of(identifier)

        if kind is EntityKind.COMPANY:
            self.entity_to_expand(identifier, EntityKind.COMPANY)

            return self.expand_company(identifier.split(":", 1)[1], refresh=refresh)

        if kind is EntityKind.PERSON:
            return self.expand_person(identifier, refresh=refresh)

        if kind is EntityKind.ADDRESS:
            return self.expand_address(identifier, refresh=refresh)

        if kind is EntityKind.ESTABLISHMENT:
            return self.expand_establishment(identifier, refresh=refresh)
        raise ExpansionError(UNKNOWN_ENTITY_MESSAGE)

    def unexpanded_neighbours(self, identifier: str, visited: set[str]) -> list[str]:
        neighbours = []

        for link in self.graph_store.links_of(identifier):
            neighbour = link.target if link.source == identifier else link.source

            if neighbour in visited or kind_of(neighbour) not in PIVOT_KINDS:
                continue
            entity = self.graph_store.entity(neighbour)

            if entity is not None and EXPANDED_AT_ATTRIBUTE not in entity.attributes:
                neighbours.append(neighbour)

        return neighbours

    def label_of(self, identifier: str) -> str:
        entity = self.graph_store.entity(identifier)

        return entity.label if entity is not None else identifier
