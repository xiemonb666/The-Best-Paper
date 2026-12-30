"""Paper Studio v12.0 Anti-Goodhart 4-Channel Evaluation, Isolation, Red-Team Scorer Attacks & Human Blind-Read Kit (§8, §9)."""

from .channels import (
    ChannelVerdict,
    DevDiagnosticObservation,
    EvaluationChannel,
    FourChannelEvaluationBoard,
    HeldOutEvalRecord,
    HumanReaderEvidence,
    MechanicalCheckSummary,
    evaluate_four_channel_board,
)
from .human_kit import (
    BlindReadArm,
    HumanResponseRecord,
    TransferScenarioPair,
    aggregate_human_responses,
    build_human_blind_read_kit,
)
from .isolation import (
    FrozenEvaluationBundle,
    IsolationAuditReceipt,
    IsolationLevel,
    freeze_evaluation_bundle,
    record_leak_or_tuning_downgrade,
    verify_least_privilege_isolation,
)
from .redteam import (
    AdversarialAttackCase,
    AdversarialAttackFamily,
    RedTeamAuditReport,
    RedTeamCaseOutcome,
    build_six_family_redteam_cases,
    run_redteam_attack_suite,
)

__all__ = [
    "AdversarialAttackCase",
    "AdversarialAttackFamily",
    "BlindReadArm",
    "ChannelVerdict",
    "DevDiagnosticObservation",
    "EvaluationChannel",
    "FourChannelEvaluationBoard",
    "FrozenEvaluationBundle",
    "HeldOutEvalRecord",
    "HumanReaderEvidence",
    "HumanResponseRecord",
    "IsolationAuditReceipt",
    "IsolationLevel",
    "MechanicalCheckSummary",
    "RedTeamAuditReport",
    "RedTeamCaseOutcome",
    "TransferScenarioPair",
    "aggregate_human_responses",
    "build_human_blind_read_kit",
    "build_six_family_redteam_cases",
    "evaluate_four_channel_board",
    "freeze_evaluation_bundle",
    "record_leak_or_tuning_downgrade",
    "run_redteam_attack_suite",
    "verify_least_privilege_isolation",
]
