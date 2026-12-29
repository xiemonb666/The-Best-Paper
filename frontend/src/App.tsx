import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  Columns,
  Copy,
  Cpu,
  Download,
  Edit3,
  FileCode2,
  FileText,
  FileUp,
  FlaskConical,
  FolderOpen,
  MoreHorizontal,
  Play,
  Redo2,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Undo2,
  Upload,
  X,
} from 'lucide-react';
import { api } from './api';
import { BestPaperCuriosityLab } from './components/BestPaperCuriosityLab';
import { BidirectionalBlindReportPanel } from './components/BidirectionalBlindReportPanel';
import { DualPdfCompareStudio } from './components/DualPdfCompareStudio';
import { describeGuardCheck } from './components/GuardGlossary';
import { LatexMacroContext, MathText } from './components/MathText';
import { PdfProofCanvas } from './components/PdfProofCanvas';
import { SemanticFocusDiff } from './components/SemanticFocusDiff';
import {
  buildCitationFixAgentPrompt,
  buildMultiRefineAgentPrompt,
  buildSingleAgentPrompt,
  buildWholePaperAgentPrompt,
  copyTextToClipboard,
} from './utils/agentPrompt';
import { classifyProposal } from './utils/issueTaxonomy';
import type {
  CitationAuditReport,
  ExemplarRecord,
  FullProjectPayload,
  MergedBlock,
  MergedView,
  ProjectSummary,
  Proposal,
} from './types';

type TabKey = 'workbench' | 'claims' | 'citations' | 'overview' | 'corpus' | 'blind';
type WorkbenchLayout = 'dual_pdf' | 'pdf' | 'split';

