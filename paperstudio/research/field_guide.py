"""Paper Studio v16 — Universal AI Contribution & Domain Review Matrix (8 Contributions x 22 Domains).

Supports venue-independent, claim-level multi-label scientific auditing across all AI research
subfields (theory, optimization, architecture, vision, NLP, multimodal, generative, speech,
retrieval, RL, agents, robotics, ML systems, federated/continual, datasets/benchmarks,
reliability/fairness, causality/SciML, clinical/medical AI, climate/physics, and HCI/AI).
"""

from __future__ import annotations

from typing import Any

CONTRIBUTION_GUIDE: dict[str, dict[str, str]] = {
    "new_problem_or_formulation": {
        "label_en": "New Problem, Task, or Formulation",
        "label_zh": "提出新问题、任务或表述",
        "evidence_to_guard": "Show why existing formulations cannot represent a real decision, with two cases where the old metric ties but the new decision diverges.",
        "exposition_priority": "Stage a concrete choice that exposes the old formulation's blind spot before writing formal definitions.",
    },
    "algorithm_or_architecture": {
        "label_en": "Algorithm or Architecture Construction",
        "label_zh": "构造算法或架构",
        "evidence_to_guard": "Test whether the closest baseline reproduces the substantive gain once the key proposed operation is ablated at matched budget.",
        "exposition_priority": "Present a minimal runnable instance or exact baseline reduction before general equations and complexity.",
    },
    "mechanism_explanation": {
        "label_en": "Mechanism Discovery or Explanation",
        "label_zh": "揭示机制",
        "evidence_to_guard": "Verify that two competing explanations predict opposite outcomes under a targeted intervention.",
        "exposition_priority": "Contrast the competing explanations and their diverging predictions before revealing experimental outcomes.",
    },
    "theorem_bound_or_impossibility": {
        "label_en": "Theorem, Bound, or Impossibility Result",
        "label_zh": "定理、界或不可能性",
        "evidence_to_guard": "Maintain exact 1-to-1 correspondence across assumptions, comparison classes, quantifier order, and bounds; necessity claims require independent proof or counterexample.",
        "exposition_priority": "Highlight the counterintuitive obstruction with a minimal finite example showing which assumption carries the weight.",
    },
    "dataset_benchmark_or_measurement": {
        "label_en": "Dataset, Benchmark, or Measurement Method",
        "label_zh": "数据、基准或测量方法",
        "evidence_to_guard": "Audit construct definition, sampling unit, annotation quality, leakage risk, and discriminative power over existing benchmarks.",
        "exposition_priority": "Show a concrete decision where older evaluations misrank systems while the new measurement separates them.",
    },
    "systems_or_engineering": {
        "label_en": "Systems & Hardware-Software Co-Design",
        "label_zh": "系统和工程贡献",
        "evidence_to_guard": "Measure end-to-end resource use, queuing, and failure/tail-latency distributions under fixed load and quality constraints.",
        "exposition_priority": "Break down end-to-end cost and explicitly mark the first operating regime where the system degrades.",
    },
    "empirical_finding_or_negative_result": {
        "label_en": "Empirical Finding, Reproduction, or Negative Result",
        "label_zh": "经验发现、复现或负结果",
        "evidence_to_guard": "Report detectable effect sizes, search/tuning budgets, failure samples, alternative causes, and statistical uncertainty.",
        "exposition_priority": "State clearly which expectation failed and which competing hypotheses remain open.",
    },
    "survey_or_unified_framework": {
        "label_en": "Survey, Position, or Unifying Framework",
        "label_zh": "综述、观点与统一框架",
        "evidence_to_guard": "Document inclusion boundaries, counterexamples, dissenting perspectives, and phenomena the framework cannot unify.",
        "exposition_priority": "Compare competing interpretations on one shared set of phenomena and name the next decisive study.",
    },
}

