"""My connections: each person connects their own HKTVmall account and decides whom they share it with.

People authenticate through OIDC (signin-window's ``BrowserAuth``); the administrator-owned ``person_id`` claim
selects their record, created on first contact. Only the owner connects, reconnects, disconnects or shares a
connection. A recipient chooses or leaves shared access and independently manages their own slot (docs/PERMISSIONS.md).
"""

from __future__ import annotations

import html
import logging
import os
from urllib.parse import parse_qs, urlsplit

from signin_window.client import LoginClient
from signin_window.connections import badge, disconnect_confirmation
from signin_window.connections import page as connection_page
from signin_window.oidc import BrowserAuth, OIDCConfig
from signin_window.page import NO_RETRY, PageText
from signin_window.relay import AttemptContext, LinkLimited, LinkSpec, Relay
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Route

from .accounts import _tag, mask_email
from .config import ConfigError
from .connections_state import GenerationAdvanced
from .errors import HktvError
from .ui import renderer_options

log = logging.getLogger(__name__)

DEFAULT_NAME = "Your account"  # signin-window's stand-in when the provider sends no name
INCOMPLETE = "<h1>Sign-in did not complete</h1><p>Return to Connections to start a new sign-in.</p>"


class _PreviousCompleted(Exception):
    """Raised inside ``on_commit`` when a prior link finished after ``_snapshot_links``."""


def configured_auth(settings, env=None, *, on_sign_in=None, on_group_refused=None):
    env = os.environ if env is None else env
    try:
        claim = None if settings.subject_mode else env.get("HKTVMALL_CONNECTIONS_ACCOUNT_CLAIM", "person_id")
        return BrowserAuth(
            OIDCConfig(
                env["HKTVMALL_CONNECTIONS_ISSUER"].rstrip("/"),
                env["HKTVMALL_CONNECTIONS_CLIENT_ID"],
                settings.public_url,
                settings.state_dir / "browser-sessions",
                cookie_name="__Host-hktvmall-connections",
                required_group=env.get("HKTVMALL_CONNECTIONS_GROUP", "mcp-hktvmall"),
                claim_names=() if claim is None else (claim,),
            ),
            on_sign_in=on_sign_in,
            on_group_refused=on_group_refused,
            home="/",
            **renderer_options(BrowserAuth),
        ), claim
    except (ValueError, KeyError, OSError):
        raise ConfigError("Configure connection OIDC before enabling browser sign-in") from None


