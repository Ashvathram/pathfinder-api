"""Checks on what browsers send."""
import re

from flask import abort, request

# Maps travel as compact codes that only the browser needs to read.
CODE = re.compile(r"[A-Za-z0-9_-]{8,12000}")


def body() -> dict:
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        abort(400, "Expected a JSON object.")
    return data


def text(data: dict, key: str, limit: int, required: bool = True) -> str:
    value = data.get(key, "")
    if not isinstance(value, str):
        abort(400, f"{key} must be text.")
    # Control characters have no place in a name.
    value = " ".join("".join(c if c.isprintable() else " " for c in value).split())
    if required and not value:
        abort(400, f"{key} is missing.")
    if len(value) > limit:
        abort(400, f"{key} can be at most {limit} characters.")
    return value


def code(data: dict) -> str:
    value = data.get("code")
    if not isinstance(value, str) or not CODE.fullmatch(value):
        abort(400, "That map can't be read.")
    return value
