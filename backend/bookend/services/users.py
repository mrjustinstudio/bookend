"""The Users page and "Delete my account": people are Audiobookshelf users,
managed with the Audiobookshelf admin key from the Connections page.

Bookend never passes on what ABS sends about a user beyond the few fields
below. In particular each user's old never-expiring ABS key stays here.
"""

from __future__ import annotations

import logging
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ..config import settings
from ..models import Account, SignIn
from ..words import keep, tr
from . import connections, limits
from .abs import AbsAuthError, AbsBusyError, AbsClient, AbsError
from .limits import KINDS

log = logging.getLogger(__name__)

# ABS's plain-text answers, in Bookend's words.
ABS_WORDS = {
    "Username already taken": keep("That user name is taken."),
    "Invalid account type": keep("That kind of account doesn't exist."),
    "Username and password are required": keep("A user name and a password are needed."),
}


class UserProblem(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


def admin_client(db: Session, transport: Any = None) -> AbsClient:
    """ABS, as the admin whose key is on the Connections page."""
    key = connections.key_for(db, connections.ABS_ADMIN)
    return AbsClient(settings.abs_url, access_token=key, transport=transport)


def _problem(e: AbsError, *, about: str = "") -> UserProblem:
    if e.status == 401:
        return UserProblem(
            tr("Audiobookshelf turned down the admin key. An admin can check it under Admin, Connections."),
            502,
        )
    if e.status == 403:
        return UserProblem(tr(ROOT_ONLY), 403)
    if e.status == 404:
        return UserProblem(tr("That person isn't in Audiobookshelf."), 404)
    if e.status == 400 and e.body:
        said = e.body.strip()
        return UserProblem(
            tr(ABS_WORDS[said]) if said in ABS_WORDS else tr("Audiobookshelf said: {said}", said=said), 400
        )
    return UserProblem(str(e), 502)


def user_out(u: dict, account: Account | None) -> dict:
    perms = u.get("permissions") or {}
    all_libraries = bool(perms.get("accessAllLibraries", True))
    kind = str(u.get("type") or "user")
    kinds = account.allowed_kinds if account else default_kinds(kind)
    return {
        "id": str(u.get("id") or ""),
        "username": str(u.get("username") or ""),
        "type": kind,
        "is_active": bool(u.get("isActive", True)),
        "can_download": bool(perms.get("download", False)),
        "libraries": None if all_libraries else [str(x) for x in u.get("librariesAccessible") or []],
        # What an admin lets them see (a kind whose server isn't connected is
        # still hidden from them).
        "kinds": kinds,
        "comics": "comics" in kinds,
        # The highest age rating they see ("adult": no limit).
        "max_rating": (account.max_rating if account else None) or "adult",
        "last_seen": u.get("lastSeen"),
        "uses_bookend": bool(account and account.last_login_at),
    }


def _accounts(db: Session) -> dict[str, Account]:
    return {a.abs_user_id: a for a in db.scalars(select(Account))}


def list_users(db: Session, transport: Any = None) -> dict:
    try:
        with admin_client(db, transport) as abs_:
            users = (abs_.get("/api/users") or {}).get("users") or []
            libraries = (abs_.get("/api/libraries") or {}).get("libraries") or []
    except AbsError as e:
        raise _problem(e) from None
    accounts = _accounts(db)
    order = {"root": 0, "admin": 1, "user": 2, "guest": 3}
    people = [user_out(u, accounts.get(str(u.get("id")))) for u in users]
    people.sort(key=lambda p: (order.get(p["type"], 9), p["username"].lower()))
    ready = limits.ready_kinds(db)
    if not any(lib.get("mediaType") == "podcast" for lib in libraries):
        ready.discard("podcasts")
    return {
        "users": people,
        # The kinds whose app is connected (the others show to nobody yet;
        # podcasts need a podcast library in Audiobookshelf).
        "connected": [k for k in KINDS if k in ready],
        "libraries": [
            {"id": lib["id"], "name": lib.get("name") or "", "kind": lib.get("mediaType")}
            for lib in libraries
        ],
    }


def _permissions(can_download: bool | None, libraries: list[str] | None, *, change_libraries: bool) -> dict:
    """ABS's permissions object. ABS applies a library list only when it
    comes with this object, so a change of libraries always sends it."""
    body: dict[str, Any] = {}
    if can_download is not None:
        body["download"] = can_download
    if change_libraries:
        body["accessAllLibraries"] = libraries is None
    return body


def default_kinds(kind: str) -> list[str]:
    """What someone sees before an admin chooses: everything for admins;
    audiobooks, ebooks and podcasts for everyone else."""
    return list(KINDS) if kind in ("root", "admin") else ["audiobooks", "ebooks", "podcasts"]


def _remember_comics(
    db: Session,
    user: dict,
    comics: bool | None,
    kinds: list[str] | None = None,
    max_rating: str | None = None,
) -> Account:
    """Bookend's own row for this person, made now if they haven't signed in
    yet, so what they see is there when they do."""
    account = db.scalar(select(Account).where(Account.abs_user_id == user["id"]))
    if account is None:
        account = Account(
            abs_user_id=user["id"], username=user["username"], abs_type=user.get("type") or "user"
        )
        db.add(account)
    if kinds is not None:
        account.audiobooks = "audiobooks" in kinds
        account.ebooks = "ebooks" in kinds
        account.podcasts = "podcasts" in kinds
        account.comics = "comics" in kinds
        account.music = "music" in kinds
    elif comics is not None:
        account.comics = comics
    if max_rating is not None:
        account.max_rating = None if max_rating == "adult" else max_rating
    account.can_download = bool((user.get("permissions") or {}).get("download", account.can_download))
    account.abs_type = user.get("type") or account.abs_type
    db.commit()
    return account


def add_user(
    db: Session,
    *,
    username: str,
    password: str,
    kind: str,
    can_download: bool,
    libraries: list[str] | None,
    comics: bool,
    kinds: list[str] | None = None,
    max_rating: str | None = None,
    by: str,
    transport: Any = None,
) -> dict:
    body = {
        "username": username,
        "password": password,
        "type": kind,
        "isActive": True,  # ABS makes accounts turned off unless told
        "permissions": _permissions(can_download, libraries, change_libraries=True),
        "librariesAccessible": libraries or [],
    }
    try:
        with admin_client(db, transport) as abs_:
            user = (abs_.post("/api/users", body) or {}).get("user") or {}
    except AbsError as e:
        raise _problem(e) from None
    account = _remember_comics(db, user, comics, kinds, max_rating)
    log.info("User %s (%s) added by %s", username, kind, by)
    return user_out(user, account)


ROOT_ONLY = keep("Only the root user can change the root account.")


def _guard_root(abs_: AbsClient, user_id: str, by_type: str) -> dict:
    """The person being changed, as ABS has them. The Users page acts with the
    pasted admin key, which may be root's own; ABS would let that key change
    root, so Bookend keeps root to root, as ABS does for its own admins."""
    target = abs_.get(f"/api/users/{user_id}") or {}
    if target.get("type") == "root" and by_type != "root":
        raise UserProblem(tr(ROOT_ONLY), 403)
    return target


def change_user(
    db: Session, user_id: str, change: dict, *, by: str, by_type: str = "root", transport: Any = None
) -> dict:
    body: dict[str, Any] = {}
    if change.get("password"):
        body["password"] = change["password"]
    if change.get("type"):
        body["type"] = change["type"]
    if change.get("is_active") is not None:
        body["isActive"] = change["is_active"]
    libraries_change = "libraries" in change
    perms = _permissions(
        change.get("can_download"), change.get("libraries"), change_libraries=libraries_change
    )
    if perms:
        body["permissions"] = perms
        if libraries_change:
            body["librariesAccessible"] = change.get("libraries") or []
    try:
        with admin_client(db, transport) as abs_:
            user = _guard_root(abs_, user_id, by_type)
            if body:
                user = (abs_.patch(f"/api/users/{user_id}", body) or {}).get("user") or {}
    except AbsError as e:
        raise _problem(e) from None
    account = _remember_comics(db, user, change.get("comics"), change.get("kinds"), change.get("max_rating"))
    if change.get("password") or change.get("is_active") is False:
        # Their Bookend sign-ins hold ABS keys ABS just ended (or will refuse).
        db.execute(delete(SignIn).where(SignIn.account_id == account.id))
        db.commit()
    what = ", ".join(
        k for k in ("password", "type", "is_active", "can_download", "libraries", "comics") if k in change
    )
    log.info("User %s changed by %s (%s)", user.get("username"), by, what or "nothing")
    return user_out(user, account)


def remove_user(db: Session, user_id: str, *, by: str, by_type: str = "root", transport: Any = None) -> None:
    try:
        with admin_client(db, transport) as abs_:
            if _guard_root(abs_, user_id, by_type).get("type") == "root":
                raise UserProblem(tr("The root account can't be removed."), 403)
            abs_.delete(f"/api/users/{user_id}")
    except AbsError as e:
        if e.status == 400:
            raise UserProblem(
                tr(
                    "That's the account behind the Audiobookshelf admin key, so Bookend can't remove it. "
                    "Another admin can, in Audiobookshelf."
                )
            ) from None
        if e.status == 403:
            raise UserProblem(tr("The root account can't be removed."), 403) from None
        raise _problem(e) from None
    account = db.scalar(select(Account).where(Account.abs_user_id == user_id))
    if account is not None:
        db.delete(account)  # with their sign-ins, settings and comic places
        db.commit()
    log.info("User %s removed by %s", user_id, by)


def delete_own_account(
    db: Session, account: Account, password: str, *, ip: str, transport: Any = None
) -> None:
    """Remove someone's Audiobookshelf account (and with it their progress)
    and everything Bookend keeps for them, after checking their password."""
    if account.abs_type == "root":
        raise UserProblem(tr("The root account can't be deleted: it owns the Audiobookshelf server."), 403)
    try:
        with AbsClient(settings.abs_url, client_ip=ip, transport=transport) as abs_:
            check = abs_.login(account.username, password)
            if check.refresh_token:
                abs_.logout(check.refresh_token)
    except AbsAuthError:
        raise UserProblem(tr("That password isn't right."), 400) from None
    except AbsBusyError as e:
        raise UserProblem(str(e), 429) from None
    except AbsError as e:
        raise UserProblem(str(e), 502) from None
    try:
        with admin_client(db, transport) as abs_:
            abs_.delete(f"/api/users/{account.abs_user_id}")
    except connections.NotConnected:
        raise UserProblem(
            tr(
                "Bookend can't delete accounts until an admin adds the Audiobookshelf admin key "
                "under Admin, Connections."
            ),
            503,
        ) from None
    except AbsError as e:
        if e.status == 400:
            raise UserProblem(
                tr(
                    "Your account is the one behind Bookend's Audiobookshelf admin key, so it can't delete "
                    "itself. Another admin can remove it."
                ),
            ) from None
        raise _problem(e) from None
    log.info("%s deleted their own account", account.username)
    db.delete(account)
    db.commit()
