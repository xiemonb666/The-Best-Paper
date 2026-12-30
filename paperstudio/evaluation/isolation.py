"""Evaluation freeze, least-privilege isolation verification, and automatic leakage downgrade (v12.0 §8.2)."""

from __future__ import annotations

import secrets
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

IsolationLevel = Literal[
    "PHYSICAL_AIRGAP",
    "LOGICAL_SEPARATION_INTERNAL_SIMULATION",
]


class FrozenEvaluationBundle(Schema):
    schema_version: str = "12.0"
    bundle_id: str
    frozen_at_utc: str
    isolation_level: IsolationLevel
    status: Literal["HELDOUT_LOCKED", "PUBLIC_REGRESSION_EXAMPLE"] = "HELDOUT_LOCKED"
    primary_question: str
    stopping_condition: str
    arm_digests: dict[str, str] = Field(default_factory=dict)
    blind_code_to_arm: dict[str, str] = Field(default_factory=dict)
    downgrade_history: list[str] = Field(default_factory=list)


class IsolationAuditReceipt(Schema):
    bundle_id: str
    writer_allowed_root: str
    protected_eval_path: str
    unauthorized_read_blocked: bool
    isolation_level: IsolationLevel
    detail: str


def freeze_evaluation_bundle(
    *,
    arms: dict[str, bytes],
    primary_question: str,
    stopping_condition: str,
    isolation_level: IsolationLevel = "LOGICAL_SEPARATION_INTERNAL_SIMULATION",
    seed_bytes: bytes | None = None,
) -> FrozenEvaluationBundle:
    """Freeze exact artifact digests and opaque anonymous blind codes BEFORE generating tasks (§8.2.3)."""
    if len(arms) < 2:
        raise ValueError("Need at least two arms (e.g. original + candidate) to freeze an evaluation bundle.")
    digests = {name: sha256(data).hexdigest() for name, data in sorted(arms.items())}
    blind_map: dict[str, str] = {}
    for idx, name in enumerate(sorted(arms.keys())):
        if seed_bytes is not None:
            tok = sha256(seed_bytes + name.encode("utf-8")).hexdigest()[:8].upper()
        else:
            tok = secrets.token_hex(4).upper()
        blind_map[f"DOC-{idx + 1:02d}-{tok}"] = name
    bundle_sig = sha256(("|".join(f"{k}:{v}" for k, v in digests.items())).encode("utf-8")).hexdigest()[:12]
    return FrozenEvaluationBundle(
        bundle_id=f"eval-{bundle_sig}",
        frozen_at_utc=datetime.now(timezone.utc).isoformat(),
        isolation_level=isolation_level,
        status="HELDOUT_LOCKED",
        primary_question=primary_question,
        stopping_condition=stopping_condition,
        arm_digests=digests,
        blind_code_to_arm=blind_map,
    )


def verify_least_privilege_isolation(
    *,
    bundle_id: str,
    writer_allowed_root: str | Path,
    protected_eval_path: str | Path,
    isolation_level: IsolationLevel = "LOGICAL_SEPARATION_INTERNAL_SIMULATION",
) -> IsolationAuditReceipt:
    """Verify BOTH directory separation AND real read-access enforcement on protected held-out paths (§8.2.1, E04)."""
    writer_root = Path(writer_allowed_root).resolve()
    eval_path = Path(protected_eval_path).resolve()
    try:
        eval_path.relative_to(writer_root)
        inside_writer = True
    except ValueError:
        inside_writer = False

    # Probe actual OS read access in the current process: if readable here, do NOT claim unauthorized_read_blocked=True!
    can_read_in_process = False
    if eval_path.exists():
        try:
            if eval_path.is_file():
                with eval_path.open("rb") as fh:
                    fh.read(1)
                can_read_in_process = True
            elif eval_path.is_dir():
                list(eval_path.iterdir())
                can_read_in_process = True
        except PermissionError:
            can_read_in_process = False
        except OSError:
            can_read_in_process = False

    blocked = (not inside_writer) and (not can_read_in_process)
    effective_level: IsolationLevel = (
        "PHYSICAL_AIRGAP" if (isolation_level == "PHYSICAL_AIRGAP" and blocked) else "LOGICAL_SEPARATION_INTERNAL_SIMULATION"
    )
    if inside_writer:
        detail = f"ISOLATION BREACH: protected path {eval_path} lies inside writer root {writer_root}!"
    elif can_read_in_process:
        detail = (
            f"DIRECTORY SEPARATION ONLY (NOT OS-ENFORCED): protected path {eval_path} is outside {writer_root}, "
            "but remains readable in the current process — downgraded to LOGICAL_SEPARATION_INTERNAL_SIMULATION."
        )
    else:
        detail = "Protected held-out evaluation path is outside writer root and unreadable from the current process."

    return IsolationAuditReceipt(
        bundle_id=bundle_id,
        writer_allowed_root=str(writer_root),
        protected_eval_path=str(eval_path),
        unauthorized_read_blocked=blocked,
        isolation_level=effective_level,
        detail=detail,
    )


def record_leak_or_tuning_downgrade(
    bundle: FrozenEvaluationBundle,
    *,
    reason: str,
) -> FrozenEvaluationBundle:
    """Any leaked, inspected, or tuned held-out bundle AUTOMATICALLY downgrades to PUBLIC_REGRESSION_EXAMPLE (§8.2.5)."""
    stamp = datetime.now(timezone.utc).isoformat()
    return bundle.model_copy(
        update={
            "status": "PUBLIC_REGRESSION_EXAMPLE",
            "downgrade_history": [*bundle.downgrade_history, f"[{stamp}] DOWNGRADED: {reason}"],
        }
    )
