"""HKTVmall fails single queries of a batch inside an HTTP 200 (``success: false``, code 500, no hits). That is never
"not sold": the failed ones are asked again, and one that stays failed says so."""

import asyncio
import json

import pytest
from conftest import FakeSite, product
from fastmcp import Client
from test_site import account

from hktvmall_mcp import cart, server
from hktvmall_mcp.errors import HktvError
from hktvmall_mcp.server import Query
from hktvmall_mcp.site import SEARCH_RETRY_WAITS

FAILED = {"success": False, "codeNumber": "500", "count": 0, "totalValue": 0}


def found(code, total=1):
    return {"success": True, "codeNumber": "KWS-200", "totalValue": total, "hits": [{"source": {"code": code}}]}


def scripted(*answers):
    """A Site whose search service gives ``answers`` in turn; ``sent`` records the keywords of each request."""
    _, site = account({})
    site.search_key, waits, sent, queue = "k", [], [], list(answers)
    site._sleep = waits.append

    def post(reqs):
        sent.append([r["keyword"] for r in reqs])
        return 200, json.dumps({"results": queue.pop(0) if len(queue) > 1 else queue[0]})  # the last one repeats

    site._post_search = post
    return site, sent, waits


def test_only_the_failed_queries_are_asked_again():
    site, sent, waits = scripted([found("A"), FAILED, found("C")], [found("B", 7)])
    out = site.search([{"q": "a"}, {"q": "b"}, {"q": "c"}])
    assert [r["hits"][0]["code"] for r in out] == ["A", "B", "C"] and out[1]["total"] == 7
    assert not any(r["failed"] for r in out) and sent == [["a", "b", "c"], ["b"]] and len(waits) == 1


def test_the_first_retry_does_not_wait():
    assert SEARCH_RETRY_WAITS[0] == 0 and sum(SEARCH_RETRY_WAITS) < 5  # the account's other calls wait behind it


def test_a_query_that_keeps_failing_is_marked_and_the_retries_are_bounded():
    site, sent, waits = scripted([found("A"), FAILED], [FAILED], [FAILED])
    out = site.search([{"q": "a"}, {"q": "b"}])
    assert [r["failed"] for r in out] == [False, True] and sent == [["a", "b"], ["b"], ["b"], ["b"]]
    assert waits == list(SEARCH_RETRY_WAITS)


def test_an_error_while_asking_again_keeps_the_answers_there_are():
    site, sent, _ = scripted([found("A"), FAILED])
    real = site._post_search

    def post(reqs):
        if sent:
            raise HktvError("blocked")
        return real(reqs)

    site._post_search = post
    out = site.search([{"q": "a"}, {"q": "b"}])
    assert out[0]["hits"] and out[1]["failed"] is True


def test_when_nothing_was_answered_the_reason_is_reported():
    site, sent, _ = scripted([FAILED])
    real = site._post_search

    def post(reqs):
        if sent:
            raise HktvError("blocked")
        return real(reqs)

    site._post_search = post
    with pytest.raises(HktvError) as err:
        site.search([{"q": "a"}])
    assert err.value.code == "blocked"


def test_an_error_while_widening_keeps_the_supermarket_results(service, site):
    real = site.search

    def search(queries):
        if queries[0]["zone"] == "all":
            raise HktvError("upstream_error")
        return real(queries)

    site.search = search
    r = service.search([Query(q="eggs"), Query(q="batteries")], "supermarket", 3)
    assert r.results[0]["products"] and r.results[1]["unavailable"] is True
    with pytest.raises(HktvError):
        service.search([Query(q="batteries")], "supermarket", 3)


def test_an_honest_empty_answer_is_not_retried():
    site, sent, _ = scripted([{"success": True, "codeNumber": "KWS-200", "totalValue": 0, "hits": []}])
    assert site.search([{"q": "a"}]) == [{"total": 0, "hits": [], "failed": False}] and len(sent) == 1


@pytest.mark.parametrize(
    "answer",
    [
        {"codeNumber": "500", "totalValue": 0, "hits": []},
        {"success": True, "codeNumber": "500", "totalValue": 0, "hits": []},
        {"success": True, "codeNumber": "KWS-200", "totalValue": 9, "hits": []},
        {"success": True, "codeNumber": "KWS-200", "totalValue": 0},
        {"success": True, "codeNumber": "KWS-206", "totalValue": 0, "hits": []},
        {"success": True, "codeNumber": "KWS-200", "totalValue": False, "hits": []},
        {"success": True, "codeNumber": "KWS-200", "totalValue": 0, "hits": [{"source": {"code": "A"}}]},
        {"success": True, "codeNumber": "KWS-200", "totalValue": 1, "hits": [{"source": None}]},
        {"success": True, "codeNumber": "KWS-200", "totalValue": 1, "hits": [{"source": {}}]},
        {},
    ],
)
def test_anything_less_than_an_honest_empty_answer_is_a_failure(answer):
    site, sent, _ = scripted([found("A"), answer], [answer], [answer])
    assert [r["failed"] for r in site.search([{"q": "a"}, {"q": "b"}])] == [False, True] and len(sent) == 1 + len(
        SEARCH_RETRY_WAITS
    )
    site, _, _ = scripted([answer], [answer], [answer])
    assert site.search_works() is False


