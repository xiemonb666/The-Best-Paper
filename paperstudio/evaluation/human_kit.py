"""Author-hostable Offline Human Blind-Read Kit (v12.0 §9).

Implements the full unprompted curiosity & transfer protocol:
- Zero priming (NO contribution list, NO "this paper has a twist", NO pressure to feel amazed).
- Randomized first-read assignment (one version per reader) + uninterrupted reading control arm
  vs natural-pause arm (so pausing itself is controlled for!).
- Pre-reveal judgment & rationale -> post-reveal evidence check (including confirming why an already-correct guess is now better explained).
- Closed-book 3-4 sentence peer retelling + novel unseen decision transfer (with opposing-direction pair AND insufficient-evidence abstain case!).
- Optional 24-72h delayed recall sheet.
- Strict offline HTML + JSON export — NEVER contacts external people or uploads manuscripts!
"""

from __future__ import annotations

import json
import secrets
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from pathlib import Path
from typing import Literal

from pydantic import Field

from paperstudio.models import Schema

ReaderRole = Literal["general_ml", "domain_peer", "adjacent_field", "theory_expert"]
ReadingProtocolArm = Literal["natural_pause", "uninterrupted_full_read"]


class BlindReadArm(Schema):
    arm_label: str
    artifact_path: str
    artifact_sha256: str
    description_for_host_only: str = ""


class TransferScenarioPair(Schema):
    scenario_id: str
    expected_direction: Literal["action_positive", "action_negative", "abstain_insufficient_evidence"]
    prompt: str
    grading_rubric_for_host_only: str


class HumanResponseRecord(Schema):
    participant_id: str
    reader_role: ReaderRole
    protocol_arm: ReadingProtocolArm
    blind_code: str
    natural_pause_choice: Literal["continue", "reread", "ask_question", "stop", "uninterrupted_arm"] = "continue"
    spontaneous_next_question: str = ""
    confusion_vs_curiosity: Literal["undefined_symbol_confusion", "understood_wants_next_condition", "neither"] = "neither"
    pre_reveal_guess: str = ""
    post_reveal_evidence_that_mattered: str = ""
    closed_book_retelling_3_to_4_sentences: str = ""
    transfer_answers: dict[str, str] = Field(default_factory=dict)
    transfer_correct_by_scenario: dict[str, bool] = Field(default_factory=dict)
    delayed_recall_mechanism: str = ""
    delayed_recall_followup_experiment: str = ""
    preference_pair_winner_code: str | None = None  # allows blind_code, "TIE", "NEITHER"


