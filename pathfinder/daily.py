"""One map a day, the same for everyone. Scores are always worked out here, never taken on trust."""
import heapq
import random
from datetime import date

from flask import Blueprint, abort, jsonify
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from . import checks
from .auth import current_user
from .models import DailyEntry, DailyMap, User, db, now

bp = Blueprint("daily", __name__)

WIDTH, HEIGHT = 19, 15
# Terrain ids and costs match src/core/map.ts in the web app.
COSTS = [1, 2, 3, 5, 8, None]
OPEN, GRASS, SAND, SWAMP, WATER, WALL = range(6)
BOARD = 20


def steps(cell: int):
    x, y = cell % WIDTH, cell // WIDTH
    if x:
        yield cell - 1
    if x < WIDTH - 1:
        yield cell + 1
    if y:
        yield cell - WIDTH
    if y < HEIGHT - 1:
        yield cell + WIDTH


def cheapest(terrain: list[int], start: int, goal: int) -> tuple[int, list[int]] | None:
    cost, parent, queue = {start: 0}, {}, [(0, start)]
    while queue:
        spent, cell = heapq.heappop(queue)
        if spent > cost[cell]:
            continue
        if cell == goal:
            path = [goal]
            while path[-1] != start:
                path.append(parent[path[-1]])
            return spent, path[::-1]
        for near in steps(cell):
            if terrain[near] == WALL:
                continue
            total = spent + COSTS[terrain[near]]
            if total < cost.get(near, float("inf")):
                cost[near], parent[near] = total, cell
                heapq.heappush(queue, (total, near))
    return None


def score(terrain: list[int], start: int, goal: int, path) -> int:
    """The cost of a drawn route, or a 400 if it isn't one."""
    cells = WIDTH * HEIGHT
    if not isinstance(path, list) or not 2 <= len(path) <= cells or not all(type(c) is int and 0 <= c < cells for c in path):
        abort(400, "That isn't a route.")
    if path[0] != start or path[-1] != goal:
        abort(400, "Your route must run from the start to the goal.")
    for before, after in zip(path, path[1:]):
        if terrain[after] == WALL or after not in steps(before):
            abort(400, "Your route has a gap or crosses a ridge.")
    return sum(COSTS[terrain[c]] for c in path[1:])


def build(day: date) -> tuple[list[int], int, int, int]:
    """Terrain with real decisions in it: the best route must be a detour, and cost more than a stroll."""
    rng = random.Random(f"pathfinder {day.isoformat()}")
    row = rng.randrange(3, HEIGHT - 3)
    start, goal = row * WIDTH + 1, rng.randrange(3, HEIGHT - 3) * WIDTH + WIDTH - 2
    straight = WIDTH - 3 + abs(goal // WIDTH - row)
    terrain, best = [], 0
    for attempt in range(200):
        terrain = [OPEN] * (WIDTH * HEIGHT)
        for kind, patches, size in ((GRASS, 6, 16), (SAND, 5, 13), (SWAMP, 5, 12), (WATER, 4, 14), (WALL, 9, 7)):
            for _ in range(patches):
                cell = rng.randrange(len(terrain))
                for _ in range(size * 2):
                    terrain[cell] = kind
                    cell = rng.choice(list(steps(cell)))
        terrain[start] = terrain[goal] = OPEN
        found = cheapest(terrain, start, goal)
        if found is None:
            continue
        best, path = found
        if best >= straight + 6 and len(path) - 1 >= straight + 2:
            return terrain, start, goal, best
    # Vanishingly unlikely, but a plain map beats no map.
    if cheapest(terrain, start, goal) is None:
        terrain = [GRASS] * (WIDTH * HEIGHT)
    return terrain, start, goal, cheapest(terrain, start, goal)[0]


def pack(terrain: list[int], start: int, goal: int) -> dict:
    """The web app's saved-map format."""
    runs, i = [], 0
    while i < len(terrain):
        j = i
        while j < len(terrain) and terrain[j] == terrain[i]:
            j += 1
        runs.append(f"{j - i}.{terrain[i]}")
        i = j
    return {"v": 1, "w": WIDTH, "h": HEIGHT, "t": ",".join(runs), "s": start, "g": goal, "p": []}


def unpack(saved: dict) -> tuple[list[int], int, int]:
    terrain = [int(kind) for run in saved["t"].split(",") for count, kind in [run.split(".")] for _ in range(int(count))]
    return terrain, saved["s"], saved["g"]


def today() -> DailyMap:
    day = now().date()
    daily = db.session.get(DailyMap, day)
    if daily is None:
        terrain, start, goal, best = build(day)
        # Stored, so changing the generator can never change a map people have already played.
        db.session.add(DailyMap(day=day, map=pack(terrain, start, goal), best=best))
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()  # Someone else got there first, with the same map.
        daily = db.session.get(DailyMap, day)
    return daily


def standing(daily: DailyMap) -> dict:
    entries = db.select(DailyEntry).filter_by(day=daily.day).subquery()
    # Equal routes share a place.
    ranked = db.select(entries.c.user_id, entries.c.cost, func.rank().over(order_by=entries.c.cost).label("rank"), entries.c.created).subquery()
    rows = db.session.execute(
        db.select(ranked.c.rank, User.name, ranked.c.cost)
        .join(User, User.id == ranked.c.user_id)
        .order_by(ranked.c.rank, ranked.c.created)
        .limit(BOARD)
    )
    result = {
        "day": daily.day.isoformat(),
        "map": daily.map,
        "players": db.session.scalar(db.select(func.count()).select_from(entries)),
        "board": [{"rank": rank, "name": name, "cost": cost} for rank, name, cost in rows],
        "mine": None,
    }
    user = current_user()
    mine = user and db.session.scalar(db.select(DailyEntry).filter_by(day=daily.day, user_id=user.id))
    if mine:
        result["mine"] = {
            "cost": mine.cost,
            "path": mine.path,
            "rank": db.session.scalar(db.select(ranked.c.rank).filter_by(user_id=user.id)),
            "best": daily.best,
            "bestPath": cheapest(*unpack(daily.map))[1],
        }
    return result


@bp.get("/daily")
def show():
    return jsonify(standing(today()))


@bp.post("/daily")
def enter():
    data = checks.body()
    daily = today()
    if data.get("day") != daily.day.isoformat():
        abort(409, "A new day has started, with a new map.")
    cost = score(*unpack(daily.map), data.get("path"))
    user = current_user()
    if user is None:
        # Told how close they came, but not shown the answer they could then sign in and enter.
        return jsonify(cost=cost, best=daily.best, saved=False)
    db.session.add(DailyEntry(day=daily.day, user_id=user.id, cost=cost, path=data["path"]))
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        abort(409, "You have already entered today. A new map arrives at midnight UTC.")
    return jsonify(cost=cost, best=daily.best, saved=True, standing=standing(daily)), 201
