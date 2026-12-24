"""A signed app can declare an exact, flat integer record for JSON import."""
import json
import os
import stat

from .storage import quota
from .targets import LaunchError


def valid_rule(rule):
    if isinstance(rule, list):
        return bool(rule) and all(type(n) is int for n in rule)
    return (isinstance(rule, dict) and set(rule) == {"min", "max", "step"}
            and all(type(n) is int for n in rule.values())
            and rule["min"] <= rule["max"] and rule["step"] > 0)


def valid_schema(schema):
    return (isinstance(schema, dict) and 1 <= len(schema) <= 64
            and all(valid_rule(rule) for rule in schema.values()))


def unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate field.")
    return result


def accepted(rule, n):
    if type(n) is not int:
        return False
    if isinstance(rule, list):
        return n in rule
    return rule["min"] <= n <= rule["max"] and (n - rule["min"]) % rule["step"] == 0


def review(path, package):
    schema = package.manifest.get("save")
    if not valid_schema(schema):
        raise LaunchError("This app version does not support import.")
    limit = quota("data")
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        if not stat.S_ISREG(os.fstat(source.fileno()).st_mode):
            raise LaunchError("Choose a regular JSON file.")
        raw = source.read(limit + 1)
    if len(raw) > limit:
        raise LaunchError(f"Save exceeds the {limit:,} byte limit.")
    return validate(raw, schema)


def validate(raw, schema):
    try:
        text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
        values = json.loads(text, object_pairs_hook=unique)
    except (ValueError, RecursionError) as exc:
        raise LaunchError("Choose a valid UTF-8 JSON save with unique fields.") from exc
    if (not isinstance(values, dict) or values.keys() != schema.keys()
            or not all(accepted(rule, values[key]) for key, rule in schema.items())):
        raise LaunchError("Save fields or values do not match this app version.")
    return json.dumps(values, separators=(",", ":"))
