from datetime import date
from pathlib import Path

import httpx
from pytestqt.qtbot import QtBot

from fake_time import FakeTime
from lacis.collectors.asset_freezes import RegisterUpdate, UpdateOutcome
from lacis.collectors.environment import CollectionEnvironment
from lacis.collectors.fake_api import FakeApi
from lacis.collectors.fake_plumbers import FAKE_PLUMBERS_SCENARIO
from lacis.collectors.http_client import CollectorTiming
from lacis.collectors.rate_limiting import RateLimiters
from lacis.register_update import RegisterUpdateJob, local_copy_at


def fake_environment() -> CollectionEnvironment:
    fake_time = FakeTime()

    return CollectionEnvironment(
        httpx.MockTransport(FakeApi(FAKE_PLUMBERS_SCENARIO)),
        timing=CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            sleep=fake_time.sleep,
            monotonic=fake_time.clock,
        ),
    )


def test_a_missing_register_has_no_copy_and_is_not_created(tmp_path: Path) -> None:
    # GIVEN
    path = tmp_path / "asset-freezes.sqlite"

    # WHEN
    local_copy = local_copy_at(path)

    # THEN
    assert local_copy is None
    assert not path.exists()


def test_a_finished_update_can_be_waited_for_again(qtbot: QtBot, tmp_path: Path) -> None:
    # GIVEN
    job = RegisterUpdateJob(
        fake_environment(), tmp_path / "asset-freezes.sqlite", lambda: date(2026, 12, 15)
    )

    with qtbot.waitSignal(job.succeeded) as finished:
        job.start()
    job.wait()

    # WHEN
    job.wait()

    # THEN
    [update] = finished.args
    assert isinstance(update, RegisterUpdate)
    assert update.outcome is UpdateOutcome.UPDATED
