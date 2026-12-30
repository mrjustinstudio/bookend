from __future__ import annotations

from datetime import UTC, datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base

# Audiobookshelf's kinds of user. Its root and admins are Bookend's admins.
ABS_ADMIN_TYPES = ("root", "admin")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Account(Base):
    """Someone who has signed in to Bookend.

    Their user name and password live in Audiobookshelf. This row only
    remembers who they are, so Bookend can keep its own things for them
    (settings, comic progress) and show who is signed in.
    """

    __tablename__ = "accounts"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    abs_user_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    username: Mapped[str] = mapped_column(String(128))
    # root, admin, user or guest, as Audiobookshelf says at each sign-in.
    abs_type: Mapped[str] = mapped_column(String(16), default="user")
    # Audiobookshelf's "Can download" permission: saving books to a phone.
    can_download: Mapped[bool] = mapped_column(Boolean, default=False)
    # Whether they see comics (from Kavita), as an admin set it on the Users
    # page. Not set: admins do, everyone else doesn't.
    comics: Mapped[bool | None] = mapped_column(Boolean, default=None)
    # The other kinds they see, as an admin set them on the Users page. Not
    # set: everyone sees audiobooks and ebooks; only admins hear music.
    audiobooks: Mapped[bool | None] = mapped_column(Boolean, default=None)
    ebooks: Mapped[bool | None] = mapped_column(Boolean, default=None)
    music: Mapped[bool | None] = mapped_column(Boolean, default=None)
    # Podcasts (Audiobookshelf's podcast libraries). Not set: everyone hears
    # them, as with audiobooks.
    podcasts: Mapped[bool | None] = mapped_column(Boolean, default=None)
    # The highest age rating they see (services/ratings.py): "kids" or
    # "teen". Not set: no limit.
    max_rating: Mapped[str | None] = mapped_column(String(8), default=None)
    # Their Send-to-Kindle address (name@kindle.com), saved on My account.
    kindle_email: Mapped[str | None] = mapped_column(String(255), default=None)
    # Their own app choices that aren't reading or player settings, as JSON
    # (languages.py): {"language": "de"}. Empty: follow the device.
    app_settings: Mapped[str | None] = mapped_column(Text, default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    @property
    def is_admin(self) -> bool:
        return self.abs_type in ABS_ADMIN_TYPES

    @property
    def sees_comics(self) -> bool:
        return self.is_admin if self.comics is None else self.comics

    @property
    def allowed_kinds(self) -> list[str]:
        """The kinds an admin lets them see (whether or not each one's server
        is connected): audiobooks, ebooks, podcasts, comics, music."""
        out = []
        if self.audiobooks is not False:
            out.append("audiobooks")
        if self.ebooks is not False:
            out.append("ebooks")
        if self.podcasts is not False:
            out.append("podcasts")
        if self.sees_comics:
            out.append("comics")
        if self.is_admin if self.music is None else self.music:
            out.append("music")
        return out


class SignIn(Base):
    """One signed-in browser or phone.

    The device holds a random Bookend key (only its SHA-256 is stored here).
    This row holds that device's Audiobookshelf keys, which never leave the
    server. Times are whole seconds since 1970 (UTC).
    """

    __tablename__ = "sign_ins"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    device: Mapped[str | None] = mapped_column(String(128), default=None)
    abs_access_token: Mapped[str] = mapped_column(Text)
    abs_refresh_token: Mapped[str] = mapped_column(Text)
    access_expires_at: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[int] = mapped_column(Integer, default=0)
    last_used_at: Mapped[int] = mapped_column(Integer, default=0)
    last_ip: Mapped[str | None] = mapped_column(String(64), default=None)

    account: Mapped[Account] = relationship(lazy="joined")


class Setting(Base):
    """Flat key/value store for values the app makes or keeps itself."""

    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")


class PlaySession(Base):
    """A listening session Bookend started in Audiobookshelf for someone.

    ABS keeps open sessions in memory. Bookend remembers whose each one is
    (ABS serves converted streams to anyone who knows the session id, so
    Bookend checks), which book it plays, and the place it last saved, to
    tell when another device moved the place on. Times are seconds since
    1970 (UTC); ``last_saved_at`` is in milliseconds, like ABS's own times.
    """

    __tablename__ = "play_sessions"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)  # ABS's session id
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(64))
    # The podcast episode playing (None: a book).
    episode_id: Mapped[str | None] = mapped_column(String(64), default=None)
    converted: Mapped[bool] = mapped_column(Boolean, default=False)
    started_at: Mapped[int] = mapped_column(Integer, default=0)
    last_saved_at: Mapped[int] = mapped_column(Integer, default=0)
    last_place: Mapped[float] = mapped_column(Float, default=0.0)