def build_human_blind_read_kit(
    *,
    paper_id: str,
    arms: list[BlindReadArm],
    transfer_scenarios: list[TransferScenarioPair],
    out_dir: str | Path,
    seed_bytes: bytes | None = None,
) -> dict[str, str]:
    """Generate a self-contained offline Human Blind-Read Kit with separated host key and participant form."""
    if len(arms) < 2:
        raise ValueError("Need at least two arms (e.g., Original vs Candidate) for a blind-read kit.")
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    host_dir = target / "HOST_ONLY_PRIVATE"
    host_dir.mkdir(parents=True, exist_ok=True)

    blind_codes: dict[str, dict] = {}
    public_arms: list[dict] = []
    for idx, arm in enumerate(arms, 1):
        tok = (
            sha256(seed_bytes + arm.arm_label.encode("utf-8")).hexdigest()[:6].upper()
            if seed_bytes is not None
            else secrets.token_hex(3).upper()
        )
        code = f"MANUSCRIPT-{chr(64 + idx)}-{tok}"
        blind_codes[code] = {
            "arm_label": arm.arm_label,
            "artifact_sha256": arm.artifact_sha256,
            "description": arm.description_for_host_only,
        }
        # E05: NEVER embed original filenames in public HTML/JSON — expose ONLY opaque blind codes!
        public_arms.append({"blind_code": code})

    # Host-only key (NEVER share with participants!)
    key_payload = {
        "schema_version": "12.0",
        "paper_id": paper_id,
        "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "status": "HUMAN_UNVERIFIED",
        "notice": "真人效果待验证 — 本材料仅由作者线下主持发放，严禁由模型代填反馈。",
        "blind_code_map": blind_codes,
        "transfer_rubrics": [s.model_dump(mode="json") for s in transfer_scenarios],
    }
    key_path = host_dir / "blinding_key_and_rubrics.json"
    key_path.write_text(json.dumps(key_payload, indent=2, ensure_ascii=False), encoding="utf-8")

    # Public scenario sheet (NO rubrics, NO contribution list, NO priming!)
    public_scenarios = [
        {"scenario_id": s.scenario_id, "prompt": s.prompt}
        for s in transfer_scenarios
    ]
    protocol_md = f"""# Offline Human Blind-Read Host Protocol — `{paper_id}`

> **Status: 真人效果待验证 (HUMAN_UNVERIFIED)**
> Paper Studio NEVER fills human responses, NEVER contacts external reviewers automatically, and NEVER uploads unpublished manuscripts.

## Host Rules (§8.2 & §9)
1. **Zero Priming**: Do NOT give participants a contribution list, do NOT tell them *"this paper has a twist"*, and do NOT ask them to feel amazed.
2. **First-Read Between-Subjects**: Each reader reads **only ONE** version (`{', '.join(a['blind_code'] for a in public_arms)}`) for first-read comprehension and spontaneous curiosity. Balance reader roles (`general_ml`, `domain_peer`, `adjacent_field`, `theory_expert`).
3. **Uninterrupted Control Arm**: Assign half of readers to `uninterrupted_full_read` (no mid-reading stops) and half to `natural_pause` (reader may freely choose Continue / Reread / Ask Question / Stop at natural breaks) so pausing itself does not artificially create curiosity.
4. **Separate Preference Comparison**: Use separate readers (or post-first-read swapped-order comparison) explicitly permitting `TIE`, `NEITHER`, and `ORIGINAL_WINS`.
5. **Closed-Book Retelling & Transfer**: After closing the PDF, ask for a 3–4 sentence explanation in their own words, followed by the `{len(public_scenarios)}` unseen decision transfer scenarios (which include opposing-direction cases AND an insufficient-evidence abstain case).
6. **Delayed Recall (Optional, 24–72h)**: Re-ask what mechanism they still remember, whether they can sketch the core relationship, and whether they spontaneously propose a falsifiable follow-up test.
7. **Unblind Only After Grading**: Grade free-text answers and transfer correctness BEFORE opening `HOST_ONLY_PRIVATE/blinding_key_and_rubrics.json`.
"""
    proto_path = target / "HOST_PROTOCOL.md"
    proto_path.write_text(protocol_md, encoding="utf-8")

    # Self-contained 100% offline HTML response collector (zero external CDN / zero network calls!)
    scenarios_json = json.dumps(public_scenarios, ensure_ascii=False)
    arms_json = json.dumps(public_arms, ensure_ascii=False)
    html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Paper Studio Offline Blind-Read Sheet — {paper_id}</title>