class Connections:
    def __init__(self, accounts, *, auth=None, claim="person_id", client=None):
        self.accounts, self.settings = accounts, accounts.settings
        if not accounts.people or self.settings.session_key is None:
            raise ConfigError("My connections needs people mode and a session key")
        if auth is None:
            auth, claim = configured_auth(
                self.settings,
                on_sign_in=self.on_sign_in if accounts.subject_mode else None,
                on_group_refused=self.on_group_refused if accounts.subject_mode else None,
            )
        elif accounts.subject_mode:
            claim = None
            if getattr(auth, "on_sign_in", None) is None:
                auth.on_sign_in = self.on_sign_in
            if getattr(auth, "on_group_refused", None) is None:
                auth.on_group_refused = self.on_group_refused
        self.auth, self.claim = auth, claim
        if auth.config.public_url != self.settings.public_url:
            raise ConfigError("Connection authentication must use the fixed application address")
        if (
            accounts.subject_mode
            and self.settings.trusted_issuers
            and auth.config.issuer not in self.settings.trusted_issuers
        ):
            raise ConfigError("Connection authentication issuer is not in HKTVMALL_TRUSTED_ISSUERS")
        self.prefix = urlsplit(self.settings.public_url).path.rstrip("/")
        self.home = self.prefix + "/"
        self.path = self.prefix + "/connections/"
        self.client = client or LoginClient(self.settings.login_url, self.settings.login_token)
        self._pending_close: dict[str, list] = {}
        self._known_links: dict[str, dict[str, object]] = {}
        self.relay = Relay(
            self.client,
            self.settings.public_url + "/connect",
            authorize=self.authorize,
            on_signed_in=self.adopt,
            on_ended=self.ended,
            before_start=self.before_start,
            text=PageText(
                service="HKTVmall",
                title="Connect your HKTVmall account",
                reconnect=True,
                # Every link is bound to the signed-in person who just pressed Connect (authorize refuses anyone
                # else), so the window opens at once without the intro.
                auto_start=True,
                return_url=self.home,
                notice="Use your password or email code — device passkeys aren't available in this remote window.",
                intro_html="Sign in to your own HKTVmall account.",
                no_retry=(*NO_RETRY, "verifying", "reconnect_incomplete"),
                **renderer_options(PageText),
            ).with_outcomes(
                verifying="<h1>Verifying cart access</h1><p>Return to Connections to see when your cart is ready.</p>",
                cancelled=INCOMPLETE,
                expired=INCOMPLETE,
                reconnect_incomplete=INCOMPLETE,
                wrong_account="<h1>Different account</h1><p>Nothing was changed. Sign in to the HKTVmall account "
                "already connected here; an account another person connected cannot be connected again.</p>",
            ),
        )
        self.app = auth.middleware(
            Starlette(
                routes=[
                    Route("/", self.index),
                    Route("/connections", self.redirect_home),
                    Route("/connections/", self.redirect_home),
                    Route("/connections/status", self.status_route),
                    Route("/connections/start", self.start, methods=["POST"]),
                    Route("/connections/disconnect", self.disconnect, methods=["POST"]),
                    Route("/connections/share", self.share, methods=["POST"]),
                    Route("/connections/unshare", self.unshare, methods=["POST"]),
                    Route("/connections/leave", self.leave, methods=["POST"]),
                    Route("/connections/select", self.select, methods=["POST"]),
                    *auth.routes(),
                    *self.relay.routes("/connect"),
                ]
            )
        )

    # -- who is asking ---------------------------------------------------------------------------

    def on_sign_in(self, identity):
        """Resolve and (re)admit a verified OIDC callback in subject mode."""
        if not self.accounts.subject_mode or not isinstance(identity, dict):
            return
        if identity.get("issuer") != self.auth.config.issuer:
            return
        name = identity.get("name")
        label = None if name == DEFAULT_NAME else name
        person = self.accounts.resolve_subject(identity, readmit=True, label=label)
        if label:
            self.accounts.note_name(person, label)

    def on_group_refused(self, identity):
        """Disable a known subject on a verified lost-group callback without allocating."""
        if not self.accounts.subject_mode or not isinstance(identity, dict):
            return
        if identity.get("issuer") != self.auth.config.issuer:
            return
        self.accounts.group_refused(identity)

    def account(self, request):
        """The signed-in person, when their record's owner binding (pinned on their first action) matches."""
        identity = self.auth.identity(request)
        if identity is None:
            return None
        try:
            if self.accounts.subject_mode:
                if identity.get("issuer") != self.auth.config.issuer:
                    return None
                person = self.accounts.lookup_subject(identity)
                if person is None:
                    return None
                control = self.accounts.control(person)
            else:
                person = identity["claims"].get(self.claim)
                control = self.accounts.person(person)
            if not control.owner_matches(identity):
                return None
            if identity.get("name") != DEFAULT_NAME:
                self.accounts.note_name(person, identity.get("name"))
            return person
        except HktvError:
            return None

    # -- the sign-in window ----------------------------------------------------------------------

    def _cancel_and_check(self, link) -> tuple[bool, bool]:
        if link.state != "saving":
            link.closed = True
        self.relay.cancel(link)
        with link.lock:
            still_open = link.window_id is not None or link.closing or link.state in ("starting", "waiting", "saving")
            completed = link.state in ("verifying", "connected")
            return still_open, completed

    def _snapshot_links(self, person) -> tuple[list, set[str]]:
        """Return known/active/retired links and IDs already idle+completed before this request."""
        snap = self.relay.snapshot(person)
        seen = {}
        known = self._known_links.get(person)
        if known:
            for link_id, link in list(known.items()):
                if link.key == person:
                    seen[link_id] = link
        live_ids = {link.id for link in snap.links}
        for link in snap.links:
            seen[link.id] = link
        already_completed: set[str] = set()
        for link_id, link in list(seen.items()):
            if link.lock.acquire(blocking=False):
                try:
                    still_open = (
                        link.window_id is not None or link.closing or link.state in ("starting", "waiting", "saving")
                    )
                    if not still_open and link.state in ("verifying", "connected"):
                        already_completed.add(link_id)
                finally:
                    link.lock.release()
                if known and link_id not in live_ids and not still_open:
                    known.pop(link_id, None)
        return list(seen.values()), already_completed

    async def authorize(self, request, link, operation):
        person = self.account(request)
        if person is None or link.context is None or link.context.owner != person:
            return False
        if link.closed or self.relay.is_draining(person):
            return False
        control = self.accounts.control(person)
        try:
            control.require_active(link.context.target)
        except HktvError:
            return False
        if operation == "start":
            control.bind(self.auth.identity(request))
        return True

    def before_start(self, link):
        try:
            self.accounts.control(link.key).require_active(link.context.target)
        except HktvError:
            return "expired"
        return None

    def adopt(self, link, result):
        try:
            self.accounts.adopt_owned(
                link.key, link.context.target, result["email"], result["cookies"], result["user_agent"]
            )
        except HktvError as exc:
            return "wrong_account" if exc.code == "account_mismatch" else "failed"
        except (KeyError, TypeError, ValueError, OSError):
            return "failed"
        return "verifying"

    @staticmethod
    def ended(link, result):
        state = result.get("state")
        return "reconnect_incomplete" if state == "expired" else state

    # -- state -----------------------------------------------------------------------------------

    def status(self, person):
        """The person's own connection, based on the sign-in attempt and the current generation's cart check."""
        control = self.accounts.control(person).read()
        if control["state"] != "active":
            return {"state": control["state"]}
        snap = self.relay.snapshot(person)
        matching = [link for link in snap.active if link.context and link.context.target == control["epoch"]]
        pending = (
            []
            if snap.draining
            else [
                link
                for link in matching
                if not link.closed and link.state in ("ready", "starting", "waiting", "saving")
            ]
        )
        if pending:
            link = pending[-1]
            saving = link.state == "saving"
            layout = getattr(link, "layout", "")
            return {"state": "saving" if saving else "connecting", "url": link.url, "layout": layout}
        try:
            session = self.accounts.get(person).session
            state = session.status()
            generation = state["generation"]
            source = state["session_source"]["state"]
            cart_ok = session.cart_check(generation)
            self.accounts.control(person).require_active(control["epoch"])
        except HktvError:
            return {"state": "check_needed"}
        email = self.accounts.email(person)
        ended = next(
            (link for link in matching if not link.closed and link.state in ("cancelled", "reconnect_incomplete")),
            None,
        )
        if ended is not None or (source == "ready" and generation < control["generation"]):
            connection = "reconnect_incomplete"
        elif state["state"] == "dead" or source == "missing":
            connection = "sign_in_needed"
        elif source == "invalid" or cart_ok is False:
            connection = "check_needed"
        elif state["signed_in"] and cart_ok is True:
            connection = "connected"
        else:
            connection = "verifying"
        return {"state": connection, "account": mask_email(email) if email else None}

    def view(self, person):
        """The selected connection; management of the owned connection is independent."""
        own = self.accounts.owns(person)
        selected = self.accounts.control(person).read()["selection"]
        if selected is None:
            return {"role": "none", "state": "selection_needed"}
        owner = selected["account"]
        if owner != person:
            grant = self.accounts.control(owner).read()["shares"].get(person)
            if grant is None or grant["revision"] != selected["grant"]:
                return {"role": "member", "owner": owner, "state": "access_removed"}
            state = {k: v for k, v in self.status(owner).items() if k == "state"}  # never the owner's sign-in link
            return {"role": "member", "owner": owner, **state}
        return {"role": "owner" if own else "none", **self.status(person)}

    def candidates(self, person):
        """Everyone else on the roster and whether this owner can share with them."""
        shared = set(self.accounts.control(person).read().get("shared_with", []))
        out = []
        # Existing grants must remain revocable even if the recipient's control record is lost.
        for other in sorted(set(self.accounts.known()) | shared):
            if other == person:
                continue
            entry = {"person": other, "name": self.accounts.name(other), "shared": other in shared}
            out.append(entry)
        return out

    # -- forms -----------------------------------------------------------------------------------

    @staticmethod
    def _initial(text: str) -> str:
        for ch in text.strip():
            if ch.isalnum():
                return ch.upper()
        return "?"

    def notice_page(self, heading, message, *, badge_text, tone="warn", status_code=409, request=None):
        body = (
            f'<article><div class="card-head"><h2>{html.escape(heading)}</h2>'
            + badge(badge_text, tone)
            + f'</div><div class="callout {tone}" role="alert"><p>{html.escape(message)}</p></div>'
            + f'<div class="actions"><a class="button" href="{html.escape(self.home, quote=True)}">'
            + "Back to HKTVmall</a></div></article>"
        )
        return self.page(body, request=request, status_code=status_code)

    def changed(self, exc=None, *, request=None):
        message = {
            "account_changed": "The account choice or sharing access changed in another window. Refresh and try again.",
            "shared_access_removed": "This sharing offer was removed or changed. Choose an available account.",
        }.get(exc.code if exc else None, "This connection changed or could not complete the action.")
        return self.notice_page(
            "Connection changed",
            message,
            badge_text="Refresh needed",
            tone="warn",
            status_code=409,
            request=request,
        )

    def form(self, action, label, *, control=None, person=None, kind="", extra=None, form_id=None):
        control = control or {}
        hidden = "".join(
            f'<input type="hidden" name="{name}" value="{html.escape(str(value), quote=True)}">'
            for name, value in (("epoch", control.get("epoch", "")), ("state", control.get("state", "")))
        )
        if person is not None:
            hidden += f'<input type="hidden" name="person" value="{html.escape(person, quote=True)}">'
        hidden += "".join(
            f'<input type="hidden" name="{name}" value="{html.escape(str(value), quote=True)}">'
            for name, value in (extra or {}).items()
        )
        if action == "disconnect" and not kind:
            kind = "danger"
        button_class = f' class="{html.escape(kind, quote=True)}"' if kind else ""
        return (
            f'<form method="post" action="{self.path}{action}"'
            + (f' id="{html.escape(form_id, quote=True)}"' if form_id else "")
            + f">{hidden}"
            + f"<button{button_class}>{html.escape(label)}</button></form>"
        )

    @staticmethod
    async def intent(request, *, person=False, extra=(), optional=()):
        raw = b""
        async for chunk in request.stream():
            raw += chunk
            if len(raw) > 4096:
                raise HktvError("connection_disconnected")
        expected = {"epoch", "state", "person"} if person else {"epoch", "state"}
        expected.update(extra)
        try:
            fields = parse_qs(raw.decode(), keep_blank_values=True, max_num_fields=8)
            if not expected <= set(fields) <= expected | set(optional) or any(
                len(value) != 1 or not value[0] for value in fields.values()
            ):
                raise ValueError
            values = [fields[name][0] for name in ("epoch", "state", "person") if name in expected]
            values += [fields[name][0] for name in extra]
            values += [fields[name][0] if name in fields else None for name in optional]
            return tuple(values)
        except (ValueError, UnicodeError):
            raise HktvError("connection_disconnected") from None

    # -- pages -----------------------------------------------------------------------------------

    def page(self, body, *, request=None, intro="", headers=None, status_code=200, refresh=False):
        suite = self.auth.suite(request) if request is not None else None
        return HTMLResponse(
            connection_page(
                "HKTVmall",
                body,
                intro=intro,
                refresh=refresh,
                login_url=self.path + "login",
                suite=suite,
                **renderer_options(connection_page),
            ),
            headers={"Cache-Control": "no-store", **(headers or {})},
            status_code=status_code,
        )

    async def redirect_home(self, _request):
        return RedirectResponse(self.home, status_code=308, headers={"Cache-Control": "no-store"})

    async def index(self, request):
        identity = self.auth.identity(request)
        if identity is None:
            return RedirectResponse(self.path + "login", status_code=303)
        person = self.account(request)
        if person is None:
            return self.page(
                '<article><div class="card-head"><h2>Cannot manage this connection</h2>'
                + badge("Access refused", "bad")
                + '</div><div class="callout bad" role="alert"><p>'
                "This sign-in cannot manage this HKTVmall connection. "
                "Sign in with another account, or ask your administrator to check access.</p></div>"
                '<div class="actions">' + self.form("logout", "Sign out", kind="secondary") + "</div></article>",
            )
        body = ""
        view, own = {}, {}
        try:
            view = self.view(person)
            body += self.selection_body(person, view)
        except HktvError:
            body += self.unavailable("The selected account")
        try:
            own = {"role": "owner" if self.accounts.owns(person) else "none", **self.status(person)}
            body += self.owner_body(person, own)
        except HktvError:
            body += self.unavailable("Your own connection")
        try:
            body += self.offers_body(person)
        except HktvError:
            body += self.unavailable("Shared account choices")
        try:
            body += (
                self.sharing_body(person, self.accounts.control(person).read())
                if self.accounts.owns(person)
                else self.sharing_help()
            )
        except HktvError:
            body += self.unavailable("Sharing management")
        refresh = any(v.get("state") in ("connecting", "saving", "verifying", "disconnecting") for v in (view, own))
        body += (
            '<div class="callout info"><p>'
            "Connecting HKTVmall does not give an assistant permission to use it. "
            "Signing out keeps your saved connections.</p></div>"
            '<div class="actions"><span class="muted">Signed in as '
            + html.escape(identity["name"])
            + "</span>"
            + self.form("logout", "Sign out", kind="quiet")
            + "</div>"
        )
        return self.page(
            body,
            request=request,
            intro="Choose which basket your assistant uses. Switching never moves or changes basket items.",
            refresh=refresh,
        )

    @staticmethod
    def unavailable(section):
        return (
            '<div class="callout bad" role="alert"><p>'
            f"{html.escape(section)} cannot be shown: a connection record needs the administrator’s attention. "
            "Other available account controls can still be used.</p></div>"
        )

    def selection_body(self, person, view):
        state = view["state"]
        actions = []
        if state == "selection_needed":
            pill = badge("Choose an account", "warn")
            headline = "No account selected"
            detail = "Choose your own account or a shared account below to continue."
        elif view["role"] == "member":
            owner = view["owner"]
            name = self.accounts.name(owner)
            escaped = html.escape(name)
            headline = f"{escaped}’s HKTVmall account"
            owner_control = None
            grant = None
            if state != "access_removed":
                try:
                    owner_control = self.accounts.control(owner).read()
                    grant = owner_control["shares"].get(person)
                except HktvError:
                    owner_control = None
            history_note = ", read order history" if grant and grant.get("order_history") else ""
            pill_info, detail = {
                "access_removed": (
                    ("Access removed", "bad"),
                    f"Access to {escaped}’s account was removed or changed. Choose an available account below.",
                ),
                "connected": (
                    ("In use", "ok"),
                    f"Shared with you · read and change the basket{history_note}.",
                ),
                "connecting": (
                    ("Connecting…", "info"),
                    f"{escaped} is reconnecting HKTVmall. Your assistant is waiting for this account.",
                ),
                "saving": (
                    ("Saving…", "info"),
                    f"{escaped} is saving their HKTVmall connection. Your assistant is waiting for this account.",
                ),
                "verifying": (
                    ("Checking…", "info"),
                    f"Verifying cart access for {escaped}’s HKTVmall account.",
                ),
                "check_needed": (
                    ("Check needed", "warn"),
                    f"Cart access for {escaped}’s HKTVmall account could not be verified.",
                ),
            }.get(
                state,
                (
                    ("Sign-in needed", "warn"),
                    f"{escaped} needs to reconnect HKTVmall. Ask them to open Connections and reconnect.",
                ),
            )
            pill = badge(*pill_info)
            if self.accounts.owns(person):
                actions.append(self.choice_form(person, person, None, "Use my own account", kind=""))
            if owner_control is not None and grant is not None:
                actions.append(
                    self.form(
                        "leave",
                        "Leave shared account",
                        control=owner_control,
                        person=owner,
                        kind="secondary",
                        extra={"grant": grant["revision"]},
                    )
                )
        elif view["role"] == "none":
            pill = badge("Not connected", "warn")
            headline = "No HKTVmall account connected yet"
            detail = "Connect your own HKTVmall account or choose a shared account below."
        else:
            account = view.get("account")
            headline = "My HKTVmall account" + (f" · {html.escape(account)}" if account else "")
            layout = view.get("layout", "")
            view_note = " (mobile view)" if layout == "phone" else " (desktop view)" if layout == "desktop" else ""
            pill_info, detail = {
                "connected": (("Connected", "ok"), "Your assistant uses your basket and order history."),
                "connecting": (
                    ("Connecting…", "info"),
                    f"Sign-in in progress{view_note} for your selected HKTVmall account.",
                ),
                "saving": (
                    ("Saving…", "info"),
                    "Saving connection for your selected HKTVmall account.",
                ),
                "verifying": (
                    ("Checking…", "info"),
                    "Verifying cart access for your selected HKTVmall account.",
                ),
                "check_needed": (
                    ("Check needed", "warn"),
                    "Your HKTVmall account is selected, but cart access could not be verified.",
                ),
                "reconnect_incomplete": (
                    ("Sign-in needed", "warn"),
                    "Sign-in did not complete. Reconnect below to continue.",
                ),
                "disconnecting": (
                    ("Disconnecting…", "warn"),
                    "Access stopped. Finish disconnecting below.",
                ),
                "disconnected": (
                    ("Disconnected", "neutral"),
                    "Your HKTVmall account is disconnected. Reconnect below to use it again.",
                ),
            }.get(
                state,
                (("Sign-in needed", "warn"), "Your HKTVmall account is selected. Reconnect below to continue."),
            )
            pill = badge(*pill_info)
        action_html = '<div class="actions">' + "".join(actions) + "</div>" if actions else ""
        return (
            '<section class="panel hero" aria-labelledby="selected-heading">'
            f'<div class="card-head"><h2 id="selected-heading">Your assistant’s basket</h2>{pill}</div>'
            f"<p><b>{headline}</b></p>"
            f'<p class="muted">{detail}</p>'
            f"{action_html}</section>"
        )

    def choice_form(self, person, owner, grant, label, *, kind="secondary"):
        control = self.accounts.control(person).read()
        return self.form(
            "select",
            label,
            control=control,
            person=owner,
            kind=kind,
            extra={"selection_revision": control["selection_revision"], "grant": grant or "own"},
        )

    def owner_body(self, person, view):
        control = self.accounts.control(person).read()
        state = view["state"]
        selected = control["selection"] == {"account": person, "grant": None}
        layout = view.get("layout", "")
        view_note = " (mobile view)" if layout == "phone" else " (desktop view)" if layout == "desktop" else ""
        pill_text, pill_tone = {
            "connected": ("Connected", "ok"),
            "sign_in_needed": ("Sign-in needed", "warn") if view["role"] == "owner" else ("Not connected", "neutral"),
            "check_needed": ("Check needed", "warn"),
            "connecting": ("Connecting…", "info"),
            "saving": ("Saving…", "info"),
            "verifying": ("Checking…", "info"),
            "reconnect_incomplete": ("Sign-in needed", "warn"),
            "disconnecting": ("Disconnecting…", "warn"),
            "disconnected": ("Disconnected", "neutral"),
        }[state]
        parts = [
            '<article aria-labelledby="my-account-heading">',
            f'<div class="card-head"><h2 id="my-account-heading">My account</h2>{badge(pill_text, pill_tone)}</div>',
        ]
        if view["role"] == "owner":
            facts = []
            if view.get("account"):
                facts.append(f"<dt>Account</dt><dd>{html.escape(view['account'])}</dd>")
            facts.append(
                "<dt>Basket</dt><dd>" + ("In use by your assistant" if selected else "Not currently in use") + "</dd>"
            )
            if state == "connecting" and layout in ("phone", "desktop"):
                facts.append("<dt>Window</dt><dd>" + ("Mobile view" if layout == "phone" else "Desktop view") + "</dd>")
            parts.append('<dl class="facts">' + "".join(facts) + "</dl>")
            if state == "check_needed":
                parts.append(
                    '<div class="callout warn"><p>'
                    "We could not verify cart access — check again later or try reconnecting.</p></div>"
                )
            elif state == "reconnect_incomplete":
                parts.append('<div class="callout warn"><p>Sign-in did not complete — try reconnecting.</p></div>')
            elif state == "verifying":
                parts.append('<p class="muted">Verifying cart access. This page updates automatically.</p>')
            elif state == "saving":
                parts.append('<p class="muted">Saving connection. You can close this page while it finishes.</p>')
            elif state == "connecting":
                parts.append(f'<p class="muted">Sign-in in progress{view_note}.</p>')
            elif state == "disconnecting":
                parts.append('<div class="callout warn"><p>Access stopped — finish disconnecting.</p></div>')
        else:
            if state == "connecting":
                parts.append(f'<p class="muted">Sign-in in progress{view_note}.</p>')
            elif state == "saving":
                parts.append('<p class="muted">Saving connection. You can close this page while it finishes.</p>')
            else:
                parts.append(
                    '<p class="muted">Connect your own HKTVmall account to give your assistant its own basket.</p>'
                )

        actions = []
        if view["role"] == "owner" and not selected:
            use_kind = "" if state == "connected" else "secondary"
            actions.append(self.choice_form(person, person, None, "Use my account", kind=use_kind))
        if state == "disconnecting":
            actions.append(self.form("disconnect", "Finish disconnecting", control=control, kind="danger"))
        elif state == "saving":
            pass
        elif state == "connecting":
            actions.append(f'<a class="button" href="{html.escape(view["url"], quote=True)}">Continue sign-in</a>')
            actions.append(
                self.form(
                    "start",
                    "Start new sign-in",
                    control=control,
                    kind="secondary",
                    extra={"replace": view["url"].rsplit("/", 1)[-1]},
                )
            )
        else:
            if view["role"] == "owner":
                btn_label = "Reconnect"
                btn_kind = "secondary" if state == "connected" or not selected else ""
            else:
                btn_label = "Connect HKTVmall"
                btn_kind = ""
            actions.append(self.form("start", btn_label, control=control, kind=btn_kind))
        if actions:
            parts.append('<div class="actions">' + "".join(actions) + "</div>")

        if view["role"] == "owner" and state not in ("disconnecting", "saving", "connecting", "disconnected"):
            members = len(control["shared_with"])
            effect = (
                f"This also stops shared access for {members} {'person' if members == 1 else 'people'} "
                "until you reconnect. "
                if members
                else ""
            ) + (
                "Your selected shared account, if any, is unaffected. "
                "Your saved sign-in is removed from this application. "
                "Your order history and browser profile are kept. "
                "It does not sign you out on other devices."
            )
            parts.append(
                disconnect_confirmation(
                    self.form("disconnect", "Disconnect", control=control, kind="danger"),
                    "HKTVmall",
                    effect,
                )
            )
        parts.append("</article>")
        return "".join(parts)

    @staticmethod
    def sharing_help():
        return (
            '<article aria-labelledby="sharing-heading"><h2 id="sharing-heading">Sharing</h2>'
            '<p class="muted">After connecting your account, use <b>People with access</b> on this page. '
            "To use someone else’s account, ask them to share it with you, then choose it under "
            "<b>Shared with me</b>. You do not need to connect an account of your own first.</p></article>"
        )

    def sharing_body(self, person, control):
        shared_count = len(control.get("shared_with", []))
        count_badge = badge(f"{shared_count} shared", "ok") if shared_count else ""
        parts = [
            '<article aria-labelledby="sharing-heading">',
            f'<div class="card-head"><h2 id="sharing-heading">People with access</h2>{count_badge}</div>',
            '<p class="muted">Share shopping access to your own account. '
            "People you share with can read and change this basket through their assistant. "
            "Order history is optional. They cannot see your password, reconnect or disconnect it. "
            "They choose when to use it; sharing never switches their account.</p>",
        ]
        candidates = self.candidates(person)
        if not candidates:
            parts.append(
                '<div class="callout info"><p>Nobody else has used HKTVmall here yet. People appear once they have '
                "used HKTVmall through their assistant or opened this page. To add someone, the administrator adds "
                "them to the HKTVmall group; then send them this page.</p></div></article>"
            )
            return "".join(parts)
        items = []
        for entry in candidates:
            member = entry["person"]
            raw_name = entry["name"]
            name = html.escape(raw_name)
            disambig = ""
            if raw_name != member and sum(other["name"] == raw_name for other in candidates) > 1:
                disambig = f' <span class="muted">({html.escape(member)})</span>'
            grant = control["shares"].get(member)
            check_id, form_id = "history-" + member, "share-" + member
            checkbox = (
                f'<label for="{check_id}"><input id="{check_id}" form="{html.escape(form_id, quote=True)}" '
                'type="checkbox" name="history" value="1"'
                + (" checked" if grant and grant["order_history"] else "")
                + "> Order history</label>"
            )
            if grant:
                scope = (
                    "Can read and change the basket, and read order history"
                    if grant["order_history"]
                    else "Can read and change the basket"
                )
                status_badge = badge("Shared", "ok")
            else:
                scope = "Not shared"
                status_badge = badge("Not shared", "neutral")
            initial = html.escape(self._initial(raw_name))
            item = (
                f'<li><div class="who"><span class="avatar" aria-hidden="true">{initial}</span>'
                f"<span><b>{name}{disambig}</b><small>{scope}</small></span></div>"
                + status_badge
                + checkbox
                + self.form(
                    "share",
                    "Update access" if grant else "Share",
                    control=control,
                    person=member,
                    kind="secondary",
                    extra={"grant": grant["revision"] if grant else "new"},
                    form_id=form_id,
                )
            )
            if grant:
                item += self.form(
                    "unshare",
                    "Stop sharing",
                    control=control,
                    person=member,
                    kind="quiet",
                    extra={"grant": grant["revision"]},
                )
            items.append(item + "</li>")
        parts.append('<ul class="rows">' + "".join(items) + "</ul></article>")
        return "".join(parts)

    def offers_body(self, person):
        offers, unavailable = self.accounts.offers(person)
        count_badge = badge(f"{len(offers)} available", "info") if offers else ""
        parts = [
            '<article aria-labelledby="shared-with-me-heading">',
            f'<div class="card-head"><h2 id="shared-with-me-heading">Shared with me</h2>{count_badge}</div>',
        ]
        if unavailable:
            parts.append(self.unavailable("Some shared accounts"))
        if not offers:
            if not unavailable:
                parts.append(
                    '<p class="muted">No shared accounts available. Ask the account owner to share with you.</p>'
                )
            parts.append("</article>")
            return "".join(parts)
        selected = self.accounts.control(person).read()["selection"]
        items = []
        for offer in offers:
            owner, grant = offer["owner"], offer["revision"]
            raw_name = self.accounts.name(owner)
            name = html.escape(raw_name)
            scope = (
                "Can read and change this basket and read its order history"
                if offer["order_history"]
                else "Can read and change this basket · order history not shared"
            )
            owner_tag = f" ({html.escape(owner)})" if raw_name != owner else ""
            initial = html.escape(self._initial(raw_name))
            row = (
                f'<li><div class="who"><span class="avatar" aria-hidden="true">{initial}</span>'
                f"<span><b>{name}</b><small>{scope}{owner_tag}</small></span></div>"
            )
            if selected == {"account": owner, "grant": grant}:
                row += badge("In use", "ok")
            else:
                row += self.choice_form(person, owner, grant, f"Use {raw_name}’s account", kind="secondary")
                row += self.form(
                    "leave",
                    "Leave shared account" if selected and selected["account"] == owner else "Decline access",
                    control=self.accounts.control(owner).read(),
                    person=owner,
                    kind="quiet",
                    extra={"grant": grant},
                )
            items.append(row + "</li>")
        parts.append('<ul class="rows">' + "".join(items) + "</ul></article>")
        return "".join(parts)

    async def status_route(self, request):
        person = self.account(request)
        if person is None:
            return Response(status_code=401)
        try:
            return JSONResponse(self.view(person))
        except HktvError:
            return JSONResponse({"state": "check_needed"}, status_code=503)

    # -- actions ---------------------------------------------------------------------------------

    async def start(self, request):
        person = self.account(request)
        if person is None or not self.auth.origin_ok(request):
            return self.auth.refused(request)
        control = self.accounts.control(person)
        try:
            expected, state, replace_id = await self.intent(request, optional=("replace",))
            async with control.lifecycle():
                if self.account(request) != person:
                    return self.auth.refused(request)
                still_open = []
                pending_completed = False
                for held in self._pending_close.get(person, ()):
                    open_now, done_now = await run_in_threadpool(self._cancel_and_check, held)
                    if open_now:
                        still_open.append(held)
                    if done_now:
                        pending_completed = True
                if still_open:
                    self._pending_close[person] = still_open
                    return self.notice_page(
                        "Sign-in window still closing",
                        "The previous sign-in window is still closing. Wait a moment and try again.",
                        badge_text="Closing…",
                        tone="warn",
                        status_code=409,
                        request=request,
                    )
                self._pending_close.pop(person, None)
                if pending_completed:
                    return self.notice_page(
                        "Sign-in completed",
                        "Your previous sign-in just completed. Return to HKTVmall to see its status.",
                        badge_text="Completed",
                        tone="info",
                        status_code=409,
                        request=request,
                    )
                identity = self.auth.identity(request)
                current = control.read()
                control.expected(current, expected, state)
                if current["state"] == "disconnecting":
                    raise HktvError("connection_disconnected")
                if not control.owner_matches(identity):
                    raise HktvError("not_connected")
                expected_generation = current["generation"] if current["state"] == "active" else None
                with await run_in_threadpool(self.relay.reserve, person) as reservation:
                    extra_links, pre_completed = await run_in_threadpool(self._snapshot_links, person)

                    def commit(new_link):
                        for item in extra_links:
                            if item.id in pre_completed:
                                continue
                            with item.lock:
                                if item.state in ("verifying", "connected"):
                                    raise _PreviousCompleted()
                        epoch = control.resume(
                            expected,
                            state,
                            identity,
                            reconnect=True,
                            expected_generation=expected_generation,
                        )
                        new_link.params["epoch"] = epoch
                        new_link.context = AttemptContext(owner=person, target=epoch)
                        self.accounts.forget(person)
                        self._known_links.setdefault(person, {})[new_link.id] = new_link

                    result = await run_in_threadpool(
                        lambda: self.relay.replace(
                            person,
                            LinkSpec(
                                params={"key": person, "epoch": ""}, context=AttemptContext(owner=person, target="")
                            ),
                            replace_id=replace_id,
                            completed_states=("verifying", "connected"),
                            on_commit=commit,
                            reservation=reservation,
                            extra_links=extra_links,
                        )
                    )
                if result.outcome == "stale_target":
                    return self.notice_page(
                        "Sign-in attempt ended",
                        "This sign-in attempt is no longer active. Return to HKTVmall to see its status.",
                        badge_text="Expired",
                        tone="warn",
                        status_code=409,
                        request=request,
                    )
                if result.outcome == "saving":
                    if result.still_open:
                        self._pending_close[person] = list(result.still_open)
                    return self.notice_page(
                        "Sign-in still finishing",
                        "A previous sign-in is still finishing. Wait a moment and try again.",
                        badge_text="Saving…",
                        tone="info",
                        status_code=409,
                        request=request,
                    )
                if result.outcome == "closing":
                    self._pending_close[person] = list(result.still_open)
                    return self.notice_page(
                        "Sign-in window still closing",
                        "The previous sign-in window is still closing. Wait a moment and try again.",
                        badge_text="Closing…",
                        tone="warn",
                        status_code=409,
                        request=request,
                    )
                if result.outcome == "completed":
                    return self.notice_page(
                        "Sign-in completed",
                        "Your previous sign-in just completed. Return to HKTVmall to see its status.",
                        badge_text="Completed",
                        tone="info",
                        status_code=409,
                        request=request,
                    )
                link = result.link
                if person in self._known_links:
                    for drained in result.drained:
                        self._known_links[person].pop(drained.id, None)
        except (GenerationAdvanced, _PreviousCompleted):
            return self.notice_page(
                "Sign-in completed",
                "Your previous sign-in just completed. Return to HKTVmall to see its status.",
                badge_text="Completed",
                tone="info",
                status_code=409,
                request=request,
            )
        except HktvError:
            return self.changed(request=request)
        except LinkLimited:
            return self.notice_page(
                "Too many sign-in attempts",
                "Too many sign-in attempts in the last hour. Try again later.",
                badge_text="Rate limited",
                tone="bad",
                status_code=429,
                request=request,
            )
        return RedirectResponse(link.url, status_code=303)

    async def disconnect(self, request):
        person = self.account(request)
        if person is None or not self.auth.origin_ok(request):
            return self.auth.refused(request)
        control = self.accounts.control(person)
        try:
            expected, state = await self.intent(request)
            if not self.accounts.owns(person) and control.read()["state"] != "disconnecting":
                # Nothing of their own to disconnect (a member cannot stop the owner's).
                return self.changed(request=request)
            epoch = control.suspend(expected, state, self.auth.identity(request))
            async with control.lifecycle():
                current = control.read()
                if current["epoch"] != epoch or current["state"] != "disconnecting":
                    return self.changed(request=request)
                extra_links = (*self._pending_close.get(person, ()), *self._known_links.get(person, {}).values())
                drain = await run_in_threadpool(
                    lambda: self.relay.drain_and_purge(
                        person,
                        before_purge=lambda: self.accounts.disconnect_owned(person, epoch),
                        extra_links=extra_links,
                    )
                )
                if drain.still_open:
                    self._pending_close[person] = list(drain.still_open)
                else:
                    self._pending_close.pop(person, None)
                open_ids = {item.id for item in drain.still_open}
                if person in self._known_links:
                    for link_id in list(self._known_links[person]):
                        if link_id not in open_ids:
                            self._known_links[person].pop(link_id, None)
                    if not self._known_links[person]:
                        self._known_links.pop(person, None)
        except HktvError:
            return self.changed(request=request)
        except Exception as e:
            log.warning("person %s: disconnect incomplete (%s); the barrier stays", _tag(person), type(e).__name__)
        return RedirectResponse(self.home, status_code=303)

    async def share(self, request):
        person = self.account(request)
        if person is None or not self.auth.origin_ok(request):
            return self.auth.refused(request)
        try:
            epoch, state, member, grant, history = await self.intent(
                request, person=True, extra=("grant",), optional=("history",)
            )
            if history not in (None, "1"):
                return self.changed(request=request)
            self.accounts.control(person).bind(self.auth.identity(request))
            await run_in_threadpool(
                self.accounts.share, person, member, epoch, state, history=history == "1", grant=grant
            )
        except HktvError as exc:
            return self.changed(exc, request=request)
        return RedirectResponse(self.home, status_code=303)

    async def unshare(self, request):
        person = self.account(request)
        if person is None or not self.auth.origin_ok(request):
            return self.auth.refused(request)
        try:
            epoch, state, member, grant = await self.intent(request, person=True, extra=("grant",))
            self.accounts.control(person).bind(self.auth.identity(request))
            await run_in_threadpool(self.accounts.unshare, person, member, epoch, state, grant=grant)
        except HktvError as exc:
            return self.changed(exc, request=request)
        return RedirectResponse(self.home, status_code=303)

    async def leave(self, request):
        person = self.account(request)
        if person is None or not self.auth.origin_ok(request):
            return self.auth.refused(request)
        try:
            epoch, state, owner, grant = await self.intent(request, person=True, extra=("grant",))
            self.accounts.control(person).bind(self.auth.identity(request))
            await run_in_threadpool(self.accounts.unshare, owner, person, epoch, state, grant=grant, leaving=True)
        except HktvError as exc:
            return self.changed(exc, request=request)
        return RedirectResponse(self.home, status_code=303)

    async def select(self, request):
        person = self.account(request)
        if person is None or not self.auth.origin_ok(request):
            return self.auth.refused(request)
        try:
            epoch, state, owner, expected, grant = await self.intent(
                request, person=True, extra=("selection_revision", "grant")
            )
            control = self.accounts.control(person)
            control.expected(control.read(), epoch, state)
            control.bind(self.auth.identity(request))
            await run_in_threadpool(self.accounts.select, person, owner, expected, None if grant == "own" else grant)
        except HktvError as exc:
            return self.changed(exc, request=request)
        return RedirectResponse(self.home, status_code=303)


class BrowserRoutes:
    def __init__(self, app, connections):
        self.app, self.connections = app, connections

    async def __call__(self, scope, receive, send):
        if scope["type"] in ("http", "websocket"):
            path = scope.get("path", "")
            if path in ("/", "/connections") or path.startswith(("/connections/", "/connect/")):
                return await self.connections.app(scope, receive, send)
        return await self.app(scope, receive, send)