class AccountSettings(Base):
    """Someone's Bookend settings (the player's amounts), as JSON, so every
    device they sign in on uses the same ones."""

    __tablename__ = "account_settings"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    player: Mapped[str] = mapped_column(Text, default="{}")
    reader: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[int] = mapped_column(Integer, default=0)


class BookSpeed(Base):
    """The speed someone last listened to a book at, when Settings says to
    remember speed for each book."""

    __tablename__ = "book_speeds"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    speed: Mapped[float] = mapped_column(Float, default=1.0)
    updated_at: Mapped[int] = mapped_column(Integer, default=0)


class Connection(Base):
    """A key Bookend keeps for reaching Audiobookshelf or Kavita on
    everyone's behalf, pasted by an admin on the Connections page. The key
    never leaves the server: pages see only whether it works."""

    __tablename__ = "connections"

    # "abs_admin" (makes users, deletes accounts) or "kavita" (comics).
    kind: Mapped[str] = mapped_column(String(16), primary_key=True)
    key: Mapped[str] = mapped_column(Text)
    # For Navidrome: the address an admin typed, and the account's user name
    # (``key`` holds its password).
    url: Mapped[str | None] = mapped_column(String(500), nullable=True)
    username: Mapped[str | None] = mapped_column(String(128), nullable=True)
    saved_at: Mapped[int] = mapped_column(Integer, default=0)
    saved_by: Mapped[str] = mapped_column(String(128), default="")
    checked_at: Mapped[int] = mapped_column(Integer, default=0)
    ok: Mapped[bool] = mapped_column(Boolean, default=False)
    # The last check's result, in plain words.
    detail: Mapped[str] = mapped_column(String(300), default="")


class MatchBook(Base):
    """A book automatic matching couldn't finish on its own ("Needs a look"),
    or one an admin skipped with "None of these" so it isn't asked about
    again. Books that went well have no row here, only changes in History."""

    __tablename__ = "match_books"

    item_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    author: Mapped[str | None] = mapped_column(String(200), default=None)
    # "look" (waiting for an admin) or "skipped" (None of these).
    state: Mapped[str] = mapped_column(String(16), default="look", index=True)
    # What needs a look: "match" (which Audible book it is) or "chapters".
    kind: Mapped[str] = mapped_column(String(16), default="match")
    # Why, in plain words.
    reason: Mapped[str] = mapped_column(String(300), default="")
    # JSON: the book as it was, and Audible's best results or chapter list.
    detail: Mapped[str] = mapped_column(Text, default="{}")
    updated_at: Mapped[int] = mapped_column(Integer, default=0, index=True)
    skipped_by: Mapped[str | None] = mapped_column(String(128), default=None)


class MatchChange(Base):
    """One change matching made to a book in Audiobookshelf (details from
    Audible, or chapters), with what's needed to undo it."""

    __tablename__ = "match_changes"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    item_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    # "match" (details filled from Audible) or "chapters".
    kind: Mapped[str] = mapped_column(String(16))
    # Who: "" when it was automatic, else the admin's user name.
    by: Mapped[str] = mapped_column(String(128), default="")
    at: Mapped[int] = mapped_column(Integer, default=0, index=True)
    asin: Mapped[str | None] = mapped_column(String(16), default=None)
    score: Mapped[int | None] = mapped_column(Integer, default=None)
    summary: Mapped[str] = mapped_column(String(300), default="")
    # JSON: each field changed, as [before, after]; or the old chapters.
    undo: Mapped[str] = mapped_column(Text, default="{}")
    undone_at: Mapped[int | None] = mapped_column(Integer, default=None)
    undone_by: Mapped[str | None] = mapped_column(String(128), default=None)


class ComicProgress(Base):
    """Someone's place in a comic chapter (Kavita's key can't tell people
    apart, so Bookend keeps this). The names are kept so Home can show
    "Continue reading" without asking Kavita about each one."""

    __tablename__ = "comic_progress"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    chapter_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    series_id: Mapped[int] = mapped_column(Integer, index=True)
    series_name: Mapped[str] = mapped_column(String(300), default="")
    chapter_title: Mapped[str] = mapped_column(String(300), default="")
    page: Mapped[int] = mapped_column(Integer, default=0)  # 0-based, as Kavita counts
    pages: Mapped[int] = mapped_column(Integer, default=0)
    finished: Mapped[bool] = mapped_column(Boolean, default=False)
    updated_at: Mapped[int] = mapped_column(Integer, default=0, index=True)


