from scraper.relaystatus import describe


def test_describe():
    assert describe(None, 100) == "The mailbox has never heard from the board."
    # 2026-12-22 07:10 UTC is 08:10 in Amsterdam (winter); asked at 09:25 UTC.
    seen = 1797923400
    out = describe(seen, seen + 75 * 60)
    assert "2026-12-22 07:10 UTC (08:10 Dutch time), 1 h 15 min ago." in out and "awake now" not in out
    assert describe(seen, seen + 30).endswith("It is awake now.")
