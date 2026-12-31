# resources/lib/persistence.py
"""Versioned, reversible persistence documents used by profile state.

Legacy delimiter files remain readable.  New writers emit a compact JSON
container with an explicit kind/version header so untrusted field values can
contain arbitrary separators without changing record boundaries.
"""
from __future__ import annotations

import json
import math
from typing import Any


class PersistenceFormatError(ValueError):
    """The current document is recognized but malformed or unsupported."""


class UnsupportedPersistenceVersion(PersistenceFormatError):
    """The document uses a format this addon cannot safely interpret."""


_HEADER = 'ATL-JSON'
_CODEC_VERSION = 1


def has_document_header(data: str | bytes) -> bool:
    if isinstance(data, bytes):
        try:
            data = data.decode('utf-8')
        except UnicodeDecodeError as error:
            raise PersistenceFormatError('document is not UTF-8') from error
    return isinstance(data, str) and data.startswith(_HEADER + '\t')


def encode_document(kind: str, version: int, payload: Any) -> str:
    """Encode one compact deterministic document."""
    if not isinstance(kind, str) or not kind or '\t' in kind or '\n' in kind:
        raise ValueError('invalid persistence kind')
    try:
        version = int(version)
    except (TypeError, ValueError) as error:
        raise ValueError('invalid persistence version') from error
    if version < 1:
        raise ValueError('invalid persistence version')
    try:
        body = json.dumps(
            payload, ensure_ascii=False, separators=(',', ':'),
            sort_keys=True, allow_nan=False,
        )
    except (TypeError, ValueError) as error:
        raise PersistenceFormatError('payload is not finite JSON data') from error
    return '%s\t%d\t%s\t%d\n%s\n' % (
        _HEADER, _CODEC_VERSION, kind, version, body,
    )


def _reject_constant(value: str) -> None:
    raise PersistenceFormatError('non-finite JSON number: %s' % value)


def _parse_finite_float(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise PersistenceFormatError('non-finite JSON number: %s' % value)
    return result


def _object_pairs(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise PersistenceFormatError('duplicate JSON key: %s' % key)
        result[key] = value
    return result


def decode_document(
    data: str | bytes,
    kind: str,
    supported_versions: frozenset[int] | set[int] | tuple[int, ...],
) -> tuple[int, Any] | None:
    """Decode a current document, or return None for a legacy document.

    A recognized header never falls through to a legacy parser.  This is
    what makes corrupt/unsupported current state fail closed instead of being
    silently reinterpreted as delimiter text.
    """
    if not has_document_header(data):
        return None
    if isinstance(data, bytes):
        data = data.decode('utf-8')
    header, separator, body = data.partition('\n')
    if not separator:
        raise PersistenceFormatError('persistence header has no body')
    fields = header.split('\t')
    if len(fields) != 4 or fields[0] != _HEADER:
        raise PersistenceFormatError('malformed persistence header')
    try:
        codec_version = int(fields[1])
    except (TypeError, ValueError) as error:
        raise PersistenceFormatError('malformed codec version') from error
    if codec_version != _CODEC_VERSION:
        raise UnsupportedPersistenceVersion('unsupported codec version')
    if fields[2] != kind:
        raise PersistenceFormatError('wrong persistence kind')
    try:
        version = int(fields[3])
    except (TypeError, ValueError) as error:
        raise PersistenceFormatError('malformed schema version') from error
    if version not in set(supported_versions):
        raise UnsupportedPersistenceVersion('unsupported schema version')
    try:
        payload = json.loads(
            body.rstrip('\r\n'),
            object_pairs_hook=_object_pairs,
            parse_constant=_reject_constant,
            parse_float=_parse_finite_float,
        )
    except PersistenceFormatError:
        raise
    except (TypeError, ValueError) as error:
        raise PersistenceFormatError('malformed JSON body') from error
    return version, payload
