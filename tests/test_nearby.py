from gateway.nearby import locations, search


HOME = locations()[0]
SELF = dict(id="a", name="小尤", level=5, focus="步伐", style="双打",
            free=[18, 19], job="设计师", lat=HOME["lat"], lon=HOME["lon"])
PEOPLE = [SELF, dict(SELF, id="b", name="小余", level=6),
          dict(SELF, id="c", name="小芩", level=9),
          dict(SELF, id="d", name="小池", free=[9]),
          dict(SELF, id="e", name="小焦", lat=23),
          dict(SELF, id="f", name="小辛", style="单打")]


def query(text="", **kw):
    params = dict(day="2026-12-18", hour=19, minutes=60, budget=None,
                  lat=HOME["lat"], lon=HOME["lon"])
    return search(text, SELF, PEOPLE, **{**params, **kw})


def test_named_opening_and_mixed_retrieval():
    hit = query("星羽球馆营业时间", kind="venue")
    assert "07:00–23:00" in hit["note"]
    assert [row["price"] for row in hit["items"]] == [64]
    assert hit == query("星羽球馆营业时间", kind="venue")
    closed = query("星羽球馆", day="2026-12-19", hour=22, minutes=90)
    assert not closed["items"] and "06:00–23:00" in closed["note"] and "可约" in closed["note"]
    assert not query("流云球馆几点开门")["items"]
    rows = query(hour=None)["items"]
    assert {r["kind"] for r in rows} == {"venue", "partner", "event", "coach"}
    assert len({r["id"] for r in rows}) == len(rows) <= 6
    assert all("模拟" in r["source"] and "lat" not in r and "lon" not in r for r in rows)


def test_distance_price_and_ability_limits():
    assert not query(lat=39.9, lon=116.4)["items"]
    assert not query(radius=.01)["items"]
    assert not query(budget=0)["items"]
    assert not query("星羽球馆", budget=63, kind="venue")["items"]
    assert not query("星羽球馆", budget=31, kind="partner")["items"]
    assert {r["kind"] for r in query("单练")["items"]} == {"venue"}
    assert [r["title"] for r in query("双打", kind="partner")["items"]] == ["小余"]
    assert [r["title"] for r in query("同水平", kind="partner")["items"]] == ["小辛"]
    assert not query("星羽球馆", kind="event", hour=15)["items"]
    assert query("星羽球馆", kind="event")["items"][0]["price"] == 32
    coaches = query("教我步法", kind="coach", hour=None)["items"]
    assert coaches and all("步伐" in r["detail"] for r in coaches)
    assert not query("单练", kind="partner")["items"]
    prices = [r["price"] for r in query("最便宜", hour=None, kind="venue")["items"]]
    assert prices == sorted(prices)


def test_two_sided_budget_and_named_result_kinds():
    params = dict(day="2026-12-19", hour=19, minutes=60, budget=100,
                  lat=HOME["lat"], lon=HOME["lon"])
    result = search("星羽球馆找步伐教练", SELF, PEOPLE, kind="coach", **params)
    assert not result["items"]
    assert all(s in result["note"] for s in ("最低约 142 元", "40 分钟", "95 元"))
    result = search("星羽球馆找林禾", SELF, PEOPLE, **{**params, "budget":200})
    assert [(r["title"], r["price"]) for r in result["items"]] == [("林禾教练",142)]
    assert not search("周末和小余去星羽球馆", SELF, [SELF,dict(PEOPLE[1],budget=31)], **params)["items"]
    assert [x["title"] for x in search("周末和小余去星羽球馆", SELF, PEOPLE, **params)["items"]] == ["小余"]
    assert [x["title"] for x in search("下班搭子局", SELF, PEOPLE, **params)["items"]] == ["下班搭子局"]


def test_weekend_companion_roster():
    from gateway.academy import people
    roster = people(locations())
    rows = search("周末找搭子", roster[0], roster, day="2026-12-19", hour=None,
                  minutes=60, lat=HOME["lat"], lon=HOME["lon"], budget=100,
                  kind="partner")["items"]
    assert rows and all(x["kind"] == "partner" for x in rows)
    for row in rows:
        other = next(p for p in roster if p["name"] == row["title"])
        assert row["price"] <= other["budget"] and row["hour"] in other["free"]
