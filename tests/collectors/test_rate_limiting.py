import httpx
import pytest

from fake_time import FakeTime
from lacis.collectors.http_client import CollectorHttpClient, CollectorTiming
from lacis.collectors.rate_limiting import (
    REQUESTS_PER_SECOND,
    SHARED_RATE_LIMITERS,
    RateLimiter,
    RateLimiters,
)
from lacis.storage.collection_log import CollectionLog
from lacis.storage.responses import ResponseSource, ResponseStore

DOCUMENTED_COMPANY_REGISTER_QUOTA = 7


def most_requests_in_one_second(request_times: list[float]) -> int:
    return max(
        sum(1 for other_time in request_times if start <= other_time < start + 1)
        for start in request_times
    )


def test_the_company_register_rate_stays_below_its_documented_quota() -> None:
    # WHEN
    rate = REQUESTS_PER_SECOND[ResponseSource.COMPANY_REGISTER]

    # THEN
    assert rate < DOCUMENTED_COMPANY_REGISTER_QUOTA


def test_every_source_has_a_rate() -> None:
    # WHEN
    sources = set(REQUESTS_PER_SECOND)

    # THEN
    assert sources == set(ResponseSource)


def test_every_source_has_a_shared_rate_limiter() -> None:
    # WHEN
    sources = set(SHARED_RATE_LIMITERS.limiters)

    # THEN
    assert sources == set(ResponseSource)


@pytest.mark.parametrize("requests_per_second", [6, 5, 1])
def test_no_more_requests_per_second_than_the_limit(requests_per_second: int) -> None:
    # GIVEN
    fake_time = FakeTime()
    limiter = RateLimiter(requests_per_second, fake_time.clock, fake_time.sleep)
    request_times: list[float] = []

    # WHEN
    for _ in range(30):
        limiter.wait()
        request_times.append(fake_time.now)

    # THEN
    assert most_requests_in_one_second(request_times) <= requests_per_second


def test_the_first_request_does_not_wait() -> None:
    # GIVEN
    fake_time = FakeTime()

    # WHEN
    RateLimiter(6, fake_time.clock, fake_time.sleep).wait()

    # THEN
    assert fake_time.sleeps == []


def test_requests_within_the_limit_do_not_wait() -> None:
    # GIVEN
    fake_time = FakeTime()
    limiter = RateLimiter(5, fake_time.clock, fake_time.sleep)

    # WHEN
    for _ in range(5):
        limiter.wait()

    # THEN
    assert fake_time.sleeps == []


def test_the_request_over_the_limit_waits_until_the_oldest_one_is_a_second_old() -> None:
    # GIVEN
    fake_time = FakeTime()
    limiter = RateLimiter(5, fake_time.clock, fake_time.sleep)

    for _ in range(5):
        limiter.wait()
        fake_time.advance(0.1)

    # WHEN
    limiter.wait()

    # THEN
    assert fake_time.sleeps == [pytest.approx(0.5)]


def test_a_request_after_a_pause_does_not_wait() -> None:
    # GIVEN
    fake_time = FakeTime()
    limiter = RateLimiter(5, fake_time.clock, fake_time.sleep)

    for _ in range(5):
        limiter.wait()
    fake_time.advance(1.0)

    # WHEN
    limiter.wait()

    # THEN
    assert fake_time.sleeps == []


def rate_limiters_after_five_bodacc_requests() -> tuple[FakeTime, RateLimiters]:
    fake_time = FakeTime()
    rate_limiters = RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep)

    for _ in range(5):
        rate_limiters.wait_for(ResponseSource.BODACC)

    return fake_time, rate_limiters


def test_a_source_does_not_wait_for_the_rate_of_another_source() -> None:
    # GIVEN
    fake_time, rate_limiters = rate_limiters_after_five_bodacc_requests()

    # WHEN
    rate_limiters.wait_for(ResponseSource.COMPANY_REGISTER)

    # THEN
    assert fake_time.sleeps == []


def test_a_source_waits_for_its_own_rate() -> None:
    # GIVEN
    fake_time, rate_limiters = rate_limiters_after_five_bodacc_requests()
    rate_limiters.wait_for(ResponseSource.COMPANY_REGISTER)

    # WHEN
    rate_limiters.wait_for(ResponseSource.BODACC)

    # THEN
    assert fake_time.sleeps == [pytest.approx(1.0)]


def test_the_client_waits_for_the_rate_of_the_source_before_each_request(
    response_store: ResponseStore, collection_log: CollectionLog
) -> None:
    # GIVEN
    fake_time = FakeTime()
    request_times: list[float] = []

    def answer(request: httpx.Request) -> httpx.Response:
        request_times.append(fake_time.now)

        return httpx.Response(200)

    client = CollectorHttpClient(
        response_store,
        collection_log,
        httpx.MockTransport(answer),
        CollectorTiming(
            rate_limiters=RateLimiters(clock=fake_time.clock, sleep=fake_time.sleep),
            monotonic=fake_time.clock,
        ),
    )

    # WHEN
    try:
        for page in range(20):
            client.get(
                ResponseSource.COMPANY_REGISTER, "https://example.test/search", {"page": str(page)}
            )
    finally:
        client.close()

    # THEN
    assert most_requests_in_one_second(request_times) == 6
    assert request_times[-1] - request_times[0] == pytest.approx(3.0)
