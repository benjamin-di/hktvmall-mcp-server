"""Hosted immutable (issuer, subject) resolution via account_connections.subjects.Subjects."""

from __future__ import annotations

import dataclasses
import json
import os
import secrets
import time

import pytest
from starlette.testclient import TestClient
from test_accounts import ALEX, KEY, SAM, choose, connect, control_of
from test_connections import PUBLIC, Login

from hktvmall_mcp import server
from hktvmall_mcp.accounts import BEARER_CLIENT, DEFAULT, Accounts, parse_key
from hktvmall_mcp.auth import require_bearer
from hktvmall_mcp.config import ConfigError, Settings
from hktvmall_mcp.connections import Connections, configured_auth
from hktvmall_mcp.errors import HktvError
from hktvmall_mcp.site import Transport
from hktvmall_mcp.state import StateStore

ISSUER_A = "https://idp-a.example.com"
ISSUER_B = "https://idp-b.example.com"

MCP_HEADERS = {
    "Accept": "application/json, text/event-stream",
    "Authorization": "Bearer test-backend-token-0001",
    "mcp-protocol-version": "2025-03-26",
}


def _subject_settings(settings: Settings, *, trusted_issuers: tuple[str, ...] = ()) -> Settings:
    return dataclasses.replace(
        settings,
        snapshot_path=None,
        expected_email=None,
        session_key=parse_key(KEY),
        trusted_account_header=None,
        trusted_issuer_header="x-fleet-issuer",
        trusted_subject_header="x-fleet-subject",
        trusted_issuers=trusted_issuers,
    )


def _subject_accounts(settings: Settings, service, clock, *, trusted_issuers: tuple[str, ...] = ()) -> Accounts:
    s = _subject_settings(settings, trusted_issuers=trusted_issuers)
    shared = StateStore(s.state_dir, budget=1000, clock=clock, name="shared.json")
    return Accounts(s, Transport(shared, sleep=lambda _s: None), service, clock=clock)


def _call_tool(client: TestClient, name: str, arguments: dict, extra_headers: dict | list[tuple[str, str]]):
    req_headers: list[tuple[str, str]] = list(MCP_HEADERS.items())
    if isinstance(extra_headers, dict):
        req_headers.extend(extra_headers.items())
    else:
        req_headers.extend(extra_headers)
    payload = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}}
    return client.post("/mcp", headers=req_headers, json=payload)


