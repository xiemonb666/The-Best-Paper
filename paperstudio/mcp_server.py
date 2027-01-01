"""Local MCP tools over newline-delimited JSON-RPC 2.0 on stdio.

One server owns one service registry. A client can reopen a persisted project
by directory or use the project_id returned by project.open for later calls.
No provider, decision or storage logic is implemented by the transport.
"""

from __future__ import annotations

import json
import math
import sys
from contextlib import redirect_stdout
from typing import Annotated, Any, Iterable, Literal, TextIO

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from paperstudio import __version__
from paperstudio.editorial.pipeline import AnalysisConfig, PaperAnalysisPipeline
from paperstudio.manuscript.binding import bind_state
from paperstudio.models import ProjectState
from paperstudio.providers import ConsentRequired, ProviderError
from paperstudio.service import PaperStudioService
from paperstudio.storage import VersionConflict

_PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
_Name = Annotated[str, Field(min_length=1, pattern=r"\S")]
_Count = Annotated[int, Field(ge=0)]
_Provider = Literal["offline", "ollama", "codex_cli", "openai_compat", "anthropic", "gemini"]


class _Tool(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False, hide_input_in_errors=True)

    def execute(self, service: PaperStudioService) -> dict[str, Any]:
        raise NotImplementedError


class _Open(_Tool):
    """Import a local manuscript (path, optional new project_dir), or reopen an existing project_dir."""

    path: _Name | None = None
    source: _Name | None = None
    project_dir: _Name | None = None
    name: _Name | None = None
    compare_path: _Name | None = None
    companion_pdf: _Name | None = None

    @model_validator(mode="after")
    def _check_paths(self):
        if self.path and self.source:
            raise ValueError("Specify only one of path and source")
        if not (self.path or self.source):
            if not self.project_dir or self.name or self.compare_path or self.companion_pdf:
                raise ValueError("Supply a source path to import, or just project_dir to reopen")
        return self

    def execute(self, service):
        source = self.path or self.source
        if source:
            project = service.open_project(
                source, project_dir=self.project_dir, name=self.name,
                compare_path=self.compare_path, companion_pdf=self.companion_pdf,
            )
        else:
            project = service.load_project(self.project_dir)
        state = service.get_state(project.id)
        return {**_revision(state), "project": state.project.model_dump(mode="json")}


def _revision(state: ProjectState) -> dict[str, Any]:
    return {
        "project_id": state.project.id, "version": state.project.version,
        "project_revision_id": state.project_revision_id, "invalidation": state.invalidation,
        "proposals": [{"proposal_id": p.id, "status": p.status, "guard_status": p.guard_status}
                      for p in state.proposals],
    }


class _ProjectTool(_Tool):
    project_id: _Name | None = Field(None, description="ID returned by project.open. Omit when using project_dir.")
    project_dir: _Name | None = Field(None, description="Existing project directory, as an alternative to project_id.")

    @model_validator(mode="after")
    def _reference(self):
        if bool(self.project_id) == bool(self.project_dir):
            raise ValueError("Supply exactly one of project_id and project_dir")
        return self

    def _id(self, service: PaperStudioService) -> str:
        return self.project_id or service.load_project(self.project_dir).id

    def _options(self) -> dict[str, Any]:
        return self.model_dump(exclude={"project_id", "project_dir"})


class _Research(_ProjectTool):
    """Run offline checks or four live research roles. Live calls require explicit consent_granted and provider."""

    mode: Literal["offline", "live"] = "offline"
    provider: _Provider = "offline"
    model: str = ""
    consent_granted: bool = False
    max_requests: _Count | None = None
    max_tokens: _Count | None = None
    expected_version: _Count | None = None
    ledger: dict[str, Any] | None = None

    def execute(self, service):
        return service.run_research(self._id(service), **self._options())


class _ResearchGet(_ProjectTool):
    """Read a saved research run, defaulting to the latest. Never contacts a model."""

    run_id: _Name | None = None

    def execute(self, service):
        return service.get_research(self._id(service), run_id=self.run_id)


