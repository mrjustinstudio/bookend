"""The Library's All tab: one card per book across libraries, format icons,
and each person's pick of which copy to read or listen to."""

from bookend.services import versions

from .fake_kavita import KEY
from .fake_library import ARMADA, EBOOKS, PHM, RAMA, RAMA2, _book

PHM_EBOOK = "item-phm-ebook"


def add_phm_ebook(abs_server, title="Project Hail Mary (9780593135204)", author="Weir, Andy", isbn=None):
    book = _book(PHM_EBOOK, EBOOKS, title, ("author-weir-lf", author), tracks=0, ebook="epub")
    book["addedAt"] = 1_766_000_000_000
    book["media"]["metadata"]["isbn"] = isbn
    abs_server.library.items[PHM_EBOOK] = book


def by_id(cards):
    return {c["id"]: c for c in cards}


def test_one_card_per_book_with_its_formats(root, abs_server):
    add_phm_ebook(abs_server)
    r = root.get("/api/all").json()
    assert r["total"] == 4  # PHM (two copies), Armada, Rama, Rama II
    phm = next(c for c in r["items"] if c["key"] == "project hail mary|weir")
    assert phm["id"] == PHM  # the copy with progress leads
    assert phm["formats"] == ["audiobook", "ebook"]
    assert {v["id"] for v in phm["versions"]} == {PHM, PHM_EBOOK}
    assert phm["title"] == "Project Hail Mary" and phm["author"] == "Andy Weir"
    cards = by_id(r["items"])
    assert cards[ARMADA]["formats"] == ["audiobook"]
    assert cards[RAMA]["formats"] == ["ebook"] and cards[RAMA]["library"] == "eBooks"
    # Every library was read whole, once.
    sent = abs_server.library.params[f"/api/libraries/{EBOOKS}/items"]
    assert sent["limit"] == "0" and sent["minified"] == "1"


def test_titles_show_without_isbns_and_names_first_name_first(root, abs_server):
    add_phm_ebook(abs_server, title="Other Name (9780593135204)", author="Weir, Andy", isbn="9780593135204")
    abs_server.library.items[PHM]["media"]["metadata"]["isbn"] = "0593135202"  # the same book as an ISBN-10
    r = root.get("/api/all").json()
    assert r["total"] == 4  # joined by ISBN though the titles differ
    phm = by_id(r["items"])[PHM]
    assert phm["formats"] == ["audiobook", "ebook"]


def test_people_only_see_their_libraries_here_too(kid, abs_server):
    add_phm_ebook(abs_server)
    r = kid.get("/api/all").json()
    assert {c["id"] for c in r["items"]} == {PHM, ARMADA}
    assert by_id(r["items"])[PHM]["formats"] == ["audiobook"]


def test_missing_copies_are_left_out(root, abs_server):
    add_phm_ebook(abs_server)
    abs_server.library.items[PHM_EBOOK]["isMissing"] = True
    phm = by_id(root.get("/api/all").json()["items"])[PHM]
    assert phm["formats"] == ["audiobook"] and len(phm["versions"]) == 1


def test_sort_page_and_show(root, abs_server):
    add_phm_ebook(abs_server)
    r = root.get("/api/all", params={"sort": "title", "limit": 2, "page": 1}).json()
    assert r["total"] == 4 and [c["title"] for c in r["items"]] == ["Rama II", "Rendezvous with Rama"]
    r = root.get("/api/all", params={"sort": "added", "desc": True}).json()
    assert r["items"][0]["key"] == "project hail mary|weir"  # its ebook copy is the newest
    r = root.get("/api/all", params={"show": "in-progress"}).json()
    assert {c["id"] for c in r["items"]} == {PHM, RAMA}
    r = root.get("/api/all", params={"show": "not-started"}).json()
    assert {c["id"] for c in r["items"]} == {ARMADA, RAMA2}
    assert root.get("/api/all", params={"sort": "evil"}).status_code == 422


def test_comics_and_magazines_show_for_people_who_see_comics(root, kid, kavita_server):
    assert root.put("/api/admin/connections/kavita", json={"key": KEY}).status_code == 200
    kavita_server.libraries.append({"id": 9, "name": "Magazines", "type": 1})
    kavita_server.series[901] = {"id": 901, "name": "Wired 2026-11", "localizedName": "", "libraryId": 9}
    r = root.get("/api/all").json()
    names = {c["title"]: c for c in r["items"]}
    assert names["Saga"]["formats"] == ["comic"] and names["Saga"]["source"] == "kavita"
    assert names["Saga"]["cover"].startswith("/api/comics/series/")
    assert names["Wired 2026-11"]["formats"] == ["magazine"]
    assert "Some Novel" not in names  # Kavita's light novels aren't comics
    assert {c["title"] for c in kid.get("/api/all").json()["items"]} == {"Project Hail Mary", "Armada"}