# -- (a) & (b) Fresh hosted first-contact resolution and cross-issuer isolation ------------------


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_fresh_hosted_user_resolves_by_immutable_subject_without_person_id_or_alias_header(
    settings, service, clock, monkeypatch
):
    accounts = _subject_accounts(settings, service, clock)
    monkeypatch.setenv("MCP_BEARER_TOKEN", "test-backend-token-0001")
    app = server.create_server(accounts, auth=require_bearer()).http_app(**server.HTTP_OPTIONS)

    with TestClient(app) as client:
        # Fresh verified caller with (issuer, subject) and NO x-fleet-person header.
        resp = _call_tool(
            client,
            "hktv_get_cart",
            {},
            {"x-fleet-issuer": ISSUER_A, "x-fleet-subject": "user-sub-001"},
        )
        assert resp.status_code == 200, resp.text
        # Isolated empty record created on first contact; cart needs their own sign-in (not default fallback).
        result = resp.json()["result"]
        assert result["isError"] is True
        err = json.loads(result["content"][0]["text"])["error"]
        assert err["code"] == "not_signed_in"

        # hktv_status reports their own isolated connection (shared=False).
        status_resp = _call_tool(
            client,
            "hktv_status",
            {},
            {"x-fleet-issuer": ISSUER_A, "x-fleet-subject": "user-sub-001"},
        )
        assert status_resp.status_code == 200, status_resp.text
        status_res = status_resp.json()["result"]
        status_payload = status_res.get("structuredContent") or json.loads(status_res["content"][0]["text"])
        assert status_payload["connection"]["shared"] is False

    known = accounts.known()
    assert len(known) == 1
    person = known[0]
    assert person.startswith("p") and len(person) == 32
    # Subject index files exist in canonical account-connections layout.
    assert (accounts.directory / ".subjects.initialized").is_file()
    assert (accounts.directory / ".subjects.json").is_file()
    assert (accounts.directory / f"{person}.json").is_file()
    assert (accounts.directory / f"{person}.initialized").is_file()
    # Native control pins the immutable owner identity.
    control = accounts.control(person).read()
    assert control["owner"] == {"issuer": ISSUER_A, "sub": "user-sub-001"}


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_cross_issuer_same_sub_produces_distinct_isolated_records(settings, service, clock):
    accounts = _subject_accounts(settings, service, clock)

    svc_a, _, actor_a = accounts.admit(BEARER_CLIENT, identity=(ISSUER_A, "shared-sub-42"))
    svc_b, _, actor_b = accounts.admit(BEARER_CLIENT, identity=(ISSUER_B, "shared-sub-42"))

    assert actor_a == svc_a.account_id and actor_b == svc_b.account_id
    assert svc_a.account_id != svc_b.account_id
    assert svc_a.account_id != DEFAULT and svc_b.account_id != DEFAULT
    assert sorted(accounts.known()) == sorted([svc_a.account_id, svc_b.account_id])

    # Connecting account A never leaks to account B.
    connect(accounts, svc_a.account_id, ALEX, "session-a")
    assert accounts.owns(svc_a.account_id) is True
    assert accounts.owns(svc_b.account_id) is False
    with pytest.raises(HktvError) as err:
        svc_b.basket()
    assert err.value.code == "not_signed_in"


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_browser_oidc_subject_mode_resolves_without_person_id_claim_and_enforces_admission(
    settings, service, clock, tmp_path
):
    from signin_window.oidc import BrowserAuth, OIDCConfig

    accounts = _subject_accounts(settings, service, clock)
    accounts.settings = dataclasses.replace(
        accounts.settings,
        public_url=PUBLIC,
        login_url="http://login.example.com:8080",
        login_token="x" * 40,
    )
    auth, claim = configured_auth(
        accounts.settings,
        env={
            "HKTVMALL_CONNECTIONS_ISSUER": ISSUER_A,
            "HKTVMALL_CONNECTIONS_CLIENT_ID": "hktvmall-connections",
            "HKTVMALL_CONNECTIONS_GROUP": "example-users",
        },
    )
    assert claim is None
    assert auth.config.claim_names == ()

    test_auth = BrowserAuth(
        OIDCConfig(
            ISSUER_A,
            "hktvmall-connections",
            PUBLIC,
            tmp_path / "browser",
            cookie_name="__Host-hktvmall-connections",
            required_group="example-users",
            claim_names=(),
        ),
        home="/",
    )
    portal = Connections(accounts, auth=test_auth, client=Login())
    client = TestClient(portal.app, base_url=PUBLIC, follow_redirects=False)

    # An ordinary browser cookie for an unknown subject does NOT allocate a record.
    now = time.time()
    sid_unknown = secrets.token_urlsafe(32)
    test_auth.store.save(
        sid_unknown,
        {
            "issuer": ISSUER_A,
            "sub": "unseen-sub",
            "name": "Unseen User",
            "groups": ["example-users"],
            "claims": {},
            "expires": now + 900,
            "auth_time": now,
            "reauthenticated_at": now,
        },
    )
    resp = client.get("/", headers={"Cookie": f"{test_auth.cookie}={sid_unknown}"})
    assert resp.status_code == 200
    assert "cannot manage this HKTVmall connection" in resp.text
    assert accounts.known() == []

    # Verified OIDC sign-in callback (no person_id claim!) resolves and creates the isolated record.
    fresh_identity = {"issuer": ISSUER_A, "sub": "fresh-browser-sub", "name": "Fresh Person", "claims": {}}
    portal.on_sign_in(fresh_identity)
    assert len(accounts.known()) == 1
    person = accounts.known()[0]

    sid = secrets.token_urlsafe(32)
    test_auth.store.save(
        sid,
        {
            **fresh_identity,
            "groups": ["example-users"],
            "expires": now + 900,
            "auth_time": now,
            "reauthenticated_at": now,
        },
    )
    headers = {"Cookie": f"{test_auth.cookie}={sid}"}
    page = client.get("/", headers=headers)
    assert page.status_code == 200
    assert "Connect HKTVmall" in page.text
    assert "Fresh Person" in page.text

    # Verified lost-group callback disables the known person without creating new records.
    portal.on_group_refused({"issuer": ISSUER_A, "sub": "never-seen-denied", "claims": {}})
    assert accounts.known() == [person]

    portal.on_group_refused(fresh_identity)
    # Ordinary browser request is now refused.
    denied_page = client.get("/", headers=headers)
    assert "cannot manage this HKTVmall connection" in denied_page.text
    # Ordinary MCP call is also refused and CANNOT clear departure.
    with pytest.raises(HktvError) as err:
        accounts.admit(BEARER_CLIENT, identity=(ISSUER_A, "fresh-browser-sub"))
    assert err.value.code == "not_connected"

    # Fresh verified OIDC sign-in callback readmits the same person.
    portal.on_sign_in(fresh_identity)
    readmitted_page = client.get("/", headers=headers)
    assert "Connect HKTVmall" in readmitted_page.text
    svc, _, actor = accounts.admit(BEARER_CLIENT, identity=(ISSUER_A, "fresh-browser-sub"))
    assert svc.account_id == person and actor == person


