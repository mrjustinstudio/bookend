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
    # Their Send-to-Kindle address (name@kindle.com), saved on My account.
    kindle_email: Mapped[str | None] = mapped_column(String(255), default=None)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=None)

    @property
    def is_admin(self) -> bool:
        return self.abs_type in ABS_ADMIN_TYPES

    @property
    def sees_comics(self) -> bool:
        return self.is_admin if self.comics is None else self.comics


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
