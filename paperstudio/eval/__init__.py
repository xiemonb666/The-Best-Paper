"""Blind reader probes, anonymized A/B pairing, and separated-evidence evaluation."""

from .blind_lab import (
    BlindEvaluator,
    ProbeBundle,
    ReaderRecord,
    EvidenceChannel,
    generate_probe_bundle,
    pair_blind_versions,
    score_blind_study,
)

__all__ = [
    "BlindEvaluator",
    "ProbeBundle",
    "ReaderRecord",
    "EvidenceChannel",
    "generate_probe_bundle",
    "pair_blind_versions",
    "score_blind_study",
]