# -- (c) Local stdio single-owner/custodian flows remain unbroken --------------------------------


def test_local_stdio_and_single_account_mode_remain_unbroken(settings, service, clock):
    assert settings.trusted_account_header is None
    assert settings.trusted_issuer_header is None
    assert settings.trusted_subject_header is None
    assert settings.subject_mode is False

    shared = StateStore(settings.state_dir, budget=1000, clock=clock, name="shared.json")
    accounts = Accounts(settings, Transport(shared, sleep=lambda _s: None), service, clock=clock)
    assert accounts.people is False
    assert accounts.subject_mode is False

    # open_default=True (stdio) and single-account bearer both resolve to DEFAULT without Subjects.
    svc_stdio, ctx_stdio, actor_stdio = accounts.admit(None, open_default=True)
    assert svc_stdio is service and ctx_stdio is None and actor_stdio is None
    svc_bearer, ctx_bearer, actor_bearer = accounts.admit(BEARER_CLIENT)
    assert svc_bearer is service and ctx_bearer is None and actor_bearer is None
    assert not (settings.state_dir / "people").exists()


# -- (d) Migration, crash-retry, and lost-authority refusal --------------------------------------


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_migration_preserves_bindings_credentials_grants_selections_budgets_and_stops(settings, service, clock):
    # 1. Start in legacy x-fleet-person mode with two users: alex (owner, shares with sam) and sam (uses alex's).
    legacy_settings = dataclasses.replace(
        settings,
        snapshot_path=None,
        expected_email=None,
        session_key=parse_key(KEY),
        trusted_account_header="x-fleet-person",
    )
    shared = StateStore(legacy_settings.state_dir, budget=1000, clock=clock, name="shared.json")
    legacy = Accounts(legacy_settings, Transport(shared, sleep=lambda _s: None), service, clock=clock)

    connect(legacy, "alex", ALEX, "alex-sess")
    legacy.person("sam")
    legacy.control("alex").bind({"issuer": ISSUER_A, "sub": "sub-alex"})
    legacy.share("alex", "sam", *control_of(legacy, "alex"), history=True)
    choose(legacy, "sam", "alex")
    # Record a budget spend for alex.
    alex_state = StateStore(legacy.directory / "alex", budget=500, clock=clock)
    alex_state.take()
    # Add a third user ("pat") who is durably disconnected (stop state).
    connect(legacy, "pat", SAM, "pat-sess")
    pat_epoch = legacy.control("pat").suspend()
    legacy.disconnect_owned("pat", pat_epoch)
    assert legacy.control("pat").read()["state"] == "disconnected"

    # 2. Switch to subject mode WITHOUT migrating first -> MUST REFUSE (never auto-init over retained state!).
    migrated = _subject_accounts(settings, service, clock)
    with pytest.raises(HktvError):
        migrated.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-alex"))
    with pytest.raises(HktvError):
        migrated.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-newcomer"))

    # 3. Partial/unmapped bindings refuse.
    with pytest.raises(HktvError):
        migrated.initialize_subjects([(ISSUER_A, "sub-alex", "alex")])

    # 4. Run explicit migration with complete bindings.
    bindings = [
        (ISSUER_A, "sub-alex", "alex"),
        (ISSUER_A, "sub-sam", "sam"),
        (ISSUER_A, "sub-pat", "pat"),
    ]
    migrated.initialize_subjects(bindings)
    # Idempotent retry with identical bindings succeeds.
    migrated.initialize_subjects(bindings)

    # 5. Verify all retained state survived intact!
    svc_alex, ctx_alex, actor_alex = migrated.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-alex"))
    assert svc_alex.account_id == "alex" and ctx_alex is not None and actor_alex == "alex"
    assert migrated.owns("alex") is True
    assert json.loads((migrated.directory / "alex" / "state.json").read_text())["budget"]["used"] == 1

    # Sam still routes to alex's shared connection with order_history=True.
    svc_sam, _, actor_sam = migrated.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-sam"), history=True)
    assert svc_sam.account_id == "alex" and actor_sam == "sam"

    # Pat's disconnected stop state is preserved and refuses access.
    with pytest.raises(HktvError) as err:
        migrated.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-pat"))
    assert err.value.code == "connection_disconnected"

    # A brand-new fourth user resolves cleanly alongside migrated users!
    svc_new, _, actor_new = migrated.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-newcomer"))
    assert svc_new.account_id not in ("alex", "sam", "pat", DEFAULT) and actor_new == svc_new.account_id


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_lost_subject_authority_refuses_rather_than_recreating(settings, service, clock):
    accounts = _subject_accounts(settings, service, clock)
    svc, _, _ = accounts.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-1"))
    person = svc.account_id

    # Deleting .subjects.json while .subjects.initialized exists refuses.
    (accounts.directory / ".subjects.json").unlink()
    with pytest.raises(HktvError):
        accounts.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-1"))
    with pytest.raises(HktvError):
        accounts.admit(BEARER_CLIENT, identity=(ISSUER_A, "sub-2"))
    # No replacement person was created.
    assert accounts.known() == [person]


