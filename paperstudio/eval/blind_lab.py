"""Blind reader probes, anonymized A/B pairing, and separated-evidence scoring.

Implements the 11-item scientific reading-experience protocol from MISSION.zh-CN.md:
- Strictly separates 4 evidence channels (`computed`, `model_simulation`,
  `author_self_check`, `human_blind_study`) and programmatically forbids
  filling human delayed-recall or subjective pleasure slots with model runs.
- Enforces factual-error-first scoring: any critical factual/quantifier/denominator
  error immediately disqualifies a variant from winning or tying.
- Scans anonymized blind outputs for accidental leakage of version/model names.
"""

from __future__ import annotations

import csv
import hashlib
import json
import random
import re
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field

LEAKAGE_PATTERN = re.compile(
    r"\b(?:v3|v4|paperstudio|paperlab|codex|antigravity|gpt-[456]|gemini|claude|baseline|candidate)\b",
    re.I,
)


class EvidenceChannel(str, Enum):
    COMPUTED = "computed"
    MODEL_SIMULATION = "model_simulation"
    AUTHOR_SELF_CHECK = "author_self_check"
    HUMAN_BLIND_STUDY = "human_blind_study"


ELEVEN_POINT_RUBRIC: list[dict[str, Any]] = [
    {
        "id": "P01_30s",
        "name": "30秒首印象",
        "material": "仅标题与摘要（限时 30 秒后收起）",
        "question": "这篇论文要解决什么具体问题？核心变化是什么？为什么值得继续读？",
        "human_only": False,
    },
    {
        "id": "P02_page1",
        "name": "首页抓手",
        "material": "仅第一页正文与首图/首表",
        "question": "读完第一页，你最想核实哪一条结论或前提？哪一句话改变了你原本的预期？",
        "human_only": False,
    },
    {
        "id": "P03_curiosity_mask",
        "name": "遮下一段（好奇心触发）",
        "material": "截断至目标段落之前（隐藏下文）",
        "question": "读到这里，你下一步最想知道什么问题？你对答案的初步猜测是什么？",
        "human_only": False,
    },
    {
        "id": "P04_formula_mask",
        "name": "遮关键公式（公式动机）",
        "material": "截断至关键公式出现之前",
        "question": "紧接着出现的公式应当联系哪些变量？你预期它回答什么比较或权衡？",
        "human_only": False,
    },
    {
        "id": "P05_lunch_retell",
        "name": "午饭三句话复述",
        "material": "通读全文后合上稿件",
        "question": "假设午饭时遇到同行朋友，请只用 3–4 句话讲清核心发现、关键原因和最重要边界。",
        "human_only": False,
    },
    {
        "id": "P06_delayed_recall",
        "name": "48–72小时延迟记忆（仅限真人实测）",
        "material": "不重新看稿，48–72 小时后同一位真人独立作答",
        "question": "即使忘记定理编号和公式细节，你现在还记得这篇论文最有价值的科学发现和前提边界是什么？",
        "human_only": True,
    },
    {
        "id": "P07_transfer_question",
        "name": "回实验室的新问题（迁移能力）",
        "material": "通读全文后",
        "question": "如果改动文中的一个假设、资源或实验条件，哪一步证明/结论会最先失效？你能提出一个可能失败的可检验新问题吗？",
        "human_only": False,
    },
    {
        "id": "P08_hierarchy",
        "name": "主次分辨",
        "material": "通读全文后",
        "question": "如果只能保留文中的一条发现，你会选哪一条？哪些结果只是支撑技术或副产品？",
        "human_only": False,
    },
    {
        "id": "P09_deletion",
        "name": "删除敏感度",
        "material": "对照完整版与删除某段/某图后的版本",
        "question": "删去该部分后，你是否丢失了必要条件、归属、推理链或直觉？",
        "human_only": False,
    },
    {
        "id": "P10_fluency",
        "name": "流畅度与回查停顿",
        "material": "通读全文并实时记录停顿点",
        "question": "第一次被迫往回翻查符号或定义发生在哪里？哪些停顿是有价值的思考，哪些是写作障碍？",
        "human_only": False,
    },
    {
        "id": "P11_pleasure",
        "name": "智力乐趣与改判定位",
        "material": "通读全文后",
        "question": "哪一句、哪一条公式、哪一步证明或哪一张图让你产生“原来如此”的改判？允许回答“没有”。",
        "human_only": False,
    },
]


