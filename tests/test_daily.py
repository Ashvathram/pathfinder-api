from datetime import date, datetime, timedelta

import pytest

from pathfinder import daily as game
from pathfinder.daily import COSTS, GRASS, HEIGHT, OPEN, WALL, WIDTH, build, cheapest, pack, steps, unpack


def slow_way(terrain, start, goal):
    """A longer but valid route: the fewest steps, ignoring what they cost."""
    flat = [t if t == WALL else OPEN for t in terrain]
    return cheapest(flat, start, goal)[1]


def test_two_years_of_maps_are_solvable_and_interesting():
    for n in range(730):
        day = date(2026, 12, 1) + timedelta(n)
        terrain, start, goal, best = build(day)
        assert len(terrain) == WIDTH * HEIGHT and terrain[start] == terrain[goal] == OPEN
        assert unpack(pack(terrain, start, goal)) == (terrain, start, goal)
        # The quickest-looking route is usually a trap, and the best one is never a straight line.
        assert best >= abs(goal % WIDTH - start % WIDTH) + abs(goal // WIDTH - start // WIDTH) + 6


def test_the_map_depends_only_on_the_day():
    assert build(date(2027, 3, 1)) == build(date(2027, 3, 1)) != build(date(2027, 3, 2))


def test_cheapest_agrees_with_checking_every_edge():
    for n in range(40):
        terrain, start, goal, best = build(date(2028, 1, 1) + timedelta(n))
        cost = [float("inf")] * len(terrain)
        cost[start] = 0
        for _ in terrain:
            for cell in range(len(terrain)):
                for near in steps(cell):
                    if terrain[near] != WALL:
                        cost[near] = min(cost[near], cost[cell] + COSTS[terrain[near]])
        assert cost[goal] == best


def test_playing_as_a_guest_scores_but_saves_nothing(browser):
    guest = browser()
    today = guest.get("/daily").json
    assert today["mine"] is None and "best" not in today
    answer = guest.post("/daily", {"day": today["day"], "path": slow_way(*unpack(today["map"]))}).json
    assert answer["cost"] >= answer["best"] and not answer["saved"]
    assert "bestPath" not in str(answer)
    assert guest.get("/daily").json["players"] == 0


def test_ranking_ties_and_one_entry_each(person):
    ada, bob, cat = person(1, "ada"), person(2, "bob"), person(3, "cat")
    today = ada.get("/daily").json
    terrain, start, goal = unpack(today["map"])
    good, best = cheapest(terrain, start, goal)[1], cheapest(terrain, start, goal)[0]
    # Stepping back and forth is a legal, worse route.
    worse = [good[0], good[1], good[0], *good[1:]]
    assert ada.post("/daily", {"day": today["day"], "path": worse}).json["standing"]["mine"]["rank"] == 1
    assert bob.post("/daily", {"day": today["day"], "path": good}).status_code == 201
    cat.post("/daily", {"day": today["day"], "path": good})
    after = ada.get("/daily").json
    assert [(r["rank"], r["name"]) for r in after["board"]] == [(1, "bob"), (1, "cat"), (3, "ada")]
    assert after["mine"]["rank"] == 3 and after["mine"]["best"] == best and after["mine"]["bestPath"] == good
    assert ada.post("/daily", {"day": today["day"], "path": good}).status_code == 409
    assert ada.get("/daily").json["mine"]["cost"] > best


def test_claimed_scores_are_ignored(person):
    ada = person(1, "ada")
    today = ada.get("/daily").json
    path = cheapest(*unpack(today["map"]))[1]
    assert ada.post("/daily", {"day": today["day"], "path": path, "cost": 1}).json["cost"] > 1


def test_impossible_routes_are_refused(person):
    ada = person(1, "ada")
    today = ada.get("/daily").json
    terrain, start, goal = unpack(today["map"])
    path = cheapest(terrain, start, goal)[1]
    wall = terrain.index(WALL)
    for bad in [None, [], "x", path[:-1], path[1:], [start, goal], path[:3] + path[4:], [start, wall, *path[1:]],
                [True, *path[1:]], [-1, *path], [10**9, *path], [float(c) for c in path], path * 40]:
        assert ada.post("/daily", {"day": today["day"], "path": bad}).status_code == 400, bad
    assert ada.get("/daily").json["mine"] is None


def test_a_wrapping_step_is_not_a_step():
    # The end of one row and the start of the next are neighbours only by number.
    assert WIDTH not in steps(WIDTH - 1)


def test_yesterdays_map_is_closed(person, monkeypatch):
    ada = person(1, "ada")
    today = ada.get("/daily").json
    path = cheapest(*unpack(today["map"]))[1]
    monkeypatch.setattr(game, "now", lambda: datetime.fromisoformat(today["day"]) + timedelta(days=1, hours=1))
    assert ada.post("/daily", {"day": today["day"], "path": path}).status_code == 409
    assert ada.get("/daily").json["day"] != today["day"]


def test_a_published_map_never_changes(browser, monkeypatch):
    guest = browser()
    first = guest.get("/daily").json["map"]
    monkeypatch.setattr(game, "build", lambda day: pytest.fail("rebuilt"))
    assert guest.get("/daily").json["map"] == first
    assert GRASS