def test_http_errors_are_not_retried_as_failed_queries():
    body = json.dumps({"results": [FAILED]})
    for status, code, posts in ((403, "blocked", 2), (500, "upstream_error", 1), (404, "schema_changed", 1)):
        site, _, waits = scripted()
        sent, pauses = [], []
        site._ensure_key = lambda: None
        site.transport.state = type("State", (), {"pause": lambda self, why, seen=pauses: seen.append(why)})()
        site._post_search = lambda reqs, status=status, sent=sent: (sent.append(reqs), (status, body))[1]
        with pytest.raises(HktvError) as err:
            site.search([{"q": "a"}])
        assert err.value.code == code and len(sent) == posts and waits == [] and len(pauses) == (status == 403)


def test_a_lookup_that_counts_more_than_it_sends_never_says_not_found():
    site, _, _ = scripted([found("A", 2)])
    with pytest.raises(HktvError) as err:
        site.lookup(["A", "B"])
    assert err.value.code == "upstream_error"
    site, _, _ = scripted([found("A", 1)])
    assert set(site.lookup(["A", "B"])) == {"A"}


@pytest.mark.parametrize("codes", [["A", "A"], ["A", "C"]])
def test_a_repeated_or_foreign_hit_never_makes_another_id_not_found(codes):
    answer = {**found("A", 2), "hits": [{"source": {"code": c}} for c in codes]}
    site, _, _ = scripted([answer])
    with pytest.raises(HktvError) as err:
        site.lookup(["A", "B"])
    assert err.value.code == "upstream_error"
    site, _, _ = scripted([answer])
    assert set(site.lookup(["A"])) == {"A"}  # everything asked for is there


def test_a_missing_answer_is_a_format_change_not_a_crash():
    site, _, _ = scripted([found("A")])
    with pytest.raises(HktvError) as err:
        site.search([{"q": "a"}, {"q": "b"}])
    assert err.value.code == "schema_changed"


def test_a_failed_lookup_is_an_error_never_not_found():
    site, _, _ = scripted([FAILED], [FAILED], [FAILED])
    with pytest.raises(HktvError) as err:
        site.lookup(["H9990001_S_1"])
    assert err.value.code == "upstream_error"


def test_the_probe_does_not_pass_on_a_failed_search():
    site, _, _ = scripted([FAILED], [FAILED], [FAILED])
    assert site.search_works() is False


def test_a_partly_failed_search_names_the_item_and_never_widens_it(service, site):
    site.failing = {"oat milk"}
    r = service.search([Query(q="eggs"), Query(q="oat milk")], "supermarket", 3)
    assert r.results[0]["products"][0]["id"] == "EGG" and "unavailable" not in r.results[0]
    assert r.results[1] == {"q": "oat milk", "total": None, "widened": False, "products": [], "unavailable": True}
    assert r.notes[0]["code"] == "search_unavailable" and "not sold" in r.notes[0]["text"]
    assert len(site.searches) == 1


def test_an_empty_answer_beside_a_failed_one_is_probed_too(service, site):
    site.failing, site.search_up = {"oat milk"}, False
    r = service.search([Query(q="oat milk"), Query(q="nothing like this")], "supermarket", 3)
    assert {n["code"] for n in r.notes} == {"search_unavailable", "search_empty"}


def test_a_search_that_fails_while_widening_is_unavailable_too(service, site):
    real = site.search
    site.search = lambda qs: (
        [{"total": 0, "hits": [], "failed": True} for _ in qs] if qs[0]["zone"] == "all" else real(qs)
    )
    r = service.search([Query(q="eggs"), Query(q="batteries")], "supermarket", 3)
    assert r.results[0]["total"] == 1 and r.results[1]["unavailable"] is True


def test_a_fully_failed_search_is_a_retryable_error(service, site):
    site.failing = {"eggs"}

    async def go():
        async with Client(server.create_server(service)) as c:
            return await c.call_tool("hktv_search", {"queries": [{"q": "eggs"}]}, raise_on_error=False)

    result = asyncio.run(go())
    error = json.loads(result.content[0].text)["error"]
    assert result.is_error and error["code"] == "upstream_error" and error["retryable"] is True


def test_a_failed_lookup_stops_additions_but_not_removals():
    site = FakeSite(lines={"A": 3, "B": 2}, products=[product("A"), product("NEW")])
    site.lookup_fails = True
    with pytest.raises(HktvError) as err:
        cart.update(site, [{"id": "A", "quantity": 0}, {"id": "NEW", "quantity": 1}], False)
    assert err.value.code == "upstream_error" and site.lines == {"A": 3, "B": 2}
    site.lookup = None  # removing and lowering ask search nothing at all
    r = cart.update(site, [{"id": "A", "quantity": 0}, {"id": "B", "quantity": 1}], False)
    assert r["status"] == "ok" and site.lines == {"B": 1}


def test_the_health_check_fails_when_search_finds_nothing(service, site, clock):
    from tests_support import publish_snapshot

    publish_snapshot(service.settings.snapshot_path, clock())
    service.keepalive = lambda: None
    site.search_up = False
    checked = service.canary()
    assert checked["ok"] is False and checked["code"] == "upstream_error"
    clock.now += server.CANARY_RETRY
    site.search_up = True
    assert service.canary()["ok"] is True