# -- (e) Header spoofing, repeated headers, issuer pinning, and config validation ----------------


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_mcp_header_spoofing_repeated_headers_and_issuer_pinning(settings, service, clock, monkeypatch):
    accounts = _subject_accounts(settings, service, clock, trusted_issuers=(ISSUER_A,))
    monkeypatch.setenv("MCP_BEARER_TOKEN", "test-backend-token-0001")
    app = server.create_server(accounts, auth=require_bearer()).http_app(**server.HTTP_OPTIONS)

    with TestClient(app) as client:
        # 1. Missing headers -> refused (no default fallback).
        r = _call_tool(client, "hktv_get_cart", {}, {})
        assert json.loads(r.json()["result"]["content"][0]["text"])["error"]["code"] == "not_connected"

        # 2. Legacy x-fleet-person alone is ignored/refused in subject mode.
        r = _call_tool(client, "hktv_get_cart", {}, {"x-fleet-person": "alex"})
        assert json.loads(r.json()["result"]["content"][0]["text"])["error"]["code"] == "not_connected"

        # 3. Repeated x-fleet-subject header -> refused.
        r = _call_tool(
            client,
            "hktv_get_cart",
            {},
            [("x-fleet-issuer", ISSUER_A), ("x-fleet-subject", "sub-1"), ("x-fleet-subject", "sub-2")],
        )
        assert json.loads(r.json()["result"]["content"][0]["text"])["error"]["code"] == "not_connected"

        # 4. Repeated x-fleet-issuer header -> refused.
        r = _call_tool(
            client,
            "hktv_get_cart",
            {},
            [("x-fleet-issuer", ISSUER_A), ("x-fleet-issuer", ISSUER_B), ("x-fleet-subject", "sub-1")],
        )
        assert json.loads(r.json()["result"]["content"][0]["text"])["error"]["code"] == "not_connected"

        # 5. Unpinned issuer -> refused.
        r = _call_tool(client, "hktv_get_cart", {}, {"x-fleet-issuer": ISSUER_B, "x-fleet-subject": "sub-1"})
        assert json.loads(r.json()["result"]["content"][0]["text"])["error"]["code"] == "not_connected"

        # 6. Pinned issuer + single subject -> admitted (empty account -> not_signed_in).
        r = _call_tool(client, "hktv_get_cart", {}, {"x-fleet-issuer": ISSUER_A, "x-fleet-subject": "sub-1"})
        assert json.loads(r.json()["result"]["content"][0]["text"])["error"]["code"] == "not_signed_in"

    assert len(accounts.known()) == 1


