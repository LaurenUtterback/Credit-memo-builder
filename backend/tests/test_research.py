"""Spotrac player-page reading (research.py).

2026-08-20: a single-match Spotrac search redirects STRAIGHT to the player
page instead of listing results. The old code only hunted for result links to
click, found none, and silently returned nothing — the UI showed "Spotrac
page could not be retrieved" while the page had in fact loaded. spotrac_lookup
now reads whatever player page it lands on via _read_player_page; these lock
that helper's league check and chrome-trimming.
"""

from app.research import (_browser_ua, _BROWSER_UA_MIN_MAJOR, _core_tokens,
                          _looks_blocked, _pick_wiki_title,
                          _read_player_page, _search_names,
                          _surname_tokens, _SPOTRAC_MAX_CHARS)


class _FakePage:
    """Stands in for a Playwright page: just a URL and a body text."""

    def __init__(self, url, body):
        self.url = url
        self._body = body

    def inner_text(self, selector):
        assert selector == "body"
        return self._body


_BODY = ("HOME NFL NBA MLB Trending: Some Other Player\n"
         "Jalen Two-Rivers\nGotham Knights, Outside Linebacker\n"
         "Contract Details\n2026 CAP HIT $4,772,747")


def test_reads_the_loaded_player_page_and_trims_site_chrome():
    page = _FakePage(
        "https://www.spotrac.com/nfl/player/_/id/0/jalen-two-rivers",
        _BODY)
    text, url = _read_player_page(page, "Jalen Two-Rivers", "nfl")
    assert "Trending" not in text                       # nav/trending trimmed
    assert text.startswith("Contract Details")          # the later marker wins
    assert "CAP HIT" in text
    assert url == page.url


def test_a_league_mismatch_means_a_different_athlete():
    # Same surname, wrong league — the league-scoped URL is the tell.
    page = _FakePage(
        "https://www.spotrac.com/nba/player/_/id/1/jalen-two-rivers",
        _BODY)
    assert _read_player_page(page, "Jalen Two-Rivers", "nfl") is None


def test_no_known_league_accepts_any_player_page():
    page = _FakePage(
        "https://www.spotrac.com/nfl/player/_/id/0/jalen-two-rivers",
        _BODY)
    assert _read_player_page(page, "Jalen Two-Rivers", None) is not None


def test_text_is_capped():
    page = _FakePage(
        "https://www.spotrac.com/nfl/player/_/id/0/jalen-two-rivers",
        "Contract Details " + "x" * (_SPOTRAC_MAX_CHARS * 2))
    text, _ = _read_player_page(page, "Jalen Two-Rivers", "nfl")
    assert len(text) <= _SPOTRAC_MAX_CHARS


# 2026-09-02: the extraction reads the contract's LEGAL name ("Jalen A.
# Two-Rivers Jr."), but Spotrac and Wikipedia index the common one ("Jalen
# Two-Rivers Jr."), so the middle initial turned both searches into zero
# results on a real deal and the guaranteed-salary check silently fell back
# to the documents. The lookups now retry with simplified name variants.


def test_search_names_tries_legal_then_common_then_bare():
    assert _search_names("Jalen A. Two-Rivers Jr.") == [
        "Jalen A. Two-Rivers Jr.",   # as extracted
        "Jalen Two-Rivers Jr.",      # middle initial dropped
        "Jalen Two-Rivers",          # suffix dropped too
    ]


def test_search_names_for_a_plain_name_is_just_the_name():
    # No initials or suffix — no pointless retry queries.
    assert _search_names("Jalen Two-Rivers") == ["Jalen Two-Rivers"]


def test_core_tokens_surname_is_never_the_suffix():
    # "jr." as the surname test would match ANY junior on a results page.
    assert _core_tokens("Jalen A. Two-Rivers Jr.") == ["jalen", "two-rivers"]
    assert _core_tokens("Jalen Two-Rivers III") == ["jalen", "two-rivers"]


def test_wiki_title_prefers_the_suffix_over_the_fathers_page():
    hits = [{"title": "Jalen Two-Rivers"}, {"title": "Jalen Two-Rivers Jr."}]
    strong, _ = _pick_wiki_title(hits, "Jalen A. Two-Rivers Jr.")
    assert strong == "Jalen Two-Rivers Jr."


def test_wiki_junk_hits_are_only_a_weak_match():
    # The legal-name search can return exactly this junk while the common-name
    # search finds the athlete — junk must never stop the variant loop.
    hits = [{"title": "Two-Rivers (surname)"}, {"title": "Jalen (name)"}]
    strong, weak = _pick_wiki_title(hits, "Jalen A. Two-Rivers Jr.")
    assert strong is None
    assert weak == "Two-Rivers (surname)"