/** Strip raw internal 32-hex block IDs (e.g. MD5 hashes echoed by LLMs) for clean human reading. */
function cleanNarrativeDisplay(raw: string): string {
  return raw
    .replace(/\s*\([0-9a-f]{24,40}\)/gi, '')
    .replace(/（[0-9a-f]{24,40}）/gi, '')
    .replace(/在\s*[0-9a-f]{24,40}\s*的/gi, '在')
    .replace(/到\s*[0-9a-f]{24,40}\s*与\s*[0-9a-f]{24,40}\s*/gi, '到后续动机段')
    .replace(/直到\s*[0-9a-f]{24,40}\s*/gi, '直到后文关键段')
    .replace(/\b[0-9a-f]{24,40}\b/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

const STATUS_LABELS: Record<string, string> = {
  pending: '待确认',
  accept: '已采纳',
  reject: '保留原文',
  custom: '已手改并采纳',
  deferred: '暂缓',
};

const KIND_LABELS: Record<string, string> = {
  replace: '表达优化',
  insert: '补充动机',
  delete: '精简冗余',
  move: '结构调整',
  split: '段落拆分',
  merge: '段落合并',
  keep: '原文已佳',
  scientific_gap: '科学缺口',
};

const CHANGE_LABELS: Record<string, string> = {
  EQUIVALENT: '科学等价保留',
  NARROWED: '合理收窄范围',
  EVIDENCE_CORRECTED: '有据科学修正',
  UNSUPPORTED_DRIFT: '需核验科学风险',
};

const PROVIDER_DISCLOSURES: Record<string, { tier: string; text: string }> = {
  offline: {
    tier: 'LOCAL_OFFLINE · 0 外发 · $0',
    text: '完全在本地运行确定性结构、符号、公式动机、冗余与科学守卫检查，不发送任何论文内容到外部网络。',
  },
  ollama: {
    tier: 'LOCAL_MODEL · 本机模型推理',
    text: '调用本机 Ollama 服务（默认 http://127.0.0.1:11434）。请确认所选模型为本地权重（建议设置 OLLAMA_NO_CLOUD=1）。',
  },
  codex_cli: {
    tier: 'EXTERNAL_CLI · 复用本地已登录 Codex 账户',
    text: '通过非交互只读 `codex exec` 调用您已登录的 Codex 账户。所选论文片段将发送至远端推理服务并消耗账户额度。',
  },
  openai_compat: {
    tier: 'EXTERNAL_API · OpenAI 兼容端点',
    text: '将所选论文片段发送至您指定的 API 端点，并按服务商费率计费。密钥仅用于当次请求，不写入项目日志。',
  },
  anthropic: {
    tier: 'EXTERNAL_API · Anthropic API',
    text: '将所选论文片段发送至 Anthropic API 并按官方费率计费。',
  },
  gemini: {
    tier: 'EXTERNAL_API · Google Gemini API',
    text: '将所选论文片段发送至 Google Gemini API 并按官方费率计费。',
  },
};

export default function App() {
  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [payload, setPayload] = useState<FullProjectPayload | null>(null);
  const [merged, setMerged] = useState<MergedView | null>(null);
  const [envInfo, setEnvInfo] = useState<Record<string, unknown>>({});

  const [tab, setTab] = useState<TabKey>('workbench');
  const [layoutMode, setLayoutMode] = useState<WorkbenchLayout>('dual_pdf');
  const [drawerOpen, setDrawerOpen] = useState<boolean>(true);
  const [drawerTab, setDrawerTab] = useState<'rationale' | 'detail'>('rationale');
  const [compileMode, setCompileMode] = useState<'preview' | 'accepted'>('preview');
  const [compilingPdf, setCompilingPdf] = useState<boolean>(false);
  const [selectedPid, setSelectedPid] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [rightMode, setRightMode] = useState<'preview' | 'accepted'>('preview');
  const [compareMode, setCompareMode] = useState<'diff' | 'clean' | 'raw'>('diff');
  const [showDiff, setShowDiff] = useState<boolean>(true);
  const [renderMath, setRenderMath] = useState<boolean>(true);
  const [showPreamble, setShowPreamble] = useState<boolean>(false);
  const [showInnerLogic, setShowInnerLogic] = useState<boolean>(false);
  const [showIssueList, setShowIssueList] = useState<boolean>(false);
  const [moreMenuOpen, setMoreMenuOpen] = useState<boolean>(false);
  const [exportMenuOpen, setExportMenuOpen] = useState<boolean>(false);
  const [localToolsOpen, setLocalToolsOpen] = useState<boolean>(false);
  const [copiedWhole, setCopiedWhole] = useState<boolean>(false);
  const [copiedItemPid, setCopiedItemPid] = useState<string | null>(null);
  const [selectedRefineIds, setSelectedRefineIds] = useState<Set<string>>(new Set());
  const [copiedMulti, setCopiedMulti] = useState<boolean>(false);

  // Inline custom editing, regeneration, sign-off & PDF attach
  const [editingPid, setEditingPid] = useState<string | null>(null);
  const [editDraft, setEditDraft] = useState<string>('');
  const [regenOpen, setRegenOpen] = useState<boolean>(false);
  const [regenInstruction, setRegenInstruction] = useState<string>('');
  const [ackOpen, setAckOpen] = useState<boolean>(false);
  const [ackReason, setAckReason] = useState<string>('');
  const [attachingPdf, setAttachingPdf] = useState<boolean>(false);

  // Modals
  const [showImport, setShowImport] = useState<boolean>(false);
  const [importMode, setImportMode] = useState<'upload' | 'path'>('upload');
  const [importPath, setImportPath] = useState<string>('');
  const [importCompanionPdfPath, setImportCompanionPdfPath] = useState<string>('');
  const [importName, setImportName] = useState<string>('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadCompanionPdf, setUploadCompanionPdf] = useState<File | null>(null);
  const [compareFile, setCompareFile] = useState<File | null>(null);

  const [showAnalyze, setShowAnalyze] = useState<boolean>(false);
  const [analyzeCfg, setAnalyzeCfg] = useState({
    provider: 'offline',
    model: 'offline',
    base_url: '',
    api_key: '',
    analysis_depth: 'exhaustive',
    peer_provider: 'none',
    peer_model: '',
    paper_type: 'auto',
    domain: 'auto',
    venue: 'GENERAL',
    consent_granted: false,
    run_semantic_audit: true,
  });
  const [citationAudit, setCitationAudit] = useState<CitationAuditReport | null>(null);
  const [verifyingCitations, setVerifyingCitations] = useState<boolean>(false);
  const [citationFilter, setCitationFilter] = useState<'all' | 'flagged' | 'verified'>('all');
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [analyzeProgress, setAnalyzeProgress] = useState<{ msg: string; pct: number } | null>(null);

  const [showExport, setShowExport] = useState<boolean>(false);
  const [exportDir, setExportDir] = useState<string>('');
  const [exportCompile, setExportCompile] = useState<boolean>(false);
  const [exportResult, setExportResult] = useState<Record<string, unknown> | null>(null);

  // Corpus browser
  const [corpusQuery, setCorpusQuery] = useState<string>('');
  const [corpusTier, setCorpusTier] = useState<string>('');
  const [corpusDomain, setCorpusDomain] = useState<string>('');
  const [corpusHits, setCorpusHits] = useState<Array<{ exemplar: ExemplarRecord; score: number; matched_reasons: string[] }>>([]);
  const [corpusEmpty, setCorpusEmpty] = useState<string | null>(null);
  const [corpusStats, setCorpusStats] = useState<Record<string, unknown> | null>(null);

  // Blind probe lab
  const [probeNodeId, setProbeNodeId] = useState<string>('');
  const [probeData, setProbeData] = useState<{
    probes: Record<string, string>;
    rubric: Array<Record<string, unknown>>;
    warnings: string[];
    saved_dir: string;
  } | null>(null);

  // Toast
  const [toast, setToast] = useState<{ text: string; error?: boolean } | null>(null);
  const notify = useCallback((text: string, error = false) => {
    setToast({ text, error });
    window.setTimeout(() => setToast(null), 4400);
  }, []);

  const leftScrollRef = useRef<HTMLDivElement>(null);
  const rightScrollRef = useRef<HTMLDivElement>(null);
  const quickPdfInputRef = useRef<HTMLInputElement>(null);

  const refreshProjects = useCallback(async () => {
    const [h, lp] = await Promise.all([api.health(), api.listProjects()]);
    setEnvInfo(h);
    setProjects(lp.projects);
    return lp.projects;
  }, []);

  const refreshActive = useCallback(
    async (id: string, mode: 'preview' | 'accepted' = rightMode) => {
      const [st, mv] = await Promise.all([api.getState(id), api.getMerged(id, mode)]);
      setPayload(st);
      setMerged(mv);
      if (st.citation_audit !== undefined) {
        setCitationAudit(st.citation_audit ?? null);
      }
      setProjects((prev) =>
        prev.map((p) =>
          p.id === id
            ? {
                ...p,
                version: st.state.project.version,
                proposals_count: st.state.proposals.length,
                claims_count: st.state.claims.length,
                updated_at: st.state.project.updated_at,
              }
            : p,
        ),
      );
      setSelectedPid((prev) => {
        if (prev && st.state.proposals.some((p) => p.id === prev)) return prev;
        return st.state.proposals[0]?.id ?? null;
      });
      return st;
    },
    [rightMode],
  );

  useEffect(() => {
    refreshProjects()
      .then((list) => {
        if (list.length > 0) setActiveId(list[0].id);
      })
      .catch((e) => notify(`连接本地服务失败: ${e.message}`, true));
  }, [refreshProjects, notify]);

  useEffect(() => {
    if (activeId) {
      refreshActive(activeId, rightMode)
        .then((st) => {
          // Prefer 1:1 Dual-PDF Side-by-Side Comparison whenever PDF pages exist!
          if (st.pdf_renders.before.length > 0) setLayoutMode('dual_pdf');
          else setLayoutMode('split');
        })
        .catch((e) => notify(e.message, true));
    }
  }, [activeId, rightMode, refreshActive, notify]);

  const loadCorpus = useCallback(async () => {
    try {
      const [sr, st] = await Promise.all([
        api.corpusSearch({ q: corpusQuery, tier: corpusTier, domain: corpusDomain, limit: '45' }),
        api.corpusStats(),
      ]);
      setCorpusHits(sr.hits as unknown as Array<{ exemplar: ExemplarRecord; score: number; matched_reasons: string[] }>);
      setCorpusEmpty(sr.empty_reason);
      setCorpusStats(st);
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }, [corpusQuery, corpusTier, corpusDomain, notify]);

  useEffect(() => {
    if (tab === 'corpus') loadCorpus();
  }, [tab, loadCorpus]);

  useEffect(() => {
    if (tab === 'citations' && activeId && !citationAudit) {
      api
        .getCitations(activeId)
        .then((rep) => setCitationAudit(rep))
        .catch(() => {});
    }
  }, [tab, activeId, citationAudit]);

  async function handleVerifyCitations(online: boolean) {
    if (!activeId) return;
    setVerifyingCitations(true);
    try {
      const rep = await api.verifyCitations(activeId, online);
      setCitationAudit(rep);
      notify(
        online
          ? `权威文献反查完成：已核实 ${rep.verified_count} 篇 · 字段偏差 ${rep.mismatch_count} · 疑似幻觉 ${rep.suspect_hallucination_count}`
          : `本地 BibTeX 结构核查完成：共 ${rep.total_bib_entries} 条，未定义引用键 ${rep.undefined_keys.length} 处`,
      );
    } catch (e: unknown) {
      notify(`参考文献核查失败: ${(e as Error).message}`, true);
    } finally {
      setVerifyingCitations(false);
    }
  }

  async function handleCopyCitationFixPrompt() {
    if (!payload || !citationAudit) return;
    const text = buildCitationFixAgentPrompt(citationAudit, payload.state);
    const ok = await copyTextToClipboard(text);
    notify(ok ? '已复制参考文献核查修复 Agent 指令' : '复制失败', !ok);
  }

  const proposals = payload?.state.proposals ?? [];
  const dependencies = payload?.state.dependencies ?? [];
  const claims = payload?.state.claims ?? [];
  const hasPdfPages = (payload?.pdf_renders.before.length ?? 0) > 0;

  const filteredProposals = useMemo(() => {
    if (filterStatus === 'all') return proposals;
    if (filterStatus === 'warn') return proposals.filter((p) => p.guard_status === 'WARN' || p.guard_status === 'BLOCK');
    if (filterStatus === 'gap') return proposals.filter((p) => p.kind === 'scientific_gap');
    if (filterStatus === 'accept') return proposals.filter((p) => p.status === 'accept' || p.status === 'custom');
    return proposals.filter((p) => p.status === filterStatus);
  }, [proposals, filterStatus]);

  const activeProposal = useMemo(
    () => proposals.find((p) => p.id === selectedPid) ?? filteredProposals[0] ?? null,
    [proposals, filteredProposals, selectedPid],
  );

  const proposalIndexMap = useMemo(() => {
    const m = new Map<string, number>();
    proposals.forEach((p, i) => m.set(p.id, i + 1));
    return m;
  }, [proposals]);

  const semanticAuditByPid = useMemo(() => {
    const map: Record<string, { verdict: string; explanation: string; missing_condition: string }> = {};
    const fromTrace = payload?.analysis?.pipeline_trace?.semantic_audit_by_proposal;
    if (fromTrace) {
      Object.assign(map, fromTrace);
    }
    const items = payload?.analysis?.narrative?.semantic_audit?.items ?? [];
    for (const it of items) {
      if (it.proposal_id) map[it.proposal_id] = it;
    }
    return map;
  }, [payload]);

  const nodeMap = useMemo(() => {
    const m = new Map<string, MergedBlock>();
    for (const b of merged?.blocks ?? []) m.set(b.node_id, b);
    return m;
  }, [merged]);

  // Extract clean before/after texts for the currently active proposal (for the top Compare Card!)
  const activeSpanTexts = useMemo(() => {
    if (!activeProposal) return { original: '', revised: '' };
    const anc = activeProposal.source_anchors[0];
    const blk = anc?.node_id ? nodeMap.get(anc.node_id) : undefined;
    let orig = '';
    if (blk && anc) {
      const lo = Math.max(0, anc.char_start - blk.anchor.char_start);
      const hi = Math.min(blk.original_text.length, Math.max(lo, anc.char_end - blk.anchor.char_start));
      orig = blk.original_text.slice(lo, hi) || blk.original_text;
    }
    const ops = activeProposal.custom_ops.length ? activeProposal.custom_ops : activeProposal.suggested_ops;
    const rev = ops.length > 0 ? ops.map((o) => o.new_text).join('\n') : orig;
    return { original: orig, revised: rev };
  }, [activeProposal, nodeMap]);

  // Linked Claims from Claim Ledger for the active proposal
  const activeLinkedClaims = useMemo(() => {
    if (!activeProposal) return [];
    const byId = new Set(activeProposal.claim_ids);
    const activeNodeIds = new Set(activeProposal.source_anchors.map((a) => a.node_id).filter(Boolean));
    return claims.filter((c) => byId.has(c.id) || c.anchors.some((a) => a.node_id && activeNodeIds.has(a.node_id)));
  }, [activeProposal, claims]);

  const handleCopyProposalPrompt = useCallback(
    async (prop: Proposal): Promise<boolean> => {
      if (!payload) return false;
      const idx = proposalIndexMap.get(prop.id) ?? 0;
      const text = buildSingleAgentPrompt({
        proposal: prop,
        index: idx,
        state: payload.state,
        nodeMap,
        exemplars: payload.exemplars,
        analysis: payload.analysis,
      });
      const ok = await copyTextToClipboard(text);
      if (ok) {
        setCopiedItemPid(prop.id);
        window.setTimeout(() => setCopiedItemPid((cur) => (cur === prop.id ? null : cur)), 2200);
        notify(`已复制 #${String(idx).padStart(2, '0')} Agent 改稿指令，可直接粘贴给 AI Agent 执行`);
      } else {
        notify('复制失败，请检查浏览器剪贴板权限', true);
      }
      return ok;
    },
    [payload, proposalIndexMap, nodeMap, notify],
  );

  const toggleRefineSelect = useCallback((pid: string) => {
    setSelectedRefineIds((prev) => {
      const next = new Set(prev);
      if (next.has(pid)) next.delete(pid);
      else next.add(pid);
      return next;
    });
  }, []);

  const handleCopyMultiRefinePrompt = useCallback(async (): Promise<boolean> => {
    if (!payload || selectedRefineIds.size === 0) return false;
    const picked = proposals.filter((p) => selectedRefineIds.has(p.id));
    if (picked.length === 0) return false;
    const text = buildMultiRefineAgentPrompt({
      selectedProposals: picked,
      proposalIndexMap,
      state: payload.state,
      nodeMap,
      exemplars: payload.exemplars,
      analysis: payload.analysis,
    });
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setCopiedMulti(true);
      window.setTimeout(() => setCopiedMulti(false), 2400);
      notify(`已复制已选 ${picked.length} 处的联合继续精修指令（基于当前已改稿 + 贯穿全文上下文）`);
    } else {
      notify('复制失败，请检查浏览器剪贴板权限', true);
    }
    return ok;
  }, [payload, proposals, selectedRefineIds, proposalIndexMap, nodeMap, notify]);

  const handleCopyWholePaperPrompt = useCallback(async (): Promise<boolean> => {
    if (!payload) return false;
    const text = buildWholePaperAgentPrompt({
      proposals,
      proposalIndexMap,
      state: payload.state,
      nodeMap,
      exemplars: payload.exemplars,
      analysis: payload.analysis,
    });
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setCopiedWhole(true);
      window.setTimeout(() => setCopiedWhole(false), 2400);
      notify(`已复制整篇论文 Agent 改稿任务包（含全部问题定位、科学趣味思路与红线约束）`);
    } else {
      notify('复制失败，请检查浏览器剪贴板权限', true);
    }
    return ok;
  }, [payload, proposals, proposalIndexMap, nodeMap, notify]);

  // Synchronized scroll in split mode
  const scrollToProposal = useCallback(
    (pid: string) => {
      setSelectedPid(pid);
      setEditingPid(null);
      setRegenOpen(false);
      setAckOpen(false);
      setAckReason('');
      const targetProp = proposals.find((p) => p.id === pid);
      const targetNodeId = targetProp?.source_anchors[0]?.node_id ?? null;
      requestAnimationFrame(() => {
        requestAnimationFrame(() => {
          for (const ref of [leftScrollRef, rightScrollRef]) {
            const container = ref.current;
            if (!container) continue;
            const byPid = container.querySelector(`[data-pid="${pid}"]`) as HTMLElement | null;
            const byNode = targetNodeId
              ? (container.querySelector(`[data-node-id="${targetNodeId}"]`) as HTMLElement | null)
              : null;
            const el = byPid || byNode;
            if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
          }
        });
      });
    },
    [proposals],
  );

  // Keyboard shortcuts
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || showImport || showAnalyze || showExport) return;
      if (!activeId || tab !== 'workbench') return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (payload?.state.can_undo) {
          api.undo(activeId).then(() => refreshActive(activeId)).then(() => notify('已撤销上一步'));
        }
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        e.preventDefault();
        if (payload?.state.can_redo) {
          api.redo(activeId).then(() => refreshActive(activeId)).then(() => notify('已重做'));
        }
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const list = filteredProposals;
      if (!list.length) return;
      const curIdx = list.findIndex((p) => p.id === activeProposal?.id);
      if (e.key.toLowerCase() === 'j') {
        e.preventDefault();
        scrollToProposal(list[(curIdx + 1) % list.length].id);
      } else if (e.key.toLowerCase() === 'k') {
        e.preventDefault();
        scrollToProposal(list[(curIdx - 1 + list.length) % list.length].id);
      } else if (e.key.toLowerCase() === 'a' && activeProposal && activeProposal.kind !== 'keep' && activeProposal.kind !== 'scientific_gap') {
        e.preventDefault();
        handleDecide(activeProposal, 'accept');
      } else if (e.key.toLowerCase() === 'r' && activeProposal) {
        e.preventDefault();
        handleDecide(activeProposal, 'reject');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  });

  const missingPrereqs = useMemo(() => {
    if (!activeProposal) return [];
    const byId = new Map(proposals.map((p) => [p.id, p]));
    return dependencies
      .filter((d) => d.source_proposal_id === activeProposal.id && (d.kind === 'requires_definition' || d.kind === 'co_required'))
      .map((d) => ({ dep: d, target: byId.get(d.target_proposal_id) }))
      .filter((x): x is { dep: typeof dependencies[number]; target: Proposal } =>
        Boolean(x.target && x.target.status !== 'accept' && x.target.status !== 'custom'),
      );
  }, [activeProposal, dependencies, proposals]);

  async function handleDecide(prop: Proposal, decision: 'accept' | 'reject' | 'deferred' | 'pending', extraAccepts: string[] = []) {
    if (!activeId) return;
    try {
      const nextDec = prop.status === decision ? 'pending' : decision;
      await api.decide(activeId, prop.id, nextDec, extraAccepts);
      await refreshActive(activeId);
      notify(`#${proposalIndexMap.get(prop.id)} 已更新为「${STATUS_LABELS[nextDec]}」`);
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleSaveCustomEdit(prop: Proposal) {
    if (!activeId || !editDraft.trim()) return;
    try {
      await api.editProposal(activeId, prop.id, editDraft);
      setEditingPid(null);
      await refreshActive(activeId);
      notify('手改已保存，科学守卫已立即重算');
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleResetSuggestion(prop: Proposal) {
    if (!activeId) return;
    try {
      await api.resetProposal(activeId, prop.id);
      setEditingPid(null);
      await refreshActive(activeId);
      notify('已恢复为初始建议');
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleAcknowledge(prop: Proposal) {
    if (!activeId) return;
    if (!ackReason.trim()) {
      notify('请填写核实说明（例如确认未改变量词与结论边界）。', true);
      return;
    }
    try {
      await api.acknowledgeProposal(activeId, prop.id, ackReason.trim());
      setAckOpen(false);
      setAckReason('');
      await refreshActive(activeId);
      notify('已记录作者科学签核（绑定当前文本指纹，改文后自动重新校验）');
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleAttachPdfFile(file: File) {
    if (!activeId) return;
    setAttachingPdf(true);
    try {
      await api.attachPdfUpload(activeId, file);
      await refreshActive(activeId);
      setLayoutMode('dual_pdf');
      notify('原版 PDF 绑定成功，已自动生成高清页面与红/蓝/绿句级圈注！');
    } catch (e: unknown) {
      notify(`绑定原版 PDF 失败: ${(e as Error).message}`, true);
    } finally {
      setAttachingPdf(false);
    }
  }

  async function handleCompilePdf(mode: 'preview' | 'accepted' = compileMode) {
    if (!activeId) return;
    setCompilingPdf(true);
    try {
      const res = await api.compilePdf(activeId, mode);
      await refreshActive(activeId);
      if (res.status === 'compiled') {
        setLayoutMode('dual_pdf');
        notify(`1:1 双 PDF 编译完成！左右两侧已同步呈现整篇原版与新版 PDF 及原位圈注框。`);
      } else {
        notify(`LaTeX 编译未完成 (${res.status}): ${res.log.slice(0, 160)}`, true);
      }
    } catch (e: unknown) {
      notify(`编译 1:1 PDF 失败: ${(e as Error).message}`, true);
    } finally {
      setCompilingPdf(false);
    }
  }

  async function handleRegenerate(prop: Proposal) {
    if (!activeId) return;
    if (analyzeCfg.provider === 'offline') {
      notify('请先在「运行分析」中选择本地 Ollama / Codex CLI / API 模型后再重写建议。', true);
      return;
    }
    try {
      setAnalyzing(true);
      await api.regenerateProposal(activeId, prop.id, regenInstruction, analyzeCfg);
      setRegenOpen(false);
      setRegenInstruction('');
      await refreshActive(activeId);
      notify('已按您的指令重新生成改写并完成科学核验');
    } catch (e: unknown) {
      notify((e as Error).message, true);
    } finally {
      setAnalyzing(false);
    }
  }

  async function handleImport() {
    try {
      let res: { project: { id: string } };
      if (importMode === 'upload') {
        if (!uploadFile) {
          notify('请先选择论文文件 (.tex / .zip / .md / .pdf)', true);
          return;
        }
        res = await api.uploadProject(uploadFile, compareFile, importName || undefined, uploadCompanionPdf);
      } else {
        if (!importPath.trim()) {
          notify('请输入本机论文路径', true);
          return;
        }
        res = await api.openProject({
          path: importPath.trim(),
          companion_pdf: importCompanionPdfPath.trim() || undefined,
          name: importName || undefined,
        });
      }
      setShowImport(false);
      setUploadFile(null);
      setUploadCompanionPdf(null);
      setCompareFile(null);
      setImportPath('');
      setImportCompanionPdfPath('');
      setImportName('');
      await refreshProjects();
      setActiveId(res.project.id);
      notify('论文导入成功！现在可点击「运行分析」启动科学诊断与红框圈注。');
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleRunAnalysis() {
    if (!activeId) return;
    if (analyzeCfg.provider !== 'offline' && !analyzeCfg.consent_granted) {
      notify('请先阅读数据去向与费用披露，并勾选同意授权。', true);
      return;
    }
    setShowAnalyze(false);
    setAnalyzing(true);
    setAnalyzeProgress({ msg: '正在启动 6 阶段科学诊断与红框定位流水线...', pct: 6 });
    try {
      await api.analyzeStream(activeId, analyzeCfg, (evt) => {
        if (evt.event === 'progress') {
          setAnalyzeProgress({ msg: String(evt.message || ''), pct: Number(evt.percent || 0) });
        } else if (evt.event === 'error') {
          notify(String(evt.message || '分析失败'), true);
        } else if (evt.event === 'complete') {
          notify('科学诊断、红框定位与守卫核验完成！');
        }
      });
      await refreshActive(activeId);
      await refreshProjects();
    } catch (e: unknown) {
      notify((e as Error).message, true);
    } finally {
      setAnalyzing(false);
      setAnalyzeProgress(null);
    }
  }

  async function handleExport() {
    if (!activeId) return;
    try {
      const res = await api.exportProject(activeId, {
        output_dir: exportDir.trim() || undefined,
        compile_tex: exportCompile,
      });
      setExportResult(res);
      notify(res.success ? '无损导出与整稿核验完成！' : '导出受阻：请查看科学守卫告警', !res.success);
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  // Preamble filter for Typeset Split Mode
  const firstBodyBlockIndex = useMemo(() => {
    const blks = merged?.blocks ?? [];
    const idx = blks.findIndex((b) => b.type === 'abstract' || b.type === 'section' || b.type === 'heading');
    return idx >= 0 ? idx : 0;
  }, [merged]);

  const isPreambleBlock = useCallback(
    (blk: MergedBlock, idx: number) => {
      if (blk.type === 'comment' || blk.type === 'other') return true;
      if (idx < firstBodyBlockIndex) {
        const s = blk.original_text.trim();
        if (s.startsWith('\\') || s.startsWith('=') || (s.length <= 12 && (s.startsWith('[') || s.startsWith('%')))) {
          return true;
        }
      }
      return false;
    },
    [firstBodyBlockIndex],
  );

  // Immutable original sweep-line spans for Split Mode Left Pane
  function buildOriginalSegments(blk: MergedBlock): Array<{ text: string; proposal_ids: string[] }> {
    const orig = blk.original_text;
    const nodeStart = blk.anchor.char_start;
    const nodeEnd = blk.anchor.char_end;
    const spans: Array<{ lo: number; hi: number; pid: string }> = [];
    for (const p of proposals) {
      for (const a of p.source_anchors) {
        if (a.source_file_id !== blk.anchor.source_file_id) continue;
        if (a.occurrence_id && blk.anchor.occurrence_id && a.occurrence_id !== blk.anchor.occurrence_id) continue;
        const overlaps = a.char_start < nodeEnd && a.char_end > nodeStart;
        const sameNodePoint = a.node_id === blk.node_id && a.char_start === a.char_end;
        if (!overlaps && !sameNodePoint) continue;
        const lo = Math.max(0, Math.min(orig.length, a.char_start - nodeStart));
        const hi = Math.max(lo, Math.min(orig.length, a.char_end - nodeStart));
        spans.push({ lo, hi, pid: p.id });
      }
    }
    if (!spans.length) return [];
    const pts = new Set<number>([0, orig.length]);
    for (const s of spans) {
      pts.add(s.lo);
      pts.add(s.hi);
    }
    const sortedPts = Array.from(pts).sort((a, b) => a - b);
    const out: Array<{ text: string; proposal_ids: string[] }> = [];
    for (let i = 0; i < sortedPts.length - 1; i++) {
      const a = sortedPts[i];
      const b = sortedPts[i + 1];
      if (a === b) continue;
      const pids = Array.from(new Set(spans.filter((s) => s.lo <= a && s.hi >= b).map((s) => s.pid)));
      const text = orig.slice(a, b);
      if (out.length && JSON.stringify(out[out.length - 1].proposal_ids) === JSON.stringify(pids)) {
        out[out.length - 1].text += text;
      } else {
        out.push({ text, proposal_ids: pids });
      }
    }
    return out;
  }

  function renderOriginalBlock(blk: MergedBlock) {
    const isActiveBlock = Boolean(
      activeProposal &&
        (activeProposal.source_anchors.some((a) => a.node_id === blk.node_id) ||
          blk.segments.some((s) => s.proposal_ids.includes(activeProposal.id))),
    );
    const propMap = new Map(proposals.map((p) => [p.id, p]));
    const isEquation = blk.type === 'equation';
    const origSegments = buildOriginalSegments(blk);
    const hasSegments = origSegments.some((s) => s.proposal_ids.length > 0);

    return (
      <div
        key={blk.node_id}
        data-node-id={blk.node_id}
        className={`paper-block block-${blk.type} ${isActiveBlock ? 'block-active' : ''}`}
      >
        {blk.type !== 'paragraph' && blk.type !== 'heading' && blk.type !== 'section' && (
          <div className="block-meta-tag">
            {blk.type} {blk.title ? `· ${blk.title}` : ''}
          </div>
        )}
        {hasSegments ? (
          <div>
            {origSegments.map((seg, si) => {
              if (!seg.proposal_ids.length) {
                return <MathText key={si} text={seg.text} renderMath={renderMath} displayBlock={isEquation} />;
              }
              const primaryPid = seg.proposal_ids.includes(activeProposal?.id || '')
                ? activeProposal!.id
                : seg.proposal_ids[0];
              const pObj = propMap.get(primaryPid);
              const isSelected = Boolean(activeProposal && seg.proposal_ids.includes(activeProposal.id));
              const cls = [
                'hl-span',
                isSelected ? 'hl-active' : '',
                seg.proposal_ids.length > 1 ? 'hl-multi' : '',
                pObj?.status === 'accept' || pObj?.status === 'custom' ? 'hl-accepted' : '',
                pObj?.status === 'reject' ? 'hl-rejected' : '',
                pObj?.kind === 'keep' ? 'hl-keep' : '',
                pObj?.kind === 'scientific_gap' ? 'hl-gap' : '',
              ]
                .filter(Boolean)
                .join(' ');
              return (
                <span
                  key={si}
                  data-pid={primaryPid}
                  className={cls}
                  title={seg.proposal_ids.map((id) => `#${proposalIndexMap.get(id)} ${propMap.get(id)?.title || ''}`).join(' | ')}
                  onClick={() => {
                    if (seg.proposal_ids.length > 1 && activeProposal && seg.proposal_ids.includes(activeProposal.id)) {
                      const next = seg.proposal_ids[(seg.proposal_ids.indexOf(activeProposal.id) + 1) % seg.proposal_ids.length];
                      scrollToProposal(next);
                    } else {
                      scrollToProposal(primaryPid);
                    }
                  }}
                >
                  <MathText text={seg.text || '[锚点]'} renderMath={renderMath} />
                  {seg.proposal_ids.map((id) => (
                    <span
                      key={id}
                      className={`seg-badge ${
                        propMap.get(id)?.kind === 'move'
                          ? 'badge-move'
                          : propMap.get(id)?.kind === 'keep'
                            ? 'badge-keep'
                            : propMap.get(id)?.kind === 'scientific_gap'
                              ? 'badge-gap'
                              : ''
                      }`}
                    >
                      {String(proposalIndexMap.get(id) ?? '?').padStart(2, '0')}
                    </span>
                  ))}
                </span>
              );
            })}
          </div>
        ) : (
          <MathText text={blk.original_text} renderMath={renderMath} displayBlock={isEquation} />
        )}
      </div>
    );
  }

  function renderRevisedBlock(blk: MergedBlock) {
    const changed = blk.text !== blk.original_text;
    const matchingActive = Boolean(
      activeProposal &&
        (activeProposal.source_anchors.some((a) => a.node_id === blk.node_id) ||
          blk.segments.some((s) => s.proposal_ids.includes(activeProposal.id))),
    );
    const firstBlockPid =
      blk.segments.find((s) => s.proposal_ids.length > 0)?.proposal_ids[0] ??
      proposals.find((p) => p.source_anchors.some((a) => a.node_id === blk.node_id))?.id;
    const isEquation = blk.type === 'equation';

    return (
      <div
        key={blk.node_id}
        data-node-id={blk.node_id}
        data-pid={matchingActive ? activeProposal?.id : firstBlockPid}
        className={`paper-block block-${blk.type} ${matchingActive ? 'block-active' : ''} ${changed ? 'block-changed-right' : ''}`}
        onClick={() => {
          if (firstBlockPid) scrollToProposal(firstBlockPid);
        }}
      >
        {blk.type !== 'paragraph' && blk.type !== 'heading' && blk.type !== 'section' && (
          <div className="block-meta-tag">
            {blk.type} {changed ? '· 已优化' : ''}
          </div>
        )}
        {changed && showDiff ? (
          <SemanticFocusDiff original={blk.original_text} revised={blk.text} renderMath={renderMath} variant="accordion" />
        ) : (
          <MathText text={blk.text} renderMath={renderMath} displayBlock={isEquation} />
        )}
      </div>
    );
  }

  // Reusable Editorial Inspector Panel (used as Right Dock in PDF Mode AND Center Pane in Split Mode)
  function renderInspectorContent() {
    const curPos = activeProposal ? filteredProposals.findIndex((p) => p.id === activeProposal.id) : -1;
    const activeAudit = activeProposal ? semanticAuditByPid[activeProposal.id] : null;

    return (
      <>
        <div className="pane-header">
          <span className="pane-title">精读诊断与科学核验</span>
          <span className="pill pill-blue">
            {activeProposal ? `#${String(proposalIndexMap.get(activeProposal.id)).padStart(2, '0')} / ${proposals.length}` : '0 / 0'}
          </span>
          <div className="spacer" />
          <button
            className="icon-btn"
            title="上一条 (K)"
            disabled={filteredProposals.length <= 1}
            onClick={() => {
              if (!filteredProposals.length) return;
              const prevIdx = (curPos - 1 + filteredProposals.length) % filteredProposals.length;
              scrollToProposal(filteredProposals[prevIdx].id);
            }}
          >
            <ChevronLeft size={14} />
          </button>
          <button
            className="icon-btn"
            title="下一条 (J)"
            disabled={filteredProposals.length <= 1}
            onClick={() => {
              if (!filteredProposals.length) return;
              const nextIdx = (curPos + 1) % filteredProposals.length;
              scrollToProposal(filteredProposals[nextIdx].id);
            }}
          >
            <ChevronRight size={14} />
          </button>
          <button
            className="btn btn-sm"
            onClick={() => setShowIssueList((v) => !v)}
          >
            {showIssueList ? '收起清单' : `展开清单 (${proposals.length})`}
          </button>
        </div>

        <div className="inspector-scroll">
          {/* Compact Collapsible Issue Picker */}
          {showIssueList && proposals.length > 0 && (
            <div className="card" style={{ padding: '10px 12px' }}>
              <div className="filter-row">
                {[
                  ['all', `全部 ${proposals.length}`],
                  ['pending', `待确认 ${proposals.filter((p) => p.status === 'pending').length}`],
                  ['accept', `已采纳 ${acceptedCount}`],
                  ['reject', `保留 ${rejectedCount}`],
                  ['warn', `守卫提示 ${warnCount}`],
                ].map(([k, lbl]) => (
                  <button
                    key={k}
                    className={`filter-pill ${filterStatus === k ? 'active' : ''}`}
                    onClick={() => setFilterStatus(k)}
                  >
                    {lbl}
                  </button>
                ))}
              </div>
              <div className="prop-list">
                {filteredProposals.map((p) => {
                  const pg = p.source_anchors.find((a) => a.pdf_page)?.pdf_page;
                  return (
                    <button
                      key={p.id}
                      className={`prop-item ${activeProposal?.id === p.id ? 'active' : ''}`}
                      onClick={() => scrollToProposal(p.id)}
                    >
                      <span className="prop-idx">#{String(proposalIndexMap.get(p.id)).padStart(2, '0')}</span>
                      <span className="prop-title">{p.title || p.category}</span>
                      {pg && <span className="pill">P.{pg}</span>}
                      <span className={`guard-dot dot-${p.guard_status}`} title={`守卫: ${p.guard_status}`} />
                      <span className="pill">{STATUS_LABELS[p.status]}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {!activeProposal ? (
            <div className="card">
              <p className="diag-body">
                当前论文尚未运行诊断。请点击顶部 <b>「运行分析」</b> 启动 6 阶段科学诊断，系统将自动把问题圈注到原版 PDF 上。
              </p>
            </div>
          ) : (() => {
            const activeMeta = classifyProposal(activeProposal);
            const isCopiedHere = copiedItemPid === activeProposal.id;
            return (
            <div className="card">
              {/* Calm Issue Taxonomy Header */}
              <div className="card-header">
                <span className={`dim-tag dim-tone-${activeMeta.tone}`} style={{ fontSize: 12 }}>
                  <i className={`mini-dot dot-tone-${activeMeta.tone}`} />
                  {activeMeta.label}
                </span>
                {activeProposal.source_anchors[0]?.pdf_page && (
                  <span className="pill">第 {activeProposal.source_anchors[0].pdf_page} 页</span>
                )}
                <span
                  className={`pill ${
                    activeProposal.guard_status === 'BLOCK'
                      ? 'pill-red'
                      : activeProposal.guard_status === 'WARN'
                        ? 'pill-warn'
                        : activeProposal.guard_status === 'PASS'
                          ? 'pill-ok'
                          : ''
                  }`}
                  style={{ marginLeft: 'auto' }}
                >
                  {activeProposal.guard_status === 'PASS'
                    ? '科学等价'
                    : activeProposal.guard_status === 'WARN'
                      ? '需核对'
                      : activeProposal.guard_status === 'BLOCK'
                        ? '红线告警'
                        : '待核验'}
                </span>
              </div>

              <div style={{ fontWeight: 650, fontSize: 15, lineHeight: 1.45, marginBottom: 10 }}>
                {activeProposal.title || activeProposal.category}
              </div>

              {/* PRIMARY ACTION: One-Click Copy Agent Revision Prompt */}
              <div style={{ display: 'flex', gap: 6, marginBottom: 12 }}>
                <button
                  type="button"
                  className={`btn btn-ink btn-sm ${isCopiedHere ? 'is-copied' : ''}`}
                  style={{ flex: 1, justifyContent: 'center' }}
                  onClick={() => handleCopyProposalPrompt(activeProposal)}
                >
                  {isCopiedHere ? <Check size={13} /> : <Copy size={13} />}
                  <span>{isCopiedHere ? '已复制，可直接交给 Agent 执行' : '复制给 Agent 改稿指令'}</span>
                </button>
              </div>

              {activeProposal.what_changed_summary && (
                <div className="hover-outcome-box" style={{ marginBottom: 10 }}>
                  <div className="hover-kicker" style={{ color: 'var(--emerald)' }}>改后核心变化与科学趣味增益</div>
                  <div className="hover-prose" style={{ color: 'var(--ink)' }}>
                    <MathText text={activeProposal.what_changed_summary} renderMath={true} />
                  </div>
                </div>
              )}

              {activeProposal.scientific_charm_hook && (
                <div className="hover-charm-line" style={{ marginBottom: 10 }}>
                  <div className="hover-kicker">科学趣味与记忆点目标</div>
                  <div className="hover-prose">
                    <MathText text={activeProposal.scientific_charm_hook} renderMath={true} />
                  </div>
                </div>
              )}

              {/* Independent-Context Per-Edit Score Panel (1-Harness or 2-Harness per user config) */}
              {(() => {
                const editScore = payload?.per_edit_scores?.by_proposal_id?.[activeProposal.id];
                const semAudit = ((payload?.analysis?.pipeline_trace as Record<string, unknown> | undefined)
                  ?.semantic_audit_by_proposal as Record<string, Record<string, unknown>> | undefined)?.[activeProposal.id];
                if (!editScore && !semAudit) return null;
                const modeBadge = editScore
                  ? payload?.per_edit_scores?.harness_count === 2
                    ? '双 Harness 独立上下文评审'
                    : '单 Harness 独立上下文评审'
                  : '阶段 6 独立上下文复核';
                const overall =
                  editScore?.consensus_overall_score ??
                  (typeof semAudit?.overall_edit_score === 'number' ? semAudit.overall_edit_score : null);
                const dims = editScore?.consensus_dimensions;
                return (
                  <div
                    style={{
                      border: '1px solid var(--border-subtle)',
                      borderRadius: 8,
                      padding: '8px 10px',
                      marginBottom: 10,
                      background: '#fafafa',
                      fontSize: 12,
                    }}
                  >
                    <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 5 }}>
                      <span style={{ fontWeight: 650, color: 'var(--ink)' }}>{modeBadge}</span>
                      {overall !== null && (
                        <span
                          className={`pill ${overall >= 8.2 ? 'pill-ok' : overall >= 7.0 ? 'pill-warn' : 'pill-red'}`}
                          style={{ fontWeight: 700 }}
                        >
                          {overall.toFixed(1)} / 10
                        </span>
                      )}
                    </div>
                    {dims && (
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 5, fontSize: 11, color: 'var(--ink-soft)' }}>
                        <span>保真 <b>{dims.scientific_fidelity.toFixed(1)}</b></span>
                        <span>好奇心 <b>{dims.curiosity_and_pull.toFixed(1)}</b></span>
                        <span>连贯 <b>{dims.coherence_fit.toFixed(1)}</b></span>
                        <span>自然度 <b>{dims.voice_naturalness.toFixed(1)}</b></span>
                        {editScore.harness_score_gap > 0 && (
                          <span style={{ color: editScore.harness_score_gap >= 2 ? 'var(--crimson)' : 'var(--ink-soft)' }}>
                            双端分差 {editScore.harness_score_gap.toFixed(1)}
                          </span>
                        )}
                      </div>
                    )}
                    {editScore ? (
                      Object.entries(editScore.scores_by_harness).map(([hName, hRec]) => (
                        <div key={hName} style={{ fontSize: 11.5, lineHeight: 1.5, color: 'var(--ink-mid)', marginTop: 3 }}>
                          <span style={{ fontWeight: 600, color: 'var(--ink)' }}>{hName}</span>（{hRec.overall_edit_score.toFixed(1)} · {hRec.verdict}）：{hRec.rationale_zh}
                        </div>
                      ))
                    ) : (
                      Boolean(semAudit?.explanation) && (
                        <div style={{ fontSize: 11.5, lineHeight: 1.5, color: 'var(--ink-mid)' }}>
                          {String(semAudit?.explanation ?? '')}
                        </div>
                      )
                    )}
                  </div>
                );
              })()}

              {/* Cross-Proposal Dependency Warning */}
              {missingPrereqs.length > 0 && (
                <div className="dep-alert">
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, marginBottom: 4 }}>
                    <AlertTriangle size={14} /> 跨段依赖预警（防止部分采纳造成逻辑断裂）
                  </div>
                  {missingPrereqs.map(({ dep, target }) => (
                    <div key={target.id} style={{ marginBottom: 4 }}>
                      本条依赖前置批注 <b>#{proposalIndexMap.get(target.id)} {target.title || target.category}</b>
                      {dep.term ? `（引入概念：${dep.term}）` : ''}。{dep.reason}
                    </div>
                  ))}
                  <div className="action-row" style={{ marginTop: 6 }}>
                    <button
                      className="btn btn-sm btn-primary"
                      onClick={() =>
                        handleDecide(
                          activeProposal,
                          'accept',
                          missingPrereqs.map((m) => m.target.id),
                        )
                      }
                    >
                      一并采纳前置定义并采纳本条
                    </button>
                  </div>
                </div>
              )}

              {/* SEMANTIC FOCUS DIFF COMPARE CARD (Red original -> Green revised, compact accordion!) */}
              {activeProposal.kind !== 'keep' && activeProposal.kind !== 'scientific_gap' && activeSpanTexts.revised && (
                <div className="compare-card">
                  <div className="compare-card-head">
                    <span>逐句对照</span>
                    <div style={{ display: 'flex', gap: 4 }}>
                      {([
                        ['diff', '逐句对照'],
                        ['clean', '改后纯净'],
                        ['raw', 'LaTeX源码'],
                      ] as const).map(([mKey, mLbl]) => (
                        <button
                          key={mKey}
                          className={`filter-pill ${compareMode === mKey ? 'active' : ''}`}
                          onClick={() => setCompareMode(mKey)}
                        >
                          {mLbl}
                        </button>
                      ))}
                    </div>
                  </div>
                  <div className="compare-card-body">
                    {compareMode === 'diff' ? (
                      <SemanticFocusDiff
                        key={activeProposal.id}
                        original={activeSpanTexts.original}
                        revised={activeSpanTexts.revised}
                        renderMath={true}
                        variant="accordion"
                      />
                    ) : compareMode === 'clean' ? (
                      <MathText text={activeSpanTexts.revised} renderMath={true} />
                    ) : (
                      <pre className="raw-source-text" style={{ margin: 0 }}>{activeSpanTexts.revised}</pre>
                    )}
                  </div>
                </div>
              )}

              {/* Reader Experience Shift */}
              {(activeProposal.reader_expectation_before || activeProposal.reader_takeaway_after) && (
                <div className="expectation-box">
                  {activeProposal.reader_expectation_before && (
                    <div>
                      <b>读前预期：</b>
                      <MathText text={activeProposal.reader_expectation_before} renderMath={true} />
                    </div>
                  )}
                  {activeProposal.reader_expectation_gap && (
                    <div>
                      <b>预期缺口：</b>
                      <MathText text={activeProposal.reader_expectation_gap} renderMath={true} />
                    </div>
                  )}
                  {activeProposal.reader_takeaway_after && (
                    <div>
                      <b>改后收获：</b>
                      <MathText text={activeProposal.reader_takeaway_after} renderMath={true} />
                    </div>
                  )}
                </div>
              )}

              <div className="diag-section">
                <div className="diag-label">为什么这里难读</div>
                <p className="diag-body">
                  <MathText text={activeProposal.why_hard_to_read || '—'} renderMath={true} />
                </p>
              </div>

              {activeProposal.reader_misconception && (
                <div className="diag-section">
                  <div className="diag-label">读者容易产生的误解</div>
                  <p className="diag-body">
                    <MathText text={activeProposal.reader_misconception} renderMath={true} />
                  </p>
                </div>
              )}

              <div className="diag-section">
                <div className="diag-label">具体改法与科学理由</div>
                <p className="diag-body">
                  <MathText text={activeProposal.how_revised || '—'} renderMath={true} />
                </p>
              </div>

              {activeProposal.tradeoff_cost && (
                <div className="diag-section">
                  <div className="diag-label">修改代价与权衡</div>
                  <p className="diag-body">
                    <MathText text={activeProposal.tradeoff_cost} renderMath={true} />
                  </p>
                </div>
              )}

              {/* TRANSPARENT INNER-LOGIC PANEL (Claim Guard Tokens + Stage 6 Audit + Claim Ledger + Exemplars) */}
              <div className="inner-logic-panel">
                <button
                  type="button"
                  className="inner-logic-toggle"
                  onClick={() => setShowInnerLogic((v) => !v)}
                >
                  <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    <Cpu size={14} /> 透视内部逻辑（科学守卫词元 · 独立语义复核 · 主张账本 · 范例依据）
                  </span>
                  {showInnerLogic ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                </button>

                {showInnerLogic && (
                  <div className="inner-logic-body">
                    {/* 1. Deterministic Scientific Claim Guard with transparent Chinese breakdown & Before/After tokens */}
                    <div className={`guard-box guard-${activeProposal.guard_status}`} style={{ margin: 0 }}>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, marginBottom: 4 }}>
                        {activeProposal.guard_status === 'BLOCK' ? <ShieldAlert size={14} /> : <ShieldCheck size={14} />}
                        <span>
                          确定性科学守卫 · {CHANGE_LABELS[activeProposal.change_class] || activeProposal.change_class}
                        </span>
                      </div>
                      {activeProposal.guard_conditions.length > 0 && (
                        <ul style={{ margin: '4px 0 6px', paddingLeft: 18 }}>
                          {activeProposal.guard_conditions.map((g, i) => (
                            <li key={i}>
                              <MathText text={g} renderMath={true} />
                            </li>
                          ))}
                        </ul>
                      )}
                      {activeProposal.guard_checks.length === 0 ? (
                        <div style={{ fontSize: 12, color: 'var(--ok)' }}>
                          所有数学符号、数值、单位、分母、量词顺序、否定极性与引用键均完整保持一致。
                        </div>
                      ) : (
                        <div style={{ borderTop: '1px solid rgba(0,0,0,0.08)', paddingTop: 6, display: 'flex', flexDirection: 'column', gap: 6 }}>
                          {activeProposal.guard_checks.map((c, i) => {
                            const desc = describeGuardCheck(c.code, c.message, c.details);
                            return (
                              <div key={i}>
                                <div>
                                  <b>[{c.status === 'BLOCK' ? '拦截' : '提示'}] {desc.title}</b>
                                  {Boolean(c.details?.author_acknowledged) && (
                                    <span className="pill pill-ok" style={{ marginLeft: 6 }}>作者已签核</span>
                                  )}
                                </div>
                                <div style={{ fontSize: 12, color: 'var(--ink-secondary)', marginTop: 2 }}>{desc.explain}</div>
                                {(desc.beforeTokens.length > 0 || desc.afterTokens.length > 0) && (
                                  <div className="token-diff-row">
                                    <span style={{ color: 'var(--ink-muted)' }}>程序抽样比对：</span>
                                    {desc.beforeTokens.map((t, ti) => (
                                      <span key={`b-${ti}`} className="token-chip-old">{t}</span>
                                    ))}
                                    <span>→</span>
                                    {desc.afterTokens.map((t, ti) => (
                                      <span key={`a-${ti}`} className="token-chip-new">{t}</span>
                                    ))}
                                  </div>
                                )}
                              </div>
                            );
                          })}
                        </div>
                      )}

                      {activeProposal.author_signoff && (
                        <div style={{ marginTop: 8, fontSize: 12, color: 'var(--ok)', fontWeight: 600 }}>
                          ✓ 作者已科学签核：{activeProposal.author_signoff.reason}（指纹{' '}
                          <code>{activeProposal.author_signoff.pair_sha256.slice(0, 10)}</code>）
                        </div>
                      )}

                      {activeProposal.guard_status === 'BLOCK' && (
                        <div style={{ marginTop: 8 }}>
                          {!ackOpen ? (
                            <button className="btn btn-sm" onClick={() => setAckOpen(true)}>
                              <ShieldCheck size={13} /> 作者已核实科学等价，签署放行启发式告警
                            </button>
                          ) : (
                            <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                              <input
                                type="text"
                                style={{ width: '100%', padding: '6px 9px', borderRadius: 7, border: '1px solid var(--border-strong)', fontSize: 12 }}
                                placeholder="填写核实说明（例：仅新增范围澄清句，未改变原命题量词与否定极性）"
                                value={ackReason}
                                onChange={(e) => setAckReason(e.target.value)}
                              />
                              <div className="action-row" style={{ marginTop: 2 }}>
                                <button className="btn btn-sm btn-primary" onClick={() => handleAcknowledge(activeProposal)}>
                                  确认科学签核
                                </button>
                                <button className="btn btn-sm" onClick={() => setAckOpen(false)}>
                                  取消
                                </button>
                              </div>
                            </div>
                          )}
                        </div>
                      )}
                    </div>

                    {/* 2. Stage 6 Independent Adversarial Semantic Fidelity Audit */}
                    {activeAudit && (
                      <div style={{ padding: '9px 11px', borderRadius: 8, background: '#f5f3ff', border: '1px solid #ddd6fe' }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 700, color: '#5b21b6', marginBottom: 3 }}>
                          <Sparkles size={13} /> 阶段 6 独立对抗语义复核：
                          <span className="pill pill-purple">{CHANGE_LABELS[activeAudit.verdict] || activeAudit.verdict}</span>
                        </div>
                        <div style={{ fontSize: 12.2, color: '#3b0764', lineHeight: 1.5 }}>{activeAudit.explanation}</div>
                        {activeAudit.missing_condition && (
                          <div style={{ fontSize: 12, color: '#9a3412', marginTop: 3 }}>
                            <b>缺失条件提醒：</b>{activeAudit.missing_condition}
                          </div>
                        )}
                      </div>
                    )}

                    {/* 3. Linked Scientific Claims from Claim Ledger */}
                    {activeLinkedClaims.length > 0 && (
                      <div>
                        <div className="diag-label">关联的科学主张账本 ({activeLinkedClaims.length} 条)</div>
                        {activeLinkedClaims.map((cl) => (
                          <div
                            key={cl.id}
                            style={{
                              padding: '7px 10px', borderRadius: 7, border: '1px solid var(--border)',
                              background: 'var(--surface-tint)', fontSize: 12, marginBottom: 5,
                            }}
                          >
                            <MathText text={cl.text} renderMath={true} />
                          </div>
                        ))}
                      </div>
                    )}

                    {/* 4. Matched Classic / 2025-2026 Primary-Source Exemplars */}
                    {activeProposal.exemplar_ids.length > 0 && (
                      <div>
                        <div className="diag-label">参考顶级原论文范例（附失效边界）</div>
                        {activeProposal.exemplar_ids.map((eid) => {
                          const ex = payload?.exemplars[eid];
                          if (!ex) return null;
                          return (
                            <div key={eid} className="exemplar-mini" style={{ marginBottom: 6 }}>
                              <div>
                                <b>{ex.id}</b> · {ex.title} <span className="pill">{ex.venue}</span>
                              </div>
                              {ex.verified_quote && (
                                <blockquote>
                                  “{ex.verified_quote}” {ex.quote_page ? `(原 PDF 第 ${ex.quote_page} 页)` : ''}
                                </blockquote>
                              )}
                              <div>
                                <b>可迁移动作：</b>{ex.transferable_move}
                              </div>
                              <div style={{ color: '#9a3412', marginTop: 2 }}>
                                <b>何时不要照搬：</b>{ex.when_it_fails}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Inline Manual Editor */}
              {editingPid === activeProposal.id && (
                <div style={{ marginTop: 12 }}>
                  <div className="diag-label">手改文本（保存后立即重算科学守卫，不覆盖左栏原稿与初始建议）</div>
                  <textarea className="edit-area" value={editDraft} onChange={(e) => setEditDraft(e.target.value)} />
                  <div className="action-row">
                    <button className="btn btn-sm btn-primary" onClick={() => handleSaveCustomEdit(activeProposal)}>
                      <Check size={13} /> 保存手改并核验
                    </button>
                    <button className="btn btn-sm" onClick={() => setEditingPid(null)}>
                      取消
                    </button>
                  </div>
                </div>
              )}

              {/* Targeted Regeneration Input */}
              {regenOpen && (
                <div style={{ marginTop: 12 }}>
                  <div className="diag-label">按您的要求重新生成替代改写</div>
                  <input
                    type="text"
                    style={{ width: '100%', padding: '7px 10px', borderRadius: 7, border: '1px solid var(--border-strong)' }}
                    placeholder="例：保留原有术语，仅在公式前补一句自然语言动机..."
                    value={regenInstruction}
                    onChange={(e) => setRegenInstruction(e.target.value)}
                  />
                  <div className="action-row">
                    <button className="btn btn-sm btn-primary" disabled={analyzing} onClick={() => handleRegenerate(activeProposal)}>
                      <Sparkles size={13} /> 生成替代方案
                    </button>
                    <button className="btn btn-sm" onClick={() => setRegenOpen(false)}>
                      取消
                    </button>
                  </div>
                </div>
              )}
              {/* Optional Demoted Local Accept/Reject/Custom-Edit Tools */}
              <div className="optional-local-box">
                <button
                  type="button"
                  className="optional-local-toggle"
                  onClick={() => setLocalToolsOpen((v) => !v)}
                >
                  <span>本地直接改稿与标记（可选 · 当前：{STATUS_LABELS[activeProposal.status] || activeProposal.status}）</span>
                  {localToolsOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                </button>
                {localToolsOpen && (
                  <div className="optional-local-body">
                    {activeProposal.kind !== 'keep' && activeProposal.kind !== 'scientific_gap' && (
                      <button
                        className={`btn btn-sm ${activeProposal.status === 'accept' || activeProposal.status === 'custom' ? 'btn-ok' : ''}`}
                        onClick={() => handleDecide(activeProposal, 'accept')}
                      >
                        <Check size={12} /> {activeProposal.status === 'accept' ? '撤销采纳' : '本地采纳'}
                      </button>
                    )}
                    <button
                      className={`btn btn-sm ${activeProposal.status === 'reject' ? 'btn-danger' : ''}`}
                      onClick={() => handleDecide(activeProposal, 'reject')}
                    >
                      <X size={12} /> {activeProposal.status === 'reject' ? '撤销保留' : '标记保留原文'}
                    </button>
                    <button
                      className="btn btn-sm"
                      onClick={() => {
                        const ops = activeProposal.custom_ops.length ? activeProposal.custom_ops : activeProposal.suggested_ops;
                        setEditDraft(ops[0]?.new_text ?? activeSpanTexts.original);
                        setEditingPid(activeProposal.id);
                      }}
                    >
                      <Edit3 size={12} /> 手改
                    </button>
                    {activeProposal.custom_ops.length > 0 && (
                      <button className="btn btn-sm" onClick={() => handleResetSuggestion(activeProposal)}>
                        <RotateCcw size={12} /> 恢复建议
                      </button>
                    )}
                    <button className="btn btn-sm" onClick={() => setRegenOpen((v) => !v)}>
                      <RefreshCw size={12} /> 重写建议
                    </button>
                  </div>
                )}
              </div>
            </div>
            );
          })()}
        </div>
      </>
    );
  }

  // Render Full Paper Modification Rationale Overview inside the sleek right drawer
  function renderRationaleOverview() {
    return (
      <div className="inspector-scroll">
        {analysis && (
          <div className="card" style={{ background: 'var(--surface-subtle)' }}>
            <div className="diag-label">整篇科学魅力与叙事锚点</div>
            <div style={{ fontSize: 13.5, fontWeight: 650, color: 'var(--ink)', lineHeight: 1.5, marginBottom: 8 }}>
              <MathText text={analysis.narrative.core_scientific_question || '—'} renderMath={true} />
            </div>
            {analysis.narrative.signature_analogy_or_paradox && (
              <div className="hover-charm-line" style={{ marginBottom: 8 }}>
                <div className="hover-kicker">核心心智类比 / 反直觉张力（含适用边界）</div>
                <div className="hover-prose">
                  <MathText text={analysis.narrative.signature_analogy_or_paradox} renderMath={true} />
                </div>
              </div>
            )}
            {analysis.narrative.intro_pacing_diagnosis && (
              <div style={{ fontSize: 12, color: 'var(--ink-secondary)', lineHeight: 1.55, marginBottom: 6 }}>
                <span style={{ fontWeight: 600, color: 'var(--ink)' }}>引言节奏体检：</span>
                <MathText text={cleanNarrativeDisplay(analysis.narrative.intro_pacing_diagnosis)} renderMath={true} />
              </div>
            )}
            {analysis.narrative.figure_audit_summary && (
              <div style={{ fontSize: 12, color: 'var(--ink-secondary)', lineHeight: 1.55, marginBottom: 6 }}>
                <span style={{ fontWeight: 600, color: 'var(--violet)' }}>配图与视觉体检：</span>
                <MathText text={cleanNarrativeDisplay(analysis.narrative.figure_audit_summary)} renderMath={true} />
              </div>
            )}
            {analysis.narrative.lunch_retell_three_sentences.length > 0 && (
              <div style={{ fontSize: 12, color: 'var(--ink-secondary)', lineHeight: 1.58, marginTop: 6 }}>
                <div className="diag-label" style={{ marginBottom: 3 }}>午饭时用三句话讲给同行听</div>
                <ol style={{ margin: '2px 0 0', paddingLeft: 17 }}>
                  {analysis.narrative.lunch_retell_three_sentences.map((s, i) => (
                    <li key={i} style={{ marginBottom: 4 }}>
                      <MathText text={s} renderMath={true} />
                    </li>
                  ))}
                </ol>
              </div>
            )}
            {analysis.narrative.next_day_lab_question && (
              <div style={{ fontSize: 12, color: 'var(--ink-secondary)', marginTop: 8, paddingTop: 7, borderTop: '1px solid var(--border)' }}>
                <span style={{ fontWeight: 600, color: 'var(--ink)' }}>回实验室值得继续追问：</span>
                <MathText text={analysis.narrative.next_day_lab_question} renderMath={true} />
              </div>
            )}
            <div style={{ marginTop: 10, display: 'flex', flexDirection: 'column', gap: 6 }}>
              <button
                type="button"
                className={`btn btn-ink btn-sm ${copiedWhole ? 'is-copied' : ''}`}
                style={{ width: '100%', justifyContent: 'center' }}
                onClick={handleCopyWholePaperPrompt}
              >
                {copiedWhole ? <Check size={13} /> : <Copy size={13} />}
                <span>{copiedWhole ? '已复制整篇改稿任务包' : '复制整篇给 Agent 的改稿任务包'}</span>
              </button>
              {activeId && (
                <div style={{ display: 'flex', gap: 6 }}>
                  <a
                    href={`/api/projects/${activeId}/review-bundle.zip`}
                    download
                    className="btn btn-sm"
                    style={{ flex: 1, justifyContent: 'center', textDecoration: 'none' }}
                    title="包含全部修改结果、思路、原因、diff、改后源码与 PDF，可直接发给合作者或上传给 ChatGPT 讨论"
                  >
                    <Download size={12} /> 导出审阅包 (.zip)
                  </a>
                  <a
                    href={`/api/projects/${activeId}/review-brief.md`}
                    download
                    className="btn btn-sm"
                    style={{ flex: 1, justifyContent: 'center', textDecoration: 'none' }}
                    title="单文件纯 Markdown 审阅稿，最适合直接丢给 ChatGPT 逐条讨论合理性"
                  >
                    <FileText size={12} /> 审阅文档 (.md)
                  </a>
                </div>
              )}
            </div>
          </div>
        )}

        <div className="diag-label" style={{ marginTop: 2 }}>
          全部 {proposals.length} 处修改思路（悬浮 PDF 外框或点下方按钮复制给 Agent）
        </div>
        {proposals.map((p) => {
          const idx = proposalIndexMap.get(p.id) ?? 0;
          const meta = classifyProposal(p);
          const pg = p.source_anchors.find((a) => a.pdf_page)?.pdf_page;
          const isCopied = copiedItemPid === p.id;
          const editScore = payload?.per_edit_scores?.by_proposal_id?.[p.id];
          const semItem = ((payload?.analysis?.pipeline_trace as Record<string, unknown> | undefined)
            ?.semantic_audit_by_proposal as Record<string, Record<string, unknown>> | undefined)?.[p.id];
          const scoreVal =
            editScore?.consensus_overall_score ??
            (typeof semItem?.overall_edit_score === 'number' ? semItem.overall_edit_score : null);
          const scoreModeLbl = editScore
            ? `${payload?.per_edit_scores?.harness_count === 2 ? '双Harness' : '独立审'} ${scoreVal?.toFixed(1)}`
            : scoreVal !== null
              ? `复核 ${scoreVal.toFixed(1)}`
              : null;
          return (
            <div
              key={`rat-${p.id}`}
              className={`rationale-card tone-${meta.tone} ${activeProposal?.id === p.id ? 'active' : ''}`}
            >
              <div className="rationale-card-head">
                <label
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}
                  title="勾选多处后可在顶部一键复制给 Agent 联合继续精修"
                  onClick={(e) => e.stopPropagation()}
                >
                  <input
                    type="checkbox"
                    checked={selectedRefineIds.has(p.id)}
                    onChange={() => toggleRefineSelect(p.id)}
                    style={{ margin: 0, accentColor: '#18181b', cursor: 'pointer' }}
                  />
                  <span className={`dim-tag dim-tone-${meta.tone}`}>
                    <i className={`mini-dot dot-tone-${meta.tone}`} />
                    {String(idx).padStart(2, '0')} · {meta.shortLabel}
                  </span>
                </label>
                {pg && <span className="pill">P{pg}</span>}
                {scoreModeLbl && (
                  <span
                    className={`pill ${(scoreVal ?? 0) >= 8.2 ? 'pill-ok' : (scoreVal ?? 0) >= 7 ? 'pill-warn' : 'pill-red'}`}
                    title="独立上下文对话对本处改动的综合评分 (1–10)"
                  >
                    {scoreModeLbl}
                  </span>
                )}
                <span className={`guard-dot dot-${p.guard_status}`} style={{ marginLeft: 'auto' }} title={`科学守卫: ${p.guard_status}`} />
              </div>
              <div
                className="rationale-card-title"
                onClick={() => {
                  scrollToProposal(p.id);
                  setDrawerTab('detail');
                }}
              >
                {p.title || p.category}
              </div>
              <div className="rationale-card-row">
                <span style={{ color: 'var(--ink-soft)' }}>问题：</span>
                <MathText text={p.why_hard_to_read.slice(0, 105) + (p.why_hard_to_read.length > 105 ? '…' : '')} renderMath={true} />
              </div>
              <div className="rationale-card-row" style={{ color: 'var(--emerald)' }}>
                <span style={{ fontWeight: 600 }}>改后：</span>
                <MathText
                  text={((p.what_changed_summary || p.how_revised).slice(0, 118)) + ((p.what_changed_summary || p.how_revised).length > 118 ? '…' : '')}
                  renderMath={true}
                />
              </div>
              <div className="rationale-card-foot">
                <button
                  type="button"
                  className={`btn btn-sm ${isCopied ? 'btn-ok' : ''}`}
                  onClick={() => handleCopyProposalPrompt(p)}
                >
                  {isCopied ? <Check size={11} /> : <Copy size={11} />}
                  <span>{isCopied ? '已复制指令' : '复制 Agent 指令'}</span>
                </button>
                <button
                  type="button"
                  className="btn btn-ghost btn-sm"
                  style={{ marginLeft: 'auto' }}
                  onClick={() => {
                    scrollToProposal(p.id);
                    setDrawerTab('detail');
                  }}
                >
                  定位并细读
                </button>
              </div>
            </div>
          );
        })}
      </div>
    );
  }

  const metrics = payload?.metrics ?? {};
  const analysis = payload?.analysis ?? null;
  const validation = payload?.state.validation ?? null;
  const acceptedCount = proposals.filter((p) => p.status === 'accept' || p.status === 'custom').length;
  const rejectedCount = proposals.filter((p) => p.status === 'reject').length;
  const warnCount = proposals.filter((p) => p.guard_status === 'WARN' || p.guard_status === 'BLOCK').length;
  const hasCompiler = Object.keys(((envInfo.environment as Record<string, unknown>)?.tex_compilers as Record<string, string>) || {}).length > 0;

  return (
    <LatexMacroContext.Provider value={payload?.latex_macros ?? {}}>
      <div
        className="app-shell"
        onClick={() => {
          if (moreMenuOpen) setMoreMenuOpen(false);
          if (exportMenuOpen) setExportMenuOpen(false);
        }}
      >
        {/* SINGLE 46px CALM EDITORIAL TOP BAR */}
        <header className="topbar">
          <div className="brand">
            <span>Paper Studio</span>
          </div>

          <select
            className="project-select"
            value={activeId || ''}
            onChange={(e) => setActiveId(e.target.value || null)}
            aria-label="切换论文项目"
          >
            {projects.length === 0 && <option value="">选择论文</option>}
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>

          <nav className="nav-inline" aria-label="主导航">
            <button className={`nav-link ${tab === 'workbench' ? 'active' : ''}`} onClick={() => setTab('workbench')}>
              精读 <span className="nav-count">{proposals.length}</span>
            </button>
            <button className={`nav-link ${tab === 'overview' ? 'active' : ''}`} onClick={() => setTab('overview')}>
              科学魅力
            </button>
            <button className={`nav-link ${tab === 'claims' ? 'active' : ''}`} onClick={() => setTab('claims')}>
              主张守卫 <span className="nav-count">{claims.length}</span>
            </button>
            <button className={`nav-link ${tab === 'citations' ? 'active' : ''}`} onClick={() => setTab('citations')}>
              引用核查
              {citationAudit && (citationAudit.suspect_hallucination_count + citationAudit.mismatch_count + citationAudit.undefined_keys.length) > 0 && (
                <span className="nav-count" style={{ color: 'var(--crimson)', fontWeight: 700 }}>
                  {citationAudit.suspect_hallucination_count + citationAudit.mismatch_count + citationAudit.undefined_keys.length}
                </span>
              )}
            </button>
            <button className={`nav-link ${tab === 'corpus' ? 'active' : ''}`} onClick={() => setTab('corpus')}>
              范例库
            </button>
            <button className={`nav-link ${tab === 'blind' ? 'active' : ''}`} onClick={() => setTab('blind')}>
              盲读
            </button>
          </nav>

          <div className="spacer" />

          <input
            ref={quickPdfInputRef}
            type="file"
            accept=".pdf"
            style={{ display: 'none' }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleAttachPdfFile(f);
              e.target.value = '';
            }}
          />

          <button className="btn btn-ghost btn-sm" onClick={() => setShowImport(true)}>
            <FolderOpen size={13} /> 导入
          </button>

          {activeId && !hasPdfPages && (
            <button
              className="btn btn-ghost btn-sm"
              disabled={attachingPdf}
              onClick={() => quickPdfInputRef.current?.click()}
            >
              <FileUp size={13} /> {attachingPdf ? '绑定中…' : '绑定 PDF'}
            </button>
          )}

          <button className="btn btn-ghost btn-sm" disabled={!activeId || analyzing} onClick={() => setShowAnalyze(true)}>
            <RefreshCw size={13} className={analyzing ? 'spin-icon' : ''} /> {analyzing ? '分析中…' : '分析'}
          </button>

          {activeId && proposals.length > 0 && (
            <>
              <div className="more-menu-wrap" onClick={(e) => e.stopPropagation()}>
                <button
                  type="button"
                  className="btn btn-sm"
                  onClick={() => {
                    setExportMenuOpen((v) => !v);
                    setMoreMenuOpen(false);
                  }}
                  title="一键导出包含全部修改结果、思路和原因的文档或压缩包（可直接发给 ChatGPT 或同行审阅）"
                >
                  <Download size={13} />
                  <span>审阅包</span>
                </button>
                {exportMenuOpen && (
                  <div className="more-dropdown" style={{ width: 280 }}>
                    <div className="more-section-label">Gate 1 · 修改前问题清单审批</div>
                    <a
                      href={`/api/projects/${activeId}/diagnosis-bundle.zip`}
                      download
                      className="more-item"
                      style={{ textDecoration: 'none' }}
                      onClick={() => setExportMenuOpen(false)}
                    >
                      <Download size={13} /> 问题审批包 (.zip · 先批再改)
                    </a>
                    <div className="more-divider" />
                    <div className="more-section-label">Gate 2 · 改后对比包（给 ChatGPT / Codex / Gemini 讨论）</div>
                    <a
                      href={`/api/projects/${activeId}/review-bundle.zip`}
                      download
                      className="more-item"
                      style={{ textDecoration: 'none' }}
                      onClick={() => setExportMenuOpen(false)}
                    >
                      <Download size={13} /> 修改前后完整对比包 (.zip · 含逐条独立打分)
                    </a>
                    <a
                      href={`/api/projects/${activeId}/review-brief.md`}
                      download
                      className="more-item"
                      style={{ textDecoration: 'none' }}
                      onClick={() => setExportMenuOpen(false)}
                    >
                      <FileText size={13} /> 单文件 Markdown 审阅稿 (.md)
                    </a>
                    <a
                      href={`/api/projects/${activeId}/report.html`}
                      target="_blank"
                      rel="noreferrer"
                      className="more-item"
                      style={{ textDecoration: 'none' }}
                      onClick={() => setExportMenuOpen(false)}
                    >
                      <BookOpen size={13} /> 离线 HTML 审阅报告 ↗
                    </a>
                    <div className="more-divider" />
                    <button
                      className="more-item"
                      onClick={() => {
                        setExportMenuOpen(false);
                        setExportResult(null);
                        setShowExport(true);
                      }}
                    >
                      <FolderOpen size={13} /> 导出无损 LaTeX 源码到本地目录
                    </button>
                  </div>
                )}
              </div>

              {selectedRefineIds.size > 0 ? (
                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                  <button
                    type="button"
                    className={`btn btn-sm ${copiedMulti ? 'btn-ok' : 'btn-ink'}`}
                    style={{ background: copiedMulti ? undefined : '#047857', borderColor: '#047857', color: '#fff' }}
                    onClick={handleCopyMultiRefinePrompt}
                    title="把已勾选的多处合并为一条连贯上下文指令，发给 Agent 在已改稿基础上继续精修"
                  >
                    {copiedMulti ? <Check size={13} /> : <Copy size={13} />}
                    <span>{copiedMulti ? '已复制多选指令' : `复制已选 ${selectedRefineIds.size} 处精修`}</span>
                  </button>
                  <button
                    type="button"
                    className="btn btn-ghost btn-sm"
                    style={{ padding: '0 5px' }}
                    title="清空多选"
                    onClick={() => setSelectedRefineIds(new Set())}
                  >
                    <X size={12} />
                  </button>
                </div>
              ) : (
                <button
                  type="button"
                  className={`btn btn-ink btn-sm ${copiedWhole ? 'is-copied' : ''}`}
                  onClick={handleCopyWholePaperPrompt}
                  title="一键复制整篇论文的问题诊断、科学趣味思路与红线约束，直接发给 AI Agent 改稿"
                >
                  {copiedWhole ? <Check size={13} /> : <Copy size={13} />}
                  <span>{copiedWhole ? '已复制指令' : '复制 Agent 指令'}</span>
                </button>
              )}
            </>
          )}

          <div className="more-menu-wrap" onClick={(e) => e.stopPropagation()}>
            <button
              type="button"
              className="quiet-icon-btn"
              title="更多视图、本地历史与导出选项"
              onClick={() => setMoreMenuOpen((v) => !v)}
            >
              <MoreHorizontal size={16} />
            </button>
            {moreMenuOpen && (
              <div className="more-dropdown">
                <div className="more-section-label">阅读视图</div>
                <button
                  className={`more-item ${layoutMode === 'dual_pdf' ? 'is-active' : ''}`}
                  disabled={!hasPdfPages}
                  onClick={() => { setTab('workbench'); setLayoutMode('dual_pdf'); setMoreMenuOpen(false); }}
                >
                  <BookOpen size={13} /> 1:1 双 PDF 对照
                </button>
                <button
                  className={`more-item ${layoutMode === 'pdf' ? 'is-active' : ''}`}
                  disabled={!hasPdfPages}
                  onClick={() => { setTab('workbench'); setLayoutMode('pdf'); setMoreMenuOpen(false); }}
                >
                  <FileText size={13} /> 单页页边批注
                </button>
                <button
                  className={`more-item ${layoutMode === 'split' ? 'is-active' : ''}`}
                  onClick={() => { setTab('workbench'); setLayoutMode('split'); setMoreMenuOpen(false); }}
                >
                  <Columns size={13} /> 源码排版对照
                </button>
                <div className="more-divider" />
                <div className="more-section-label">本地直接改稿与导出</div>
                <button
                  className="more-item"
                  disabled={!activeId}
                  onClick={() => { setExportResult(null); setShowExport(true); setMoreMenuOpen(false); }}
                >
                  <Download size={13} /> 核验并导出无损源码
                </button>
                <button
                  className="more-item"
                  disabled={!payload?.state.can_undo}
                  onClick={async () => {
                    if (!activeId) return;
                    setMoreMenuOpen(false);
                    await api.undo(activeId);
                    await refreshActive(activeId);
                    notify('已撤销上一步');
                  }}
                >
                  <Undo2 size={13} /> 撤销本地更改
                </button>
                <button
                  className="more-item"
                  disabled={!payload?.state.can_redo}
                  onClick={async () => {
                    if (!activeId) return;
                    setMoreMenuOpen(false);
                    await api.redo(activeId);
                    await refreshActive(activeId);
                    notify('已重做');
                  }}
                >
                  <Redo2 size={13} /> 重做
                </button>
                <button
                  className="more-item"
                  disabled={!activeId}
                  onClick={async () => {
                    if (!activeId) return;
                    setMoreMenuOpen(false);
                    if (!window.confirm('确认重置本地全部标记并回到原稿吗？（可通过撤销恢复）')) return;
                    await api.restore(activeId);
                    await refreshActive(activeId);
                    notify('已恢复至原稿状态');
                  }}
                >
                  <RotateCcw size={13} /> 恢复原稿状态
                </button>
              </div>
            )}
          </div>
        </header>

        {/* Live SSE Progress Strip */}
        {analyzeProgress && (
          <div className="progress-strip">
            <RefreshCw size={13} className="spin-icon" />
            <span>{analyzeProgress.msg}</span>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${analyzeProgress.pct}%` }} />
            </div>
            <strong>{analyzeProgress.pct}%</strong>
          </div>
        )}

        {/* Empty Hero */}
        {(!activeId || !payload) && tab !== 'corpus' && (
          <div className="empty-hero">
            <div className="empty-hero-card">
              <h1>Paper Studio</h1>
              <p>
                导入论文源码（LaTeX / Markdown）或编译版 PDF，在 1:1 真实页面上用细外框标注出影响好奇心、
                公式直觉与可读性的位置。悬浮即可看清问题诊断与科学趣味改稿思路，并一键复制给 AI Agent 执行。
              </p>
              <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
                <button className="btn btn-ink" onClick={() => setShowImport(true)}>
                  <Upload size={14} /> 导入论文
                </button>
                <button className="btn" onClick={() => setTab('corpus')}>
                  <BookOpen size={14} /> 浏览 105 篇顶会范例库
                </button>
              </div>
            </div>
          </div>
        )}

        {/* TAB 1: WORKBENCH — Mode 0 (DEFAULT): TRUE 1:1 SIDE-BY-SIDE DUAL PDF BOOK STUDIO */}
        {activeId && payload && merged && tab === 'workbench' && layoutMode === 'dual_pdf' && hasPdfPages && (
          <main className="workbench-dual-wrap">
            <DualPdfCompareStudio
              beforePages={payload.pdf_renders.before}
              afterPages={payload.pdf_renders.after}
              proposals={proposals}
              activeProposalId={activeProposal?.id ?? null}
              proposalIndexMap={proposalIndexMap}
              nodeMap={nodeMap}
              exemplars={payload.exemplars}
              semanticAuditByPid={semanticAuditByPid}
              drawerOpen={drawerOpen}
              selectedRefineIds={selectedRefineIds}
              onToggleRefineSelect={toggleRefineSelect}
              onToggleDrawer={() => setDrawerOpen((v) => !v)}
              onSelectProposal={(pid, openDrw) => {
                scrollToProposal(pid);
                if (openDrw) {
                  setDrawerOpen(true);
                  setDrawerTab('detail');
                }
              }}
              onCopyProposalPrompt={handleCopyProposalPrompt}
              onAttachPdfFile={handleAttachPdfFile}
              onCompilePdf={handleCompilePdf}
              compileMode={compileMode}
              onChangeCompileMode={(m) => setCompileMode(m)}
              compilingPdf={compilingPdf}
              attachingPdf={attachingPdf}
              hasCompiler={hasCompiler}
              isLatex={payload.state.project.format === 'latex'}
            />
            {drawerOpen && (
              <aside className="dual-drawer">
                <div className="drawer-subtabs">
                  <button
                    className={`drawer-subtab ${drawerTab === 'rationale' ? 'active' : ''}`}
                    onClick={() => setDrawerTab('rationale')}
                  >
                    全部修改思路 ({proposals.length})
                  </button>
                  <button
                    className={`drawer-subtab ${drawerTab === 'detail' ? 'active' : ''}`}
                    onClick={() => setDrawerTab('detail')}
                  >
                    当前圈注精读与内核
                  </button>
                </div>
                {drawerTab === 'rationale' ? renderRationaleOverview() : renderInspectorContent()}
              </aside>
            )}
          </main>
        )}

        {/* TAB 1: WORKBENCH — Mode A: Original High-DPI PDF + Margin Callouts */}
        {activeId && payload && merged && tab === 'workbench' && layoutMode === 'pdf' && hasPdfPages && (
          <main className="workbench-pdf">
            <PdfProofCanvas
              pages={payload.pdf_renders.before}
              proposals={proposals}
              activeProposalId={activeProposal?.id ?? null}
              proposalIndexMap={proposalIndexMap}
              nodeMap={nodeMap}
              exemplars={payload.exemplars}
              semanticAuditByPid={semanticAuditByPid}
              onSelectProposal={(pid) => scrollToProposal(pid)}
              onCopyProposalPrompt={handleCopyProposalPrompt}
              onAttachPdfFile={handleAttachPdfFile}
              attachingPdf={attachingPdf}
            />
            <aside className="inspector-dock">{renderInspectorContent()}</aside>
          </main>
        )}

        {/* TAB 1: WORKBENCH — Mode B: Clean Typeset 3-Pane Split */}
        {activeId && payload && merged && tab === 'workbench' && (layoutMode === 'split' || !hasPdfPages) && (
          <div style={{ flex: 1, display: 'flex', flexDirection: 'column', minHeight: 0 }}>
            {!hasPdfPages && (
              <div className="attach-pdf-banner">
                <span>
                  当前为洁净排版视图。
                  {payload.state.project.format === 'latex' && hasCompiler
                    ? '本机已检测到 LaTeX 编译引擎，一键即可 1:1 编译出左右对照的原版 + 优化版交付 PDF！'
                    : '上传该论文编译后的原版 PDF 即可开启原版高清 PDF 红/蓝/绿框圈注视图。'}
                </span>
                <div style={{ display: 'flex', gap: 8 }}>
                  {payload.state.project.format === 'latex' && hasCompiler && (
                    <button
                      className="btn btn-sm btn-primary"
                      disabled={compilingPdf}
                      onClick={() => handleCompilePdf(compileMode)}
                    >
                      <RefreshCw size={13} className={compilingPdf ? 'spin-icon' : ''} />
                      {compilingPdf ? '正在编译 1:1 PDF...' : '一键 1:1 编译左右对照 PDF'}
                    </button>
                  )}
                  <button
                    className="btn btn-sm"
                    disabled={attachingPdf}
                    onClick={() => quickPdfInputRef.current?.click()}
                  >
                    <FileUp size={13} /> {attachingPdf ? '绑定中...' : '上传已有原版 PDF'}
                  </button>
                </div>
              </div>
            )}
            <main className="workbench-split">
              {/* LEFT: Clean Typeset Immutable Original */}
              <section className="pane">
                <div className="pane-header">
                  <span className="pane-title">原始论文 (Original)</span>
                  <span className="pill">{payload.state.project.format.toUpperCase()}</span>
                  <div className="spacer" />
                  <button className="btn btn-sm" onClick={() => setShowPreamble((v) => !v)}>
                    {showPreamble ? '隐藏导言' : '显示导言'}
                  </button>
                  <button className="btn btn-sm" onClick={() => setRenderMath((v) => !v)}>
                    <FileCode2 size={13} /> {renderMath ? '看源码' : '洁净排版'}
                  </button>
                </div>
                <div className="pane-scroll pane-paper" ref={leftScrollRef}>
                  <div className="paper-sheet-wrap">
                    {merged.blocks
                      .filter((blk, idx) => showPreamble || !isPreambleBlock(blk, idx))
                      .map((blk) => renderOriginalBlock(blk))}
                  </div>
                </div>
              </section>

              {/* CENTER: Editorial Inspector */}
              <section className="pane">{renderInspectorContent()}</section>

              {/* RIGHT: Clean Typeset Revised */}
              <section className="pane">
                <div className="pane-header">
                  <span className="pane-title">优化后论文 (Revised)</span>
                  <div className="spacer" />
                  <button
                    className={`btn btn-sm ${rightMode === 'preview' ? 'btn-soft-active' : ''}`}
                    onClick={() => setRightMode(rightMode === 'preview' ? 'accepted' : 'preview')}
                  >
                    {rightMode === 'preview' ? '预览含待确认' : '仅看已采纳'}
                  </button>
                  <button
                    className={`btn btn-sm ${showDiff ? 'btn-soft-active' : ''}`}
                    onClick={() => setShowDiff((v) => !v)}
                  >
                    {showDiff ? '词级对比: 开' : '干净阅读'}
                  </button>
                </div>
                <div className="pane-scroll pane-paper" ref={rightScrollRef}>
                  <div className="paper-sheet-wrap">
                    {merged.blocks
                      .filter((blk, idx) => showPreamble || !isPreambleBlock(blk, idx))
                      .map((blk) => renderRevisedBlock(blk))}
                  </div>
                </div>
              </section>
            </main>
          </div>
        )}

        {/* TAB 2: Claim Ledger & Transparent Whole-Manuscript Guard */}
        {activeId && payload && tab === 'claims' && (
          <div className="page-scroll">
            <div className="card" style={{ marginBottom: 16 }}>
              <div className="card-header">
                <ShieldCheck size={18} />
                <strong>整稿合并后确定性科学守卫报告</strong>
                <span
                  className={`pill ${
                    validation?.status === 'BLOCK' ? 'pill-red' : validation?.status === 'WARN' ? 'pill-warn' : 'pill-ok'
                  }`}
                >
                  总状态: {validation?.status ?? '未运行'}
                </span>
                <div className="spacer" />
                <button
                  className="btn btn-sm"
                  onClick={async () => {
                    await api.validate(activeId, rightMode);
                    await refreshActive(activeId);
                    notify('整稿科学守卫已刷新');
                  }}
                >
                  <RefreshCw size={13} /> 重新校验当前合并稿
                </button>
              </div>
              {validation?.checks?.length ? (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th style={{ width: 80 }}>级别</th>
                      <th style={{ width: 220 }}>核验项目</th>
                      <th>透明核验说明与词元比对</th>
                      <th style={{ width: 90 }}>来源</th>
                    </tr>
                  </thead>
                  <tbody>
                    {validation.checks.map((c, idx) => {
                      const desc = describeGuardCheck(c.code, c.message, c.details);
                      return (
                        <tr key={idx}>
                          <td>
                            <span className={`pill ${c.status === 'BLOCK' ? 'pill-red' : c.status === 'WARN' ? 'pill-warn' : 'pill-ok'}`}>
                              {c.status === 'BLOCK' ? '拦截' : c.status === 'WARN' ? '提示' : '通过'}
                            </span>
                          </td>
                          <td>
                            <b>{desc.title}</b>
                            <div style={{ fontSize: 11, color: 'var(--ink-soft)' }}><code>{c.code}</code></div>
                          </td>
                          <td>
                            <div>
                              {desc.explain}
                              {typeof c.details?.term === 'string' && c.details.term && (
                                <span className="pill pill-blue" style={{ marginLeft: 6 }}>
                                  符号: <code>{c.details.term}</code>
                                </span>
                              )}
                            </div>
                            {(desc.beforeTokens.length > 0 || desc.afterTokens.length > 0) && (
                              <div className="token-diff-row">
                                {desc.beforeTokens.map((t, ti) => (
                                  <span key={`b-${ti}`} className="token-chip-old">{t}</span>
                                ))}
                                <span>→</span>
                                {desc.afterTokens.map((t, ti) => (
                                  <span key={`a-${ti}`} className="token-chip-new">{t}</span>
                                ))}
                              </div>
                            )}
                          </td>
                          <td><span className="pill">{c.source === 'computed' ? '程序计算' : c.source}</span></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              ) : (
                <p className="diag-body">当前合并稿未发现硬性损坏或未解决的高风险科学漂移。</p>
              )}
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>科学主张账本 ({claims.length} 条)</h3>
              {claims.length === 0 ? (
                <p className="diag-body">运行分析后将自动抽取每条科学主张、关系数值与不可丢失边界。</p>
              ) : (
                <table className="data-table">
                  <thead>
                    <tr>
                      <th style={{ width: 56 }}>编号</th>
                      <th>科学主张与必须保留边界</th>
                      <th>结构化关系（主体 / 指标 / 数值 / 单位 / 方向 / 条件）</th>
                      <th style={{ width: 90 }}>证据通道</th>
                    </tr>
                  </thead>
                  <tbody>
                    {claims.map((c, i) => (
                      <tr key={c.id}>
                        <td><b>C{String(i + 1).padStart(2, '0')}</b></td>
                        <td><MathText text={c.text} renderMath={true} /></td>
                        <td>
                          {c.relations.length
                            ? c.relations.map((r, ri) => (
                                <div key={ri} style={{ marginBottom: 4 }}>
                                  <b>{r.subject || '对象'}</b> {r.metric} = <code>{r.value} {r.unit}</code>{' '}
                                  {r.direction && `(${r.direction})`} {r.baseline && `vs ${r.baseline}`}{' '}
                                  {r.condition && `[${r.condition}]`}
                                </div>
                              ))
                            : '—'}
                        </td>
                        <td><span className="pill">{c.evidence_source === 'model' ? '模型抽取' : '程序抽取'}</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        )}

        {/* TAB 2B: Anti-Hallucination Citation & Bibliography Verification */}
        {activeId && payload && tab === 'citations' && (
          <div className="page-scroll">
            <div className="card" style={{ marginBottom: 16 }}>
              <div className="card-header">
                <strong>防幻觉参考文献核查（本地 BibTeX + CrossRef / OpenAlex / arXiv 权威反查）</strong>
                <div className="spacer" />
                <button
                  className="btn btn-sm"
                  disabled={verifyingCitations}
                  onClick={() => handleVerifyCitations(false)}
                >
                  <RefreshCw size={12} className={verifyingCitations ? 'spin-icon' : ''} /> 本地结构体检
                </button>
                <button
                  className="btn btn-ink btn-sm"
                  disabled={verifyingCitations}
                  onClick={() => handleVerifyCitations(true)}
                >
                  <Search size={12} /> {verifyingCitations ? '正在联网反查 CrossRef / OpenAlex / arXiv…' : '联网反查全部引用（防大模型幻觉）'}
                </button>
                {citationAudit && (
                  <button className="btn btn-sm" onClick={handleCopyCitationFixPrompt}>
                    <Copy size={12} /> 复制引用修复 Agent 指令
                  </button>
                )}
              </div>

              {citationAudit ? (
                <>
                  <div className="grid-6" style={{ marginTop: 10 }}>
                    {[
                      ['BibTeX 条目总数', citationAudit.total_bib_entries],
                      ['正文引用文献数', citationAudit.total_cited_keys],
                      ['权威库已核实', citationAudit.verified_count],
                      ['字段偏差 (作者/年/刊)', citationAudit.mismatch_count],
                      ['高度疑似幻觉', citationAudit.suspect_hallucination_count],
                      ['未定义引用键', citationAudit.undefined_keys.length],
                    ].map(([lbl, val]) => (
                      <div key={String(lbl)} className="metric-tile">
                        <small>{lbl}</small>
                        <strong
                          style={{
                            color:
                              (lbl === '高度疑似幻觉' || lbl === '未定义引用键') && Number(val) > 0
                                ? 'var(--crimson)'
                                : lbl === '权威库已核实' && Number(val) > 0
                                  ? 'var(--emerald)'
                                  : undefined,
                          }}
                        >
                          {String(val)}
                        </strong>
                      </div>
                    ))}
                  </div>

                  <div className="filter-row" style={{ marginBottom: 10 }}>
                    {(
                      [
                        ['all', `全部 (${citationAudit.entries.length})`],
                        [
                          'flagged',
                          `存在风险 / 待修 (${citationAudit.entries.filter((e) => e.verification_status !== 'VERIFIED' && e.verification_status !== 'UNVERIFIED_OFFLINE' || e.local_issues.length > 0).length})`,
                        ],
                        ['verified', `已权威核实 (${citationAudit.verified_count})`],
                      ] as const
                    ).map(([fk, fl]) => (
                      <button
                        key={fk}
                        className={`filter-pill ${citationFilter === fk ? 'active' : ''}`}
                        onClick={() => setCitationFilter(fk)}
                      >
                        {fl}
                      </button>
                    ))}
                    <span style={{ marginLeft: 'auto', fontSize: 11.5, color: 'var(--ink-soft)' }}>
                      当前核查模式：{citationAudit.mode === 'online' ? 'CrossRef + OpenAlex + arXiv 在线反查' : '离线结构检查（点击上方按钮即可联网反查）'}
                    </span>
                  </div>

                  <table className="data-table">
                    <thead>
                      <tr>
                        <th style={{ width: 130 }}>引用键 & 次数</th>
                        <th style={{ width: 120 }}>核查结论</th>
                        <th>BibTeX 原记录（标题 / 作者 / 年份）</th>
                        <th>权威库比对与差异说明</th>
                      </tr>
                    </thead>
                    <tbody>
                      {citationAudit.entries
                        .filter((e) => {
                          if (citationFilter === 'verified') return e.verification_status === 'VERIFIED';
                          if (citationFilter === 'flagged') {
                            return (
                              e.verification_status === 'SUSPECT_HALLUCINATION' ||
                              e.verification_status === 'METADATA_MISMATCH' ||
                              e.verification_status === 'UNDEFINED_KEY' ||
                              e.local_issues.length > 0
                            );
                          }
                          return true;
                        })
                        .map((e) => (
                          <tr key={e.key}>
                            <td>
                              <code>{e.key}</code>
                              <div style={{ fontSize: 11, color: 'var(--ink-soft)' }}>
                                {e.cited_in_body ? `正文引用 ${e.cite_count} 次` : '未在正文引用'}
                              </div>
                            </td>
                            <td>
                              <span
                                className={`pill ${
                                  e.verification_status === 'VERIFIED'
                                    ? 'pill-ok'
                                    : e.verification_status === 'SUSPECT_HALLUCINATION' || e.verification_status === 'UNDEFINED_KEY'
                                      ? 'pill-red'
                                      : e.verification_status === 'METADATA_MISMATCH'
                                        ? 'pill-warn'
                                        : ''
                                }`}
                              >
                                {e.verification_status === 'VERIFIED'
                                  ? '权威已核实'
                                  : e.verification_status === 'METADATA_MISMATCH'
                                    ? '字段偏差'
                                    : e.verification_status === 'SUSPECT_HALLUCINATION'
                                      ? '疑似幻觉'
                                      : e.verification_status === 'UNDEFINED_KEY'
                                        ? '未定义键'
                                        : e.verification_status === 'LOOKUP_ERROR'
                                          ? '网络异常'
                                          : '待联网核查'}
                              </span>
                            </td>
                            <td>
                              <div style={{ fontWeight: 600 }}>{e.raw_title || '（无标题记录）'}</div>
                              <div style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>
                                {e.raw_authors} {e.raw_year ? `(${e.raw_year})` : ''} {e.raw_venue ? `· ${e.raw_venue}` : ''}
                              </div>
                              {e.local_issues.length > 0 && (
                                <div style={{ fontSize: 11, color: 'var(--warn)', marginTop: 2 }}>
                                  本地提醒：{e.local_issues.join(' · ')}
                                </div>
                              )}
                            </td>
                            <td>
                              {e.matched_title && (
                                <div style={{ fontSize: 12 }}>
                                  <b>{e.matched_source.toUpperCase()}</b>：{e.matched_title} ({e.matched_year})
                                  {e.matched_url && (
                                    <>
                                      {' '}
                                      <a href={e.matched_url} target="_blank" rel="noreferrer" style={{ color: 'var(--link)' }}>
                                        官方记录 ↗
                                      </a>
                                    </>
                                  )}
                                </div>
                              )}
                              {e.mismatches.length > 0 && (
                                <div style={{ fontSize: 11.5, color: 'var(--crimson)', marginTop: 2 }}>
                                  {e.mismatches.join('；')}
                                </div>
                              )}
                              {e.explanation && (
                                <div style={{ fontSize: 11.5, color: 'var(--ink-muted)', marginTop: 2 }}>{e.explanation}</div>
                              )}
                            </td>
                          </tr>
                        ))}
                    </tbody>
                  </table>
                </>
              ) : (
                <p className="diag-body">
                  点击右上角「本地结构体检」或「联网反查全部引用」，逐条核查论文中每一条 <code>\cite</code> 与 <code>.bib</code> 文献的真实性，防止大模型引用幻觉与年份/作者错漏。
                </p>
              )}
            </div>
          </div>
        )}

        {/* TAB 3: Whole-Paper Curiosity Pull-Through, Best-Paper Benchmarks, Sentence X-Ray & Narrative Arc */}
        {activeId && payload && tab === 'overview' && (
          <div className="page-scroll">
            {payload.best_paper_audit && (
              <BestPaperCuriosityLab
                audit={payload.best_paper_audit}
                coherence={payload.coherence_audit}
                analysis={analysis}
                projectName={payload.state.project.name}
                onCopyStandardPrompt={async () => {
                  try {
                    const pType = analysis?.narrative.detected_paper_type || 'overall';
                    const res = await api.corpusStandard(pType);
                    if (res.prompt_constitution) {
                      await copyTextToClipboard(res.prompt_constitution);
                    }
                  } catch {
                    // ignore
                  }
                }}
              />
            )}

            <div className="channel-banner ch-computed" style={{ marginTop: 18 }}>
              通道 1 · 程序直接计算基础文本指标 (Computed · 离线 100% 可复现)
            </div>
            <div className="grid-4">
              {[
                ['总词数估算', metrics.word_count],
                ['平均句长 (词)', metrics.avg_sentence_words],
                ['句长节奏波动 (CV)', metrics.sentence_rhythm_cv],
                ['≥30词长句数', metrics.long_sentences_30plus],
                ['≥180词密集段', metrics.dense_paragraphs_180plus],
                ['公式 / 定理数', `${metrics.equation_count ?? 0} / ${metrics.theorem_count ?? 0}`],
                ['配图 / 表格数', `${metrics.figure_count ?? 0} / ${metrics.table_count ?? 0}`],
                ['引言词数 / 占比', metrics.intro_word_count ? `${metrics.intro_word_count} (${metrics.intro_share_pct ?? 0}%)` : '—'],
                ['过度防御/空转词', metrics.hedge_or_filler_count],
                ['无对照空泛评价', metrics.vague_superlative_count],
                ['高复杂度公式数', metrics.complex_formula_count ?? 0],
                ['跨段反复重复对', metrics.repetition_pairs ?? 0],
              ].map(([label, val]) => (
                <div key={String(label)} className="metric-tile">
                  <small>{label}</small>
                  <strong>{String(val ?? '—')}</strong>
                </div>
              ))}
            </div>

            <div className="grid-2" style={{ marginBottom: 16 }}>
              <div className="card">
                <div className="channel-banner ch-model">
                  通道 2 · {analysis?.narrative.evidence_source === 'model' ? '模型阅读体验诊断 (Model Inference)' : '离线结构摘要 (Computed)'}
                </div>
                {analysis ? (
                  <>
                    <p className="diag-body" style={{ marginBottom: 10 }}>
                      <b>识别论文类型 / 领域 / 会刊：</b>
                      <span className="pill pill-blue" style={{ marginLeft: 4 }}>{analysis.narrative.detected_paper_type}</span>{' '}
                      <span className="pill">{analysis.narrative.detected_domain}</span>{' '}
                      <span className="pill">{analysis.narrative.target_venue}</span>
                    </p>
                    <div className="diag-section">
                      <div className="diag-label">核心科学问题</div>
                      <p className="diag-body">
                        <MathText text={analysis.narrative.core_scientific_question} renderMath={true} />
                      </p>
                    </div>
                    {analysis.narrative.signature_analogy_or_paradox && (
                      <div className="diag-section">
                        <div className="diag-label">GAN / ResNet 式核心心智类比与反直觉张力（含边界）</div>
                        <p className="diag-body">
                          <MathText text={analysis.narrative.signature_analogy_or_paradox} renderMath={true} />
                        </p>
                      </div>
                    )}
                    {analysis.narrative.intro_pacing_diagnosis && (
                      <div className="diag-section">
                        <div className="diag-label">引言长度、推进节奏与过度防御体检</div>
                        <p className="diag-body">
                          <MathText text={cleanNarrativeDisplay(analysis.narrative.intro_pacing_diagnosis)} renderMath={true} />
                        </p>
                      </div>
                    )}
                    {analysis.narrative.figure_audit_summary && (
                      <div className="diag-section">
                        <div className="diag-label">
                          全篇配图、表格与视觉叙事审计
                          {typeof analysis.pipeline_trace?.figure_images_inspected === 'number' &&
                            analysis.pipeline_trace.figure_images_inspected > 0 && (
                              <span className="pill" style={{ marginLeft: 6 }}>
                                已多模态实看 {analysis.pipeline_trace.figure_images_inspected} 张含图页面
                              </span>
                            )}
                        </div>
                        <p className="diag-body">
                          <MathText text={cleanNarrativeDisplay(analysis.narrative.figure_audit_summary)} renderMath={true} />
                        </p>
                      </div>
                    )}
                    {analysis.narrative.lunch_retell_three_sentences.length > 0 && (
                      <div className="diag-section">
                        <div className="diag-label">午饭三句话复述（模型拟稿，需真人盲读验证）</div>
                        <ol style={{ margin: '6px 0', paddingLeft: 20, lineHeight: 1.65 }}>
                          {analysis.narrative.lunch_retell_three_sentences.map((s, i) => (
                            <li key={i} style={{ marginBottom: 5 }}>
                              <MathText text={s} renderMath={true} />
                            </li>
                          ))}
                        </ol>
                      </div>
                    )}
                    {analysis.narrative.next_day_lab_question && (
                      <div className="diag-section">
                        <div className="diag-label">回实验室可检验的新问题</div>
                        <p className="diag-body">
                          <MathText text={analysis.narrative.next_day_lab_question} renderMath={true} />
                        </p>
                      </div>
                    )}
                    {analysis.narrative.promise_consistency_check && (
                      <div className="diag-section">
                        <div className="diag-label">标题–摘要–引言–结论 前后承诺一致性审计</div>
                        <p className="diag-body">
                          <MathText text={cleanNarrativeDisplay(analysis.narrative.promise_consistency_check)} renderMath={true} />
                        </p>
                      </div>
                    )}
                    {analysis.narrative.reviewer_objection_radar && analysis.narrative.reviewer_objection_radar.length > 0 && (
                      <div className="diag-section">
                        <div className="diag-label">审稿人高危狙击预判雷达</div>
                        <ol style={{ margin: '4px 0', paddingLeft: 20, lineHeight: 1.6, fontSize: 12.5 }}>
                          {analysis.narrative.reviewer_objection_radar.map((obj, oi) => (
                            <li key={oi} style={{ marginBottom: 4 }}>
                              <MathText text={cleanNarrativeDisplay(obj)} renderMath={true} />
                            </li>
                          ))}
                        </ol>
                      </div>
                    )}
                    {analysis.narrative.scientific_gaps.length > 0 && (
                      <div className="dep-alert">
                        <b>诚实科学缺口（写作润色无法替代的证据缺口）：</b>
                        <ul style={{ margin: '5px 0', paddingLeft: 18 }}>
                          {analysis.narrative.scientific_gaps.map((g, i) => (
                            <li key={i}><MathText text={g} renderMath={true} /></li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </>
                ) : (
                  <p className="diag-body">尚未运行分析流水线。</p>
                )}
              </div>

              {/* Inner Pipeline Trace & Evidence Separation */}
              <div className="card">
                <div className="channel-banner ch-human">通道 3 & 4 · 内部 6 阶段执行链路与真人盲读边界</div>
                <p className="diag-body" style={{ marginBottom: 10 }}>
                  <b>作者审阅进度：</b>已采纳 {acceptedCount} 处 · 保留原文 {rejectedCount} 处 · 待确认{' '}
                  {proposals.filter((p) => p.status === 'pending').length} 处 · 当前版本 v{payload.state.project.version}
                </p>

                {analysis?.pipeline_trace?.stages && analysis.pipeline_trace.stages.length > 0 && (
                  <div style={{ marginBottom: 12 }}>
                    <div className="diag-label">
                      内核执行链路（总耗时 {analysis.pipeline_trace.total_duration_sec ?? '—'}s · 后端 {analysis.provider}/{analysis.model}）
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {analysis.pipeline_trace.stages.map((st, idx) => (
                        <div key={idx} className="trace-step">
                          <CheckCircle2 size={14} style={{ color: 'var(--ok)', flexShrink: 0, marginTop: 2 }} />
                          <div>
                            <b>{st.label}</b>
                            <div style={{ fontSize: 12, color: 'var(--ink-muted)' }}>{st.summary}</div>
                          </div>
                          <span className="trace-dur">{st.duration_sec}s</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {analysis?.narrative.semantic_audit && (
                  <div style={{ padding: '9px 12px', borderRadius: 8, background: '#f5f3ff', border: '1px solid #ddd6fe', marginBottom: 10, fontSize: 12.5 }}>
                    <b>阶段 6 整稿独立语义复核：</b>{analysis.narrative.semantic_audit.summary}
                  </div>
                )}

                <div className="disclosure-box">
                  <b>真人盲读状态：尚未录入真人试读与 48–72 小时延迟记忆实测。</b>
                  <br />
                  Paper Studio 严禁使用 AI 模型打分替代真实人类读者的理解与记忆曲线检验。
                </div>
                <button className="btn btn-primary" onClick={() => setTab('blind')}>
                  <FlaskConical size={14} /> 前往 11 项盲读实验台
                </button>
              </div>
            </div>

            {/* Interactive Reader Curiosity Timeline (Stage 3 Checkpoints — previously hidden!) */}
            {analysis && analysis.narrative.checkpoints.length > 0 && (
              <div className="card">
                <div className="card-header">
                  <strong>读者好奇心与预期转折时间线（Stage 3 内核轨迹透视）</strong>
                  <span className="pill">{analysis.narrative.checkpoints.length} 个关键认知节点</span>
                </div>
                <div className="timeline">
                  {analysis.narrative.checkpoints.map((cp, idx) => (
                    <div key={idx} className="timeline-item">
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 4 }}>
                        <span className="pill pill-blue">节点 {idx + 1}</span>
                        <b>{cp.section || cp.node_id}</b>
                      </div>
                      <div><b>读者此刻已知：</b><MathText text={cp.reader_knows_now} renderMath={true} /></div>
                      <div><b>读者自然期待：</b><MathText text={cp.reader_expects_next} renderMath={true} /></div>
                      <div style={{ color: 'var(--crimson-deep)' }}>
                        <b>预期断点：</b><MathText text={cleanNarrativeDisplay(cp.expectation_break_or_gap)} renderMath={true} />
                      </div>
                      <div style={{ color: 'var(--ok)' }}>
                        <b>建议叙事动作：</b><MathText text={cleanNarrativeDisplay(cp.recommended_move)} renderMath={true} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* TAB 4: Curated Primary-Source Exemplar Library (105 papers incl. 2025-2026) */}
        {tab === 'corpus' && (
          <div className="page-scroll">
            <div className="card" style={{ marginBottom: 16 }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <Search size={16} />
                <input
                  type="text"
                  style={{ flex: 1, minWidth: 220, padding: '7px 11px', borderRadius: 8, border: '1px solid var(--border-strong)' }}
                  placeholder="检索 105 篇顶级原论文精读库（例：公式动机、反例、FlashAttention、Succinct、2026、信息论、负结果...）"
                  value={corpusQuery}
                  onChange={(e) => setCorpusQuery(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && loadCorpus()}
                />
                <select className="project-select" value={corpusTier} onChange={(e) => setCorpusTier(e.target.value)}>
                  <option value="">全部分层</option>
                  <option value="curated_v4">v4 双审原论文精读 (45篇)</option>
                  <option value="legacy_v3_reading">v3 经典精读 (15篇)</option>
                  <option value="legacy_v3_award">v3 理论获奖 (45篇)</option>
                </select>
                <select className="project-select" value={corpusDomain} onChange={(e) => setCorpusDomain(e.target.value)}>
                  <option value="">全部学科领域</option>
                  <option value="optimization">优化与理论</option>
                  <option value="statistics">统计学与因果</option>
                  <option value="information_theory">信息论</option>
                  <option value="probability">概率论</option>
                  <option value="vision">计算机视觉</option>
                  <option value="generative">生成模型/扩散/流</option>
                  <option value="language">大语言模型</option>
                  <option value="rl">强化学习</option>
                  <option value="multimodal">多模态</option>
                  <option value="systems">AI 系统</option>
                  <option value="ai_for_science">AI for Science</option>
                </select>
                <button className="btn btn-primary" onClick={loadCorpus}>检索</button>
              </div>
              {corpusStats && (
                <div style={{ marginTop: 10, fontSize: 12, color: 'var(--ink-muted)', display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span>
                    收录总计 <b>{(corpusStats.index as Record<string, unknown>)?.total as number}</b> 篇精选记录（严格剔除普通录用稿）：
                  </span>
                  {Object.entries(((corpusStats.index as Record<string, unknown>)?.by_tier as Record<string, number>) || {}).map(([tier, cnt]) => (
                    <span key={tier} className="pill">
                      {tier === 'curated_v4' ? 'v4 双审原论文精读' : tier === 'legacy_v3_reading' ? 'v3 经典精读' : 'v3 理论库'} · {cnt} 篇
                    </span>
                  ))}
                </div>
              )}
            </div>

            {corpusEmpty && <div className="disclosure-box">{corpusEmpty}</div>}

            <div className="grid-2">
              {corpusHits.map(({ exemplar: ex, score }) => (
                <div key={ex.id} className="card">
                  <div className="card-header">
                    <span className="pill pill-blue">{ex.id}</span>
                    <span className="pill">{ex.venue}</span>
                    <span className={`pill ${ex.status === 'dual_verified' ? 'pill-ok' : 'pill-warn'}`}>
                      {ex.status === 'dual_verified' ? '双审原稿核验' : ex.status}
                    </span>
                    <div className="spacer" />
                    <small style={{ color: 'var(--ink-soft)' }}>匹配度 {score}</small>
                  </div>
                  <div style={{ fontWeight: 700, fontSize: 14.5, marginBottom: 5 }}>{ex.title}</div>
                  {ex.verified_quote && (
                    <blockquote style={{ margin: '7px 0', paddingLeft: 11, borderLeft: '3px solid #93b4eb', fontSize: 12.5, color: 'var(--ink-secondary)', fontStyle: 'italic' }}>
                      “{ex.verified_quote}” {ex.quote_page ? `(原 PDF 第 ${ex.quote_page} 页)` : ''}
                    </blockquote>
                  )}
                  <p className="diag-body" style={{ fontSize: 12.6 }}>
                    <b>可迁移表达动作：</b>{ex.transferable_move}
                  </p>
                  <p className="diag-body" style={{ fontSize: 12.5, color: '#9a3412', marginTop: 5 }}>
                    <b>失效边界（何时不要用）：</b>{ex.when_it_fails}
                  </p>
                  <div style={{ marginTop: 8, display: 'flex', gap: 5, flexWrap: 'wrap', alignItems: 'center' }}>
                    {ex.bottleneck_tags.slice(0, 4).map((t) => (
                      <span key={t} className="pill">{t}</span>
                    ))}
                    {ex.source_url && (
                      <a href={ex.source_url} target="_blank" rel="noreferrer" style={{ fontSize: 12, marginLeft: 'auto', color: 'var(--accent)', fontWeight: 500 }}>
                        核验原论文 PDF ↗
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {/* TAB 5: Bidirectional Blind Review Report + 11-Point Blind Reader Probe Lab */}
        {activeId && payload && tab === 'blind' && (
          <div className="page-scroll">
            {payload.blind_review_report && (
              <BidirectionalBlindReportPanel report={payload.blind_review_report} />
            )}
            <div className="card" style={{ marginBottom: 16 }}>
              <h3 style={{ marginTop: 0 }}>11 项盲读探针生成器（隔离遮式 / 遮段 / 午饭复述 / 48–72h 延迟记忆）</h3>
              <p className="diag-body">
                自动剔除 LaTeX 导言区噪声，生成严格隔离的盲读题签（分发给不同新读者，避免答案污染）及主持人私有答案对照表。
              </p>
              <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                <select
                  className="project-select"
                  style={{ maxWidth: 440 }}
                  value={probeNodeId}
                  onChange={(e) => setProbeNodeId(e.target.value)}
                >
                  <option value="">自动定位首个关键公式或定理</option>
                  {payload.state.nodes
                    .filter((n, idx) => {
                      const firstBody = payload.state.nodes.findIndex(
                        (x) => x.type === 'abstract' || x.type === 'section' || x.type === 'heading',
                      );
                      if (n.type === 'comment' || n.type === 'other') return false;
                      if (firstBody > 0 && idx < firstBody) return false;
                      if (/^\s*=\s*-?\d+\s*$/.test(n.text)) return false;
                      return true;
                    })
                    .map((n) => (
                      <option key={n.id} value={n.id}>
                        [{n.type}] L{n.anchor.line_start} · {n.text.slice(0, 55)}
                      </option>
                    ))}
                </select>
                <button
                  className="btn btn-primary"
                  onClick={async () => {
                    const res = await api.generateProbe(activeId, probeNodeId || undefined);
                    setProbeData(res);
                    notify(`已生成 ${Object.keys(res.probes).length} 份隔离盲读题签`);
                  }}
                >
                  <Play size={14} /> 生成盲读材料包
                </button>
              </div>
            </div>

            {probeData && (
              <div className="card">
                <div className="disclosure-box">
                  已保存至：<code>{probeData.saved_dir}</code>（<code>inputs/</code> 分发给读者，<code>private/</code> 由主持人保管）。
                  {probeData.warnings.map((w, i) => (
                    <div key={i}>• {w}</div>
                  ))}
                </div>
                <div className="grid-2">
                  {Object.entries(probeData.probes).map(([fname, content]) => (
                    <div key={fname} className="card">
                      <div className="card-header"><strong>{fname}</strong></div>
                      <pre className="math-fallback" style={{ maxHeight: 240, overflowY: 'auto' }}>{content}</pre>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {/* Minimal Archival Footer */}
        <footer className="footerbar">
          <span>Paper Studio</span>
          {payload && (
            <>
              <span>{payload.state.project.name}</span>
              <span>{proposals.length} 处全文诊断</span>
              <span>科学守卫 {validation?.status ?? '—'}</span>
              <span>
                {hasPdfPages
                  ? `1:1 双 PDF (${payload.pdf_renders.before.length}${
                      payload.pdf_renders.after.length &&
                      payload.pdf_renders.after.length !== payload.pdf_renders.before.length
                        ? `/${payload.pdf_renders.after.length}`
                        : ''
                    } 页)`
                  : '源码模式'}
              </span>
            </>
          )}
          <div className="spacer" />
          <a
            href={activeId ? `/api/projects/${activeId}/report.html` : '#'}
            target="_blank"
            rel="noreferrer"
            style={{ pointerEvents: activeId ? 'auto' : 'none', opacity: activeId ? 1 : 0.4 }}
          >
            离线 HTML 审阅报告 ↗
          </a>
        </footer>

        {/* MODAL: Import Paper */}
        {showImport && (
          <div className="modal-backdrop" onClick={() => setShowImport(false)}>
            <div className="modal-box" onClick={(e) => e.stopPropagation()}>
              <h2>导入论文（支持同步绑定原版 PDF）</h2>
              <div style={{ display: 'flex', gap: 6, marginBottom: 14 }}>
                <button className={`btn btn-sm ${importMode === 'upload' ? 'btn-primary' : ''}`} onClick={() => setImportMode('upload')}>
                  上传文件 / 多文件 ZIP
                </button>
                <button className={`btn btn-sm ${importMode === 'path' ? 'btn-primary' : ''}`} onClick={() => setImportMode('path')}>
                  打开本机路径
                </button>
              </div>

              <div className="field">
                <label>项目名称（可选）</label>
                <input type="text" value={importName} onChange={(e) => setImportName(e.target.value)} placeholder="默认使用主文件名" />
              </div>

              {importMode === 'upload' ? (
                <>
                  <div className="field">
                    <label>主论文文件 (.tex / 多文件 .zip / .md / .pdf)</label>
                    <input type="file" accept=".tex,.zip,.md,.txt,.pdf" onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)} />
                  </div>
                  <div className="field">
                    <label>推荐：同时上传编译后的原版 PDF（在原版 PDF 页面直接画红框圈注，同时无损回写 LaTeX 源码！）</label>
                    <input type="file" accept=".pdf" onChange={(e) => setUploadCompanionPdf(e.target.files?.[0] ?? null)} />
                  </div>
                  <div className="field">
                    <label>可选：第二份对照 PDF（双版 PDF 定位对照）</label>
                    <input type="file" accept=".pdf" onChange={(e) => setCompareFile(e.target.files?.[0] ?? null)} />
                  </div>
                </>
              ) : (
                <>
                  <div className="field">
                    <label>本机主文件路径（支持包含 \input 的 .tex 工程入口或 .pdf）</label>
                    <input
                      type="text"
                      value={importPath}
                      onChange={(e) => setImportPath(e.target.value)}
                      placeholder="例如: C:\Users\...\paper\main.tex"
                    />
                  </div>
                  <div className="field">
                    <label>可选：配套原版 PDF 路径（留空则自动探测同级/父级目录中的同名 PDF）</label>
                    <input
                      type="text"
                      value={importCompanionPdfPath}
                      onChange={(e) => setImportCompanionPdfPath(e.target.value)}
                      placeholder="例如: C:\Users\...\paper\main.pdf"
                    />
                  </div>
                </>
              )}

              <div className="action-row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" onClick={() => setShowImport(false)}>取消</button>
                <button className="btn btn-primary" onClick={handleImport}>导入并建立本地项目</button>
              </div>
            </div>
          </div>
        )}

        {/* MODAL: Run Analysis */}
        {showAnalyze && (
          <div className="modal-backdrop" onClick={() => setShowAnalyze(false)}>
            <div className="modal-box" onClick={(e) => e.stopPropagation()}>
              <h2>运行 6 阶段科学诊断与红框改写流水线</h2>
              <div className="field">
                <label>推理后端（严禁静默切换或未经授权外发）</label>
                <select
                  value={analyzeCfg.provider}
                  onChange={(e) => {
                    const p = e.target.value;
                    const defaultModels: Record<string, string> = {
                      offline: 'offline',
                      ollama: 'qwen2.5:14b',
                      codex_cli: 'gpt-6.3-astra',
                      openai_compat: 'gpt-4o-mini',
                      anthropic: 'claude-sonnet-4-20250514',
                      gemini: 'gemini-2.5-pro',
                    };
                    setAnalyzeCfg({ ...analyzeCfg, provider: p, model: defaultModels[p] || '', consent_granted: p === 'offline' });
                  }}
                >
                  <option value="offline">本地离线确定性诊断 (LOCAL_OFFLINE · 0 外发)</option>
                  <option value="ollama">本机 Ollama 模型 (LOCAL_MODEL · 本地推理)</option>
                  <option value="codex_cli">本地已登录 Codex CLI (EXTERNAL_CLI · 零额外 Key)</option>
                  <option value="openai_compat">OpenAI / DeepSeek / OpenRouter / vLLM API (EXTERNAL_API)</option>
                  <option value="anthropic">Anthropic Claude API (EXTERNAL_API)</option>
                  <option value="gemini">Google Gemini API (EXTERNAL_API)</option>
                </select>
              </div>

              {analyzeCfg.provider !== 'offline' && (
                <div className="grid-2" style={{ gap: 10 }}>
                  <div className="field">
                    <label>模型名称</label>
                    <input
                      type="text"
                      value={analyzeCfg.model}
                      onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, model: e.target.value })}
                    />
                  </div>
                  {(analyzeCfg.provider === 'openai_compat' || analyzeCfg.provider === 'ollama') && (
                    <div className="field">
                      <label>服务地址 Base URL（可选）</label>
                      <input
                        type="text"
                        value={analyzeCfg.base_url}
                        onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, base_url: e.target.value })}
                        placeholder={analyzeCfg.provider === 'ollama' ? 'http://127.0.0.1:11434' : 'https://api.openai.com/v1'}
                      />
                    </div>
                  )}
                </div>
              )}

              {(analyzeCfg.provider === 'openai_compat' || analyzeCfg.provider === 'anthropic' || analyzeCfg.provider === 'gemini') && (
                <div className="field">
                  <label>API Key（可选；留空则读取本机对应环境变量，不写入项目数据库）</label>
                  <input
                    type="password"
                    value={analyzeCfg.api_key}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, api_key: e.target.value })}
                    placeholder="sk-..."
                  />
                </div>
              )}

              <div className="grid-2" style={{ gap: 10 }}>
                <div className="field">
                  <label>审读深度（质量优先，不省 token）</label>
                  <select
                    value={analyzeCfg.analysis_depth}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, analysis_depth: e.target.value })}
                  >
                    <option value="exhaustive">彻底逐节全篇精读 (exhaustive · 默认 · 全文+配图+公式无省略)</option>
                    <option value="standard">标准精读 (standard · 适合短稿快速浏览)</option>
                  </select>
                </div>
                <div className="field">
                  <label>双 Harness 协同评判（可选第二独立模型对抗复核）</label>
                  <select
                    value={analyzeCfg.peer_provider}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, peer_provider: e.target.value })}
                  >
                    <option value="none">单 Harness 独立模式 (solo)</option>
                    <option value="codex_cli">第二 Harness · Codex CLI</option>
                    <option value="gemini">第二 Harness · Gemini API</option>
                    <option value="anthropic">第二 Harness · Anthropic API</option>
                    <option value="openai_compat">第二 Harness · OpenAI 兼容 API</option>
                    <option value="ollama">第二 Harness · 本机 Ollama</option>
                  </select>
                </div>
              </div>

              {analyzeCfg.peer_provider !== 'none' && (
                <div className="field">
                  <label>第二 Harness 模型名称（例如 gemini-2.5-pro / gpt-6.3-astra / claude-sonnet-4-20250514）</label>
                  <input
                    type="text"
                    value={analyzeCfg.peer_model}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, peer_model: e.target.value })}
                    placeholder="留空则使用该后端默认强模型"
                  />
                </div>
              )}

              <div className="grid-2" style={{ gap: 10 }}>
                <div className="field">
                  <label>论文类型（支持自动识别）</label>
                  <select value={analyzeCfg.paper_type} onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, paper_type: e.target.value })}>
                    <option value="auto">自动识别 (auto)</option>
                    <option value="theory">理论论文 (theory)</option>
                    <option value="architecture">创新架构 (architecture)</option>
                    <option value="mechanism">创新机制 (mechanism)</option>
                    <option value="algorithm">算法与优化 (algorithm)</option>
                    <option value="empirical">实证发现 (empirical)</option>
                    <option value="systems">AI 系统与硬件 (systems)</option>
                  </select>
                </div>
                <div className="field">
                  <label>目标会刊（差异化审阅侧重）</label>
                  <select value={analyzeCfg.venue} onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, venue: e.target.value })}>
                    <option value="GENERAL">通用顶会/期刊</option>
                    <option value="ICLR">ICLR</option>
                    <option value="NeurIPS">NeurIPS</option>
                    <option value="ICML">ICML</option>
                    <option value="COLT">COLT / ALT</option>
                    <option value="CVPR">CVPR / ICCV</option>
                    <option value="ACL">ACL / EMNLP</option>
                    <option value="JMLR">JMLR / Annals</option>
                    <option value="NATURE_SCIENCE">Nature / Science 系列</option>
                  </select>
                </div>
              </div>

              <div className="disclosure-box">
                <b>{PROVIDER_DISCLOSURES[analyzeCfg.provider]?.tier}</b>
                <br />
                {PROVIDER_DISCLOSURES[analyzeCfg.provider]?.text}
                {analyzeCfg.provider !== 'offline' && (
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 8, cursor: 'pointer', fontWeight: 600 }}>
                    <input
                      type="checkbox"
                      checked={analyzeCfg.consent_granted}
                      onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, consent_granted: e.target.checked })}
                    />
                    我已确认上述数据去向与费用说明，授权本次分析调用该模型
                  </label>
                )}
              </div>

              <div className="action-row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" onClick={() => setShowAnalyze(false)}>取消</button>
                <button className="btn btn-primary" onClick={handleRunAnalysis}>开始运行分析</button>
              </div>
            </div>
          </div>
        )}

        {/* MODAL: Export */}
        {showExport && (
          <div className="modal-backdrop" onClick={() => setShowExport(false)}>
            <div className="modal-box" onClick={(e) => e.stopPropagation()}>
              <h2>无损回写导出与整稿科学核验</h2>
              <p className="diag-body" style={{ marginBottom: 12 }}>
                仅应用已采纳和已手改的修改，其余全部字节原样保留。自动生成 unified <code>.diff</code>、
                可 100% 字节级还原原稿的逆补丁及独立离线 HTML 审阅报告。
              </p>
              <div className="field">
                <label>导出目录（留空则自动保存到项目 exports/ 下带时间戳的新目录）</label>
                <input
                  type="text"
                  value={exportDir}
                  onChange={(e) => setExportDir(e.target.value)}
                  placeholder="留空自动生成安全新目录"
                />
              </div>
              <div className="field">
                <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                  <input type="checkbox" checked={exportCompile} onChange={(e) => setExportCompile(e.target.checked)} />
                  尝试使用本机 TeX 编译器安全编译检查（关闭 shell-escape）
                </label>
                <small style={{ color: 'var(--ink-soft)' }}>
                  本机已检测 TeX 编译器：
                  {Object.keys(((envInfo.environment as Record<string, unknown>)?.tex_compilers as Record<string, string>) || {}).join(', ') ||
                    '未检测到本地 TeX 编译器（导出时将诚实返回 compiler_unavailable）'}
                </small>
              </div>

              {exportResult && (
                <div className={`guard-box guard-${exportResult.success ? 'PASS' : 'BLOCK'}`}>
                  <b>{exportResult.success ? '✓ 无损导出成功' : '✕ 导出受科学守卫拦截'}</b>
                  <div style={{ marginTop: 4 }}>输出路径：<code>{String(exportResult.output_dir || '')}</code></div>
                  <div>编译状态：<code>{String(exportResult.compiler_status || 'not_requested')}</code></div>
                  {Boolean(exportResult.html_report) && (
                    <div>离线审阅报告：<code>{String(exportResult.html_report)}</code></div>
                  )}
                </div>
              )}

              <div className="action-row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" onClick={() => setShowExport(false)}>关闭</button>
                <button className="btn btn-ok" onClick={handleExport}>执行整稿核验并导出</button>
              </div>
            </div>
          </div>
        )}

        {toast && <div className={`toast-bar ${toast.error ? 'error' : ''}`}>{toast.text}</div>}
      </div>
    </LatexMacroContext.Provider>
  );
}
