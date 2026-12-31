"""Opaque signatures for known embargoed material. Never quote matches in errors."""

from hashlib import sha256
import re


# Keys are byte lengths after case and whitespace normalization.
_SIGNATURES = {
    6: {
        "41429d8c20b432db888d0023df52ff100714df32a3b722366ab3d50b0b0b88e6",
        "c4ab226bfc7c6c1efdea8093f61c5cbd6ea36104d536b65766ad8687a5d0dec5",
    },
    11: {
        "46b46abd1fc76c6bb6ec8087ec52efee71c6b2fc96d31a2b8cc5aefbd7d19c4b",
        "93588fd30258c4eaf72bc6b002f025c681c39edf73ef249f727d7504d9fbf67c",
        "031364a5bc3869d308c9b8a215613acb6f0503147a8f37f25442a2edad2c8509",
    },
    15: {"65cfb1ef842827e632e70c7912550656bf7c3361cee88457f053b204b5416453"},
    27: {"c28e2a5f702992129c970d4a087b54ce691a66cbafcfbcce0abb22be27a69449"},
    29: {"8a4095c020ea6dd577982cd9d538c4fe72ca2e8d8f76ad04f3b533ac8eabcab9"},
    30: {"db02586b50fd94c899ed3e8bd39d2390abdb189aab67481a21168c8f13af3279"},
    34: {"55b93819bd092e1e7885aafdc309eb371056e25be406d61fb3dc7ac5e70dc758"},
    37: {"d2a388fa765d11bcf0367decf0a7f85f6fadd1498306fabbbbf115f16d6a1ffb"},
    42: {"d7189bf9fd4e8061b85c9bd5b29399a8e36d1b17a7fc967d39f0ee54e977357f"},
    47: {"80e88cc04b0ea585b1fc3a6b15a9483f0ddb0ebff0f49579def7ecf64488e37b"},
    48: {"c532df707efc6b8f4a621a480172ef84330437b5a3b4365b2f81be2c806693f0"},
}
_CANDIDATES = re.compile(
    rb"(?=(\d{4}/\d|[a-z]\d(?:_[a-z]{8}|-[a-z]\d\d-[a-z]{4})|"
    rb"[a-z]{3} [a-z]{5}-[a-z]{4} [a-z]{8} [a-z]{3}|"
    rb"[a-z]\d'[a-z] \d\d[a-z] [a-z]{5} / \d\d[a-z] [a-z]{8}|"
    rb"[a-z]{5} [a-z]{8} [a-z]{8} [a-z]{6}|[a-z]{6} [a-z]{3} [a-z]{13} [a-z]{6} [a-z]{5}|"
    rb"[a-z]{8} [a-z]{10} (?:[a-z]{6} [a-z]{5} [a-z]{3} [a-z]{5}|[a-z]{5} [a-z]{6} [a-z]{6} [a-z]{7})|"
    rb"[a-z]{7} [a-z]{3} [a-z]{5} [a-z]{5} [a-z]{5} [a-z]{4} [a-z] [a-z]{6} [a-z]{4}|"
    rb"[a-z]\d\d_[a-z]{7}_[a-z]{3}|[a-z]{5} [a-z]{8} [a-z]{4} [a-z]{6} [a-z]{7}))"
)


def private_phrase_hits(data: bytes) -> list[str]:
    """Match inside longer paths, line-wrapped prose and UTF-16 text."""
    normalized = b" ".join(data.replace(b"\0", b"").lower().split())
    hits = set()
    for match in _CANDIDATES.finditer(normalized):
        candidate = match[1]
        digest = sha256(candidate).hexdigest()
        if digest in _SIGNATURES.get(len(candidate), ()):
            hits.add(digest)
    return sorted(hits)