def test_player_page_trim_finds_the_common_name_for_a_legal_one():
    # The page prints "Jalen Two-Rivers"; the extracted legal name carries a
    # middle initial and suffix the page never shows. The trim must still
    # find the player content (no "Contract Details" marker here on purpose).
    page = _FakePage(
        "https://www.spotrac.com/nfl/player/_/id/0/jalen-two-rivers",
        "HOME NFL NBA Trending: Some Other Player\n"
        "Jalen Two-Rivers\nGotham Knights, Outside Linebacker\n"
        "2026 CAP HIT $4,772,747")
    text, _ = _read_player_page(page, "Jalen A. Two-Rivers Jr.", "nfl")
    assert text.startswith("Jalen Two-Rivers")
    assert "Trending" not in text


# 2026-10-01: the extracted name now carries the borrower's FULL legal name,
# including the second surname a passport shows ("Mateo Rivas Delgado"), while
# Spotrac and Wikipedia index the given name plus the FIRST surname. Without
# these, every lookup on a compound-surname athlete would come back empty and
# the salary check would silently fall back to the documents.


def test_search_names_retries_without_the_second_surname():
    assert _search_names("Mateo Rivas Delgado") == [
        "Mateo Rivas Delgado",       # as extracted, from the ID
        "Mateo Rivas",               # how the sports world indexes him
    ]


def test_search_names_never_drops_the_first_surname():
    # "Mateo Delgado" would be a different person who really is named that,
    # and the league check would wave them through as the borrower.
    assert "Mateo Delgado" not in _search_names("Mateo Rivas Delgado")


def test_surname_tokens_cover_both_halves_of_a_compound_surname():
    assert _surname_tokens("Mateo Rivas Delgado") == ["rivas", "delgado"]
    # A hyphenated surname keeps the full form FIRST and adds each half, so a
    # result naming the athlete under one of them still matches (2026-12-02).
    assert _surname_tokens("Jalen A. Two-Rivers Jr.") == [
        "two-rivers", "two", "rivers"]
    # Still never the suffix, and never the given name.
    assert _surname_tokens("Jalen") == ["jalen"]


def test_player_page_trim_finds_the_common_name_for_a_compound_surname():
    # The page prints "Mateo Rivas"; the extracted legal name carries the
    # second surname the page never shows (no "Contract Details" marker here).
    page = _FakePage(
        "https://www.spotrac.com/mlb/player/_/id/0/mateo-rivas",
        "HOME NFL NBA Trending: Some Other Player\n"
        "Mateo Rivas\nHarbor City Mariners, Outfielder\n"
        "2026 CAP HIT $4,772,747")
    text, _ = _read_player_page(page, "Mateo Rivas Delgado", "mlb")
    assert text.startswith("Mateo Rivas")
    assert "Trending" not in text


def test_wiki_hits_are_judged_against_the_query_that_found_them():
    # The article is titled with the common name, so the legal name matches
    # nothing - the point of searching the shortened variant at all.
    hits = [{"title": "Mateo Rivas"}]
    assert _pick_wiki_title(hits, "Mateo Rivas Delgado")[0] is None
    assert _pick_wiki_title(hits, "Mateo Rivas")[0] == "Mateo Rivas"


# --- The browser UA Spotrac is shown -----------------------------------
#
# 2026-12-02: the UA was pinned at Chrome/126 and Spotrac's edge had begun
# answering it with a 403 "Update Your Browser" page carrying no player
# links. To spotrac_lookup that was a clean no-result, so EVERY salary, team
# and remaining-value cross-check quietly fell back to the documents with
# nothing in the log to say why. The UA now tracks the launched Chromium.


class _FakeBrowser:
    def __init__(self, version):
        self.version = version


class _FakeResponse:
    def __init__(self, status):
        self.status = status


class _TitledPage:
    def __init__(self, title):
        self._title = title

    def title(self):
        return self._title


def test_the_ua_carries_the_launched_browsers_own_version():
    ua = _browser_ua(_FakeBrowser("148.0.7778.96"))
    assert "Chrome/148.0.0.0" in ua
    assert "Headless" not in ua


def test_the_ua_never_claims_a_version_spotrac_rejects():
    # An old Chromium must not bring the 403 back: the string is floored.
    ua = _browser_ua(_FakeBrowser("126.0.6478.61"))
    assert f"Chrome/{_BROWSER_UA_MIN_MAJOR}.0.0.0" in ua


def test_an_unreadable_browser_version_still_yields_a_usable_ua():
    ua = _browser_ua(_FakeBrowser(None))
    assert f"Chrome/{_BROWSER_UA_MIN_MAJOR}.0.0.0" in ua


def test_a_403_is_recognized_as_a_block():
    assert _looks_blocked(_FakeResponse(403), _TitledPage("Search"))


def test_the_update_your_browser_wall_is_recognized_as_a_block():
    assert _looks_blocked(_FakeResponse(200),
                          _TitledPage("Update Your Browser — Spotrac"))


def test_a_real_search_page_is_not_a_block():
    assert not _looks_blocked(_FakeResponse(200), _TitledPage("Search"))