def test_subject_mode_config_validation():
    base = {"HKTVMALL_STATE_DIR": "/state", "HKTVMALL_SESSION_KEY": KEY}

    # Valid subject mode config
    s = Settings.from_env(
        {
            **base,
            "HKTVMALL_TRUSTED_ISSUER_HEADER": "X-Fleet-Issuer",
            "HKTVMALL_TRUSTED_SUBJECT_HEADER": "X-Fleet-Subject",
            "HKTVMALL_TRUSTED_ISSUERS": f" {ISSUER_A}/ , {ISSUER_B} ",
        }
    )
    assert s.subject_mode is True
    assert s.trusted_issuer_header == "x-fleet-issuer"
    assert s.trusted_subject_header == "x-fleet-subject"
    assert s.trusted_issuers == (ISSUER_A, ISSUER_B)

    # Half-configured headers refuse
    with pytest.raises(ConfigError):
        Settings.from_env({**base, "HKTVMALL_TRUSTED_ISSUER_HEADER": "x-fleet-issuer"})
    with pytest.raises(ConfigError):
        Settings.from_env({**base, "HKTVMALL_TRUSTED_SUBJECT_HEADER": "x-fleet-subject"})

    # Same header name for issuer and subject refuses
    with pytest.raises(ConfigError):
        Settings.from_env(
            {
                **base,
                "HKTVMALL_TRUSTED_ISSUER_HEADER": "x-fleet-id",
                "HKTVMALL_TRUSTED_SUBJECT_HEADER": "x-fleet-id",
            }
        )

    # Mixing legacy x-fleet-person and subject mode refuses
    with pytest.raises(ConfigError):
        Settings.from_env(
            {
                **base,
                "HKTVMALL_TRUSTED_ACCOUNT_HEADER": "x-fleet-person",
                "HKTVMALL_TRUSTED_ISSUER_HEADER": "x-fleet-issuer",
                "HKTVMALL_TRUSTED_SUBJECT_HEADER": "x-fleet-subject",
            }
        )

    # Missing session key refuses
    with pytest.raises(ConfigError):
        Settings.from_env(
            {
                "HKTVMALL_STATE_DIR": "/state",
                "HKTVMALL_TRUSTED_ISSUER_HEADER": "x-fleet-issuer",
                "HKTVMALL_TRUSTED_SUBJECT_HEADER": "x-fleet-subject",
            }
        )

    # Direct Settings construction with mixed-case identical issuer/subject headers refuses
    with pytest.raises(ConfigError):
        Settings(
            state_dir=Settings.from_env(base).state_dir,
            session_key=parse_key(KEY),
            trusted_issuer_header="X-Fleet-Id",
            trusted_subject_header="x-fleet-id",
        )


# -- (f) Regression tests for review findings ----------------------------------------------------