<style>
  body {{ font-family: system-ui, -apple-system, sans-serif; max-width: 820px; margin: 28px auto; padding: 0 18px; color: #1e293b; line-height: 1.55; }}
  h1 {{ font-size: 1.35rem; border-bottom: 2px solid #e2e8f0; padding-bottom: 8px; }}
  fieldset {{ border: 1px solid #cbd5e1; border-radius: 8px; margin: 16px 0; padding: 14px 16px; }}
  legend {{ font-weight: 600; padding: 0 6px; }}
  label {{ display: block; margin: 10px 0 4px; font-weight: 500; }}
  input, select, textarea {{ width: 100%; box-sizing: border-box; padding: 8px; border: 1px solid #94a3b8; border-radius: 6px; font: inherit; }}
  textarea {{ min-height: 76px; }}
  button {{ background: #0f766e; color: #fff; border: none; border-radius: 6px; padding: 10px 18px; font-size: 1rem; cursor: pointer; }}
  .note {{ background: #f8fafc; border-left: 4px solid #64748b; padding: 10px 12px; font-size: 0.92rem; }}
</style>
</head>
<body>
<h1>Offline Blind-Read Response Sheet ({paper_id})</h1>
<p class="note">This form works 100% offline. Please answer in your own words. There are no trick questions; stating that you would stop reading, that an argument felt unclear, or that evidence is insufficient is equally valuable.</p>
<form id="f">
  <fieldset><legend>1. Session Info (Anonymous)</legend>
    <label>Anonymous Participant ID</label><input id="pid" required placeholder="e.g. P01">
    <label>Background Role</label>
    <select id="role">
      <option value="general_ml">General ML Researcher</option>
      <option value="domain_peer">Domain Peer</option>
      <option value="adjacent_field">Adjacent Field Researcher</option>
      <option value="theory_expert">Theory Specialist</option>
    </select>
    <label>Assigned Blind Manuscript Code</label><select id="code"></select>
    <label>Reading Protocol Arm</label>
    <select id="parm">
      <option value="natural_pause">Natural Pause (stop/ask anytime)</option>
      <option value="uninterrupted_full_read">Uninterrupted Full Read (read straight through first)</option>
    </select>
  </fieldset>
  <fieldset><legend>2. Natural Reading Reaction (Before Looking Ahead)</legend>
    <label>At your first natural pause, what did you want to do?</label>
    <select id="pchoice">
      <option value="continue">Continue reading</option>
      <option value="reread">Reread previous section</option>
      <option value="ask_question">Ask a concrete question</option>
      <option value="stop">Stop reading</option>
      <option value="uninterrupted_arm">N/A (Uninterrupted Arm)</option>
    </select>
    <label>What is the ONE thing you spontaneously wondered next?</label><textarea id="spont"></textarea>
    <label>Was that driven by undefined notation/confusion, or understanding the setup and wondering what changes next?</label>
    <select id="conf">
      <option value="understood_wants_next_condition">Understood setup; wanted to know what happens under another condition</option>
      <option value="undefined_symbol_confusion">Confusion from undefined symbol / unclear text</option>
      <option value="neither">Neither / neutral</option>
    </select>
    <label>Before the paper gave its answer, what was your guess and why?</label><textarea id="pre"></textarea>
    <label>After reading the evidence, what specific piece of evidence kept or changed your judgment?</label><textarea id="post"></textarea>
  </fieldset>
  <fieldset><legend>3. Closed-Book Retelling &amp; Novel Decision Transfer</legend>
    <label>Close the PDF. In 3–4 sentences in your own words, how would you explain the core finding to a colleague?</label>
    <textarea id="retell" required></textarea>
    <div id="scenarios"></div>
  </fieldset>
  <fieldset><legend>4. Optional 24–72h Delayed Recall</legend>
    <label>What mechanism do you still remember without reopening the paper?</label><textarea id="dmech"></textarea>
    <label>What follow-up test or counterexample would you run in your own work?</label><textarea id="dfollow"></textarea>
  </fieldset>
  <button type="submit">Download Anonymous Response JSON</button>
</form>
<script>
const ARMS = {arms_json};
const SCENARIOS = {scenarios_json};
const codeSel = document.getElementById('code');
ARMS.forEach(a => {{ const o = document.createElement('option'); o.value = a.blind_code; o.textContent = a.blind_code; codeSel.appendChild(o); }});
const scDiv = document.getElementById('scenarios');
SCENARIOS.forEach(s => {{
  const l = document.createElement('label'); l.textContent = '[' + s.scenario_id + '] ' + s.prompt;
  const t = document.createElement('textarea'); t.dataset.sid = s.scenario_id; t.placeholder = 'State your action, reasoning, and scope (or state if evidence is insufficient).';
  scDiv.appendChild(l); scDiv.appendChild(t);
}});
document.getElementById('f').addEventListener('submit', e => {{
  e.preventDefault();
  const tans = {{}};
  scDiv.querySelectorAll('textarea').forEach(t => {{ tans[t.dataset.sid] = t.value.trim(); }});
  const rec = {{
    participant_id: document.getElementById('pid').value.trim(),
    reader_role: document.getElementById('role').value,
    protocol_arm: document.getElementById('parm').value,
    blind_code: document.getElementById('code').value,
    natural_pause_choice: document.getElementById('pchoice').value,
    spontaneous_next_question: document.getElementById('spont').value.trim(),
    confusion_vs_curiosity: document.getElementById('conf').value,
    pre_reveal_guess: document.getElementById('pre').value.trim(),
    post_reveal_evidence_that_mattered: document.getElementById('post').value.trim(),
    closed_book_retelling_3_to_4_sentences: document.getElementById('retell').value.trim(),
    transfer_answers: tans,
    delayed_recall_mechanism: document.getElementById('dmech').value.trim(),
    delayed_recall_followup_experiment: document.getElementById('dfollow').value.trim(),
  }};
  const blob = new Blob([JSON.stringify(rec, null, 2)], {{type: 'application/json'}});
  const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = rec.participant_id + '_blind_read.json'; a.click();
}});
</script>
</body>
</html>
"""
    form_path = target / "blind_read_form.html"
    form_path.write_text(html, encoding="utf-8")

    return {
        "kit_dir": str(target),
        "host_protocol": str(proto_path),
        "offline_form_html": str(form_path),
        "private_blinding_key": str(key_path),
    }


def aggregate_human_responses(
    responses: list[HumanResponseRecord],
    blind_code_map: dict[str, dict],
    *,
    valid_scenario_ids: set[str] | None = None,
) -> dict:
    """Aggregate real human blind-read responses strictly by deduplicated valid participants and known arms (§9, E06)."""
    if not responses or not blind_code_map:
        return {
            "status": "HUMAN_UNVERIFIED",
            "enrolled_unique_participants": 0,
            "valid_participants": 0,
            "duplicate_records_ignored": 0,
            "invalid_arm_records_ignored": len(responses) if responses else 0,
            "notice": "真人效果待验证 — 尚未收到有效且可核验的真实人类盲读数据。",
            "by_arm": {},
            "by_role": {},
        }

    seen_pids: set[str] = set()
    duplicate_records_ignored = 0
    invalid_arm_records_ignored = 0
    valid_responses: list[HumanResponseRecord] = []

    for r in responses:
        pid = (r.participant_id or "").strip()
        if not pid or pid in seen_pids:
            duplicate_records_ignored += 1
            continue
        if r.blind_code not in blind_code_map:
            invalid_arm_records_ignored += 1
            continue
        seen_pids.add(pid)
        valid_responses.append(r)

    if not valid_responses:
        return {
            "status": "HUMAN_UNVERIFIED",
            "enrolled_unique_participants": 0,
            "valid_participants": 0,
            "duplicate_records_ignored": duplicate_records_ignored,
            "invalid_arm_records_ignored": invalid_arm_records_ignored,
            "notice": "真人效果待验证 — 所有记录均因无效盲码或重复提交被拒收。",
            "by_arm": {},
            "by_role": {},
        }

    by_arm: dict[str, dict] = defaultdict(
        lambda: {
            "participants": 0,
            "completed_retellings": 0,
            "understood_curiosity_count": 0,
            "symbol_confusion_count": 0,
            "transfer_correct": 0,
            "transfer_total": 0,
        }
    )
    by_role: dict[str, Counter] = defaultdict(Counter)
    pref_votes: Counter = Counter()
    total_measured_evidence = 0

    for r in valid_responses:
        arm_info = blind_code_map[r.blind_code]
        arm = str(arm_info["arm_label"])
        bucket = by_arm[arm]
        bucket["participants"] += 1
        if len((r.closed_book_retelling_3_to_4_sentences or "").strip()) >= 20:
            bucket["completed_retellings"] += 1
            total_measured_evidence += 1
        if r.confusion_vs_curiosity == "understood_wants_next_condition":
            bucket["understood_curiosity_count"] += 1
        elif r.confusion_vs_curiosity == "undefined_symbol_confusion":
            bucket["symbol_confusion_count"] += 1
        for sid, ok in r.transfer_correct_by_scenario.items():
            if valid_scenario_ids is not None and sid not in valid_scenario_ids:
                continue
            bucket["transfer_total"] += 1
            total_measured_evidence += 1
            if ok:
                bucket["transfer_correct"] += 1
        by_role[r.reader_role][arm] += 1
        # A vote records preference only. It does not establish comprehension,
        # successful transfer, recall, or even that those outcomes were measured.
        if r.preference_pair_winner_code:
            if r.preference_pair_winner_code in ("TIE", "NEITHER"):
                pref_votes[r.preference_pair_winner_code] += 1
            elif r.preference_pair_winner_code in blind_code_map:
                pref_votes[str(blind_code_map[r.preference_pair_winner_code]["arm_label"])] += 1

    verified = len(valid_responses) >= 1 and total_measured_evidence >= 1
    return {
        "status": "HUMAN_VERIFIED" if verified else "HUMAN_UNVERIFIED",
        "enrolled_unique_participants": len(valid_responses),
        "valid_participants": len(valid_responses),
        "duplicate_records_ignored": duplicate_records_ignored,
        "invalid_arm_records_ignored": invalid_arm_records_ignored,
        "by_arm": {
            arm: {
                **stats,
                "transfer_accuracy": round(stats["transfer_correct"] / max(1, stats["transfer_total"]), 4)
                if stats["transfer_total"]
                else None,
            }
            for arm, stats in by_arm.items()
        },
        "by_role": {role: dict(cnt) for role, cnt in by_role.items()},
        "preference_votes": dict(pref_votes),
    }


def build_balanced_block_schedule(
    *,
    blocks: int = 1,
    out_dir: str | Path | None = None,
) -> dict:
    """Create a cryptographically randomized 3-arm balanced blind-read schedule (9 docs x 3 versions per block).

    Never saves a seed; the sealed `KEEP_PRIVATE.csv` (with its SHA-256) is the sole reproducibility record.
    Reports `observations=0` and `status='DESIGN_ONLY'` / `HUMAN_UNVERIFIED` until real human data is collected.
    """
    import csv

    if not (1 <= blocks <= 500):
        raise ValueError("blocks must be between 1 and 500")
    rng = secrets.SystemRandom()

    def _perm(xs):
        ys = list(xs)
        rng.shuffle(ys)
        return ys

    rows: list[tuple[int, str, int, str, str, str]] = []
    used: set[str] = set()
    for b in range(blocks):
        papers = _perm(range(1, 10))
        arms = _perm("ABC")
        readers = _perm(range(1, 10))
        k = (1, 2, 4, 5)[b % 4]
        for i in range(9):
            for j in range(3):
                pid = papers[(i + k * j) % 9]
                arm = arms[(i - k * j) % 3]
                code = secrets.token_hex(8)
                while code in used:
                    code = secrets.token_hex(8)
                used.add(code)
                rows.append((b + 1, f"r{b * 9 + readers[i]:04d}", j + 1, code, f"p{pid:02d}", arm))

    for cols, expected_n, freq in [
        ((1, 4), 27 * blocks, 1),
        ((1, 5), 27 * blocks, 1),
        ((0, 4, 5), 27 * blocks, 1),
        ((0, 2, 4), 27 * blocks, 1),
        ((0, 2, 5), 9 * blocks, 3),
    ]:
        counts = Counter(tuple(row[c] for c in cols) for row in rows)
        if len(counts) != expected_n or set(counts.values()) != {freq}:
            raise RuntimeError("Balanced block schedule invariant failed.")

    rows.sort()
    meta: dict = {
        "blocks": blocks,
        "readers": 9 * blocks,
        "documents": 9,
        "versions": 3,
        "assignments": len(rows),
        "observations": 0,
        "status": "DESIGN_ONLY",
        "human_status": "HUMAN_UNVERIFIED",
        "per_document_arm": blocks,
    }
    if out_dir is not None:
        dest = Path(out_dir)
        dest.mkdir(parents=True, exist_ok=False)
        key_path = dest / "KEEP_PRIVATE.csv"
        with key_path.open("x", encoding="utf-8", newline="") as f:
            w = csv.writer(f)
            w.writerow(["block", "reader", "order", "token", "paper", "arm"])
            w.writerows(rows)
        meta["key_sha256"] = sha256(key_path.read_bytes()).hexdigest()
        for reader_id in sorted({r[1] for r in rows}):
            with (dest / f"{reader_id}.csv").open("x", encoding="utf-8", newline="") as f:
                w = csv.writer(f)
                w.writerow(["order", "token"])
                w.writerows([(r[2], r[3]) for r in rows if r[1] == reader_id])
        (dest / "design.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
    return meta
