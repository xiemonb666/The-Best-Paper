"""Synthetic registry and built-in venue resolution regressions."""

from itertools import product

import pytest

from paperstudio.venue import (
    VENUE_POLICIES,
    list_v12_venue_adapters,
    resolve_v12_venue_adapter,
    resolve_venue_against_registry,
    resolve_venue_policy,
)


def _row(
    key,
    venue="Vision Forum",
    year=2034,
    track="research",
    article_type="brief",
    phase="review",
):
    return {
        "key": key,
        "venue": venue,
        "year": year,
        "track": track,
        "article_type": article_type,
        "phase": phase,
    }


REVIEW = {"status": "REVIEW", "key": None}


def test_resolution_requires_uniqueness_across_all_dimensions():
    dimensions = {
        "year": [2032, 2033],
        "track": ["research", "datasets"],
        "article_type": ["brief", "extended_report"],
        "phase": ["review", "final_copy"],
    }
    rows = [
        _row(f"id:{i}", "3D Vision", *values)
        for i, values in enumerate(product(*dimensions.values()))
    ]
    for row in rows:
        expected = {"status": "RESOLVED", "key": row["key"]}
        query = {"name": "3d   VISION", **{k: row[k] for k in dimensions}}
        assert resolve_venue_against_registry(query, rows) == expected
        embedded = "{venue}{year} {track} {article_type} {phase}".format(**row).replace(
            "_", "-"
        )
        assert (
            resolve_venue_against_registry({"name": embedded}, rows[::-1]) == expected
        )
        for field, options in dimensions.items():
            partial = {k: v for k, v in query.items() if k != field}
            assert resolve_venue_against_registry(partial, rows) == REVIEW
            conflict = next(v for v in options if v != row[field])
            for selector in ({"key": row["key"]}, {"name": embedded}):
                assert (
                    resolve_venue_against_registry({**selector, field: conflict}, rows)
                    == REVIEW
                )


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ({"name": "Vision Forum"}, "base"),
        ({"name": "Vision Forum 2034 Brief"}, "base"),
        ({"name": "Vision Forum Brief"}, "other"),
        ({"name": "Vision Forum Brief", "year": 2034}, None),
        ({"name": "Vision Forum Brief", "key": "base"}, None),
        ({"name": "Vision Forum Letters"}, None),
        ({"name": "Vision Forum2035"}, None),
        ({"name": "Vision Forum 2034 2035"}, None),
        ({"name": "Vision Forum 2034 2034"}, None),
        ({"name": "Vision Forum", "year": "2034", "track": "research"}, "base"),
        ({"key": "base", "venue": "Vision Forum Brief"}, None),
        ({"key": "base", "track": "editorial"}, None),
        ({"key": "base", "year": True}, None),
        ({"key": "base", "phase": "final copy"}, None),
        ({"key": "base", "article_type": "full"}, None),
        ({"key": "base", "name": "   "}, None),
        ({"key": "base", "name": "Vision Forum", "phase": "review"}, "base"),
        ({"name": "Vision Forum", "key": "missing"}, None),
        ({"name": "Vision Forum", "yeer": 2035}, None),
        ({"year": 2034}, None),
        ({}, None),
    ],
)
def test_canonical_name_wins_over_a_possible_qualifier(query, expected):
    # One venue's name is also another's venue name followed by its article type.
    rows = [
        _row("base"),
        _row("other", "Vision Forum Brief", 2035, article_type="invited"),
    ]
    for registry in (rows, rows[::-1]):
        got = resolve_venue_against_registry(query, registry)
        assert got == ({"status": "RESOLVED", "key": expected} if expected else REVIEW)


def test_bad_or_ambiguous_registry_does_not_silently_select_a_row():
    for rows in (
        [],
        [_row("x"), _row("x")],
        [_row("x"), _row("y")],
        [_row("x"), _row("x", year=2035)],
        [_row("x", phase="")],
    ):
        assert (
            resolve_venue_against_registry({"name": "Vision Forum 2034"}, rows)
            == REVIEW
        )


def test_real_policy_ids_are_subject_to_the_same_constraints_as_names():
    for key, policy in VENUE_POLICIES.items():
        assert resolve_venue_policy(key) == policy
        assert resolve_venue_policy(key, year=policy.year + 1) is None
        assert resolve_venue_policy(key, phase="rebuttal") is None
        assert resolve_venue_policy(key, track="unlisted") is None
        assert resolve_venue_policy(key, article_type="unlisted") is None
        assert (
            resolve_venue_policy(
                policy.venue,
                year=policy.year,
                phase=policy.submission_phase,
                track=policy.track,
                article_type=policy.article_type,
            )
            == policy
        )


def test_real_names_aliases_and_incomplete_queries():
    assert resolve_venue_policy("ICML") is None
    assert resolve_venue_policy("ICML2026") is None  # Two phases are registered.
    assert (
        resolve_venue_policy("ICML 2026", phase="initial")
        == VENUE_POLICIES["icml_2026_initial"]
    )
    assert resolve_venue_policy("ICML2026", year=2027, phase="initial") is None
    assert resolve_venue_policy("ACL 2026") is None
    assert (
        resolve_venue_policy("ACL 2026 short")
        == VENUE_POLICIES["acl_2026_short_initial"]
    )
    assert resolve_venue_policy("ACL 2026 short", article_type="long") is None
    assert resolve_venue_policy("Nature Methods") is None
    assert (
        resolve_venue_policy("Nature Machine Intelligence")
        == VENUE_POLICIES["nature_mi_article"]
    )
    assert (
        resolve_venue_policy("Nature Communications")
        == VENUE_POLICIES["nature_comms_article"]
    )
    assert resolve_venue_policy("ncomms", phase="camera_ready") is None
    assert (
        resolve_venue_policy("NIPS 2026", phase="camera_ready")
        == VENUE_POLICIES["neurips_2026_camera_ready"]
    )


def test_adapter_selection_never_ignores_stage_or_year():
    for bundle in list_v12_venue_adapters():
        rule = bundle.official
        assert resolve_v12_venue_adapter(rule.adapter_id) == bundle
        assert resolve_v12_venue_adapter(rule.adapter_id, year=rule.year + 1) is None
        assert resolve_v12_venue_adapter(rule.venue, stage="unlisted") is None
        assert resolve_v12_venue_adapter(rule.adapter_id, stage="unlisted") is None
    assert resolve_v12_venue_adapter("ICML 2027") is None