class ComicSeriesDirection(Base):
    """The page order someone chose for one comic series: "ltr" or "rtl".
    It wins over their reader setting; with no row the setting decides."""

    __tablename__ = "comic_series_direction"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    series_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    direction: Mapped[str] = mapped_column(String(3))


class BookDescription(Base):
    """A description found for a book whose own is missing or is only a note
    about the file ("Uploaded by ..."), or that none was found. Only shown
    on the book page; Audiobookshelf isn't changed."""

    __tablename__ = "book_descriptions"

    item_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # The title it was looked up by: a book renamed later is looked up again.
    asked_title: Mapped[str] = mapped_column(String(500), default="")
    # None: nothing good enough was found (asked again after a week), or a
    # source didn't answer (source "failed", asked again after an hour).
    text: Mapped[str | None] = mapped_column(Text, default=None)
    # Where it's from: "Open Library" or "Audible".
    source: Mapped[str] = mapped_column(String(40), default="")
    checked_at: Mapped[int] = mapped_column(Integer, default=0)
    # How it was looked up (descriptions.METHOD); answers found another way are asked again.
    method: Mapped[str | None] = mapped_column(String(20), default=None)


class VersionChoice(Base):
    """Which copy of a book someone picked to read or listen to, when the
    library has the book more than once (services/versions.py). The book
    is named by its title and author key, not by any one copy's id."""

    __tablename__ = "version_choices"

    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True)
    book_key: Mapped[str] = mapped_column(String(300), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[int] = mapped_column(Integer, default=0)


class Report(Base):
    """Someone telling the admins a book's cover or details are wrong or
    missing. The title is kept as it was, so the list reads well even after
    the book is renamed or removed."""

    __tablename__ = "reports"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(64), index=True)
    title: Mapped[str] = mapped_column(String(300), default="")
    # missing_cover, wrong_cover, wrong_details or other (api/reports.py KINDS).
    kind: Mapped[str] = mapped_column(String(20))
    note: Mapped[str] = mapped_column(Text, default="")
    # open, fixed (an admin fixed it) or done (closed without a change).
    status: Mapped[str] = mapped_column(String(10), default="open", index=True)
    created_at: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[int] = mapped_column(Integer, default=0)


class PersonalCollection(Base):
    """Someone's own collection of books and comics, like a playlist: only
    they see it."""

    __tablename__ = "personal_collections"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[int] = mapped_column(Integer, default=0)


class PersonalCollectionItem(Base):
    """One book (an Audiobookshelf item) or comic series (Kavita) in a
    personal collection, in order."""

    __tablename__ = "personal_collection_items"

    collection_id: Mapped[int] = mapped_column(
        ForeignKey("personal_collections.id", ondelete="CASCADE"), primary_key=True
    )
    # "abs" or "kavita".
    source: Mapped[str] = mapped_column(String(10), primary_key=True)
    item_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, default=0)
    added_at: Mapped[int] = mapped_column(Integer, default=0)


class CollectionRule(Base):
    """An automatic collection: a rule an admin set (a series, an author,
    genres, tags, a Bindarr list or conditions) that Bookend keeps an
    Audiobookshelf collection in each library up to date with."""

    __tablename__ = "collection_rules"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    name: Mapped[str] = mapped_column(String(100), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    # series, author, genre, tag, list or smart (services/collections.py RULE_KINDS).
    kind: Mapped[str] = mapped_column(String(10))
    rule: Mapped[str] = mapped_column(Text, default="{}")  # JSON
    # JSON list of Audiobookshelf library ids, or empty for every book library.
    library_ids: Mapped[str] = mapped_column(Text, default="[]")
    # JSON {library id: Audiobookshelf collection id} of the collections it keeps.
    abs_ids: Mapped[str] = mapped_column(Text, default="{}")
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[int] = mapped_column(Integer, default=0)
    updated_at: Mapped[int] = mapped_column(Integer, default=0)
    last_run: Mapped[int] = mapped_column(Integer, default=0)
    last_count: Mapped[int] = mapped_column(Integer, default=0)
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class Picture(Base):
    """A picture someone put up as a cover for a book, a comic or a
    collection. Everyone who can see that thing can use it; who put it up
    is never shown. Its uploader or an admin can take it down."""

    __tablename__ = "pictures"

    id: Mapped[str] = mapped_column(String(32), primary_key=True)  # random, so it can't be guessed
    # What it's for: "abs:<item id>", "kavita:<series id>", "shared:<collection id>"
    # or "mine:<collection id>" (services/pictures.py).
    target: Mapped[str] = mapped_column(String(100), index=True)
    file: Mapped[str] = mapped_column(String(64))  # sha256 of the stored WebP
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    size: Mapped[int] = mapped_column(Integer, default=0)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True, index=True
    )
    created_at: Mapped[int] = mapped_column(Integer, default=0)


