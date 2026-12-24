from filmarr.core.auth.throttle import LoginThrottle


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_blocks_after_too_many_failures_until_the_window_has_passed() -> None:
    clock = Clock()
    throttle = LoginThrottle(max_failures=3, window=60, clock=clock)

    for _ in range(3):
        assert throttle.retry_after("10.0.0.1") is None
        throttle.record_failure("10.0.0.1")
        clock.now += 1

    assert throttle.retry_after("10.0.0.1") == 57
    assert throttle.retry_after("10.0.0.2") is None, "other clients are not affected"

    clock.now += 57
    assert throttle.retry_after("10.0.0.1") is None


def test_success_clears_the_failures_of_that_client() -> None:
    throttle = LoginThrottle(max_failures=2, window=60, clock=Clock())
    throttle.record_failure("a")
    throttle.record_success("a")
    throttle.record_failure("a")

    assert throttle.retry_after("a") is None


def test_total_limit_stops_guessing_from_many_addresses() -> None:
    throttle = LoginThrottle(max_failures=5, max_total_failures=4, window=60, clock=Clock())
    for client in ("a", "b", "c", "d"):
        throttle.record_failure(client)

    assert throttle.retry_after("e") is not None


def test_the_total_does_not_lock_the_home_network_out() -> None:
    throttle = LoginThrottle(max_failures=5, max_total_failures=4, window=60, clock=Clock())
    for client in ("203.0.113.1", "203.0.113.2", "203.0.113.3", "203.0.113.4"):
        throttle.record_failure(client)

    assert throttle.retry_after("203.0.113.9") is not None
    for home in ("192.168.1.20", "10.0.0.7", "::ffff:172.20.0.2", "fd00::7", "::1"):
        assert throttle.retry_after(home) is None, home


def test_guessing_from_many_addresses_at_home_ends_too() -> None:
    """A forged address of the home network is no way around the limit in total."""
    throttle = LoginThrottle(max_failures=5, max_home_failures=8, window=60, clock=Clock())
    for number in range(8):
        throttle.record_failure(f"10.0.0.{number}")

    assert throttle.retry_after("10.0.0.99") is not None
    assert throttle.retry_after("198.51.100.7") is None, "the internet has a total of its own"


def test_an_ipv6_network_counts_as_one_client() -> None:
    throttle = LoginThrottle(max_failures=2, window=60, clock=Clock())
    throttle.record_failure("2001:db8:1:2::1")
    throttle.record_failure("2001:db8:1:2:ffff::9")

    assert throttle.retry_after("2001:db8:1:2::abcd") is not None
    assert throttle.retry_after("2001:db8:1:3::1") is None


def test_memory_stays_bounded() -> None:
    throttle = LoginThrottle(max_clients=10, clock=Clock())
    for number in range(100):
        throttle.record_failure(f"client-{number}")

    assert len(throttle._failures) <= 10