DOMAIN_GUIDE: dict[str, dict[str, str]] = {
    "learning_theory_stats": {
        "label_en": "Learning Theory & Statistics",
        "label_zh": "学习理论与统计",
        "strong_rival_and_trap": "Strongest known bound under identical information, observation model, and loss; check whether upper and lower bounds target mismatched distribution classes.",
        "decisive_check": "Reduce to two hypotheses or minimal dimension, expand quantifier order explicitly, and test degenerate parameter limits for missing constants or feasibility conditions.",
        "reader_boundary": "Separate proven, gap-open, and infeasible parameter regimes; average guarantees do not imply per-instance guarantees.",
    },
    "optimization": {
        "label_en": "Optimization",
        "label_zh": "优化",
        "strong_rival_and_trap": "Mature optimizers with equal tuning budget for learning rate, preconditioning, and initialization; account for per-step oracle cost differences.",
        "decisive_check": "Test coordinate/scale invariance on a known quadratic, then compare on real tasks by BOTH gradient evaluations and wall-clock time.",
        "reader_boundary": "Local toy trajectories explain mechanism only; lower training loss does not imply better generalization.",
    },
    "architectures_dynamic_compute": {
        "label_en": "Compute Architecture & Dynamic Computation",
        "label_zh": "计算架构与动态计算",
        "strong_rival_and_trap": "Budget-matched dense models and simple routing baselines; separate parameter count, active FLOPs, and memory bandwidth.",
        "decisive_check": "Permute sample-to-route assignments while preserving layer activation loads (and retrain control if out-of-distribution).",
        "reader_boundary": "Distinguish training gradient flow from inference data flow; local sensitivity alone does not prove causal necessity.",
    },
    "representation_ssl_transfer": {
        "label_en": "Self-Supervised Learning, Representation & Transfer",
        "label_zh": "自监督、表示与迁移",
        "strong_rival_and_trap": "Strong representations matched on deduplicated data, augmentations, backbone, and pretraining budget; beware high-capacity probes learning the task themselves.",
        "decisive_check": "Freeze representations and compare nearest-neighbor retrieval, linear probe, and fine-tuning across low-label and OOD splits to check rank stability.",
        "reader_boundary": "Show transfer matrices including failure cells; 2D cluster plots are exploratory prompts only.",
    },
    "graph_geometric_ml": {
        "label_en": "Graph & Geometric Learning",
        "label_zh": "图学习与几何学习",
        "strong_rival_and_trap": "Feature-only MLPs, simple label/feature propagation, and compute-matched baselines; beware future-neighbor or transductive test-node leakage.",
        "decisive_check": "Re-evaluate under strict temporal/neighborhood visibility and challenge structural claims via degree-preserving rewiring or label-preserving group transforms.",
        "reader_boundary": "Transductive gains do not prove inductive generalization to unseen graphs.",
    },
    "vision_video_3d": {
        "label_en": "Vision, Video & 3D",
        "label_zh": "视觉、视频与三维",
        "strong_rival_and_trap": "Strong static backbones, pixel-budget-matched multi-frame baselines, and geometric priors; check for same-object or adjacent-frame split leakage.",
        "decisive_check": "Resplit strictly by instance/scene and run label-preserving background swaps (and temporal shuffling where order is non-defining).",
        "reader_boundary": "Show matched occlusion, scale, and cross-view failures side-by-side; single-view metrics do not prove 3D consistency.",
    },
    "nlp_llm": {
        "label_en": "Language Models & NLP",
        "label_zh": "语言模型与自然语言处理",
        "strong_rival_and_trap": "Strong models matched on corpus access, tokenization cost, retrieval, and inference compute; beware benchmark pattern leakage.",
        "decisive_check": "Flip one decisive fact in a fresh document, shuffle evidence positions, and test equivalent paraphrases for synchronized answer/evidence/abstention updates.",
        "reader_boundary": "Familiar benchmark scores do not establish novel-rule generalization.",
    },
    "multimodal_vlm": {
        "label_en": "Multimodal & Vision-Language",
        "label_zh": "多模态与视觉语言",
        "strong_rival_and_trap": "Unimodal baselines, late fusion, and resolution-matched rivals; language priors, filenames, or OCR text can solve items without grounding.",
        "decisive_check": "Run 2x2 counterfactuals (fix question swap image; fix image swap question) on items strictly requiring joint evidence.",
        "reader_boundary": "Attention heatmaps show localization cues only, never standalone causal proof.",
    },
    "generative_modeling": {
        "label_en": "Generative Modeling",
        "label_zh": "生成建模",
        "strong_rival_and_trap": "Strong samplers matched on data, conditioning, tuning, and inference NFE; guidance, reranking, and rejection sampling hide compute cost.",
        "decisive_check": "Fix evaluation sample set and filtering policy, sweep NFE, and report fidelity, coverage, memorization/duplication, conditioning accuracy, and failure rate together.",
        "reader_boundary": "Surrogate loss gains do not guarantee monotonic perceptual or coverage improvements.",
    },
    "speech_audio": {
        "label_en": "Speech & Audio",
        "label_zh": "语音与音频",
        "strong_rival_and_trap": "Channel- and sample-rate-matched acoustic baselines controlling LM/decoder; recording conditions can proxy for speaker identity.",
        "decisive_check": "Split strictly by speaker and recording session, cross noise/accent conditions, and verify automatic scores against blind listener tests.",
        "reader_boundary": "WER reductions do not substitute for naturalness or cross-accent fairness.",
    },
    "retrieval_recsys_ranking": {
        "label_en": "Retrieval, Recommendation & Ranking",
        "label_zh": "检索、推荐和排序",
        "strong_rival_and_trap": "Strong retrievers/rankers matched on index freshness, candidate pools, and negative sampling; logs reflect historical exposure policy.",
        "decisive_check": "Freeze candidates while swapping ranker, then freeze ranker while swapping retriever; compare full-corpus vs sampled evaluation and cold-start items.",
        "reader_boundary": "Offline relevance gains do not automatically imply online causal lift.",
    },
    "rl_offline_decision": {
        "label_en": "Reinforcement Learning & Offline Decision Making",
        "label_zh": "强化学习与离线决策",
        "strong_rival_and_trap": "Strong policies and behavior cloning matched on environment interactions, hyperparameter search, and model queries; offline logs omit unseen actions.",
        "decisive_check": "Swap estimators on identical logged trajectories to inspect support coverage and return quantiles; verify OPE bias with independent rollouts when allowed.",
        "reader_boundary": "Never assert superiority for out-of-support actions from a single off-policy estimator.",
    },
    "agents_tool_use": {
        "label_en": "Agents & Tool Use",
        "label_zh": "智能体与工具使用",
        "strong_rival_and_trap": "Direct pipelines and simple scripts with identical tools, context, retries, and budget; watch for cache hits, human interventions, or leftover state.",
        "decisive_check": "Run fresh tasks from clean snapshots, then flip one decisive tool-output fact in a controlled copy and verify final environment state.",
        "reader_boundary": "Report pass@1 separately from multi-try pass@k; self-reported completion never replaces verified environment state.",
    },
    "robotics_embodied": {
        "label_en": "Robotics & Embodied Learning",
        "label_zh": "机器人与具身学习",
        "strong_rival_and_trap": "Classical controllers or strong policies under identical hardware, control rate, demonstrations, and reset rules; watch for manual resets and latency.",
        "decisive_check": "Fix initial state distribution and stratify occlusion, actuation delay, and object variation counting failures and interventions per independent episode.",
        "reader_boundary": "Simulation success supports simulated dynamics only; cherry-picked videos do not estimate reliability.",
    },
    "ml_systems_hw": {
        "label_en": "ML Systems & Hardware-Software Co-Design",
        "label_zh": "机器学习系统与软硬件协同",
        "strong_rival_and_trap": "Well-tuned compiled, batched, and cached baselines at identical accuracy; watch for async timing bugs, dropped timeouts, and batch-size mismatches.",
        "decisive_check": "Replay identical request traces fixing runtime while swapping algorithm, then fixing algorithm while swapping runtime; record warmup, timeouts, throughput, and p95/p99 tail latency.",
        "reader_boundary": "Kernel microbenchmark speedups do not equal end-to-end serving speedups; lower mean latency does not guarantee lower tail latency.",
    },
    "continual_federated": {
        "label_en": "Continual, Distributed & Federated Learning",
        "label_zh": "持续、分布式与联邦学习",
        "strong_rival_and_trap": "Baselines matched on replay buffer, visible data, client participation, and local update budget; dropped clients must not be silently excluded.",
        "decisive_check": "Perturb task order, participation skew, or dropout separately and track old tasks, new tasks, and absent cohorts alongside bidirectional communication cost.",
        "reader_boundary": "Aggregate averages can mask severe forgetting or minority-client degradation.",
    },
    "datasets_eval": {
        "label_en": "Datasets, Evaluation & Annotation",
        "label_zh": "数据集、评测与标注",
        "strong_rival_and_trap": "Strongest existing benchmarks, lexical/metadata shortcuts, and expert baselines; item reuse and templates create spurious scores.",
        "decisive_check": "Resample from unseen sources with metadata stripped, re-annotate independently, audit item identifiability, and check system ranking stability.",
        "reader_boundary": "Inter-annotator agreement alone does not prove construct validity.",
    },
    "reliability_fairness_uq": {
        "label_en": "Reliability, Fairness & Uncertainty",
        "label_zh": "可靠性、公平性与不确定性",
        "strong_rival_and_trap": "Strong methods matched on coverage, threshold cost, and calibration data; selective abstention can hide hard subpopulations.",
        "decisive_check": "Freeze thresholds on dev and report coverage, conditional error, subgroup breakdowns, and rare high-cost failure intervals on independent shifts.",
        "reader_boundary": "Observing zero failures in a finite sample does not prove zero risk.",
    },
    "causal_sciml": {
        "label_en": "Causal Inference & Scientific Machine Learning",
        "label_zh": "因果推断与科学机器学习",
        "strong_rival_and_trap": "Classical statistical estimators, naive predictors, and domain models; watch for outcome proxies, unobserved confounding, and collider conditioning.",
        "decisive_check": "Write two mechanisms matching the observation with opposing interventional predictions; test negative controls, independent environments, or sensitivity bounds.",
        "reader_boundary": "Separate observational extrapolation cleanly from causal/interventional identification.",
    },
    "medical_clinical_ai": {
        "label_en": "Medical Imaging & Clinical AI",
        "label_zh": "医学影像与临床人工智能",
        "strong_rival_and_trap": "Current clinical workflow, simple risk scores, and specialist readings under identical inputs; watch for repeat-patient and site-marker leakage.",
        "decisive_check": "Split strictly by patient with external-site or temporal holdout; report false positives, false negatives, and abstentions at pre-specified clinical thresholds.",
        "reader_boundary": "Retrospective offline accuracy cannot directly claim clinical patient benefit.",
    },
    "physics_climate_spatiotemporal": {
        "label_en": "Physics, Climate & Spatiotemporal Forecasting",
        "label_zh": "物理建模、气候与时空预测",
        "strong_rival_and_trap": "Strong numerical solvers, persistence baselines, and initial-condition-matched peers; adjacent temporal/spatial windows leak heavily.",
        "decisive_check": "Hold out entire time periods, spatial regions, or parameter regimes and test short-term error, long-rollout stability, and physical conservation residuals.",
        "reader_boundary": "Conserving one invariant does not verify full dynamical fidelity.",
    },
    "hci_human_ai": {
        "label_en": "HCI & Human-AI Collaboration",
        "label_zh": "人机交互与人机协作",
        "strong_rival_and_trap": "Unassisted workflow and simple UI-matched baselines; novelty, ordering, and expertise confound single-session gains.",
        "decisive_check": "Counterbalance task order and measure over-reliance on wrong suggestions, completion time, and delayed independent performance across users and tasks.",
        "reader_boundary": "Preference surveys do not replace task accuracy; LLM role-play never replaces human subjects.",
    },
}


def build_domain_and_contribution_guidance(
    contributions: list[str],
    domains: list[str],
) -> list[dict[str, Any]]:
    """Return claim-level multi-label review guidance for all detected contributions & domains."""
    out: list[dict[str, Any]] = []
    for cid in contributions:
        if cid in CONTRIBUTION_GUIDE:
            out.append({"kind": "contribution", "id": cid, **CONTRIBUTION_GUIDE[cid]})
    for did in domains:
        if did in DOMAIN_GUIDE:
            out.append({"kind": "domain", "id": did, **DOMAIN_GUIDE[did]})
    return out
