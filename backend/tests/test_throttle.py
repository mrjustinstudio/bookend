from bookend.login_throttle import LoginThrottle


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def test_locks_one_address_after_five_wrong_passwords():
    clock = Clock()
    t = LoginThrottle(clock=clock)
    for _ in range(4):
        assert t.attempt("a") == 0
    assert t.retry_after("a") == 0
    assert t.attempt("a") == 0  # the fifth try still goes ahead
    assert t.retry_after("a") == 15 * 60
    assert t.attempt("a") == 15 * 60  # the sixth doesn't
    assert t.retry_after("b") == 0
    clock.t += 15 * 60
    assert t.retry_after("a") == 0
    assert t.attempt("a") == 0


def test_one_user_name_gets_ten_tries_from_any_addresses():
    t = LoginThrottle(clock=Clock())
    for i in range(10):
        assert t.attempt(f"10.0.0.{i}", "Kid") == 0
    assert t.attempt("10.0.0.99", "kid") > 0
    assert t.attempt("10.0.0.99", "robin") == 0


def test_many_addresses_never_close_sign_in_for_everyone():
    t = LoginThrottle(clock=Clock())
    for i in range(200):
        t.attempt(f"10.0.{i // 250}.{i % 250}", f"guess{i}")
    assert t.retry_after("192.168.1.50", "robin") == 0


def test_tries_count_when_they_start():
    t = LoginThrottle(clock=Clock())
    # Five tries sent together, before any answer: the sixth is refused.
    for _ in range(5):
        assert t.attempt("a", "kid") == 0
    assert t.attempt("a", "kid") > 0


def test_a_right_password_clears_the_count():
    t = LoginThrottle(clock=Clock())
    for _ in range(4):
        t.attempt("a", "kid")
    t.succeeded("a", "kid")
    for _ in range(4):
        t.attempt("a", "kid")
    assert t.retry_after("a", "kid") == 0


def test_a_try_that_never_reached_a_password_check_is_taken_back():
    t = LoginThrottle(clock=Clock())
    for _ in range(4):
        t.attempt("a")
    t.attempt("a")  # the fifth: locks...
    t.forgive("a")  # ...but Audiobookshelf couldn't be reached
    assert t.retry_after("a") == 0
    assert t.attempt("a") == 0
    assert t.retry_after("a") > 0