class _Analyze(_ProjectTool):
    """Run the editorial pipeline and bind its result to the manuscript. Defaults to offline analysis."""

    expected_version: _Count | None = None
    provider: _Provider = "offline"
    model: str = ""
    consent_granted: bool = False
    workflow_stage: Literal["diagnose_only", "full_optimize"] = "full_optimize"
    analysis_depth: Literal["exhaustive", "standard"] = "exhaustive"
    language_for_explanations: Literal["zh-CN", "en"] = "zh-CN"
    approved_issue_ids: list[_Name] | None = None
    approved_plan: dict[str, Any] | None = None
    max_requests: _Count | None = None
    max_output_tokens: int | None = Field(None, ge=1)
    max_cost_usd: float | None = Field(None, ge=0)
    timeout_seconds: float = Field(240.0, gt=0)
    paper_type: str = "auto"
    domain: str = "auto"
    venue: str = "GENERAL"

    def execute(self, service):
        if self.provider != "offline" and not self.consent_granted:
            raise ConsentRequired("analysis_requires_consent")
        pid = self._id(service)
        before = service.get_state(pid)
        if self.expected_version is not None and before.project.version != self.expected_version:
            raise VersionConflict(self.expected_version, before.project.version)
        binding = bind_state(before)
        options = self._options()
        options.pop("expected_version")
        config = AnalysisConfig(**options, harness_count=1, review_harness_mode="single_harness")
        outcome = PaperAnalysisPipeline().run(service, pid, config, on_progress=None)
        result = service.bind_analysis_result(pid, binding, outcome)
        return {**_revision(service.get_state(pid)), **result}


class _Tree(_ProjectTool):
    """Inspect the candidate tree and rejected pool for the current project."""

    def execute(self, service):
        return service.get_candidate_tree(self._id(service))


class _Decide(_ProjectTool):
    """Record a guarded proposal decision. MCP decisions never grant human author signoff."""

    proposal_id: _Name
    decision: Literal["accept", "reject", "pending", "deferred"]
    expected_version: _Count | None = None
    rationale: str = ""
    revert_to_suggested: bool = False

    def execute(self, service):
        state = service.decide_proposal(self._id(service), **self._options(), actor="mcp")
        return _revision(state)


class _Rollback(_ProjectTool):
    """Roll back the project to its original snapshot, or only the specified group of proposal decisions."""

    expected_version: _Count | None = None
    proposal_ids: list[_Name] | None = Field(None, min_length=1)

    def execute(self, service):
        pid = self._id(service)
        if self.proposal_ids is None:
            state = service.rollback_project(pid, expected_version=self.expected_version)
        else:
            state = service.rollback_group(pid, self.proposal_ids, expected_version=self.expected_version)
        return _revision(state)


class _Export(_ProjectTool):
    """Export accepted changes to a new directory. Anonymous exports exclude private reports and reverse patches."""

    output_dir: _Name
    expected_version: _Count | None = None
    compile_tex: bool = False
    shared_policy: Literal["reject", "all_occurrences"] = "reject"
    export_kind: Literal["auto", "verified", "draft"] = "auto"
    export_mode: Literal["anonymous", "private_audit"] = "anonymous"

    def execute(self, service):
        result = service.export_project(
            self._id(service), **self._options(), include_report=self.export_mode == "private_audit",
        )
        return result.model_dump(mode="json")


class _Trace(_ProjectTool):
    """Verify and return the seven-station trace for run_id, defaulting to the latest trace."""

    run_id: _Name | None = None

    def execute(self, service):
        return service.get_trace(self._id(service), run_id=self.run_id)


_TOOLS: dict[str, type[_Tool]] = {
    "project.open": _Open, "research.run": _Research, "research.get": _ResearchGet,
    "analyze.run": _Analyze, "candidate_tree.get": _Tree, "proposal.decide": _Decide,
    "project.rollback": _Rollback, "export.run": _Export, "trace.get": _Trace,
}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def _tool_result(data: dict[str, Any], failed: bool = False) -> dict[str, Any]:
    return {
        "content": [{"type": "text", "text": json.dumps(data, ensure_ascii=False, allow_nan=False)}],
        "structuredContent": data,
        "isError": failed,
    }