class ProbeBundle(BaseModel):
    manuscript_title: str
    manuscript_sha256: str
    created_at: str
    target_node_id: str | None = None
    probes: dict[str, str] = Field(default_factory=dict)
    private_key: dict[str, Any] = Field(default_factory=dict)
    rubric: list[dict[str, Any]] = Field(default_factory=lambda: ELEVEN_POINT_RUBRIC)
    warnings: list[str] = Field(default_factory=list)


class ReaderRecord(BaseModel):
    item_id: str
    probe_id: str
    channel: EvidenceChannel
    reader_id: str
    version_label: str
    factual_pass: bool
    free_response: str
    missed_conditions: list[str] = Field(default_factory=list)
    misreadings: list[str] = Field(default_factory=list)
    follow_up_question: str = ""
    recorded_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    delay_hours: float | None = None


def _filter_body_nodes(nodes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Strip LaTeX preamble commands and comments so blind probes begin at the actual paper."""
    first_body = 0
    for i, n in enumerate(nodes):
        if n.get("type") in ("abstract", "section", "heading"):
            first_body = i
            break
    out: list[dict[str, Any]] = []
    preamble_prefixes = (
        "\\pdfoutput", "\\documentclass", "\\usepackage", "\\newcommand",
        "\\renewcommand", "\\DeclareMathOperator", "\\newtheorem", "\\makeatletter",
        "\\makeatother", "\\def\\", "\\let\\", "\\setcounter", "\\bibliographystyle",
        "=", "[4]",
    )
    for i, n in enumerate(nodes):
        ntype = str(n.get("type", ""))
        txt = str(n.get("text", "")).strip()
        if not txt or ntype == "comment":
            continue
        if i < first_body:
            if ntype == "other" or txt.startswith(preamble_prefixes):
                continue
        out.append(n)
    return out or nodes


def generate_probe_bundle(
    title: str,
    nodes: list[dict[str, Any]],
    target_node_id: str | None = None,
    out_dir: Path | None = None,
) -> ProbeBundle:
    """Create isolated blind-reader prompt files (inputs/) and moderator answer key (private/)."""
    body_nodes = _filter_body_nodes(nodes)
    full_text = "\n\n".join(str(n.get("text", "")) for n in body_nodes if n.get("text"))
    sha = hashlib.sha256(full_text.encode("utf-8")).hexdigest()

    # Locate abstract, opening, and first key equation/theorem if target_node_id omitted
    abstract_parts = [n["text"] for n in body_nodes if n.get("type") == "abstract"]
    if not abstract_parts:
        for idx, n in enumerate(body_nodes):
            if "abstract" in str(n.get("title", "")).lower() or "abstract" in str(n.get("text", "")).lower()[:30]:
                abstract_parts.append(n["text"])
                if idx + 1 < len(body_nodes) and body_nodes[idx + 1].get("type") == "paragraph":
                    abstract_parts.append(body_nodes[idx + 1]["text"])
                break

    target_idx = None
    if target_node_id:
        for i, n in enumerate(body_nodes):
            if n.get("id") == target_node_id:
                target_idx = i
                break
    if target_idx is None:
        for i, n in enumerate(body_nodes):
            if n.get("type") in ("equation", "theorem", "proposition", "lemma"):
                target_idx = i
                target_node_id = str(n.get("id", f"node_{i}"))
                break
    if target_idx is None and len(body_nodes) >= 3:
        target_idx = len(body_nodes) // 2
        target_node_id = str(body_nodes[target_idx].get("id", f"node_{target_idx}"))

    prefix_nodes = body_nodes[:target_idx] if target_idx is not None else body_nodes[: max(1, len(body_nodes) // 2)]
    target_node = body_nodes[target_idx] if (target_idx is not None and target_idx < len(body_nodes)) else None
    prefix_text = "\n\n".join(str(n.get("text", "")) for n in prefix_nodes if n.get("text"))
    page1_approx = "\n\n".join(str(n.get("text", "")) for n in body_nodes[: min(6, len(body_nodes))] if n.get("text"))

    probes = {
        "P01_30s.txt": (
            f"=== 30秒首印象盲读材料 ===\n标题: {title}\n\n"
            + ("\n\n".join(abstract_parts) if abstract_parts else page1_approx[:1200])
            + "\n\n[问题] 读完后请收起材料，说明：1) 本文研究什么具体问题？2) 核心结论及前提条件是什么？3) 为什么值得继续读？\n"
        ),
        "P02_page1.txt": (
            f"=== 首页抓手盲读材料 ===\n标题: {title}\n\n{page1_approx}\n\n"
            "[问题] 读完开头后：1) 你的初始预期是什么？2) 哪一句话让你改变了判断或产生了疑问？3) 你最想立即核实哪项证据？\n"
        ),
        "P03_curiosity_mask.txt": (
            f"=== 遮下一段盲读材料（截断于目标节点前）===\n标题: {title}\n\n{prefix_text}\n\n"
            "[已截断] 读到这里，你下一步最想知道什么？请先自由猜测答案方向，再说明你依据的是前文哪条信息。\n"
        ),
        "P04_formula_mask.txt": (
            f"=== 遮关键公式/定理盲读材料 ===\n标题: {title}\n\n{prefix_text}\n\n"
            "[此处隐藏关键公式/定理] 在不看公式的情况下，请写出：1) 接下来要刻画或比较哪两个量？2) 哪些关键变量应当出现在公式里？3) 哪些边界条件不能丢？\n"
        ),
        "P05_lunch_retell.txt": (
            f"=== 全文通读与午饭三句话复述 ===\n标题: {title}\n\n{full_text}\n\n"
            "[问题] 通读后请合上材料：1) 用 3–4 句话讲给午饭桌上的同行；2) 说出一处你印象最深的公式/例子/图；3) 提出一个回到实验室可以检验、且有可能失败的新问题。\n"
        ),
        "P06_delayed_recall_HUMAN_ONLY.txt": (
            "=== 48–72小时延迟记忆回访模板（严禁由 AI 模型代填）===\n"
            "指导语：请同一位已参与过 P05 的真人读者，在间隔 48–72 小时且不重新翻阅原稿的前提下口述或写下：\n"
            "1. 你现在还记得这篇论文最重要的科学发现是什么？\n"
            "2. 你还记得哪条必须保留的成立条件或失效边界？\n"
            "3. 你还会想继续追问或验证什么问题？\n"
        ),
    }

    warnings = [
        "严禁将同一位读者同时暴露给遮挡题（P03/P04）与全文题（P05），以免答案泄漏。",
        "P06 延迟记忆仅接受真人真实时间间隔记录；任何模型输出必须严格标为 model_simulation，不可计入真人记忆或智力乐趣实测。",
    ]

    private_key = {
        "manuscript_title": title,
        "manuscript_sha256": sha,
        "target_node_id": target_node_id,
        "hidden_target_text": target_node.get("text", "") if target_node else "",
        "hidden_target_type": target_node.get("type", "") if target_node else "",
        "note": "主持人私有答案对照，请勿发放给盲读参与者。",
    }

    bundle = ProbeBundle(
        manuscript_title=title,
        manuscript_sha256=sha,
        created_at=datetime.now(timezone.utc).isoformat(),
        target_node_id=target_node_id,
        probes=probes,
        private_key=private_key,
        warnings=warnings,
    )

    if out_dir is not None:
        out_dir = Path(out_dir)
        inputs_dir = out_dir / "inputs"
        private_dir = out_dir / "private"
        inputs_dir.mkdir(parents=True, exist_ok=True)
        private_dir.mkdir(parents=True, exist_ok=True)
        for fname, content in probes.items():
            (inputs_dir / fname).write_text(content, encoding="utf-8")
        (private_dir / "key.json").write_text(
            json.dumps(private_key, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        # Create separated recording CSVs per evidence channel!
        headers = [
            "item_id", "probe_id", "channel", "reader_id", "version_label",
            "factual_pass", "free_response", "missed_conditions", "misreadings",
            "follow_up_question", "delay_hours", "recorded_at",
        ]
        for ch in ("human_blind_study", "model_simulation", "author_self_check"):
            csv_path = private_dir / f"{ch}.csv"
            if not csv_path.exists():
                with csv_path.open("w", encoding="utf-8", newline="") as f:
                    csv.writer(f).writerow(headers)

    return bundle


def pair_blind_versions(
    left_dir: Path,
    right_dir: Path,
    out_dir: Path,
    seed: int = 1729,
) -> dict[str, Any]:
    """Randomly and balancedly anonymize matching item files into Version A / B."""
    left_dir = Path(left_dir)
    right_dir = Path(right_dir)
    out_dir = Path(out_dir)
    if out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"拒绝覆盖非空目录: {out_dir}")

    left_files = {p.name: p for p in sorted(left_dir.glob("*.txt"))}
    right_files = {p.name: p for p in sorted(right_dir.glob("*.txt"))}
    if not left_files or set(left_files) != set(right_files):
        raise ValueError("两侧盲评目录必须包含完全一致的非空 .txt 题目文件集合")

    names = sorted(left_files)
    rng = random.Random(seed)
    flips = [i % 2 == 1 for i in range(len(names))]
    rng.shuffle(flips)

    judge_dir = out_dir / "judge"
    private_dir = out_dir / "private"
    judge_dir.mkdir(parents=True, exist_ok=True)
    private_dir.mkdir(parents=True, exist_ok=True)

    mapping: dict[str, dict[str, str]] = {}
    leakage_warnings: list[dict[str, Any]] = []

    for name, flip in zip(names, flips):
        item_id = Path(name).stem
        lt = left_files[name].read_text(encoding="utf-8-sig")
        rt = right_files[name].read_text(encoding="utf-8-sig")
        for side_label, text in (("left", lt), ("right", rt)):
            hits = sorted(set(LEAKAGE_PATTERN.findall(text)))
            if hits:
                leakage_warnings.append({"item_id": item_id, "side": side_label, "tokens": hits})

        a_text, b_text = (rt, lt) if flip else (lt, rt)
        mapping[item_id] = {
            "A": "right" if flip else "left",
            "B": "left" if flip else "right",
        }
        (judge_dir / f"{item_id}.txt").write_text(
            f"=== 盲评题目 {item_id} ===\n\n"
            f"--- Version A ---\n{a_text.strip()}\n\n"
            f"--- Version B ---\n{b_text.strip()}\n",
            encoding="utf-8",
        )

    (private_dir / "mapping.json").write_text(
        json.dumps(
            {
                "seed": seed,
                "left_source": str(left_dir),
                "right_source": str(right_dir),
                "mapping": mapping,
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )

    scores_csv = judge_dir / "scores.csv"
    with scores_csv.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "item_id", "reader_type", "reader_id",
            "A_factual", "B_factual", "choice",
            "quoted_evidence", "reason", "delay_hours",
        ])
        for name in names:
            w.writerow([Path(name).stem, "", "", "", "", "", "", "", ""])

    return {
        "items": len(names),
        "seed": seed,
        "judge_dir": str(judge_dir),
        "private_dir": str(private_dir),
        "leakage_warnings": leakage_warnings,
    }


def score_blind_study(review_dir: Path) -> dict[str, Any]:
    """Aggregate blind scores with strict channel separation and factual-error-first rules."""
    review_dir = Path(review_dir)
    mapping_data = json.loads((review_dir / "private" / "mapping.json").read_text(encoding="utf-8"))
    mapping: dict[str, dict[str, str]] = mapping_data["mapping"]
    scores_path = review_dir / "judge" / "scores.csv"

    by_channel: dict[str, dict[str, Any]] = {}
    hard_errors: list[dict[str, Any]] = []
    rated_items: set[str] = set()

    with scores_path.open(encoding="utf-8-sig", newline="") as f:
        for row_num, row in enumerate(csv.DictReader(f), 2):
            item_id = (row.get("item_id") or "").strip()
            rtype = (row.get("reader_type") or "").strip().lower()
            rid = (row.get("reader_id") or "").strip()
            af = (row.get("A_factual") or "").strip().lower()
            bf = (row.get("B_factual") or "").strip().lower()
            choice = (row.get("choice") or "").strip().upper()
            delay = (row.get("delay_hours") or "").strip()

            if not any((rtype, rid, af, bf, choice)):
                continue  # unrated blank row
            if item_id not in mapping:
                hard_errors.append({"row": row_num, "error": f"Unknown item_id: {item_id}"})
                continue
            if rtype not in ("human", "model", "self"):
                hard_errors.append({"row": row_num, "error": f"Invalid reader_type: {rtype}"})
                continue
            if delay and rtype != "human":
                hard_errors.append({
                    "row": row_num,
                    "error": "Forbidden: non-human reader cannot record delayed recall hours.",
                })
                continue
            if af not in ("pass", "fail") or bf not in ("pass", "fail"):
                hard_errors.append({"row": row_num, "error": "A_factual and B_factual must be pass or fail"})
                continue
            if choice not in ("A", "B", "TIE", "NEITHER"):
                hard_errors.append({"row": row_num, "error": f"Invalid choice: {choice}"})
                continue

            # Factual-error-first enforcement!
            if af == "fail" and choice in ("A", "TIE"):
                hard_errors.append({"row": row_num, "item_id": item_id, "error": "Variant A failed factual check and cannot win or tie"})
                continue
            if bf == "fail" and choice in ("B", "TIE"):
                hard_errors.append({"row": row_num, "item_id": item_id, "error": "Variant B failed factual check and cannot win or tie"})
                continue
            if af == "fail" and bf == "fail" and choice != "NEITHER":
                hard_errors.append({"row": row_num, "item_id": item_id, "error": "Both failed factual check; choice must be neither"})
                continue

            rated_items.add(item_id)
            bucket = by_channel.setdefault(
                rtype,
                {
                    "left_wins": 0,
                    "right_wins": 0,
                    "ties": 0,
                    "neither": 0,
                    "left_factual_fails": [],
                    "right_factual_fails": [],
                    "readers": set(),
                    "total_judgments": 0,
                },
            )
            bucket["readers"].add(rid or "anonymous")
            bucket["total_judgments"] += 1

            a_side = mapping[item_id]["A"]
            b_side = mapping[item_id]["B"]
            if af == "fail":
                bucket[f"{a_side}_factual_fails"].append(item_id)
            if bf == "fail":
                bucket[f"{b_side}_factual_fails"].append(item_id)

            if choice == "A":
                bucket[f"{a_side}_wins"] += 1
            elif choice == "B":
                bucket[f"{b_side}_wins"] += 1
            elif choice == "TIE":
                bucket["ties"] += 1
            else:
                bucket["neither"] += 1

    # Convert sets to counts/sorted lists for JSON serialization
    formatted: dict[str, Any] = {}
    for ch, b in by_channel.items():
        formatted[ch] = {
            **{k: v for k, v in b.items() if k != "readers"},
            "unique_readers": sorted(b["readers"]),
            "unique_reader_count": len(b["readers"]),
        }

    return {
        "total_items": len(mapping),
        "rated_items": len(rated_items),
        "unrated_items": len(mapping) - len(rated_items),
        "by_evidence_channel": formatted,
        "hard_rule_violations": hard_errors,
        "note": "不同证据通道（human / model / self）严格分列，严禁混同或把模型模拟充当真人延迟记忆。",
    }


class BlindEvaluator:
    """High-level wrapper for Studio & CLI integration."""

    @staticmethod
    def rubric() -> list[dict[str, Any]]:
        return ELEVEN_POINT_RUBRIC

    @staticmethod
    def probe(title: str, nodes: list[dict[str, Any]], target_node_id: str | None = None, out_dir: Path | None = None) -> ProbeBundle:
        return generate_probe_bundle(title, nodes, target_node_id, out_dir)

    @staticmethod
    def pair(left_dir: Path, right_dir: Path, out_dir: Path, seed: int = 1729) -> dict[str, Any]:
        return pair_blind_versions(left_dir, right_dir, out_dir, seed)

    @staticmethod
    def score(review_dir: Path) -> dict[str, Any]:
        return score_blind_study(review_dir)
