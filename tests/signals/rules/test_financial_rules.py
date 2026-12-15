import sqlite3
from collections.abc import Iterator

import httpx
import pytest

from fake_time import FakeTime
from investigation_builder import TODAY
from lacis.collectors.bodacc import Bodacc
from lacis.collectors.company_register import CompanyRegister
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import DUPONT_SERVICES, FAKE_PLUMBERS_SCENARIO
from lacis.collectors.http_client import CollectorHttpClient, CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.graph.expansion import GraphExpander
from lacis.signals.context import InvestigationContext
from lacis.signals.engine import SignalEngine
from lacis.signals.signal import Severity
from lacis.storage.collection_log import CollectionLog
from lacis.storage.entities import company_identifier
from lacis.storage.responses import ResponseStore

FINANCIAL_RULES = ("revenue_drop", "repeated_losses")


@pytest.fixture
def expander(
    investigation_connection: sqlite3.Connection,
    response_store: ResponseStore,
    collection_log: CollectionLog,
) -> Iterator[GraphExpander]:
    fake_time = FakeTime()
    client = CollectorHttpClient(
        response_store,
        collection_log,
        httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO)),
        CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            sleep=fake_time.sleep,
            monotonic=fake_time.clock,
        ),
    )
    yield GraphExpander(investigation_connection, CompanyRegister(client), Bodacc(client))
    client.close()


def test_the_figures_of_dupont_services_raise_both_financial_signals_once_expanded(
    expander: GraphExpander, investigation_connection: sqlite3.Connection
) -> None:
    # GIVEN
    expander.expand_company(DUPONT_SERVICES.siren)

    # WHEN
    signals = SignalEngine.configured().signals(
        InvestigationContext(investigation_connection, TODAY)
    )

    # THEN
    financial = {signal.rule: signal for signal in signals if signal.rule in FINANCIAL_RULES}
    assert {signal.subject for signal in financial.values()} == {
        company_identifier(DUPONT_SERVICES.siren)
    }
    assert {signal.severity for signal in financial.values()} == {Severity.LOW}
    assert financial["revenue_drop"].title == "Chute du chiffre d'affaires"
    assert financial["revenue_drop"].score == 0.61
    assert financial["revenue_drop"].explanation == (
        "Chiffre d'affaires en baisse de 61\u00a0%\u00a0: 254\u202f000\u00a0€ en 2020, "
        "puis 98\u202f000\u00a0€ en 2021, selon le registre national."
    )
    assert financial["repeated_losses"].title == "Pertes répétées"
    assert financial["repeated_losses"].score == 1.0
    assert financial["repeated_losses"].explanation == (
        "Pertes sur 3 exercices de suite, de 2019 à 2021\u00a0: \u22122\u202f300\u00a0€ en "
        "2019, \u22128\u202f100\u00a0€ en 2020, \u221236\u202f000\u00a0€ en 2021, selon le "
        "registre national."
    )
