"""Regression tests for Wave 4 P0 release-gate findings (W4-P0-1, W4-P0-2, W4-P0-3)."""

from __future__ import annotations

from pathlib import Path

from paperstudio.ingest._tex_scope import analyze_tex
from paperstudio.release.anonymity import scan_export_bytes
from paperstudio.research.live_evidence import Inventory, digest
from paperstudio.research.live_gate import Finding, VerificationGate


def test_w4_p0_1_thanks_curraddr_urladdr_contact_blocked_neutral_allowed():
    # Blocked identifying front-matter and contact prose
    leaks = [
        r"\title{Calibration\thanks{Corresponding author: Zelvar Huxlen.}}\author{Anonymous}",
        r"\author{Anonymous}\curraddr{Department of CS, Example University}",
        r"\author{Anonymous}\urladdr{https://example.org/~zhuxlen}",
        r"\author{Anonymous}\begin{document}Correspondence to: Zelvar Huxlen.\end{document}",
    ]
    for tex in leaks:
        res = scan_export_bytes("main.tex", tex.encode("utf-8"), publication=True)
        assert res["status"] == "BLOCK" and res["reason"] == "LOCAL_IDENTITY", f"Failed to block: {tex}"

    # Allowed neutral funding / anonymous placeholders
    clean = [
        r"\title{Calibration\thanks{Supported by anonymous grant 12345.}}\author{Anonymous}",
        r"\title{Calibration}\author{Anonymous}\begin{document}Results hold under standard assumptions.\end{document}",
    ]
    for tex in clean:
        res = scan_export_bytes("main.tex", tex.encode("utf-8"), publication=True)
        assert res["status"] == "PASS", f"False block on clean input: {tex} -> {res}"


def test_w4_p0_2_centerline_compact_and_spaced_track_plot_assets(tmp_path: Path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "live.dat").write_text("0 83\n1 90\n", encoding="utf-8")
    compact = r"\documentclass{article}\begin{document}\centerline{\tikz{\draw plot file {data/live.dat};}}\end{document}"
    spaced = r"\documentclass{article}\begin{document}\centerline {\tikz{\draw plot file {data/live.dat};}}\end{document}"
    for label, tex in (("compact", compact), ("spaced", spaced)):
        (tmp_path / "main.tex").write_text(tex, encoding="utf-8")
        scope = analyze_tex("main.tex", root=tmp_path)
        paths = {dep.path for dep in scope.assets}
        assert "data/live.dat" in paths, f"{label} missed data/live.dat: {paths}"


def test_w4_p0_3_operand_clipping_and_unicode_minus_unit_arithmetic():
    # 1. Clipping right fraction operand `13 - 2` out of `13 - 2 / 5 = 63/5`
    inv1 = Inventory(
        files=[], gaps=[],
        units={"u1": {"unit_id": "u1", "kind": "paragraph", "active_scope": True,
                      "text": "The bound simplifies to 13 - 2 / 5 = 63/5.", "quote_sha256": digest("The bound simplifies to 13 - 2 / 5 = 63/5.")}},
        originals={"u1": "The bound simplifies to 13 - 2 / 5 = 63/5."},
    )
    gate1 = VerificationGate(inv1)
    q = "13 - 2"
    v1 = gate1.verify(Finding(provenance="recomputable_corollary", statement="13 - 2 = 11", unit_id="u1", quote=q, quote_sha256=digest(q)), "domain_peer", {"u1"})
    assert v1["verification_state"] == "quarantined_unverified"

    # 2. Clipping spaced unary minus `(- 13 - 2)` -> `13 - 2 = 11`
    inv2 = Inventory(
        files=[], gaps=[],
        units={"u1": {"unit_id": "u1", "kind": "paragraph", "active_scope": True,
                      "text": "Evaluating (- 13 - 2) yields the offset.", "quote_sha256": digest("Evaluating (- 13 - 2) yields the offset.")}},
        originals={"u1": "Evaluating (- 13 - 2) yields the offset."},
    )
    gate2 = VerificationGate(inv2)
    v2 = gate2.verify(Finding(provenance="recomputable_corollary", statement="13 - 2 = 11", unit_id="u1", quote=q, quote_sha256=digest(q)), "domain_peer", {"u1"})
    assert v2["verification_state"] == "quarantined_unverified"

    # 3. Unicode minus unit arithmetic: −13 ms + 2 ms = 15 ms must be CONTRADICTION, not CONSISTENT
    txt3 = "Latency delta: −13 ms + 2 ms = 15 ms."
    inv3 = Inventory(
        files=[], gaps=[],
        units={"u1": {"unit_id": "u1", "kind": "paragraph", "active_scope": True,
                      "text": txt3, "quote_sha256": digest(txt3)}},
        originals={"u1": txt3},
    )
    gate3 = VerificationGate(inv3)
    assert "u1" in gate3.disputed
    v3 = gate3.verify(Finding(provenance="recomputable_corollary", statement="−13 ms + 2 ms = 15 ms", unit_id="u1", quote="−13 ms + 2 ms = 15 ms", quote_sha256=digest("−13 ms + 2 ms = 15 ms")), "domain_peer", {"u1"})
    assert v3["verification_state"] == "quarantined_unverified"


def test_w5_luatex_info_special_mount_paths_and_bullet_math():
    # LuaTeX pdfextension info & pdf.setinfo leaks
    for tex in (
        r"\pdfextension info {/Author (Zelvar Huxlen)}",
        r"\directlua{pdf.setinfo('/Author (Zelvar Huxlen)')}",
    ):
        res = scan_export_bytes("main.tex", tex.encode("utf-8"), publication=True)
        assert res["status"] == "BLOCK" and res["reason"] == "LOCAL_IDENTITY", f"Missed LuaTeX leak: {tex}"

    # Mount paths containing $ or en-dash
    for tex in (
        r"\verb|/Research $ Data/project/main.tex|",
        r"\verb|/Research – Data/project/main.tex|",
        "Path: /Research $ Data/exp/run.csv",
        "Path: /Research – Data/exp/run.csv",
    ):
        res = scan_export_bytes("main.tex", tex.encode("utf-8"), publication=True)
        assert res["status"] == "BLOCK" and res["reason"] == "LOCAL_PATH", f"Missed path leak: {tex}"

    # Valid Markdown bullet arithmetic must NOT be falsely quarantined as clipped unary sign
    bullet = "- 17/18 - 17/19 = 17/342"
    inv = Inventory(
        files=[], gaps=[],
        units={"u1": {"unit_id": "u1", "kind": "paragraph", "active_scope": True,
                      "text": bullet, "quote_sha256": digest(bullet)}},
        originals={"u1": bullet},
    )
    gate = VerificationGate(inv)
    q = "17/18 - 17/19 = 17/342"
    v = gate.verify(Finding(provenance="recomputable_corollary", statement=q, unit_id="u1", quote=q, quote_sha256=digest(q)), "domain_peer", {"u1"})
    assert v["verification_state"] == "evidence_supported"

