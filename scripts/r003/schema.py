"""A small JSON Schema (2020-12 subset) validator for task/R003/event.schema.json.

Supports exactly the keywords the event contract uses: $ref to #/$defs, type, const,
enum, required, properties, additionalProperties:false, pattern, minLength, maxLength,
minimum, uniqueItems, items, contains and allOf/if/then. Unknown keywords are ignored.
Errors are reported as a sorted list of "path: message" strings.
"""
import re


class SchemaError(ValueError):
    def __init__(self, errors):
        self.errors = sorted(errors)
        super().__init__("; ".join(self.errors[:5]) + ("" if len(self.errors) <= 5 else f"; +{len(self.errors) - 5} more"))


def _resolve(root, ref):
    if not ref.startswith("#/"):
        raise ValueError("Only local $ref is supported: " + ref)
    node = root
    for part in ref[2:].split("/"):
        node = node[part.replace("~1", "/").replace("~0", "~")]
    return node


def _type_ok(value, name):
    if name == "object":
        return isinstance(value, dict)
    if name == "array":
        return isinstance(value, list)
    if name == "string":
        return isinstance(value, str)
    if name == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if name == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if name == "boolean":
        return isinstance(value, bool)
    if name == "null":
        return value is None
    raise ValueError("Unknown type " + name)


def _check(value, schema, root, path, errors):
    if "$ref" in schema:
        _check(value, _resolve(root, schema["$ref"]), root, path, errors)
    if "type" in schema:
        names = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(value, n) for n in names):
            errors.append(f"{path}: expected {'/'.join(names)}, got {type(value).__name__}")
            return
    if "const" in schema and value != schema["const"]:
        errors.append(f"{path}: expected const {schema['const']!r}")
    if "enum" in schema and value not in schema["enum"]:
        errors.append(f"{path}: {value!r} not in enum")
    if isinstance(value, dict):
        for key in schema.get("required", []):
            if key not in value:
                errors.append(f"{path}: missing required {key!r}")
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append(f"{path}: additional property {key!r}")
        for key, sub in props.items():
            if key in value:
                _check(value[key], sub, root, f"{path}/{key}", errors)
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append(f"{path}: {value!r} does not match {schema['pattern']}")
        if len(value) < schema.get("minLength", 0) or len(value) > schema.get("maxLength", 1 << 30):
            errors.append(f"{path}: length {len(value)} out of range")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if value < schema.get("minimum", -1e308):
            errors.append(f"{path}: {value} below minimum {schema['minimum']}")
    if isinstance(value, list):
        if schema.get("uniqueItems") and len(value) != len({_hashable(v) for v in value}):
            errors.append(f"{path}: items not unique")
        if "items" in schema:
            for i, item in enumerate(value):
                _check(item, schema["items"], root, f"{path}/{i}", errors)
        if "contains" in schema:
            least = schema.get("minContains", 1)
            hits = 0
            for item in value:
                sub = []
                _check(item, schema["contains"], root, path + "/*", sub)
                hits += not sub
            if hits < least:
                errors.append(f"{path}: fewer than {least} matching item(s)")
    for sub in schema.get("allOf", []):
        _check(value, sub, root, path, errors)
    if "if" in schema:
        probe = []
        _check(value, schema["if"], root, path, probe)
        if not probe and "then" in schema:
            _check(value, schema["then"], root, path, errors)
        if probe and "else" in schema:
            _check(value, schema["else"], root, path, errors)


def _hashable(v):
    if isinstance(v, dict):
        return ("d", tuple(sorted((k, _hashable(x)) for k, x in v.items())))
    if isinstance(v, list):
        return ("l", tuple(_hashable(x) for x in v))
    return ("s", type(v).__name__, v)


def validate(instance, schema):
    """Raise SchemaError when instance violates schema; return instance otherwise."""
    errors = []
    _check(instance, schema, schema, "$", errors)
    if errors:
        raise SchemaError(errors)
    return instance
