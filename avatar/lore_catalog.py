"""Strict, local catalog of the four runtime-safe False Bottom memory segments.

The workspace root is a host setting, not a participant input. Only the
fixed files in editorial/memory are read. Provenance fields are not paths
to resolve, and actor-only scene lines require a scene chosen by the host.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
import re
from typing import Pattern


class CatalogError(ValueError):
    """Invalid or missing runtime-safe catalog; never fall back to private files."""


_POLICY = {
    "world_core": (frozenset({"approved_world"}), "player"),
    "character_public": (frozenset({"prototype_visible", "approved_public"}), "player"),
    "acting": (frozenset({"acting_direction"}), "actor"),
    "scenes": (frozenset({"prototype_scene"}), "actor"),
}
_ROOT = Path(__file__).resolve().parents[1]
_MAX_FILE_BYTES = 128 * 1024
_MAX_ENTRIES = 64
_MAX_CUES = 12
_MAX_QUERY = 600
_KEYS = frozenset({"id", "status", "audience", "source", "text", "cues"})
_OPTIONAL = frozenset({"answer", "scene_id"})
_IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}\Z", re.ASCII)
_PRIVATE_SOURCE = re.compile(
    r"(?:^|[/\\])(?:author[-_]only|archives?|archived)(?:[/\\#]|$)", re.I
)
_GLOBAL_FLAGS = re.compile(r"^\(\?([aiLmsux]+)\)")
_NUMBERED_REFERENCE = re.compile(r"(?<!\\)\\[1-9][0-9]?(?![0-9])|\(\?\([1-9][0-9]*\)")


@dataclass(frozen=True, slots=True)
class Record:
    id: str
    segment: str
    text: str
    source: str
    answer: str | None
    scene_id: str | None
    _patterns: tuple[Pattern[str], ...] = field(repr=False)
    _combined: str | None = field(repr=False)


@dataclass(frozen=True, slots=True)
class Catalog:
    _world: tuple[Record, ...]
    _public: tuple[Record, ...]
    _acting: tuple[Record, ...]
    _scenes: tuple[Record, ...]

    def world_cards(self) -> tuple[dict[str, str], ...]:
        """Convert approved world facts into the legacy dialogue-card shape."""
        return tuple(
            {"id": r.id, "status": "world_core", "fact": r.text, "match": r._combined or r"(?!)"}
            for r in self._world
        )

    def match_world(self, line: str, *, limit: int = 3) -> tuple[Record, ...]:
        """Return approved world records in editorial order, with their provenance."""
        return _match(self._world, line, limit, "World")

    def match_public(self, line: str, *, limit: int = 3) -> tuple[Record, ...]:
        """Return public-character entries matched by this line, in editorial order."""
        return _match(self._public, line, limit, "Public")

    def acting_lines(self) -> tuple[str, ...]:
        """Return only acting directions, never present them as world facts."""
        return tuple(record.text for record in self._acting)

    def scene_lines(self, scene_id: str | None = None) -> tuple[str, ...]:
        """Caller must pass only an explicit, trusted host selection; None is off."""
        if scene_id is None:
            return ()
        if not isinstance(scene_id, str) or not _IDENTIFIER.fullmatch(scene_id):
            raise CatalogError("Host scene ID must be a valid catalog identifier.")
        return tuple(record.text for record in self._scenes if record.scene_id == scene_id)


def _match(records: tuple[Record, ...], line: str, limit: int, role: str) -> tuple[Record, ...]:
    if type(limit) is not int or limit < 0:
        raise CatalogError(f"{role} match limit must be a nonnegative integer.")
    if not isinstance(line, str):
        raise CatalogError(f"{role} match requires a string.")
    query = line[:_MAX_QUERY].strip()
    if not limit or not query:
        return ()
    found: list[Record] = []
    for record in records:
        if any((hit := cue.search(query)) and hit.end() > hit.start() for cue in record._patterns):
            found.append(record)
            if len(found) == limit:
                break
    return tuple(found)


def _unique_object(pairs):
    obj = {}
    for k, value in pairs:
        if k in obj:
            raise CatalogError("Duplicate JSON object key.")
        obj[k] = value
    return obj


def _non_json_constant(_):
    raise CatalogError("Non-JSON numeric constant.")


def _read_segment(memory: Path, segment: str):
    path = memory / f"{segment}.json"
    try:
        # The known name itself must be a real file: no symlink/junction into
        # author-only/archive, even inside the same workspace.
        if path.resolve(strict=True) != path or not path.is_file():
            raise CatalogError("Expected a regular file, not an alias.")
        with path.open("rb") as handle:
            raw = handle.read(_MAX_FILE_BYTES + 1)
        if len(raw) > _MAX_FILE_BYTES:
            raise CatalogError("Segment exceeds the size limit.")
        root = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=_unique_object,
                          parse_constant=_non_json_constant)
    except CatalogError as exc:
        raise CatalogError(f"{segment}.json: {exc}") from None
    except (OSError, ValueError, RuntimeError):
        raise CatalogError(f"{segment}.json: missing, unreadable, or invalid UTF-8 JSON.") from None
    if not isinstance(root, dict) or set(root) != {"schema", "segment", "entries"}:
        raise CatalogError(f"{segment}.json: expected exactly schema, segment, and entries.")
    if type(root["schema"]) is not int or root["schema"] != 1:
        raise CatalogError(f"{segment}.json: unsupported schema version.")
    if root["segment"] != segment:
        raise CatalogError(f"{segment}.json: misplaced segment.")
    entries = root["entries"]
    if not isinstance(entries, list) or len(entries) > _MAX_ENTRIES:
        raise CatalogError(f"{segment}.json: entries must be an array of at most {_MAX_ENTRIES} records.")
    return entries


def _string(value, field_name: str, max_length: int, location: str) -> str:
    if (not isinstance(value, str) or not value.strip() or len(value) > max_length
            or any(ord(c) < 32 and c not in "\n\r\t" for c in value)
            or any(0xD800 <= ord(c) <= 0xDFFF for c in value)):
        raise CatalogError(f"{location}: {field_name} must be a valid string of 1–{max_length} characters.")
    return value


def _identifier(value, field_name: str, location: str) -> str:
    if not isinstance(value, str) or not _IDENTIFIER.fullmatch(value):
        raise CatalogError(f"{location}: invalid {field_name}.")
    return value


def _scoped_flags(pattern: str) -> str:
    # Preserve standalone (?i)... flags when that regex is put into an alternative.
    flags = []
    while (match := _GLOBAL_FLAGS.match(pattern)) is not None:
        flags.extend(match[1])
        pattern = pattern[match.end():]
    return (f"(?{''.join(dict.fromkeys(flags))}:{pattern})" if flags else pattern)


def _cues(items, segment: str, location: str) -> tuple[tuple[Pattern[str], ...], str | None]:
    if not isinstance(items, list) or len(items) > _MAX_CUES:
        raise CatalogError(f"{location}: cues must be an array of at most {_MAX_CUES} regex strings.")
    if segment in {"world_core", "character_public"} and not items:
        raise CatalogError(f"{location}: a player record requires at least one cue.")
    originals = tuple(_string(value, "cue", 320, location) for value in items)
    if len(set(originals)) != len(originals):
        raise CatalogError(f"{location}: duplicate cue.")
    try:
        compiled = tuple(re.compile(cue, re.I) for cue in originals)
        if any(cue.search("") is not None for cue in compiled):
            raise CatalogError(f"{location}: a cue must not match an empty line.")
        combined = None
        if segment == "world_core":
            if len(originals) == 1:
                combined = originals[0]
            else:
                if any(_NUMBERED_REFERENCE.search(cue) for cue in originals):
                    raise CatalogError(f"{location}: numbered references are not supported in cue alternatives.")
                combined = "|".join(f"(?:{_scoped_flags(cue)})" for cue in originals)
            re.compile(combined, re.I)
    except (re.error, OverflowError, RecursionError):
        raise CatalogError(f"{location}: invalid or incompatible cue regex.") from None
    return compiled, combined


def _record(obj, segment: str, location: str) -> Record:
    if not isinstance(obj, dict) or not _KEYS <= set(obj) <= _KEYS | _OPTIONAL:
        raise CatalogError(f"{location}: fields outside the runtime record schema.")
    statuses, audience = _POLICY[segment]
    if not isinstance(obj["status"], str) or obj["status"] not in statuses:
        raise CatalogError(f"{location}: private or misplaced status.")
    if obj["audience"] != audience:
        raise CatalogError(f"{location}: private or misplaced audience.")

    identifier = _identifier(obj["id"], "ID", location)
    source = _string(obj["source"], "source", 512, location)
    if _PRIVATE_SOURCE.search(source):
        raise CatalogError(f"{location}: private or archived provenance is not allowed.")
    text = _string(obj["text"], "text", 1200, location)
    answer = _string(obj["answer"], "answer", 300, location) if "answer" in obj else None
    scene_id = None
    if "scene_id" in obj:
        if segment != "scenes":
            raise CatalogError(f"{location}: scene ID is outside the scenes segment.")
        scene_id = _identifier(obj["scene_id"], "scene ID", location)
    cues, combined = _cues(obj["cues"], segment, location)
    return Record(identifier, segment, text, source, answer, scene_id, cues, combined)


def load_catalog(root: Path | None = None) -> Catalog:
    """Load exactly four allowlisted segments or raise CatalogError as a whole."""
    try:
        base = (_ROOT if root is None else Path(root)).resolve(strict=True)
        memory = base / "editorial" / "memory"
        if memory.resolve(strict=True) != memory or not memory.is_dir():
            raise CatalogError("Runtime memory directory must not be an alias.")
    except CatalogError:
        raise
    except (OSError, ValueError, RuntimeError):
        raise CatalogError("Missing or invalid editorial/memory directory.") from None

    seen: set[str] = set()
    parts: dict[str, tuple[Record, ...]] = {}
    for segment in _POLICY:
        records = []
        for i, obj in enumerate(_read_segment(memory, segment), start=1):
            location = f"{segment}.json entry {i}"
            record = _record(obj, segment, location)
            if record.id in seen:
                raise CatalogError(f"{location}: duplicate record ID.")
            seen.add(record.id)
            records.append(record)
        parts[segment] = tuple(records)
    return Catalog(parts["world_core"], parts["character_public"], parts["acting"], parts["scenes"])
