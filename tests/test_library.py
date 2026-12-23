import pytest

from .conftest import CODE


def run(number, **extra):
    return {"id": f"run-{number}", "title": "A*", "detail": "Cost 24", "code": CODE, "at": f"2026-01-01T00:{number:02}:00.000Z", **extra}


def test_runs_are_kept_newest_first_and_capped(person):
    ada = person(1, "ada")
    ada.post("/runs", {"runs": [run(n) for n in range(40)]})
    listed = ada.post("/runs", {"runs": [run(n) for n in range(30, 60)]}).json["runs"]
    assert [r["id"] for r in listed] == [f"run-{n}" for n in range(59, 9, -1)]
    assert ada.get("/runs").json["runs"] == listed


def test_sending_a_run_twice_stores_it_once(person):
    ada = person(1, "ada")
    ada.post("/runs", {"runs": [run(1), run(1)]})
    assert len(ada.post("/runs", {"runs": [run(1)]}).json["runs"]) == 1


def test_run_times_cannot_be_in_the_future(person):
    listed = person(1, "ada").post("/runs", {"runs": [run(1, at="9999-01-01T00:00:00Z"), run(2, at="junk"), run(3, at=5)]}).json["runs"]
    assert all(not r["at"].startswith("9999") for r in listed)


def test_deleting_runs(person):
    ada = person(1, "ada")
    ada.post("/runs", {"runs": [run(1), run(2)]})
    assert [r["id"] for r in ada.delete("/runs/run-1").json["runs"]] == ["run-2"]
    assert ada.delete("/runs").json["runs"] == [] == ada.get("/runs").json["runs"]


def test_maps_can_be_saved_renamed_and_deleted(person):
    ada = person(1, "ada")
    saved = ada.post("/maps", {"name": "  Two\n lakes ", "code": CODE}).json
    assert saved["name"] == "Two lakes"
    assert ada.patch(f"/maps/{saved['id']}", {"name": "Three lakes"}).json["name"] == "Three lakes"
    assert ada.delete(f"/maps/{saved['id']}").status_code == 200
    assert ada.get("/maps").json["maps"] == []


def test_people_cannot_reach_each_others_things(person):
    ada, bob = person(1, "ada"), person(2, "bob")
    saved = ada.post("/maps", {"name": "Secret", "code": CODE}).json
    ada.post("/runs", {"runs": [run(1)]})
    assert bob.get("/maps").json["maps"] == [] == bob.get("/runs").json["runs"]
    assert bob.patch(f"/maps/{saved['id']}", {"name": "Mine"}).status_code == 404
    assert bob.delete(f"/maps/{saved['id']}").status_code == 404
    bob.delete("/runs/run-1")
    bob.delete("/runs")
    assert ada.get("/maps").json["maps"][0]["name"] == "Secret"
    assert len(ada.get("/runs").json["runs"]) == 1


def test_there_is_a_limit_on_maps(person, monkeypatch):
    monkeypatch.setattr("pathfinder.library.MAX_MAPS", 2)
    ada = person(1, "ada")
    codes = [ada.post("/maps", {"name": "m", "code": CODE}).status_code for _ in range(3)]
    assert codes == [201, 201, 409]


@pytest.mark.parametrize(
    "bad",
    [None, [], {}, {"name": "x"}, {"name": "", "code": CODE}, {"name": "x" * 61, "code": CODE}, {"name": 5, "code": CODE},
     {"name": "x", "code": "<script>alert(1)</script>"}, {"name": "x", "code": "a" * 12001}, {"name": "x", "code": CODE + "\n"}],
)
def test_bad_maps_are_refused(person, bad):
    assert person(1, "ada").post("/maps", bad).status_code == 400


@pytest.mark.parametrize("bad", [None, {}, {"runs": []}, {"runs": "x"}, {"runs": [1]}, {"runs": [{}]}, {"runs": [run(1)] * 51}])
def test_bad_runs_are_refused(person, bad):
    assert person(1, "ada").post("/runs", bad).status_code == 400