class PictureChoice(Base):
    """The picture someone chose for a book, comic or collection, which only
    they see; with no account, the picture an admin chose for everyone (a
    shared collection's artwork)."""

    __tablename__ = "picture_choices"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    account_id: Mapped[int | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), nullable=True, index=True
    )
    target: Mapped[str] = mapped_column(String(100), index=True)
    picture_id: Mapped[str] = mapped_column(ForeignKey("pictures.id", ondelete="CASCADE"))
    updated_at: Mapped[int] = mapped_column(Integer, default=0)


class EbookBookmark(Base):
    """A place someone marked in an ebook, with their note. Audiobook
    bookmarks live in Audiobookshelf (they sync with its own apps), but it
    keeps only a time for each, so ebook bookmarks are kept here."""

    __tablename__ = "ebook_bookmarks"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    item_id: Mapped[str] = mapped_column(String(64), index=True)
    location: Mapped[str] = mapped_column(String(4000))  # the reader's place marker (an EPUB CFI)
    fraction: Mapped[float] = mapped_column(Float, default=0.0)  # how far through, 0 to 1
    label: Mapped[str] = mapped_column(String(300), default="")  # the chapter it's in
    note: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[int] = mapped_column(Integer, default=0)  # ms
    updated_at: Mapped[int] = mapped_column(Integer, default=0)


class TitleRating(Base):
    """What Bookend knows about one title's age rating (services/ratings.py):
    what outside sources said about it (Kavita's age rating, Open Library's
    subjects, Google Books' maturity), and the rating an admin set by hand,
    which wins. What Audiobookshelf and Navidrome say is read fresh each
    time and not kept here."""

    __tablename__ = "title_ratings"

    # "book" (an Audiobookshelf item), "comic" (a Kavita series) or "music"
    # (a Navidrome album).
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    ref: Mapped[str] = mapped_column(String(64), primary_key=True)
    title: Mapped[str] = mapped_column(String(500), default="")
    # What the sources said, as JSON: {"kavita": 8, "openlibrary": [...], "google": "MATURE"}.
    sources: Mapped[str] = mapped_column(Text, default="{}")
    # Set by hand on the Ratings page: "kids", "teen" or "adult".
    manual: Mapped[str | None] = mapped_column(String(8), default=None)
    manual_by: Mapped[str | None] = mapped_column(String(128), default=None)
    manual_at: Mapped[int] = mapped_column(Integer, default=0)
    # When the outside sources were last asked (0: not yet), and whether that went wrong.
    looked_at: Mapped[int] = mapped_column(Integer, default=0)
    look_failed: Mapped[bool] = mapped_column(Boolean, default=False)


class ImportRun(Base):
    """One move-over from another app (services/booklore.py): what came
    across, what didn't and why (shown and saved as a list), and what it
    replaced, so it can be undone."""

    __tablename__ = "import_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    account_id: Mapped[int] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"), index=True)
    source: Mapped[str] = mapped_column(String(20))  # "booklore"
    created_at: Mapped[int] = mapped_column(Integer, default=0)  # ms
    undone_at: Mapped[int] = mapped_column(Integer, default=0)  # ms (0: not undone)
    # JSON: the counts shown afterwards ({"books": 12, "finished": 3, ...}).
    summary: Mapped[str] = mapped_column(Text, default="{}")
    # JSON: what didn't come across, one {"title", "author", "what", "why"} each.
    left: Mapped[str] = mapped_column(Text, default="[]")
    # JSON: what Undo puts back (places as they were, collections and bookmarks it added).
    undo: Mapped[str] = mapped_column(Text, default="{}")