class MCPServer:
    """Synchronous dispatcher with separate protocol and tool execution errors."""

    def __init__(self, service: PaperStudioService | None = None):
        self.service = service if service is not None else PaperStudioService()

    def handle(self, request: Any) -> dict[str, Any] | None:
        if (not isinstance(request, dict) or request.get("jsonrpc") != "2.0"
                or not isinstance(request.get("method"), str)
                or ("id" in request and type(request["id"]) not in (int, str))):
            return _error(None, -32600, "Invalid Request")
        if "id" not in request:
            # Notifications, including notifications/initialized, never issue
            # a reply and cannot silently trigger a destructive tool call.
            return None
        rid, method, params = request["id"], request["method"], request.get("params", {})
        if not isinstance(params, dict):
            return _error(rid, -32602, "Invalid params")
        if method == "initialize":
            version = params.get("protocolVersion", _PROTOCOLS[0])
            result = {
                "protocolVersion": version if version in _PROTOCOLS else _PROTOCOLS[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "paperstudio", "version": __version__},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": [
                {"name": name, "description": tool.__doc__, "inputSchema": tool.model_json_schema()}
                for name, tool in _TOOLS.items()
            ]}
        elif method == "tools/call":
            name = params.get("name")
            if not isinstance(name, str) or name not in _TOOLS:
                return _error(rid, -32602, "Unknown tool")
            try:
                tool = _TOOLS[name].model_validate(params.get("arguments", {}))
            except ValidationError as exc:
                # Don't echo raw manuscript, prompts, or accidental credentials.
                return _error(rid, -32602, f"Invalid tool arguments: {exc}")
            try:
                data = tool.execute(self.service)
            except ProviderError as exc:
                data = {"error": exc.code}
                if exc.finish_reason == "length":
                    data["execution_status"] = "incomplete_truncated"
                result = _tool_result(data, failed=True)
            except ValidationError:
                result = _tool_result({"error": "Invalid service input or persisted data"}, failed=True)
            except (OSError, KeyError, ValueError, RuntimeError, OverflowError) as exc:
                result = _tool_result({"error": str(exc)}, failed=True)
            else:
                incomplete = (
                    (name in {"analyze.run", "research.run"} and
                     data.get("execution_status", data.get("status")) != "complete")
                    or (name == "export.run" and not data["success"])
                )
                result = _tool_result(data, failed=incomplete)
        else:
            return _error(rid, -32601, "Method not found")
        return {"jsonrpc": "2.0", "id": rid, "result": result}


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("Duplicate JSON member")
    return obj


def _finite_number(value: str) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise ValueError("Non-finite JSON number")
    return number


def serve(
    stdin: Iterable[str | bytes] | None = None,
    stdout: TextIO | None = None,
    *, service: PaperStudioService | None = None,
) -> None:
    """Serve until EOF. Reserve stdout for one flushed RPC response per request."""
    source = stdin if stdin is not None else getattr(sys.stdin, "buffer", sys.stdin)
    sink = stdout if stdout is not None else sys.stdout
    with redirect_stdout(sys.stderr):
        server = MCPServer(service)
        for line in source:
            try:
                request = json.loads(
                    line.decode("utf-8") if isinstance(line, bytes) else line,
                    object_pairs_hook=_unique_object, parse_constant=_finite_number, parse_float=_finite_number,
                )
            except (ValueError, RecursionError):
                response = _error(None, -32700, "Parse error")
            else:
                try:
                    response = server.handle(request)
                except Exception:
                    # Isolate unexpected failures to this request. Provider or
                    # parser diagnostics may contain sensitive source text.
                    rid = request.get("id") if isinstance(request, dict) else None
                    response = _error(rid, -32603, "Internal error")
            if response is not None:
                try:
                    sink.write(json.dumps(response, allow_nan=False) + "\n")
                    sink.flush()
                except BrokenPipeError:
                    return


if __name__ == "__main__":
    serve()