def _snapshot_tree(root):
    if not root.exists():
        return None
    out = {}
    for path in sorted(root.rglob("*")):
        rel = str(path.relative_to(root))
        out[rel] = path.read_bytes() if path.is_file() else "<dir>"
    return out


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_departed_owner_denies_shared_member_and_departed_member_cannot_be_shared(settings, service, clock):
    accounts = _subject_accounts(settings, service, clock)
    owner_id = (ISSUER_A, "owner-sub")
    member_id = (ISSUER_A, "member-sub")

    owner = accounts.resolve_subject(owner_id, readmit=True)
    member = accounts.resolve_subject(member_id, readmit=True)
    connect(accounts, owner, ALEX, "owner-sess")
    accounts.share(owner, member, *control_of(accounts, owner), history=True)
    choose(accounts, member, owner)

    # Active owner: member is admitted, resolved, and sees the offer.
    svc, _, actor = accounts.admit(BEARER_CLIENT, identity=member_id, history=True)
    assert svc.account_id == owner and actor == member
    assert accounts.resolve(BEARER_CLIENT, identity=member_id).account_id == owner
    offers, unavailable = accounts.offers(member)
    assert unavailable is False and [o["owner"] for o in offers] == [owner]

    # Owner departs via verified lost-group callback.
    accounts.group_refused(owner_id)

    # Member can no longer use, resolve, select, or see offers from the departed owner.
    with pytest.raises(HktvError) as err:
        accounts.admit(BEARER_CLIENT, identity=member_id)
    assert err.value.code == "not_connected"

    with pytest.raises(HktvError) as err:
        accounts.resolve(BEARER_CLIENT, identity=member_id)
    assert err.value.code == "not_connected"

    member_ctrl = accounts.control(member).read()
    grant_rev = accounts.control(owner).read()["shares"][member]["revision"]
    with pytest.raises(HktvError) as err:
        accounts.select(member, owner, member_ctrl["selection_revision"], grant_rev)
    assert err.value.code == "not_connected"

    offers, unavailable = accounts.offers(member)
    assert offers == [] and unavailable is False

    # Departed owner cannot create or update shares either.
    with pytest.raises(HktvError) as err:
        accounts.share(owner, member, *control_of(accounts, owner), history=False, grant=grant_rev)
    assert err.value.code == "not_connected"

    # Readmitting owner restores member access; departing member refuses new/updated shares to them.
    assert accounts.resolve_subject(owner_id, readmit=True) == owner
    svc, _, _ = accounts.admit(BEARER_CLIENT, identity=member_id)
    assert svc.account_id == owner

    accounts.group_refused(member_id)
    with pytest.raises(HktvError) as err:
        accounts.share(owner, member, *control_of(accounts, owner), history=False, grant=grant_rev)
    assert err.value.code == "not_connected"


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_invalid_initialize_subjects_leaves_disk_untouched_and_retry_succeeds(settings, service, clock):
    legacy_settings = dataclasses.replace(
        settings,
        snapshot_path=None,
        expected_email=None,
        session_key=parse_key(KEY),
        trusted_account_header="x-fleet-person",
    )
    shared = StateStore(legacy_settings.state_dir, budget=1000, clock=clock, name="shared.json")
    legacy = Accounts(legacy_settings, Transport(shared, sleep=lambda _s: None), service, clock=clock)

    connect(legacy, "alex", ALEX, "alex-sess")
    legacy.person("sam")
    # Pin only sam's owner so alex starts with owner=None; a mismatch on sam must NOT bind alex!
    legacy.control("sam").bind({"issuer": ISSUER_A, "sub": "sub-sam"})

    migrated = _subject_accounts(settings, service, clock)
    before = _snapshot_tree(migrated.directory)

    invalid_cases = [
        # Duplicate Identity
        [(ISSUER_A, "sub-dup", "alex"), (ISSUER_A, "sub-dup", "sam")],
        # Duplicate person
        [(ISSUER_A, "sub-alex", "alex"), (ISSUER_A, "sub-other", "alex")],
        # Missing retained person
        [(ISSUER_A, "sub-alex", "alex")],
        # Owner mismatch on second binding (first binding has owner=None and would mutate if not pre-validated)
        [(ISSUER_A, "sub-alex", "alex"), (ISSUER_A, "sub-wrong-sam", "sam")],
    ]
    for bad_bindings in invalid_cases:
        with pytest.raises(HktvError) as err:
            migrated.initialize_subjects(bad_bindings)
        assert err.value.code == "not_connected"
        assert _snapshot_tree(migrated.directory) == before
        assert migrated.control("alex").read()["owner"] is None
        assert not (migrated.directory / ".subjects.json").exists()
        assert not (migrated.directory / ".subjects.initialized").exists()

    # Valid retry succeeds cleanly.
    valid = [(ISSUER_A, "sub-alex", "alex"), (ISSUER_A, "sub-sam", "sam")]
    migrated.initialize_subjects(valid)
    after = _snapshot_tree(migrated.directory)

    # Conflicting bindings after completed marker refuse without mutating disk.
    with pytest.raises(HktvError) as err:
        migrated.initialize_subjects([(ISSUER_A, "sub-other-alex", "alex"), (ISSUER_A, "sub-sam", "sam")])
    assert err.value.code == "not_connected"
    assert _snapshot_tree(migrated.directory) == after


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_lookup_subject_and_group_refused_do_not_initialize_empty_dir(settings, service, clock):
    accounts = _subject_accounts(settings, service, clock)
    assert not accounts.directory.exists()

    assert accounts.lookup_subject((ISSUER_A, "unseen")) is None
    accounts.group_refused((ISSUER_A, "unseen"))
    assert not accounts.directory.exists()

    # Even when the people directory exists and is empty, neither call writes .subjects.initialized or .subjects.json.
    accounts.directory.mkdir(parents=True, mode=0o700)
    assert accounts.lookup_subject((ISSUER_A, "unseen")) is None
    accounts.group_refused((ISSUER_A, "unseen"))
    assert list(accounts.directory.iterdir()) == []


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_mcp_header_edge_cases_and_direct_issuer_pinning(settings, service, clock, monkeypatch):
    import anyio

    accounts = _subject_accounts(settings, service, clock, trusted_issuers=(ISSUER_A,))
    monkeypatch.setenv("MCP_BEARER_TOKEN", "test-backend-token-0001")
    app = server.create_server(accounts, auth=require_bearer()).http_app(**server.HTTP_OPTIONS)

    # Direct Accounts issuer pinning defense-in-depth
    with pytest.raises(HktvError) as err:
        accounts.resolve_subject((ISSUER_B, "sub-1"))
    assert err.value.code == "not_connected"
    assert accounts.lookup_subject((ISSUER_B, "sub-1")) is None
    assert accounts.known() == []

    # Send raw ASGI requests so control/C1/whitespace bytes reach server.py's header parser directly.
    async def raw_tool_call(extra_headers: list[tuple[bytes, bytes]]) -> dict:
        body = json.dumps(
            {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "hktv_get_cart", "arguments": {}}}
        ).encode()
        headers = [
            (b"host", b"testserver"),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode()),
            (b"accept", b"application/json, text/event-stream"),
            (b"authorization", b"Bearer test-backend-token-0001"),
            (b"mcp-protocol-version", b"2025-03-26"),
            *extra_headers,
        ]
        scope = {
            "type": "http",
            "asgi": {"version": "3.0"},
            "http_version": "1.1",
            "method": "POST",
            "scheme": "http",
            "path": "/mcp",
            "raw_path": b"/mcp",
            "query_string": b"",
            "headers": headers,
        }
        sent = False

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body, "more_body": False}
            return {"type": "http.disconnect"}

        chunks = []

        async def send(message):
            if message["type"] == "http.response.body":
                chunks.append(message.get("body", b""))

        async with app.router.lifespan_context(app):
            await app(scope, receive, send)
        return json.loads(b"".join(chunks).decode())

    edge_cases = [
        # Empty values
        [(b"x-fleet-issuer", b""), (b"x-fleet-subject", b"sub-1")],
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"")],
        # Padded whitespace
        [(b"x-fleet-issuer", f" {ISSUER_A}".encode()), (b"x-fleet-subject", b"sub-1")],
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"sub-1 ")],
        # Internal whitespace
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"sub 1")],
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"sub\t1")],
        # C0 control chars & DEL
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"sub\x071")],
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"sub\x7f1")],
        # C1 control chars (0x80-0x9f)
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"sub\x801")],
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"sub\x9f1")],
        # Exceeds 2048 chars
        [(b"x-fleet-issuer", ISSUER_A.encode()), (b"x-fleet-subject", b"a" * 2049)],
        # Half-missing
        [(b"x-fleet-issuer", ISSUER_A.encode())],
        [(b"x-fleet-subject", b"sub-1")],
    ]
    for hdrs in edge_cases:
        resp = anyio.run(raw_tool_call, hdrs)
        assert json.loads(resp["result"]["content"][0]["text"])["error"]["code"] == "not_connected", hdrs
    assert accounts.known() == []