# --- The page must belong to the BORROWER ------------------------------
#
# 2026-12-02: the league segment was the only identity test, and Spotrac's
# search page lists trending players in the same `a[href*='/player/']` shape
# as its results. A borrower whose own page was not among them could be
# matched to any same-league player sharing ONE surname token — a four-token
# Dominican legal name returned a different MLB pitcher who shared only the
# maternal surname, which would have cross-checked the memo against his cap
# hit. No page at all is the safe outcome: it falls back to the documents.

_STRANGER = ("HOME NFL NBA MLB Trending\n"
             "Framber Valdez\nDetroit Tigers, Starting Pitcher\n"
             "Contract Details\n2027 PAYROLL SALARY $42,826,679")


def test_a_same_league_stranger_sharing_one_surname_is_rejected():
    page = _FakePage(
        "https://www.spotrac.com/mlb/player/_/id/1/framber-valdez", _STRANGER)
    assert _read_player_page(page, "Ketel Ricardo Marte Valdez", "mlb") is None


def test_the_borrowers_own_page_is_still_read():
    body = ("HOME NFL NBA MLB Trending\n"
            "Ketel Marte\nArizona Diamondbacks, Second Base\n"
            "Contract Details\n2027 CAP HIT $16,400,000")
    page = _FakePage(
        "https://www.spotrac.com/mlb/player/_/id/2/ketel-marte", body)
    got = _read_player_page(page, "Ketel Ricardo Marte Valdez", "mlb")
    assert got is not None
    assert "16,400,000" in got[0]


def test_a_page_naming_the_athlete_only_in_its_url_is_accepted():
    # Spotrac's slug carries the common name even when the body text the
    # trim lands on does not repeat it.
    body = "Contract Details\n2027 CAP HIT $16,400,000"
    page = _FakePage(
        "https://www.spotrac.com/mlb/player/_/id/2/ketel-marte", body)
    assert _read_player_page(page, "Ketel Ricardo Marte Valdez", "mlb")


def test_a_strangers_page_is_rejected_even_when_its_chrome_names_the_borrower():
    """The defect Lauren's 2026-12-02 re-pull caught on screen.

    Spotrac player pages carry trending / related-player chrome, so the
    BORROWER's name can appear on a stranger's page. Judging identity on the
    body text accepted Framber Valdez's page for Ketel Marte. The slug names
    one player and nobody else.
    """
    body = ("HOME NFL NBA MLB\nTrending: Ketel Marte / Shohei Ohtani\n"
            "Framber Valdez\nDetroit Tigers, Starting Pitcher\n"
            "Contract Details\n2027 PAYROLL SALARY $42,826,679")
    page = _FakePage(
        "https://www.spotrac.com/mlb/player/_/id/27984/framber-valdez", body)
    assert _read_player_page(page, "Ketel Ricardo Marte Valdez", "mlb") is None


# --- A hyphenated surname the athlete plays under half of ----------------
#
# 2026-12-02, Lauren's NBA deal. The ID reads "Devon Marcus Hale-Brooks";
# Spotrac indexes him as "Devon Brooks". Only two queries were ever tried —
# the full name, and "Devon Marcus", which is the given name plus the MIDDLE
# name — so every result naming him matched no surname at all (the log read
# "0 matching a surname") and the lookup gave up. The salary, remaining, team
# and league checks all fell back to the documents.


def test_a_hyphenated_surname_drops_the_middle_name_and_tries_each_half():
    assert _search_names("Devon Marcus Hale-Brooks") == [
        "Devon Marcus Hale-Brooks",   # as extracted, from the ID
        "Devon Hale-Brooks",         # the middle name comes off
        "Devon Hale",                # each half of the hyphen ...
        "Devon Brooks",                # ... and this is how the NBA lists him
    ]


def test_an_unhyphenated_third_token_is_still_read_as_a_compound_surname():
    # Nothing settles whether the middle token is a middle NAME or a first
    # SURNAME, so only the conservative variant is tried — "Mateo Delgado"
    # would be a different person who really is named that.
    assert _search_names("Mateo Rivas Delgado") == [
        "Mateo Rivas Delgado", "Mateo Rivas"]


def test_the_athlete_is_accepted_under_half_a_hyphenated_surname():
    body = ("HOME NBA\nDevon Brooks\nHarbor City Kings, Forward\n"
            "Contract Details\n2027 CAP HIT $3,815,861")
    page = _FakePage(
        "https://www.spotrac.com/nba/player/_/id/0/devon-brooks", body)
    assert _read_player_page(page, "Devon Marcus Hale-Brooks", "nba")


def test_sharing_half_a_hyphenated_surname_is_not_enough():
    # Widening the surnames must not hand the borrower a stranger's contract:
    # the GIVEN name still has to be in the slug.
    body = "HOME NBA\nBobby Brooks\nContract Details\n2027 CAP HIT $9,000,000"
    page = _FakePage(
        "https://www.spotrac.com/nba/player/_/id/1/bobby-brooks", body)
    assert _read_player_page(page, "Devon Marcus Hale-Brooks", "nba") is None
