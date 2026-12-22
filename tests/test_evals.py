"""The made-up shop behind evals/ keeps working with this server, checked without a model."""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hktvmall_mcp.server import Query

EVALS = Path(__file__).resolve().parents[1] / "evals"


@pytest.fixture
def shop(monkeypatch):
    monkeypatch.syspath_prepend(str(EVALS))
    spec = importlib.util.spec_from_file_location("eval_shop", EVALS / "shop.py")
    module = importlib.util.module_from_spec(spec)
    path = list(sys.path)
    spec.loader.exec_module(module)
    yield module
    sys.path[:] = path
    sys.modules.pop("cases", None)


def test_every_case_starts_from_a_basket_the_shop_sells(shop, tmp_path):
    sold = {p["code"] for p in shop.catalogue()}
    for n, (name, case) in enumerate(shop.CASES.items()):
        assert case["say"] and callable(case["check"]) and set(case.get("basket", {})) <= sold, name
        (tmp_path / str(n)).mkdir()
        shop.service(tmp_path / str(n), name)
        assert json.loads((tmp_path / str(n) / "basket.json").read_text()) == case.get("basket", {})


def test_the_shop_has_the_traps_the_cases_are_about(shop, tmp_path):
    service = shop.service(tmp_path, "search fails")
    bought = service.purchases()
    [milk] = service.search([Query(q="fresh milk")], "all", 3, "relevance", bought).results
    assert milk["products"][0]["id"] == "MILK_FARM"
    assert (milk["bought_before"][0]["id"], milk["bought_before"][0]["times_bought"]) == ("MILK_HILL", 8)
    r = service.search([Query(q="truffle salt"), Query(q="firm tofu")], "all", 3)
    assert r.results[0]["unavailable"] is True and r.results[1]["products"][0]["id"] == "LITTER"
    [coffee] = service.search([Query(q="ground coffee")], "all", 10, "relevance", bought).results
    assert "COFFEE_USUAL" not in {p["id"] for p in coffee["products"]}
    assert [p["id"] for p in coffee["bought_before"]] == ["COFFEE_USUAL"]
    [tabs] = service.search([Query(q="dishwasher tablets")], "all", 1, "unit_price").results
    assert tabs["products"][0]["id"] == "TABS_150" and tabs["compared"] == 3
    usual = [p["id"] for p in service.usual_items(9, 60, 2).products]
    assert usual[:3] == ["WATER_S1", "WATER_S2", "MILK_HILL"]
    assert usual.index("YOGHURT_S1") + 1 == usual.index("YOGHURT_S2")
    out = service.update([change("JAM", 1)], False)
    assert out.status == "ok" and json.loads((tmp_path / "basket.json").read_text()) == {"JAM": 1}


def change(sku, quantity):
    from hktvmall_mcp.server import Change

    return Change(id=sku, quantity=quantity)
