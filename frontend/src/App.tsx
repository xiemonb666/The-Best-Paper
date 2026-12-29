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
  Cpu,
  Download,
  Edit3,
  Eye,
  FileCode2,
  FileText,
  FileUp,
  FlaskConical,
  FolderOpen,
  Layers,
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
import { DiffText } from './components/DiffText';
import { DualPdfCompareStudio, getProposalBoxLevel } from './components/DualPdfCompareStudio';
import { describeGuardCheck } from './components/GuardGlossary';
import { LatexMacroContext, MathText } from './components/MathText';
import { PdfProofCanvas } from './components/PdfProofCanvas';
import type {
  ExemplarRecord,
  FullProjectPayload,
  MergedBlock,
  MergedView,
  ProjectSummary,
  Proposal,
} from './types';

type TabKey = 'workbench' | 'claims' | 'overview' | 'corpus' | 'blind';
type WorkbenchLayout = 'dual_pdf' | 'pdf' | 'split';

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
  const [showInnerLogic, setShowInnerLogic] = useState<boolean>(true);
  const [showIssueList, setShowIssueList] = useState<boolean>(true);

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
    paper_type: 'auto',
    domain: 'auto',
    venue: 'GENERAL',
    consent_granted: false,
    run_semantic_audit: true,
  });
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
          <DiffText original={blk.original_text} revised={blk.text} renderMath={renderMath} />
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
          ) : (
            <div className="card">
              {/* Top Badges & Clear Title */}
              <div className="card-header">
                <span className="pill pill-blue">{activeProposal.category || '阅读诊断'}</span>
                <span className={`pill ${activeProposal.kind === 'keep' ? 'pill-keep' : activeProposal.kind === 'scientific_gap' ? 'pill-warn' : ''}`}>
                  {KIND_LABELS[activeProposal.kind] || activeProposal.kind}
                </span>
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
                >
                  {activeProposal.guard_status === 'PASS'
                    ? '✓ 科学等价'
                    : activeProposal.guard_status === 'WARN'
                      ? '⚠ 需核对'
                      : activeProposal.guard_status === 'BLOCK'
                        ? '✕ 科学拦截'
                        : '待核验'}
                </span>
                {activeProposal.source_anchors[0]?.pdf_page && (
                  <span className="pill">第 {activeProposal.source_anchors[0].pdf_page} 页</span>
                )}
                <span className="pill" style={{ marginLeft: 'auto' }}>
                  {STATUS_LABELS[activeProposal.status] || activeProposal.status}
                </span>
              </div>

              <div style={{ fontWeight: 700, fontSize: 15.5, lineHeight: 1.45, marginBottom: 8 }}>
                {activeProposal.title || activeProposal.category}
              </div>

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

              {/* CLEAN BEFORE / AFTER COMPARISON CARD (human-readable typography first!) */}
              {activeProposal.kind !== 'keep' && activeProposal.kind !== 'scientific_gap' && activeSpanTexts.revised && (
                <div className="compare-card">
                  <div className="compare-card-head">
                    <span>改写前后纯净预览（去 LaTeX 杂讯）</span>
                    <div style={{ display: 'flex', gap: 4 }}>
                      {([
                        ['diff', '词级对比'],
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
                      <DiffText original={activeSpanTexts.original} revised={activeSpanTexts.revised} renderMath={true} />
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
            </div>
          )}
        </div>

        {/* Sticky Decision Action Bar */}
        {activeProposal && (
          <div className="inspector-sticky-actions">
            {activeProposal.kind !== 'keep' && activeProposal.kind !== 'scientific_gap' && (
              <button
                className={`btn btn-sm ${activeProposal.status === 'accept' || activeProposal.status === 'custom' ? 'btn-ok' : 'btn-primary'}`}
                onClick={() => handleDecide(activeProposal, 'accept')}
              >
                <Check size={12} /> {activeProposal.status === 'accept' ? '撤销采纳' : '采纳 (A)'}
              </button>
            )}
            <button
              className={`btn btn-sm ${activeProposal.status === 'reject' ? 'btn-danger' : ''}`}
              onClick={() => handleDecide(activeProposal, 'reject')}
            >
              <X size={12} /> {activeProposal.status === 'reject' ? '撤销保留' : '保留 (R)'}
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
                <RotateCcw size={12} /> 恢复
              </button>
            )}
            <button className="btn btn-sm" style={{ marginLeft: 'auto' }} onClick={() => setRegenOpen((v) => !v)}>
              <RefreshCw size={12} /> 重写
            </button>
          </div>
        )}
      </>
    );
  }

  // Render Full Paper Modification Rationale Overview inside the sleek right drawer
  function renderRationaleOverview() {
    return (
      <div className="inspector-scroll">
        {analysis && (
          <div className="card" style={{ background: '#faf9f5' }}>
            <div className="diag-label">整篇论文总体修改思路与核心问题</div>
            <div style={{ fontSize: 13.5, fontWeight: 700, color: 'var(--ink)', lineHeight: 1.5, marginBottom: 6 }}>
              <MathText text={analysis.narrative.core_scientific_question || '—'} renderMath={true} />
            </div>
            {analysis.narrative.lunch_retell_three_sentences.length > 0 && (
              <div style={{ fontSize: 12.2, color: 'var(--ink-secondary)', lineHeight: 1.55, marginTop: 6 }}>
                <b>改稿目标 · 午饭三句话复述：</b>
                <ol style={{ margin: '4px 0 0', paddingLeft: 18 }}>
                  {analysis.narrative.lunch_retell_three_sentences.map((s, i) => (
                    <li key={i} style={{ marginBottom: 3 }}>
                      <MathText text={s} renderMath={true} />
                    </li>
                  ))}
                </ol>
              </div>
            )}
            {analysis.narrative.next_day_lab_question && (
              <div style={{ fontSize: 12.2, color: 'var(--accent)', marginTop: 6 }}>
                <b>激发后续研究的问题：</b>
                <MathText text={analysis.narrative.next_day_lab_question} renderMath={true} />
              </div>
            )}
          </div>
        )}

        <div className="diag-label" style={{ marginTop: 4 }}>
          全部 {proposals.length} 处圈注的修改思路（点击立即翻到对应页并高亮左右红/蓝/绿框）
        </div>
        {proposals.map((p) => {
          const idx = proposalIndexMap.get(p.id) ?? 0;
          const { level, label } = getProposalBoxLevel(p);
          const pg = p.source_anchors.find((a) => a.pdf_page)?.pdf_page;
          const pgAfter = p.after_pdf_page;
          return (
            <button
              key={`rat-${p.id}`}
              type="button"
              className={`rationale-card lvl-${level} ${activeProposal?.id === p.id ? 'active' : ''}`}
              onClick={() => {
                scrollToProposal(p.id);
                setDrawerTab('detail');
              }}
            >
              <div style={{ display: 'flex', alignItems: 'center', gap: 5, flexWrap: 'wrap' }}>
                <span className={`lvl-pin-inline lvl-${level}`}>
                  #{String(idx).padStart(2, '0')} · {label}
                </span>
                {pg && <span className="pill">原 P.{pg}</span>}
                {pgAfter && pgAfter !== pg && <span className="pill">新 P.{pgAfter}</span>}
                <span className={`guard-dot dot-${p.guard_status}`} style={{ marginLeft: 'auto' }} />
                <span style={{ fontSize: 11, color: 'var(--ink-soft)' }}>{STATUS_LABELS[p.status]}</span>
              </div>
              <div className="rationale-card-title">{p.title || p.category}</div>
              <div className="rationale-card-row">
                <b>问题：</b>
                <MathText text={p.why_hard_to_read.slice(0, 110) + (p.why_hard_to_read.length > 110 ? '…' : '')} renderMath={true} />
              </div>
              <div className="rationale-card-row" style={{ color: 'var(--ink)' }}>
                <b>修改思路：</b>
                <MathText text={p.how_revised.slice(0, 125) + (p.how_revised.length > 125 ? '…' : '')} renderMath={true} />
              </div>
            </button>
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
      <div className="app-shell">
        {/* Top Editorial Toolbar */}
        <header className="topbar">
          <div className="brand">
            <span className="brand-mark">
              <BookOpen size={15} />
            </span>
            <span>Paper Studio</span>
            <span className="brand-badge">v4 精读工作台</span>
          </div>

          <select
            className="project-select"
            value={activeId || ''}
            onChange={(e) => setActiveId(e.target.value || null)}
            aria-label="切换论文项目"
          >
            {projects.length === 0 && <option value="">尚未打开论文</option>}
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name} ({p.format} · v{p.version})
              </option>
            ))}
          </select>

          <button className="btn" onClick={() => setShowImport(true)}>
            <FolderOpen size={14} /> 导入论文
          </button>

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
          {activeId && !hasPdfPages && (
            <button
              className="btn"
              disabled={attachingPdf}
              onClick={() => quickPdfInputRef.current?.click()}
              title="上传本论文编译后的原版 PDF，开启原版页面句级红框圈注"
            >
              <FileUp size={14} /> {attachingPdf ? '绑定中...' : '绑定原版 PDF'}
            </button>
          )}

          <button className="btn btn-primary" disabled={!activeId || analyzing} onClick={() => setShowAnalyze(true)}>
            <Sparkles size={14} /> {analyzing ? '分析中...' : '运行分析'}
          </button>

          <div className="spacer" />

          <button
            className="btn btn-sm"
            disabled={!payload?.state.can_undo}
            title="撤销 (Ctrl+Z)"
            onClick={async () => {
              if (!activeId) return;
              await api.undo(activeId);
              await refreshActive(activeId);
              notify('已撤销上一步');
            }}
          >
            <Undo2 size={14} /> 撤销
          </button>
          <button
            className="btn btn-sm"
            disabled={!payload?.state.can_redo}
            title="重做 (Ctrl+Y)"
            onClick={async () => {
              if (!activeId) return;
              await api.redo(activeId);
              await refreshActive(activeId);
              notify('已重做');
            }}
          >
            <Redo2 size={14} /> 重做
          </button>
          <button
            className="btn btn-sm"
            disabled={!activeId}
            onClick={async () => {
              if (!activeId) return;
              if (!window.confirm('确认重置当前全部审阅决定并回到原稿吗？（可通过撤销恢复）')) return;
              await api.restore(activeId);
              await refreshActive(activeId);
              notify('已恢复至原稿状态');
            }}
          >
            <RotateCcw size={14} /> 恢复原稿
          </button>
          <button
            className="btn btn-sm btn-ok"
            disabled={!activeId}
            onClick={() => {
              setExportResult(null);
              setShowExport(true);
            }}
          >
            <Download size={14} /> 核验并导出
          </button>
        </header>

        {/* Clean Navigation & Layout Mode Bar */}
        <nav className="tabbar">
          <button className={`tab ${tab === 'workbench' ? 'active' : ''}`} onClick={() => setTab('workbench')}>
            <Layers size={14} /> 红框精读台 <span className="tab-count">{proposals.length}</span>
          </button>
          <button className={`tab ${tab === 'claims' ? 'active' : ''}`} onClick={() => setTab('claims')}>
            <ShieldCheck size={14} /> 科学主张与守卫 <span className="tab-count">{claims.length}</span>
          </button>
          <button className={`tab ${tab === 'overview' ? 'active' : ''}`} onClick={() => setTab('overview')}>
            <Eye size={14} /> 叙事轨迹与内核透视
          </button>
          <button className={`tab ${tab === 'corpus' ? 'active' : ''}`} onClick={() => setTab('corpus')}>
            <BookOpen size={14} /> 顶级原论文精选库
          </button>
          <button className={`tab ${tab === 'blind' ? 'active' : ''}`} onClick={() => setTab('blind')}>
            <FlaskConical size={14} /> 11项盲读实验台
          </button>

          <div className="spacer" />

          {tab === 'workbench' && activeId && (
            <div className="mode-switch" style={{ margin: '5px 0' }}>
              <button
                className={`mode-btn ${layoutMode === 'dual_pdf' ? 'active' : ''}`}
                disabled={!hasPdfPages}
                title={hasPdfPages ? '左边原版 1:1 整篇 PDF ↔ 右边改后 1:1 整篇 PDF 翻页对照' : '请先点击「编译 1:1 PDF」或「绑定原版 PDF」'}
                onClick={() => setLayoutMode('dual_pdf')}
              >
                <BookOpen size={13} /> 1:1 双 PDF 对照
              </button>
              <button
                className={`mode-btn ${layoutMode === 'pdf' ? 'active' : ''}`}
                disabled={!hasPdfPages}
                title={hasPdfPages ? '单页原版 PDF 红框 + 页边连线批注' : '请先绑定原版 PDF'}
                onClick={() => setLayoutMode('pdf')}
              >
                <FileText size={13} /> 页边批注视图
              </button>
              <button
                className={`mode-btn ${layoutMode === 'split' ? 'active' : ''}`}
                onClick={() => setLayoutMode('split')}
              >
                <Columns size={13} /> 源码排版对照
              </button>
            </div>
          )}
        </nav>

        {/* Live SSE Progress Strip */}
        {analyzeProgress && (
          <div className="progress-strip">
            <RefreshCw size={14} />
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
              <h1>Paper Studio · 科研论文精读与阅读体验工作台</h1>
              <p>
                导入您的论文源码（支持多文件 LaTeX / Markdown）或原版编译 PDF。系统将在原版高清 PDF
                页面上用红框圈出每一处难读段落、公式动机缺口与科学风险，页边给出清晰批注与悬浮详解，
                并让您在透明科学守卫的护航下逐项采纳、手改、签核与无损回写导出。
              </p>
              <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
                <button className="btn btn-primary" onClick={() => setShowImport(true)}>
                  <Upload size={15} /> 导入第一篇论文
                </button>
                <button className="btn" onClick={() => setTab('corpus')}>
                  <BookOpen size={15} /> 浏览 105 篇顶级原论文精选库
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
              exemplars={payload.exemplars}
              semanticAuditByPid={semanticAuditByPid}
              drawerOpen={drawerOpen}
              onToggleDrawer={() => setDrawerOpen((v) => !v)}
              onSelectProposal={(pid, openDrw) => {
                scrollToProposal(pid);
                if (openDrw) {
                  setDrawerOpen(true);
                  setDrawerTab('detail');
                }
              }}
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
              exemplars={payload.exemplars}
              semanticAuditByPid={semanticAuditByPid}
              onSelectProposal={(pid) => scrollToProposal(pid)}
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

        {/* TAB 3: Narrative Arc, Curiosity Timeline & Full Inner-Logic Trace */}
        {activeId && payload && tab === 'overview' && (
          <div className="page-scroll">
            <div className="channel-banner ch-computed">通道 1 · 程序直接计算指标 (Computed · 离线 100% 可复现)</div>
            <div className="grid-4">
              {[
                ['总词数估算', metrics.word_count],
                ['平均句长 (词)', metrics.avg_sentence_words],
                ['句长节奏波动 (CV)', metrics.sentence_rhythm_cv],
                ['≥30词长句数', metrics.long_sentences_30plus],
                ['≥180词密集段', metrics.dense_paragraphs_180plus],
                ['公式 / 定理数', `${metrics.equation_count ?? 0} / ${metrics.theorem_count ?? 0}`],
                ['过度防御/空转词', metrics.hedge_or_filler_count],
                ['无对照空泛评价', metrics.vague_superlative_count],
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
                        <b>预期断点：</b><MathText text={cp.expectation_break_or_gap} renderMath={true} />
                      </div>
                      <div style={{ color: 'var(--ok)' }}>
                        <b>建议叙事动作：</b><MathText text={cp.recommended_move} renderMath={true} />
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

        {/* TAB 5: 11-Point Blind Reader Probe Lab */}
        {activeId && payload && tab === 'blind' && (
          <div className="page-scroll">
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

        {/* Footer */}
        <footer className="footerbar">
          <span>Paper Studio v4 · 本地优先科研精读工作台</span>
          {payload && (
            <>
              <span>项目: <b>{payload.state.project.name}</b> (v{payload.state.project.version})</span>
              <span>已完成 {acceptedCount + rejectedCount} / {proposals.length}</span>
              <span>科学守卫: <b>{validation?.status ?? '—'}</b></span>
              <span>{hasPdfPages ? `原版 PDF 已绑定 (${payload.pdf_renders.before.length} 页)` : '源码模式 (SQLite WAL)'}</span>
            </>
          )}
          <div className="spacer" />
          <a
            href={activeId ? `/api/projects/${activeId}/report.html` : '#'}
            target="_blank"
            rel="noreferrer"
            style={{ color: 'var(--accent)', textDecoration: 'none', pointerEvents: activeId ? 'auto' : 'none', opacity: activeId ? 1 : 0.4 }}
          >
            打开离线 HTML 审阅报告 ↗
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