def test_kavita_down_still_shows_the_books(root, kavita_server):
    root.put("/api/admin/connections/kavita", json={"key": KEY})
    kavita_server.down = True
    r = root.get("/api/all")
    assert r.status_code == 200 and r.json()["total"] == 4


def test_versions_and_a_remembered_pick(root, kid, abs_server):
    add_phm_ebook(abs_server)
    r = root.get(f"/api/items/{PHM}/versions").json()
    assert r["key"] == "project hail mary|weir"
    found = by_id(r["versions"])
    assert set(found) == {PHM, PHM_EBOOK} and not any(v["chosen"] for v in r["versions"])
    assert found[PHM]["has_audio"] and found[PHM]["library"] == "Audiobooks"
    assert found[PHM_EBOOK]["ebook_format"] == "epub" and found[PHM_EBOOK]["library"] == "eBooks"

    r = root.put(f"/api/items/{PHM_EBOOK}/version").json()
    assert by_id(r["versions"])[PHM_EBOOK]["chosen"] is True
    assert by_id(root.get(f"/api/items/{PHM}/versions").json()["versions"])[PHM_EBOOK]["chosen"]
    # The All tab now opens the picked copy, for this person only.
    cards = root.get("/api/all").json()["items"]
    assert any(c["id"] == PHM_EBOOK and c["key"] == "project hail mary|weir" for c in cards)
    assert PHM in {c["id"] for c in kid.get("/api/all").json()["items"]}

    assert root.get(f"/api/items/{ARMADA}/versions").json()["versions"][0]["id"] == ARMADA
    assert root.put("/api/items/item-nope/version").status_code == 404


def test_a_book_added_since_the_list_was_kept_is_found(root, abs_server):
    root.get("/api/all")
    add_phm_ebook(abs_server)
    r = root.get(f"/api/items/{PHM_EBOOK}/versions").json()
    assert {v["id"] for v in r["versions"]} == {PHM, PHM_EBOOK}


def test_kid_cant_see_versions_in_libraries_they_cant_see(kid, abs_server):
    add_phm_ebook(abs_server)
    r = kid.get(f"/api/items/{PHM}/versions").json()
    assert [v["id"] for v in r["versions"]] == [PHM]  # the kid sees Audiobooks only


# --- the matching rules -----------------------------------------------------------


def test_title_keys():
    assert versions.title_key("Ready Player Two (9781524761356)") == "ready player two"
    assert versions.title_key("Artemis: A Novel") == "artemis"
    assert versions.title_key("The Martian") == "martian"
    assert versions.title_key("Thrawn: Alliances") != versions.title_key("Thrawn")
    assert versions.title_key("Star Wars (Book III: Lesser Evil)") == "star wars book iii lesser evil"
    assert versions.title_key("아르테미스") == "아르테미스"
    assert versions.title_key(None) == ""


def test_author_keys_and_names():
    assert versions.author_key("Ernest Cline") == versions.author_key("Cline, Ernest") == "cline"
    assert versions.author_key("Marrs, Jim; Dolan, Richard M.") == "marrs"
    assert versions.display_author("Cline, Ernest") == "Ernest Cline"
    assert versions.display_author("Marrs, Jim; Dolan, Richard M.") == "Jim Marrs, Richard M. Dolan"
    assert versions.display_author("Andy Weir, Ernest Cline") == "Andy Weir, Ernest Cline"
    assert versions.display_author("Le Guin, Ursula K.") == "Le Guin, Ursula K."  # can't tell: left alone


def test_clean_titles_and_isbns():
    assert versions.clean_title("Ready Player Two (9781524761356)") == "Ready Player Two"
    assert versions.clean_title("Artemis: A Novel") == "Artemis"
    assert versions.clean_title("Ark (Forward collection)") == "Ark"
    assert versions.clean_title("Rama II (Rama)") == "Rama II (Rama)"
    assert versions.isbn_key("0-593-13520-2") == "9780593135204"
    assert versions.isbn_key("978-0593135204") == "9780593135204"
    assert versions.isbn_key("B08G9PRS1K") == ""


def test_a_comic_joins_a_book_only_on_a_clear_title():
    book = {"id": "b", "title": "Ready Player One", "author": "Ernest Cline", "ebook_format": "epub"}
    comic = {"id": "c1", "kind": "comic", "source": "kavita", "title": "Ready Player One", "author": None}
    short = {"id": "c2", "kind": "comic", "source": "kavita", "title": "Saga", "author": None}
    saga = {"id": "b2", "title": "Saga", "author": "Someone", "has_audio": True}
    out = versions.group([book, saga, comic, short])
    assert [g["formats"] for g in out] == [["ebook", "comic"], ["audiobook"], ["comic"]]
    assert out[0]["id"] == "b"
    # A pick of the comic doesn't make the comic the card.
    assert versions.group([book, comic], {"ready player one|cline": "c1"})[0]["id"] == "b"
