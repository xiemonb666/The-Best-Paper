"""Optional opaque signature registry for caller-configured embargo checks.

Never ships hardcoded third-party manuscript fingerprints in the public package,
and never quotes matched bytes in error messages.
"""

from hashlib import sha256


# Keys are byte lengths after case and whitespace normalization.
# Empty by default in the public package; callers or test suites may register
# opaque SHA-256 digests without embedding plaintext embargoed material.
_SIGNATURES: dict[int, set[str]] = {}


def private_phrase_hits(data: bytes) -> list[str]:
    """Match registered opaque digests inside paths, line-wrapped prose, and UTF-16 text."""
    if not _SIGNATURES:
        return []
    normalized = b" ".join(data.replace(b"\0", b"").lower().split())
    total = len(normalized)
    if not total:
        return []
    hits: set[str] = set()
    # Check candidate starts at non-alphanumeric boundaries so wrapped prose,
    # quotes, and path components match cleanly without false substring noise.
    starts = [0] + [
        i for i in range(1, total)
        if not (48 <= normalized[i - 1] <= 57 or 97 <= normalized[i - 1] <= 122)
    ]
    for length, digests in _SIGNATURES.items():
        if not digests or length <= 0 or length > total:
            continue
        limit = total - length
        for i in starts:
            if i > limit:
                break
            digest = sha256(normalized[i : i + length]).hexdigest()
            if digest in digests:
                hits.add(digest)
    return sorted(hits)