@pytest.mark.skipif(os.name == "nt", reason="hosted OIDC subject storage requires POSIX private-state semantics")
def test_cross_issuer_browser_refusal(settings, service, clock, tmp_path):
    from signin_window.oidc import BrowserAuth, OIDCConfig

    accounts = _subject_accounts(settings, service, clock, trusted_issuers=(ISSUER_A,))
    accounts.settings = dataclasses.replace(
        accounts.settings,
        public_url=PUBLIC,
        login_url="http://login.example.com:8080",
        login_token="x" * 40,
    )

    # Connections.__init__ refuses an OIDC issuer not in trusted_issuers.
    auth_b = BrowserAuth(
        OIDCConfig(
            ISSUER_B,
            "hktvmall-connections",
            PUBLIC,
            tmp_path / "browser-b",
            cookie_name="__Host-hktvmall-connections",
            required_group="example-users",
            claim_names=(),
        ),
        home="/",
    )
    with pytest.raises(ConfigError):
        Connections(accounts, auth=auth_b, client=Login())

    # Portal pinned to ISSUER_A refuses ISSUER_B callbacks and cookies.
    auth_a = BrowserAuth(
        OIDCConfig(
            ISSUER_A,
            "hktvmall-connections",
            PUBLIC,
            tmp_path / "browser-a",
            cookie_name="__Host-hktvmall-connections",
            required_group="example-users",
            claim_names=(),
        ),
        home="/",
    )
    portal = Connections(accounts, auth=auth_a, client=Login())
    client = TestClient(portal.app, base_url=PUBLIC, follow_redirects=False)

    portal.on_sign_in({"issuer": ISSUER_B, "sub": "sub-1", "name": "Other IdP", "claims": {}})
    assert accounts.known() == []

    # Admit an ISSUER_A user, then verify an ISSUER_B lost-group callback does not affect them.
    portal.on_sign_in({"issuer": ISSUER_A, "sub": "sub-1", "name": "Issuer A User", "claims": {}})
    assert len(accounts.known()) == 1
    person = accounts.known()[0]
    portal.on_group_refused({"issuer": ISSUER_B, "sub": "sub-1", "claims": {}})
    assert accounts.lookup_subject((ISSUER_A, "sub-1")) == person

    # Browser cookie carrying a foreign issuer is refused on /connections/.
    now = time.time()
    sid_foreign = secrets.token_urlsafe(32)
    auth_a.store.save(
        sid_foreign,
        {
            "issuer": ISSUER_B,
            "sub": "sub-1",
            "name": "Foreign",
            "groups": ["example-users"],
            "claims": {},
            "expires": now + 900,
            "auth_time": now,
            "reauthenticated_at": now,
        },
    )
    resp = client.get("/", headers={"Cookie": f"{auth_a.cookie}={sid_foreign}"})
    assert resp.status_code == 303
    assert resp.headers["location"].endswith("/connections/login?automatic=1")
    # Defense-in-depth: even if auth.identity() returned a foreign issuer, Connections.account() refuses it.
    foreign_req = type("_Req", (), {})()
    orig_identity = portal.auth.identity
    portal.auth.identity = lambda _req: {"issuer": ISSUER_B, "sub": "sub-1", "name": "Foreign", "claims": {}}
    try:
        assert portal.account(foreign_req) is None
    finally:
        portal.auth.identity = orig_identity
