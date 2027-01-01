import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { APP_NAME_VERSION } from './version';
import {
  AlertTriangle,
  ArrowUpRight,
  BookOpen,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ChevronUp,
  ClipboardCheck,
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
  List,
  Moon,
  MoreHorizontal,
  Play,
  Redo2,
  RefreshCw,
  RotateCcw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Sun,
  Undo2,
  Upload,
  X,
} from 'lucide-react';
import { api, downloadReviewFile, reviewDownloadUrl, type OpenProjectResponse, type ReviewDownloadFile } from './api';
import { RollbackDialog, type RollbackRequest } from './components/RollbackDialog';
import { analysisStatus, analysisWarning } from './utils/analysisStatus';
import { BestPaperCuriosityLab } from './components/BestPaperCuriosityLab';
import { V8TournamentPanel } from './components/V8TournamentPanel';
import { V9SemanticAuditPanel } from './components/V9SemanticAuditPanel';
import { V10RationaleLedgerPanel } from './components/V10RationaleLedgerPanel';
import { V11StudioWorkbench } from './components/V11StudioWorkbench';
import {
  V13KnowledgeAndAuditPanel,
  type V13KnowledgeTablesPayload,
} from './components/V13KnowledgeAndAuditPanel';
import {
  V14ResearchAndCoherencePanel,
  type V14ResearchAnalysisPayload,
} from './components/V14ResearchAndCoherencePanel';
import { V15AuditAndMetricsPanel } from './components/V15AuditAndMetricsPanel';
import { BidirectionalBlindReportPanel } from './components/BidirectionalBlindReportPanel';
import { DualPdfCompareStudio } from './components/DualPdfCompareStudio';
import { describeGuardCheck } from './components/GuardGlossary';
import { LatexMacroContext, MathText } from './components/MathText';
import { PdfProofCanvas } from './components/PdfProofCanvas';
import { SemanticFocusDiff } from './components/SemanticFocusDiff';
import { useI18n, type ReadingTheme } from './i18n';
import {
  buildCitationFixAgentPrompt,
  buildMultiRefineAgentPrompt,
  buildSingleAgentPrompt,
  buildWholePaperAgentPrompt,
  copyTextToClipboard,
  extractProposalSnippets,
  getEffectiveOps,
} from './utils/agentPrompt';
import { decodeBibtexLatex, safeSnippetSlice } from './utils/latexText';
import { useModalFocusTrap } from './utils/useModalFocusTrap';
import {
  classifyProposal,
  getDimensionGlyph,
  getDimensionLabel,
  getDimensionShortLabel,
  type CanonicalDimension,
} from './utils/issueTaxonomy';
import type {
  AnalysisArtifact,
  CitationAuditReport,
  DiagnosisIssueItem,
  ExemplarRecord,
  ExportPreflight,
  FullProjectPayload,
  MergedBlock,
  MergedView,
  ProjectSummary,
  Proposal,
  ReadingStatus,
  SignoffPreflight,
  V15ProjectMetricsPayload,
} from './types';

function localizeCitationNote(s: string, isEn: boolean): string {
  if (!isEn || !s || !/[\u4e00-\u9fff]/.test(s)) return s;
  return s
    .replace(/标题不一致/g, 'Title mismatch')
    .replace(/作者不一致/g, 'Author mismatch')
    .replace(/年份不一致/g, 'Year mismatch')
    .replace(/期刊\/会议不一致/g, 'Venue mismatch')
    .replace(/未在 \.bib 中定义/g, 'Undefined in .bib')
    .replace(/记录为/g, 'records')
    .replace(/BibTeX\s*为/g, 'BibTeX has')
    .replace(/缺失\s*/g, 'Missing ')
    .replace(/字段/g, 'field')
    .replace(/相似度/g, 'similarity')
    .replace(/为/g, 'is')
    .replace(/（/g, ' (')
    .replace(/）/g, ')')
    .replace(/：/g, ': ')
    .replace(/，/g, ', ');
}

function localizeStageProgress(raw: string, isEn: boolean): string {
  if (!isEn || !raw) return raw;
  if (!/[\u4e00-\u9fff]/.test(raw)) return raw;
  if (/提取|解析|主张|claim/i.test(raw)) return 'Extracting structure, claims & baselines…';
  if (/矛盾|forensic|1\.5/i.test(raw)) return 'Checking internal contradictions & empirical priors…';
  if (/范例|检索|exemplar|corpus/i.test(raw)) return 'Retrieving primary-source exemplars…';
  if (/叙事|好奇|架构|narrative/i.test(raw)) return 'Mapping whole-paper curiosity arc…';
  if (/改写|优化|生成|rewrite|proposal/i.test(raw)) return 'Drafting coherent whole-paper elevations…';
  if (/连贯|缝合|coherence/i.test(raw)) return 'Auditing cross-section coherence & seams…';
  if (/复核|打分|守卫|audit|guard|score/i.test(raw)) return 'Running isolated Gate 3 audit & Scientific Claim Guard…';
  if (/完成|complete|done/i.test(raw)) return 'Pipeline completed!';
  return 'Running scientific elevation pipeline…';
}

type TabKey = 'workbench' | 'claims' | 'citations' | 'overview' | 'corpus' | 'blind';
type WorkbenchLayout = 'dual_pdf' | 'pdf' | 'split';

function compileErrorSummary(log: string): string {
  const lines = log.split(/\r\n?|\n/).map((line) => line.trim()).filter(Boolean);
  // Compiler banners and routine missing .aux notices often precede the actual error.
  return lines.find((line) => /^!|\berror:/i.test(line))
    ?? lines.find((line) => /\bno such file\b/i.test(line))
    ?? lines.find((line) => !/^(tectonic|pdflatex|latexmk) \(\w+\)$/.test(line))
    ?? lines[0] ?? '';
}

function cleanNarrativeDisplay(raw: string): string {
  return raw
    .replace(/\s*\([0-9a-f]{24,40}\)/gi, '')
    .replace(/（[0-9a-f]{24,40}）/gi, '')
    .replace(/\b[0-9a-f]{24,40}\b/gi, '')
    .replace(/\s{2,}/g, ' ')
    .trim();
}

const STATUS_LABELS: Record<string, { en: string; zh: string }> = {
  pending: { en: 'Pending', zh: '待确认' },
  accept: { en: 'Accepted', zh: '已采纳' },
  reject: { en: 'Kept Orig', zh: '保留原文' },
  custom: { en: 'Custom', zh: '已手改并采纳' },
  deferred: { en: 'Deferred', zh: '暂缓' },
};

const READING_STATUS_ITEMS: Array<{ key: ReadingStatus; en: string; zh: string }> = [
  { key: 'unread', en: 'Unread', zh: '未读' },
  { key: 'reviewed', en: 'Reviewed', zh: '已读' },
  { key: 'question', en: 'Doubt', zh: '存疑' },
  { key: 'discuss_external', en: 'Discuss AI', zh: '待外聊' },
];

const CHANGE_LABELS: Record<string, { en: string; zh: string }> = {
  EQUIVALENT: { en: 'Scientifically Equivalent', zh: '科学等价保留' },
  NARROWED: { en: 'Scope Narrowed', zh: '合理收窄范围' },
  EVIDENCE_CORRECTED: { en: 'Evidence Corrected', zh: '有据科学修正' },
  UNSUPPORTED_DRIFT: { en: 'Scientific Drift Risk', zh: '需核验科学风险' },
};

const PROVIDER_DISCLOSURES: Record<string, { tier: string; en: string; zh: string }> = {
  offline: {
    tier: 'LOCAL_OFFLINE · 0 External Traffic · $0',
    en: 'Runs 100% locally with deterministic structural, citation, symbol, formula-motivation, and Scientific Claim Guard checks. Zero manuscript bytes leave your machine.',
    zh: '完全在本地运行确定性结构、引用、符号、公式动机与科学守卫检查，不向任何外部网络发送论文内容。',
  },
  ollama: {
    tier: 'LOCAL_MODEL · Local Ollama Inference',
    en: 'Calls your local Ollama daemon (default http://127.0.0.1:11434). Confirm the selected tag is local (OLLAMA_NO_CLOUD=1 recommended).',
    zh: '调用本机 Ollama 服务（默认 http://127.0.0.1:11434）。请确认所选模型为本地权重（建议设置 OLLAMA_NO_CLOUD=1）。',
  },
  codex_cli: {
    tier: 'EXTERNAL_CLI · Reuses Local Logged-In Codex CLI',
    en: 'Runs non-interactive read-only `codex exec` using your existing Codex CLI login. Selected manuscript sections are sent to the remote model endpoint.',
    zh: '通过非交互只读 `codex exec` 调用您已登录的 Codex 账户。所选论文片段将发送至远端推理服务并消耗账户额度。',
  },
  openai_compat: {
    tier: 'EXTERNAL_API · OpenAI-Compatible Endpoint',
    en: 'Sends selected manuscript passages to your configured API endpoint billed at provider rates. Keys are never written to SQLite.',
    zh: '将所选论文片段发送至您指定的 API 端点，按服务商费率计费。密钥仅用于当次请求，不写入项目日志。',
  },
  anthropic: {
    tier: 'EXTERNAL_API · Anthropic API',
    en: 'Sends selected manuscript passages to the Anthropic Messages API billed at official rates.',
    zh: '将所选论文片段发送至 Anthropic API 并按官方费率计费。',
  },
  gemini: {
    tier: 'EXTERNAL_API · Google Gemini API',
    en: 'Sends selected manuscript passages to the Google Gemini API billed at official rates.',
    zh: '将所选论文片段发送至 Google Gemini API 并按官方费率计费。',
  },
};

export default function App() {
  const { lang, setLang, theme, setTheme } = useI18n();
  const isEn = lang === 'en';
  const L = useCallback((en: string, zh: string) => (isEn ? en : zh), [isEn]);

  const [projects, setProjects] = useState<ProjectSummary[]>([]);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [resumeNotice, setResumeNotice] = useState<{
    projectId: string;
    existing: string;
    incoming: string;
    warning?: string;
  } | null>(null);
  const [loadedPayload, setPayload] = useState<FullProjectPayload | null>(null);
  const payload = loadedPayload?.state.project.id === activeId ? loadedPayload : null;
  const activeIdRef = useRef(activeId);
  activeIdRef.current = activeId;
  const [merged, setMerged] = useState<MergedView | null>(null);
  const [envInfo, setEnvInfo] = useState<Record<string, unknown>>({});

  const [tab, setTab] = useState<TabKey>('workbench');
  const [layoutMode, setLayoutMode] = useState<WorkbenchLayout>('dual_pdf');
  const [drawerOpen, setDrawerOpen] = useState<boolean>(false);
  const [drawerWidth, setDrawerWidth] = useState<number>(388);
  const [isResizingDrawer, setIsResizingDrawer] = useState<boolean>(false);
  const [drawerTab, setDrawerTab] = useState<'rationale' | 'detail' | 'outline'>('rationale');
  const [macroExpanded, setMacroExpanded] = useState<boolean>(false);

  const [activeDimFilter, setActiveDimFilter] = useState<'all' | CanonicalDimension>('all');
  const [compileMode, setCompileMode] = useState<'preview' | 'accepted'>('preview');
  const [compilingPdf, setCompilingPdf] = useState<boolean>(false);
  const autoCompileKeyRef = useRef<string>('');
  const [selectedPid, setSelectedPid] = useState<string | null>(null);
  const [jumpTargetPage, setJumpTargetPage] = useState<{ origPage: number; revPage: number; seq: number } | null>(null);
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
  const [downloadMode, setDownloadMode] = useState<'anonymous' | 'private_audit'>('anonymous');
  const [localToolsOpen, setLocalToolsOpen] = useState<boolean>(false);
  const [copiedWhole, setCopiedWhole] = useState<boolean>(false);
  const [copiedItemPid, setCopiedItemPid] = useState<string | null>(null);
  const [selectedRefineIds, setSelectedRefineIds] = useState<Set<string>>(new Set());
  const [copiedMulti, setCopiedMulti] = useState<boolean>(false);

  // In-app full-text search
  const [searchOpen, setSearchOpen] = useState<boolean>(false);
  const [searchQuery, setSearchQuery] = useState<string>('');
  const searchInputRef = useRef<HTMLInputElement>(null);

  // Inline custom editing, regeneration, sign-off, sync & PDF attach
  const [editingPid, setEditingPid] = useState<string | null>(null);
  const [editBaseVersion, setEditBaseVersion] = useState<number | null>(null);
  const [editDraft, setEditDraft] = useState<string>('');
  const [regenOpen, setRegenOpen] = useState<boolean>(false);
  const [regenInstruction, setRegenInstruction] = useState<string>('');
  const [ackOpen, setAckOpen] = useState<boolean>(false);
  const [ackReason, setAckReason] = useState<string>('');
  const [signoffPreflight, setSignoffPreflight] = useState<SignoffPreflight | null>(null);
  const [attachingPdf, setAttachingPdf] = useState<boolean>(false);
  const [syncingSource, setSyncingSource] = useState<boolean>(false);
  const [scoringEdits, setScoringEdits] = useState<boolean>(false);
  const [apiKeysByProvider, setApiKeysByProvider] = useState<Record<string, string>>({});
  const [baseUrlsByProvider, setBaseUrlsByProvider] = useState<Record<string, string>>({});

  // Modals: Import, Analyze, Gate 1 Approval, Export
  const [showImport, setShowImport] = useState<boolean>(false);
  const [importMode, setImportMode] = useState<'upload' | 'path'>('upload');
  const [importPath, setImportPath] = useState<string>('');
  const [importCompanionPdfPath, setImportCompanionPdfPath] = useState<string>('');
  const [importName, setImportName] = useState<string>('');
  const [importEntrypoint, setImportEntrypoint] = useState<string>('');
  const [uploadFile, setUploadFile] = useState<File | null>(null);
  const [uploadCompanionPdf, setUploadCompanionPdf] = useState<File | null>(null);
  const [compareFile, setCompareFile] = useState<File | null>(null);

  const [showAnalyze, setShowAnalyze] = useState<boolean>(false);
  const [analyzeCfg, setAnalyzeCfg] = useState({
    workflow_stage: 'full_optimize' as 'diagnose_only' | 'full_optimize',
    elevation_intensity: 'auto' as 'auto' | 'architectural_lift' | 'surgical_polish',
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
    language_for_explanations: 'en' as 'en' | 'zh-CN',
    consent_granted: false,
    run_semantic_audit: true,
    max_requests: null as number | null,
    max_nodes_to_send: null as number | null,
  });

  const [showApprovalModal, setShowApprovalModal] = useState<boolean>(false);
  const [approvalDraftIssues, setApprovalDraftIssues] = useState<DiagnosisIssueItem[]>([]);
  const [savingApproval, setSavingApproval] = useState<boolean>(false);

  const [citationAudit, setCitationAudit] = useState<CitationAuditReport | null>(null);
  const [verifyingCitations, setVerifyingCitations] = useState<boolean>(false);
  const [citationFilter, setCitationFilter] = useState<'all' | 'flagged' | 'verified'>('all');
  const [analyzing, setAnalyzing] = useState<boolean>(false);
  const [analyzeProgress, setAnalyzeProgress] = useState<{ msg: string; pct: number } | null>(null);

  const [showExport, setShowExport] = useState<boolean>(false);
  const [exportDir, setExportDir] = useState<string>('');
  const [exportCompile, setExportCompile] = useState<boolean>(false);
  const [exportKind, setExportKind] = useState<'draft' | 'verified'>('draft');
  const [exportMode, setExportMode] = useState<'anonymous' | 'private_audit'>('anonymous');
  const [v15Metrics, setV15Metrics] = useState<V15ProjectMetricsPayload | null>(null);
  const [loadingV15Metrics, setLoadingV15Metrics] = useState<boolean>(false);
  const [rollingBack, setRollingBack] = useState<boolean>(false);
  const [rollbackRequest, setRollbackRequest] = useState<RollbackRequest | null>(null);
  const [certifyingRelease, setCertifyingRelease] = useState<boolean>(false);
  const [exportResult, setExportResult] = useState<Record<string, unknown> | null>(null);
  const [exportPreflight, setExportPreflight] = useState<ExportPreflight | null>(null);
  const [loadingExportPreflight, setLoadingExportPreflight] = useState<boolean>(false);

  // Corpus browser
  const [corpusQuery, setCorpusQuery] = useState<string>('');
  const [corpusTier, setCorpusTier] = useState<string>('');
  const [corpusDomain, setCorpusDomain] = useState<string>('');
  const [corpusHits, setCorpusHits] = useState<Array<{ exemplar: ExemplarRecord; score: number; matched_reasons: string[] }>>([]);
  const [corpusEmpty, setCorpusEmpty] = useState<string | null>(null);
  const [corpusStats, setCorpusStats] = useState<Record<string, unknown> | null>(null);
  const [v13KnowledgeTables, setV13KnowledgeTables] = useState<V13KnowledgeTablesPayload | null>(null);
  const [v14ResearchBundle, setV14ResearchBundle] = useState<V14ResearchAnalysisPayload | null>(null);
  const researchEpoch = useRef(0);
  const [loadingV14Research, setLoadingV14Research] = useState(false);
  const [v14PropagationSummary, setV14PropagationSummary] = useState<{
    trigger_table: string;
    changed_evidence_ids: string[];
    frozen_intervention_ids: string[];
    affected_prompt_blocks: string[];
  } | null>(null);
  const [loadingV13Tables, setLoadingV13Tables] = useState<boolean>(false);
  const [v13TablesError, setV13TablesError] = useState<string | null>(null);

  // Blind probe lab
  const [probeNodeId, setProbeNodeId] = useState<string>('');
  const [probeData, setProbeData] = useState<{
    probes: Record<string, string>;
    rubric: Array<Record<string, unknown>>;
    warnings: string[];
    saved_dir: string;
  } | null>(null);

  // Toast with proper timer cleanup
  const [toast, setToast] = useState<{ text: string; error?: boolean } | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const notify = useCallback((text: string, error = false) => {
    setToast({ text, error });
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 4400);
  }, []);

  useEffect(() => {
    return () => {
      if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    };
  }, []);

  const leftScrollRef = useRef<HTMLDivElement>(null);
  const rightScrollRef = useRef<HTMLDivElement>(null);
  const quickPdfInputRef = useRef<HTMLInputElement>(null);
  const syncSourceInputRef = useRef<HTMLInputElement>(null);
  const importPlanInputRef = useRef<HTMLInputElement>(null);
  const importModalRef = useRef<HTMLDivElement>(null);
  const analyzeModalRef = useRef<HTMLDivElement>(null);
  const approvalModalRef = useRef<HTMLDivElement>(null);
  const exportModalRef = useRef<HTMLDivElement>(null);
  const visiblePagesRef = useRef<{ left: number; right: number }>({ left: 1, right: 1 });
  const refreshAbortRef = useRef<AbortController | null>(null);
  const refreshEpochRef = useRef<number>(0);
  const langRef = useRef(lang);
  langRef.current = lang;

  useModalFocusTrap(showImport, () => setShowImport(false), importModalRef);
  useModalFocusTrap(showAnalyze, () => setShowAnalyze(false), analyzeModalRef);
  useModalFocusTrap(showApprovalModal, () => setShowApprovalModal(false), approvalModalRef);
  useModalFocusTrap(showExport, () => setShowExport(false), exportModalRef);

  // Sync explanation language default gently with UI toggle
  useEffect(() => {
    setAnalyzeCfg((prev) => ({
      ...prev,
      language_for_explanations: lang === 'en' ? 'en' : 'zh-CN',
    }));
  }, [lang]);

  // Drawer drag resize listener
  useEffect(() => {
    if (!isResizingDrawer) return;
    const onMove = (e: MouseEvent) => {
      const next = Math.max(280, Math.min(560, window.innerWidth - e.clientX));
      setDrawerWidth(next);
    };
    const onUp = () => setIsResizingDrawer(false);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, [isResizingDrawer]);

  const refreshProjects = useCallback(async () => {
    const [h, lp] = await Promise.all([api.health(), api.listProjects()]);
    setEnvInfo(h);
    setProjects(lp.projects);
    return lp.projects;
  }, []);

  const refreshActive = useCallback(
    async (id: string, mode: 'preview' | 'accepted' = rightMode) => {
      if (id !== activeIdRef.current) return null;
      refreshAbortRef.current?.abort();
      const ctrl = new AbortController();
      refreshAbortRef.current = ctrl;
      const epoch = ++refreshEpochRef.current;

      const [st, mv] = await Promise.all([api.getState(id, ctrl.signal), api.getMerged(id, mode, ctrl.signal)]);
      if (epoch !== refreshEpochRef.current || ctrl.signal.aborted || id !== activeIdRef.current) {
        return null;
      }
      setPayload(st);
      setMerged(mv);
      if (st.citation_audit !== undefined) setCitationAudit(st.citation_audit ?? null);
      if (st.diagnosis_plan?.issues && Array.isArray(st.diagnosis_plan.issues)) {
        setApprovalDraftIssues(st.diagnosis_plan.issues);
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

  // Run project list bootstrap ONCE (never depend on `L` so toggling EN/中文 never resets `activeId`!)
  useEffect(() => {
    refreshProjects()
      .then((list) => {
        if (list.length > 0) {
          setActiveId((cur) => (cur && list.some((p) => p.id === cur) ? cur : list[0].id));
        }
      })
      .catch((e) =>
        notify(
          langRef.current === 'en'
            ? `Failed to connect to local server: ${e.message}`
            : `连接本地服务失败: ${e.message}`,
          true,
        ),
      );
  }, [refreshProjects, notify]);

  // Reset ALL project-scoped UI state & single-run external consent whenever active project changes!
  useEffect(() => {
    setSelectedRefineIds(new Set());
    setCitationAudit(null);
    setProbeData(null);
    setProbeNodeId('');
    setApprovalDraftIssues([]);
    setExportPreflight(null);
    setExportResult(null);
    setExportMode('anonymous');
    setDownloadMode('anonymous');
    setExportMenuOpen(false);
    setResumeNotice((notice) => notice?.projectId === activeId ? notice : null);
    setRollbackRequest(null);
    setV14ResearchBundle(null);
    setV14PropagationSummary(null);
    setSignoffPreflight(null);
    setEditingPid(null);
    setRegenOpen(false);
    setAckOpen(false);
    setAckReason('');
    setSearchQuery('');
    setFilterStatus('all');
    setActiveDimFilter('all');
    setAnalyzeCfg((prev) => ({ ...prev, consent_granted: prev.provider === 'offline' }));
  }, [activeId]);

  useEffect(() => {
    if (!activeId) return;
    refreshActive(activeId, rightMode)
      .then((st) => {
        if (!st) return;
        if (st.pdf_renders.before.length > 0) setLayoutMode('dual_pdf');
        else setLayoutMode('split');
      })
      .catch((e: unknown) => {
        if ((e as Error)?.name === 'AbortError') return;
        notify((e as Error).message, true);
      });
    return () => {
      refreshAbortRef.current?.abort();
    };
  }, [activeId, rightMode, refreshActive, notify]);

  const loadV13KnowledgeTables = useCallback(async () => {
    setLoadingV13Tables(true);
    setV13TablesError(null);
    try {
      const data = await api.getV13KnowledgeTables();
      setV13KnowledgeTables(data);
    } catch (e: unknown) {
      setV13TablesError((e as Error).message);
    } finally {
      setLoadingV13Tables(false);
    }
  }, []);

  useEffect(() => {
    loadV13KnowledgeTables();
  }, [loadV13KnowledgeTables]);

  const loadV14Research = useCallback(async (pid: string) => {
    if (activeIdRef.current !== pid) return;
    const epoch = ++researchEpoch.current;
    const isCurrent = () => activeIdRef.current === pid && researchEpoch.current === epoch;
    setLoadingV14Research(true);
    setV14PropagationSummary(null);
    try {
      const res = await api.getResearchAnalysis(pid);
      if (isCurrent()) setV14ResearchBundle(res);
    } catch {
      if (isCurrent()) setV14ResearchBundle(null);
    } finally {
      if (isCurrent()) setLoadingV14Research(false);
    }
  }, []);

  useEffect(() => {
    if (activeId && payload) {
      loadV14Research(activeId);
    } else {
      setV14ResearchBundle(null);
    }
    return () => { researchEpoch.current += 1; };
  }, [activeId, payload?.state.project.version, loadV14Research]);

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

  const loadV15Metrics = useCallback(
    async (projectId: string, mode: 'preview' | 'accepted' = compileMode) => {
      setLoadingV15Metrics(true);
      try {
        const res = await api.getProjectMetrics(projectId, mode);
        setV15Metrics(res);
      } catch {
        // Older backend gracefully omits /metrics
      } finally {
        setLoadingV15Metrics(false);
      }
    },
    [compileMode],
  );

  const openExportModal = useCallback(
    async (kindOverride?: 'draft' | 'verified') => {
      if (!activeId) return;
      const targetKind = kindOverride ?? exportKind;
      setExportResult(null);
      setExportPreflight(null);
      setLoadingExportPreflight(true);
      setShowExport(true);
      try {
        const pf = await api.exportPreflight(activeId, targetKind);
        setExportPreflight(pf);
      } catch (e: unknown) {
        setExportPreflight(null);
        notify((e as Error).message, true);
      } finally {
        setLoadingExportPreflight(false);
      }
    },
    [activeId, exportKind, notify],
  );

  const proposals = payload?.state.proposals ?? [];
  const dependencies = payload?.state.dependencies ?? [];
  const claims = payload?.state.claims ?? [];
  const hasPdfPages = (payload?.pdf_renders.before.length ?? 0) > 0;

  // Hoisted O(1) lookup maps so block/proposal rendering never builds `new Map()` inside loops!
  const proposalByIdMap = useMemo(() => new Map(proposals.map((p) => [p.id, p])), [proposals]);

  // Status-filtered list passed to DualPdfCompareStudio (which applies activeDimFilter cleanly on top!)
  const statusFilteredProposals = useMemo(() => {
    return proposals.filter((p) => {
      if (filterStatus === 'all') return true;
      if (filterStatus === 'warn') return p.guard_status === 'WARN' || p.guard_status === 'BLOCK';
      if (filterStatus === 'gap') return p.kind === 'scientific_gap';
      if (filterStatus === 'accept') return p.status === 'accept' || p.status === 'custom';
      return p.status === filterStatus;
    });
  }, [proposals, filterStatus]);

  // Unified filtered proposals honoring BOTH status filter AND DualPdf dimension filter!
  const filteredProposals = useMemo(() => {
    if (activeDimFilter === 'all') return statusFilteredProposals;
    return statusFilteredProposals.filter((p) => classifyProposal(p).dimension === activeDimFilter);
  }, [statusFilteredProposals, activeDimFilter]);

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
    if (fromTrace) Object.assign(map, fromTrace);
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

  const blockFirstProposalMap = useMemo(() => {
    const m = new Map<string, string>();
    for (const p of proposals) {
      for (const a of p.source_anchors) {
        if (a.node_id && !m.has(a.node_id)) m.set(a.node_id, p.id);
      }
    }
    return m;
  }, [proposals]);

  const firstBodyNodeIdx = useMemo(() => {
    const nodes = payload?.state.nodes ?? [];
    return nodes.findIndex((x) => x.type === 'abstract' || x.type === 'section' || x.type === 'heading');
  }, [payload?.state.nodes]);

  // Section Outline TOC for quick manuscript navigation
  const sectionOutline = useMemo(() => {
    const nodes = payload?.state.nodes ?? [];
    const sections: Array<{ nodeId: string; title: string; proposalIds: string[]; page: number | null }> = [];
    let currentIdx = -1;
    const nodeToSec = new Map<string, number>();
    for (const n of nodes) {
      if (n.type === 'section' || n.type === 'heading' || n.type === 'abstract') {
        const title =
          n.title ||
          n.text
            .replace(/^\\(?:sub)*section\*?\{|\}$/g, '')
            .replace(/^#+\s*/, '')
            .trim()
            .slice(0, 64) ||
          n.type;
        currentIdx = sections.length;
        sections.push({ nodeId: n.id, title, proposalIds: [], page: n.anchor.pdf_page ?? null });
      }
      if (currentIdx >= 0) nodeToSec.set(n.id, currentIdx);
    }
    for (const p of proposals) {
      const nid = p.source_anchors[0]?.node_id;
      if (!nid) continue;
      const si = nodeToSec.get(nid);
      if (si !== undefined) {
        sections[si].proposalIds.push(p.id);
        if (!sections[si].page && p.source_anchors[0]?.pdf_page) {
          sections[si].page = p.source_anchors[0].pdf_page;
        }
      }
    }
    return sections;
  }, [payload?.state.nodes, proposals]);

  // Full-text search matches across proposals + manuscript blocks
  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q || q.length < 2) return [];
    const out: Array<{ kind: 'proposal' | 'node'; id: string; label: string; snippet: string }> = [];
    for (const p of proposals) {
      const hay = `${p.title} ${p.why_hard_to_read} ${p.how_revised} ${p.what_changed_summary ?? ''}`.toLowerCase();
      if (hay.includes(q)) {
        out.push({
          kind: 'proposal',
          id: p.id,
          label: `#${String(proposalIndexMap.get(p.id)).padStart(2, '0')} ${p.title || p.category}`,
          snippet: p.why_hard_to_read.slice(0, 60),
        });
      }
      if (out.length >= 12) break;
    }
    for (const b of merged?.blocks ?? []) {
      if (out.length >= 20) break;
      if (b.original_text.toLowerCase().includes(q) || b.text.toLowerCase().includes(q)) {
        out.push({
          kind: 'node',
          id: b.node_id,
          label: `[${b.type}] ${b.title || b.original_text.slice(0, 36)}`,
          snippet: b.original_text.slice(0, 60),
        });
      }
    }
    return out;
  }, [searchQuery, proposals, merged?.blocks, proposalIndexMap]);

  const activeSpanTexts = useMemo(() => {
    if (!activeProposal) return { original: '', revised: '', isPureDelete: false, isPureInsert: false };
    return extractProposalSnippets(activeProposal, nodeMap);
  }, [activeProposal, nodeMap]);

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
        lang,
      });
      const ok = await copyTextToClipboard(text);
      if (ok) {
        setCopiedItemPid(prop.id);
        window.setTimeout(() => setCopiedItemPid((cur) => (cur === prop.id ? null : cur)), 2200);
        notify(
          L(
            `Copied Agent prompt for #${String(idx).padStart(2, '0')} — paste directly into your AI coding agent.`,
            `已复制 #${String(idx).padStart(2, '0')} Agent 改稿指令，可直接粘贴给 AI Agent 执行`,
          ),
        );
      } else {
        notify(L('Copy failed — check browser clipboard permissions.', '复制失败，请检查浏览器剪贴板权限'), true);
      }
      return ok;
    },
    [payload, proposalIndexMap, nodeMap, notify, L],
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
      lang,
    });
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setCopiedMulti(true);
      window.setTimeout(() => setCopiedMulti(false), 2400);
      notify(L(`Copied joint refinement prompt for ${picked.length} selected items.`, `已复制已选 ${picked.length} 处的联合继续精修指令`));
    } else {
      notify(L('Copy failed.', '复制失败，请检查浏览器剪贴板权限'), true);
    }
    return ok;
  }, [payload, proposals, selectedRefineIds, proposalIndexMap, nodeMap, notify, L]);

  const handleCopyWholePaperPrompt = useCallback(async (): Promise<boolean> => {
    if (!payload) return false;
    const text = buildWholePaperAgentPrompt({
      proposals,
      proposalIndexMap,
      state: payload.state,
      nodeMap,
      exemplars: payload.exemplars,
      analysis: payload.analysis,
      lang,
    });
    const ok = await copyTextToClipboard(text);
    if (ok) {
      setCopiedWhole(true);
      window.setTimeout(() => setCopiedWhole(false), 2400);
      notify(L('Copied full-paper Agent revision brief.', '已复制整篇论文 Agent 改稿任务包'));
    } else {
      notify(L('Copy failed.', '复制失败，请检查浏览器剪贴板权限'), true);
    }
    return ok;
  }, [payload, proposals, proposalIndexMap, nodeMap, notify, L]);

  const scrollToProposal = useCallback(
    (pid: string) => {
      setTab('workbench');
      setSelectedPid(pid);
      setEditingPid(null);
      setRegenOpen(false);
      setAckOpen(false);
      setAckReason('');
      setSignoffPreflight(null);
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

  const jumpToNode = useCallback(
    (nodeId: string) => {
      const matchingProp = proposals.find((p) => p.source_anchors.some((a) => a.node_id === nodeId));
      if (matchingProp) {
        scrollToProposal(matchingProp.id);
        setDrawerOpen(true);
        setDrawerTab('detail');
        return;
      }
      setTab('workbench');
      if (!hasPdfPages || layoutMode === 'split') {
        setLayoutMode('split');
        requestAnimationFrame(() => {
          const el = leftScrollRef.current?.querySelector(`[data-node-id="${nodeId}"]`) as HTMLElement | null;
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        });
      } else {
        setLayoutMode('split');
        requestAnimationFrame(() => {
          const el = leftScrollRef.current?.querySelector(`[data-node-id="${nodeId}"]`) as HTMLElement | null;
          if (el) el.scrollIntoView({ behavior: 'smooth', block: 'center' });
        });
      }
    },
    [proposals, scrollToProposal, hasPdfPages, layoutMode],
  );

  // Keyboard shortcuts (Ctrl+F search, Ctrl+Z/Y undo/redo, J/K next/prev visible, A/R on visible active item ONLY!)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (rollbackRequest) return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f') {
        if (activeId) {
          e.preventDefault();
          setSearchOpen(true);
          window.setTimeout(() => searchInputRef.current?.focus(), 30);
        }
        return;
      }
      if (e.key === 'Escape' && searchOpen) {
        setSearchOpen(false);
        return;
      }
      const tag = (e.target as HTMLElement)?.tagName;
      if (
        tag === 'INPUT' ||
        tag === 'TEXTAREA' ||
        tag === 'SELECT' ||
        showImport ||
        showAnalyze ||
        showExport ||
        showApprovalModal
      ) {
        return;
      }
      if (!activeId || tab !== 'workbench') return;
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'z') {
        e.preventDefault();
        if (payload?.state.can_undo) {
          api.undo(activeId).then(() => refreshActive(activeId)).then(() => notify(L('Undid last change.', '已撤销上一步')));
        }
        return;
      }
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'y') {
        e.preventDefault();
        if (payload?.state.can_redo) {
          api.redo(activeId).then(() => refreshActive(activeId)).then(() => notify(L('Redid change.', '已重做')));
        }
        return;
      }
      if (e.ctrlKey || e.metaKey || e.altKey) return;
      const list = filteredProposals;
      if (!list.length) return;
      const curIdx = list.findIndex((p) => p.id === activeProposal?.id);
      const activeIsVisible =
        curIdx >= 0 &&
        (layoutMode !== 'dual_pdf' ||
          !activeProposal ||
          (!activeProposal.source_anchors.some((a) => a.pdf_page) && !activeProposal.after_pdf_page) ||
          activeProposal.source_anchors.some((a) => a.pdf_page === visiblePagesRef.current.left) ||
          activeProposal.after_pdf_page === visiblePagesRef.current.right);
      if (e.key.toLowerCase() === 'j') {
        e.preventDefault();
        scrollToProposal(list[(curIdx + 1 + list.length) % list.length].id);
      } else if (e.key.toLowerCase() === 'k') {
        e.preventDefault();
        scrollToProposal(list[(curIdx - 1 + list.length) % list.length].id);
      } else if (
        e.key.toLowerCase() === 'a' &&
        activeIsVisible &&
        activeProposal &&
        activeProposal.status !== 'custom' &&
        activeProposal.kind !== 'keep' &&
        activeProposal.kind !== 'scientific_gap'
      ) {
        e.preventDefault();
        handleDecide(activeProposal, 'accept');
      } else if (e.key.toLowerCase() === 'r' && activeIsVisible && activeProposal) {
        e.preventDefault();
        handleDecide(activeProposal, 'reject');
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [
    activeId,
    tab,
    layoutMode,
    searchOpen,
    showImport,
    showAnalyze,
    showExport,
    showApprovalModal,
    rollbackRequest,
    payload?.state.project.version,
    payload?.state.can_undo,
    payload?.state.can_redo,
    filteredProposals,
    activeProposal,
    scrollToProposal,
    refreshActive,
    notify,
    L,
  ]);

  // Bidirectional co_required + transitive requires_definition dependency closure!
  const missingPrereqs = useMemo(() => {
    if (!activeProposal) return [];
    const seen = new Set<string>([activeProposal.id]);
    const queue: string[] = [activeProposal.id];
    const collected: Array<{ dep: typeof dependencies[number]; target: Proposal }> = [];

    while (queue.length > 0) {
      const curId = queue.shift()!;
      for (const d of dependencies) {
        let nextId: string | null = null;
        if (d.source_proposal_id === curId && (d.kind === 'requires_definition' || d.kind === 'co_required')) {
          nextId = d.target_proposal_id;
        } else if (d.target_proposal_id === curId && d.kind === 'co_required') {
          nextId = d.source_proposal_id;
        }
        if (!nextId || seen.has(nextId)) continue;
        seen.add(nextId);
        const target = proposalByIdMap.get(nextId);
        if (target) {
          queue.push(nextId);
          if (target.status !== 'accept' && target.status !== 'custom') {
            collected.push({ dep: d, target });
          }
        }
      }
    }
    return collected;
  }, [activeProposal, dependencies, proposalByIdMap]);

  async function handleDecide(
    prop: Proposal,
    decision: 'accept' | 'reject' | 'deferred' | 'pending',
    extraAccepts: string[] = [],
    revertToSuggested = false,
  ) {
    if (!activeId || !payload) return;
    if (prop.status === 'custom' && decision === 'accept' && !revertToSuggested) {
      notify(
        L(
          'Custom edit is already saved & accepted. Use "Restore AI Suggestion" if you want to discard custom text.',
          '当前已采纳您的手改版本；如需丢弃手改并恢复 AI 建议，请点击「恢复 AI 建议」。',
        ),
      );
      return;
    }
    try {
      const nextDec = !revertToSuggested && prop.status === decision ? 'pending' : decision;
      await api.decide(activeId, prop.id, nextDec, extraAccepts, revertToSuggested, payload.state.project.version);
      await refreshActive(activeId);
      const lbl = STATUS_LABELS[nextDec] ? (isEn ? STATUS_LABELS[nextDec].en : STATUS_LABELS[nextDec].zh) : nextDec;
      notify(`#${proposalIndexMap.get(prop.id)} → ${lbl}`);
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleBatchAcceptPass() {
    if (!activeId || !payload) return;
    try {
      const res = await api.batchDecide(activeId, { accept_all_pass: true, expected_version: payload.state.project.version });
      await refreshActive(activeId);
      if (showExport) {
        const pf = await api.exportPreflight(activeId, exportKind);
        setExportPreflight(pf);
      }
      const skippedCount = res.skipped?.length ?? 0;
      if (res.updated_count === 0 && skippedCount > 0) {
        const reasons = Array.from(new Set(res.skipped!.map((s) => s.reason || 'skipped'))).slice(0, 3).join(', ');
        notify(
          L(
            `0 edits accepted (${skippedCount} skipped: ${reasons}).`,
            `采纳 0 处修改（跳过 ${skippedCount} 处，原因：${reasons}）`,
          ),
          true,
        );
      } else {
        notify(
          L(
            `Batch accepted ${res.updated_count} non-blocked edits${skippedCount ? ` (${skippedCount} skipped)` : ''} (single undoable revision).`,
            `已一键采纳 ${res.updated_count} 处通过科学守卫的改写${skippedCount ? `（跳过 ${skippedCount} 处）` : ''}（支持单步撤销）`,
          ),
        );
      }
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleAcceptGroup(proposalIds: string[]) {
    if (!activeId || !payload || proposalIds.length === 0) return;
    try {
      await api.acceptGroup(activeId, proposalIds, payload.state.project.version);
      await refreshActive(activeId);
      notify(
        L(
          `Atomically accepted dependency group (${proposalIds.length} edit(s) + prerequisites).`,
          `已按依赖组原子采纳（${proposalIds.length} 处及其全部前置依赖）`,
        ),
      );
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  function previewRollback(scope: 'tree' | 'group') {
    if (!activeId || !payload || rollingBack) return;
    const group = scope === 'group'
      ? proposals.filter((p) => selectedRefineIds.has(p.id)).map(({ id, title }) => ({ id, title }))
      : undefined;
    if (group && !group.length) return;
    setRollbackRequest({ projectId: activeId, version: payload.state.project.version, group });
  }

  async function confirmRollback() {
    if (!activeId || !rollbackRequest || rollingBack || rollbackRequest.projectId !== activeId
      || rollbackRequest.version !== payload?.state.project.version) return;
    const { group, version } = rollbackRequest;
    setRollingBack(true);
    try {
      if (group) await api.rollbackGroup(activeId, group.map(({ id }) => id), version);
      else await api.rollbackProject(activeId, version);
      setRollbackRequest(null);
      setSelectedRefineIds(new Set());
      setEditingPid(null);
      setAckOpen(false);
      notify(group ? L('Selected edits rolled back.', '已整组回退所选修改。')
        : L('Restored the original project, including binary figures.', '已恢复原始项目和二进制配图。'));
      if (await refreshActive(activeId)) void loadV15Metrics(activeId, compileMode);
    } catch (e: unknown) {
      notify((e as Error).message, true);
    } finally {
      setRollingBack(false);
    }
  }

  async function handleSetReadingStatus(prop: Proposal, status: ReadingStatus) {
    if (!activeId) return;
    try {
      await api.setReadingStatus(activeId, prop.id, status);
      await refreshActive(activeId);
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleSyncSourceFile(file: File) {
    if (!activeId || !payload) return;
    const trackedFiles = payload?.state.files ?? [];
    const baseName = file.name;
    const matches = trackedFiles.filter((f) => {
      const norm = f.path.replace(/\\/g, '/');
      return norm === baseName || norm.endsWith(`/${baseName}`);
    });
    let resolvedRelPath: string | undefined;
    if (matches.length === 1) {
      resolvedRelPath = matches[0].path;
    } else if (matches.length > 1) {
      const picked = window.prompt(
        L(
          `Multiple tracked files named "${baseName}" exist. Enter exact relative path:\n${matches.map((m) => m.path).join('\n')}`,
          `项目中存在多个名为 "${baseName}" 的文件，请输入精确相对路径：\n${matches.map((m) => m.path).join('\n')}`,
        ),
        matches[0].path,
      );
      if (!picked || !picked.trim()) return;
      resolvedRelPath = picked.trim();
    } else if (trackedFiles.length > 0) {
      const entry = payload?.state.project.entrypoint ?? '';
      const entryBase = entry.replace(/\\/g, '/').split('/').pop() ?? entry;
      if (baseName !== entryBase) {
        notify(
          L(
            `Blocked overwrite: "${baseName}" does not match any tracked file in this project (refusing to overwrite ${entry}).`,
            `已拦截误覆盖："${baseName}" 不在当前项目文件列表中，拒绝覆盖主文件 ${entry}。`,
          ),
          true,
        );
        return;
      }
      resolvedRelPath = entry;
    }
    setSyncingSource(true);
    try {
      const res = await api.syncSource(activeId, file, resolvedRelPath, payload.state.project.version);
      await refreshActive(activeId);
      void loadV15Metrics(activeId, compileMode);
      notify(
        L(
          `Synced updated source (${res.synced_path}) into the same project with scoped re-verification and full undo history.`,
          `已将最新文件（${res.synced_path}）精准同步回当前项目并触发局部重核（保留完整撤销历史）`,
        ),
      );
    } catch (e: unknown) {
      notify(L(`Source sync failed: ${(e as Error).message}`, `同步源码失败: ${(e as Error).message}`), true);
    } finally {
      setSyncingSource(false);
    }
  }

  function buildProviderRuntimeConfig(extra: Record<string, unknown> = {}) {
    const providerKey = apiKeysByProvider[analyzeCfg.provider] ?? '';
    const providerBaseUrl = baseUrlsByProvider[analyzeCfg.provider] ?? '';
    if (analyzeCfg.provider === 'offline') {
      return { ...analyzeCfg, api_key: '', base_url: '', peer_provider: 'none', peer_model: '', ...extra };
    }
    return { ...analyzeCfg, api_key: providerKey, base_url: providerBaseUrl, ...extra };
  }

  async function handleScoreEdits() {
    if (!activeId) return;
    if (analyzeCfg.provider === 'offline') {
      notify(
        L(
          'Select an LLM backend in "Analyze" first to run Gate 3 isolated per-edit scoring.',
          '请先在「分析」中选择非离线的本地或外部模型后再运行独立逐条打分。',
        ),
        true,
      );
      setShowAnalyze(true);
      return;
    }
    if (!analyzeCfg.consent_granted) {
      notify(
        L(
          'Confirm external/local-model consent in "Analyze" before running Gate 3 scoring.',
          '运行 Gate 3 独立打分前，请先在「分析」弹窗中勾选本次调用授权。',
        ),
        true,
      );
      setShowAnalyze(true);
      return;
    }
    setScoringEdits(true);
    try {
      const cfg = buildProviderRuntimeConfig();
      const res = await api.scoreEdits(activeId, cfg);
      await refreshActive(activeId);
      const scoreStatus = analysisStatus(res.per_edit_scores);
      if (scoreStatus && scoreStatus !== 'complete') {
        notify(`Gate 3 · ${scoreStatus} · ${analysisWarning(scoreStatus, isEn)}`, true);
        return;
      }
      notify(
        L(
          `Gate 3 isolated review complete: ${res.per_edit_scores.total_edits_scored} edits reviewed · ${res.per_edit_scores.factual_fail_count ?? 0} fidelity blocker(s).`,
          `Gate 3 独立逐条核查完成：共核 ${res.per_edit_scores.total_edits_scored} 处 · 科学保真阻断 ${res.per_edit_scores.factual_fail_count ?? 0} 处`,
        ),
      );
    } catch (e: unknown) {
      notify(L(`Per-edit scoring failed: ${(e as Error).message}`, `独立打分失败: ${(e as Error).message}`), true);
    } finally {
      setScoringEdits(false);
      setAnalyzeCfg((prev) => ({ ...prev, consent_granted: prev.provider === 'offline' }));
    }
  }

  async function handleSaveApprovalAndRun(runNow: boolean) {
    if (!activeId) return;
    setSavingApproval(true);
    try {
      const approvedIds = approvalDraftIssues.filter((it) => it.approved).map((it) => it.issue_id);
      await api.updateDiagnosisPlan(activeId, {
        issues: approvalDraftIssues,
        approved_issue_ids: approvedIds,
      });
      await refreshActive(activeId);
      setShowApprovalModal(false);
      notify(
        L(
          `Saved Gate 1 approval plan (${approvedIds.length}/${approvalDraftIssues.length} issues approved).`,
          `已保存审批清单（同意优化 ${approvedIds.length}/${approvalDraftIssues.length} 项）`,
        ),
      );
      if (runNow) {
        const nextCfg = buildProviderRuntimeConfig({
          workflow_stage: 'full_optimize',
          approved_issue_ids: approvedIds,
        });
        setAnalyzeCfg((prev) => ({ ...prev, workflow_stage: 'full_optimize' }));
        if (nextCfg.provider !== 'offline' && !nextCfg.consent_granted) {
          setShowAnalyze(true);
        } else {
          await executeAnalysisWithConfig(nextCfg);
        }
      }
    } catch (e: unknown) {
      notify((e as Error).message, true);
    } finally {
      setSavingApproval(false);
    }
  }

  async function handleImportApprovalJson(file: File) {
    if (!activeId) return;
    try {
      const res = await api.importDiagnosisPlan(activeId, file);
      setApprovalDraftIssues(res.diagnosis_plan.issues ?? []);
      await refreshActive(activeId);
      notify(L('Imported external approval plan JSON.', '已导入外部审批计划 JSON'));
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleVerifyCitations(online: boolean) {
    if (!activeId) return;
    setVerifyingCitations(true);
    try {
      const rep = await api.verifyCitations(activeId, online);
      setCitationAudit(rep);
      notify(
        online
          ? L(
              `Online citation check done: ${rep.verified_count} verified · ${rep.mismatch_count} mismatches · ${rep.suspect_hallucination_count} suspect.`,
              `权威文献反查完成：已核实 ${rep.verified_count} 篇 · 字段偏差 ${rep.mismatch_count} · 疑似幻觉 ${rep.suspect_hallucination_count}`,
            )
          : L(
              `Offline BibTeX check done: ${rep.total_bib_entries} entries · ${rep.undefined_keys.length} undefined keys.`,
              `本地 BibTeX 结构核查完成：共 ${rep.total_bib_entries} 条，未定义引用键 ${rep.undefined_keys.length} 处`,
            ),
      );
    } catch (e: unknown) {
      notify(L(`Citation check failed: ${(e as Error).message}`, `参考文献核查失败: ${(e as Error).message}`), true);
    } finally {
      setVerifyingCitations(false);
    }
  }

  async function handleCopyCitationFixPrompt() {
    if (!payload || !citationAudit) return;
    const text = buildCitationFixAgentPrompt(citationAudit, payload.state, lang);
    const ok = await copyTextToClipboard(text);
    notify(
      ok
        ? L('Copied citation-fix Agent prompt.', '已复制参考文献核查修复 Agent 指令')
        : L('Copy failed.', '复制失败'),
      !ok,
    );
  }

  async function handleSaveCustomEdit(prop: Proposal) {
    if (!activeId || !payload || !editDraft.trim() || editBaseVersion === null || prop.id !== editingPid) return;
    try {
      // Keep the version that supplied the parent operation and its claim/rationale IDs.
      await api.editProposal(activeId, prop.id, editDraft, '', '', editBaseVersion);
      setEditingPid(null);
      await refreshActive(activeId);
      notify(L('Custom edit saved and Scientific Claim Guard recomputed.', '手改已保存，科学守卫已立即重算'));
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleResetSuggestion(prop: Proposal) {
    if (!activeId || !payload) return;
    try {
      await api.resetProposal(activeId, prop.id, payload.state.project.version);
      setEditingPid(null);
      await refreshActive(activeId);
      notify(L('Restored original model suggestion.', '已恢复为初始建议'));
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function handleOpenAck(prop: Proposal) {
    if (!activeId) return;
    setAckOpen(true);
    setSignoffPreflight(null);
    try {
      const pf = await api.signoffPreflight(activeId, prop.id);
      setSignoffPreflight(pf);
    } catch {
      setSignoffPreflight(null);
    }
  }

  async function handleAcknowledge(prop: Proposal) {
    if (!activeId || !payload) return;
    if (!ackReason.trim()) {
      notify(L('Provide a brief verification rationale first.', '请填写核实说明（例如确认未改变量词与结论边界）。'), true);
      return;
    }
    try {
      const acceptDeps = signoffPreflight?.missing_dependencies ?? missingPrereqs.map((m) => m.target.id);
      await api.acknowledgeProposal(activeId, prop.id, ackReason.trim(), undefined, acceptDeps, payload.state.project.version);
      setAckOpen(false);
      setAckReason('');
      setSignoffPreflight(null);
      await refreshActive(activeId);
      notify(L('Author sign-off recorded (bound to span SHA-256).', '已记录作者科学签核（绑定当前文本指纹，改文后自动重新校验）'));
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
      notify(L('Original PDF attached and sentence overlays located.', '原版 PDF 绑定成功，已自动生成高清页面与句级定位！'));
    } catch (e: unknown) {
      notify(L(`Attach PDF failed: ${(e as Error).message}`, `绑定原版 PDF 失败: ${(e as Error).message}`), true);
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
        notify(L('1:1 Dual PDF compiled cleanly!', '1:1 双 PDF 编译完成！左右两侧已同步呈现原版与新版 PDF。'));
      } else {
        const summary = compileErrorSummary(res.log);
        notify(`${L('LaTeX compile', 'LaTeX 编译')} (${res.status}) ${summary}`.trim(), true);
      }
    } catch (e: unknown) {
      notify(L(`Compile failed: ${(e as Error).message}`, `编译 1:1 PDF 失败: ${(e as Error).message}`), true);
    } finally {
      setCompilingPdf(false);
    }
  }

  async function handleRegenerate(prop: Proposal) {
    if (!activeId) return;
    if (analyzeCfg.provider === 'offline') {
      notify(L('Choose an LLM provider in "Analyze" before regenerating.', '请先在「运行分析」中选择非离线模型后再重写建议。'), true);
      return;
    }
    if (!analyzeCfg.consent_granted) {
      notify(L('Authorize the selected model in "Analyze" first.', '请先在「分析」弹窗中勾选本次模型调用授权。'), true);
      setShowAnalyze(true);
      return;
    }
    try {
      setAnalyzing(true);
      await api.regenerateProposal(activeId, prop.id, regenInstruction, buildProviderRuntimeConfig());
      setRegenOpen(false);
      setRegenInstruction('');
      await refreshActive(activeId);
      notify(L('Regenerated edit and re-checked Scientific Claim Guard.', '已按您的指令重新生成改写并完成科学核验'));
    } catch (e: unknown) {
      notify((e as Error).message, true);
    } finally {
      setAnalyzing(false);
      setAnalyzeCfg((prev) => ({ ...prev, consent_granted: prev.provider === 'offline' }));
    }
  }

  async function handleReviewDownload(file: ReviewDownloadFile) {
    if (!activeId) return;
    setExportMenuOpen(false);
    try {
      await downloadReviewFile(activeId, file, lang, compileMode, downloadMode);
    } catch (e: unknown) {
      notify(`${L('Download failed', '下载失败')} · ${(e as Error).message}`, true);
    }
  }

  async function handleImport() {
    try {
      let res: OpenProjectResponse;
      if (importMode === 'upload') {
        if (!uploadFile) {
          notify(L('Select a manuscript file (.tex / .zip / .md / .pdf).', '请先选择论文文件 (.tex / .zip / .md / .pdf)'), true);
          return;
        }
        res = await api.uploadProject(
          uploadFile,
          compareFile,
          importName || undefined,
          uploadCompanionPdf,
          importEntrypoint.trim() || undefined,
        );
      } else {
        if (!importPath.trim()) {
          notify(L('Enter a local manuscript file path.', '请输入本机论文路径'), true);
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
      setImportEntrypoint('');
      await refreshProjects();
      setActiveId(res.project.id);
      const { existing_source_sha256: existing, incoming_source_sha256: incoming } = res;
      if (res.resumed_existing_project && existing && incoming && existing !== incoming) {
        setToast(null);
        setResumeNotice({ projectId: res.project.id, existing, incoming, warning: res.warning });
      } else {
        setResumeNotice(null);
        notify(res.resumed_existing_project
          ? L('Reopened the existing project.', '已重新打开现有项目。')
          : L('Manuscript imported! Click "Analyze" to start diagnosis.', '论文导入成功！现在可点击「分析」启动科学诊断。'));
      }
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

  async function executeAnalysisWithConfig(cfg: Record<string, unknown>) {
    if (!activeId) return;
    setShowAnalyze(false);
    setAnalyzing(true);
    setAnalyzeProgress({
      msg: L('Starting scientific elevation & guard pipeline…', '正在启动科学诊断与守卫核验流水线…'),
      pct: 6,
    });
    let terminalStatus: string | undefined;
    try {
      await api.analyzeStream(activeId, cfg, (evt) => {
        if (activeIdRef.current !== activeId || terminalStatus) return;
        if (evt.event === 'progress') {
          setAnalyzeProgress({
            msg: localizeStageProgress(String(evt.message || ''), langRef.current === 'en'),
            pct: Number(evt.percent || 0),
          });
          return;
        }
        if (!['complete', 'partial', 'incomplete_truncated', 'halted_stop_gate', 'error', 'blocked', 'hold'].includes(String(evt.event))) return;
        terminalStatus = analysisStatus(evt.outcome as AnalysisArtifact | undefined, evt);
        if (terminalStatus === 'error') {
          notify(String(evt.message || L('Analysis failed', '分析失败')), true);
        } else if (terminalStatus === 'halted_stop_gate') {
          notify(String(evt.message || L('STOP_EVIDENCE_GAP · Missing core scientific evidence.', 'STOP_EVIDENCE_GAP · 缺少核心科学证据，已停止分析。')), true);
        } else if (terminalStatus !== 'complete') {
          notify(`${terminalStatus} · ${analysisWarning(terminalStatus || '', langRef.current === 'en')}`, true);
        } else {
          notify(
            cfg.workflow_stage === 'diagnose_only'
              ? L('Gate 1 Diagnosis Plan ready for approval!', 'Gate 1 诊断清单已就绪，请审阅审批！')
              : L('Scientific diagnosis, elevation & guard checks complete!', '科学诊断、全稿优化与守卫核验完成！'),
          );
        }
      });
      if (activeIdRef.current !== activeId) return;
      if (!terminalStatus) notify(L('Analysis stream ended without a result.', '分析连接已结束，未收到最终结果。'), true);
      const fresh = await refreshActive(activeId);
      await refreshProjects();
      if (terminalStatus === 'complete' && cfg.workflow_stage === 'diagnose_only' && fresh?.diagnosis_plan?.issues?.length) {
        setApprovalDraftIssues(fresh.diagnosis_plan.issues);
        setShowApprovalModal(true);
      }
    } catch (e: unknown) {
      notify((e as Error).message, true);
    } finally {
      setAnalyzing(false);
      setAnalyzeProgress(null);
      setAnalyzeCfg((prev) => ({ ...prev, consent_granted: prev.provider === 'offline' }));
    }
  }

  async function handleRunAnalysis() {
    if (!activeId) return;
    if (analyzeCfg.provider !== 'offline' && !analyzeCfg.consent_granted) {
      notify(L('Read the data-flow disclosure and check consent first.', '请先阅读数据去向与费用披露，并勾选同意授权。'), true);
      return;
    }
    const providerKey = apiKeysByProvider[analyzeCfg.provider] ?? '';
    const providerBaseUrl = baseUrlsByProvider[analyzeCfg.provider] ?? '';
    const safeCfg =
      analyzeCfg.provider === 'offline'
        ? { ...analyzeCfg, api_key: '', base_url: '', peer_provider: 'none', peer_model: '' }
        : { ...analyzeCfg, api_key: providerKey, base_url: providerBaseUrl };
    await executeAnalysisWithConfig(safeCfg);
  }

  async function handleExport() {
    if (!activeId) return;
    try {
      const res = await api.exportProject(activeId, {
        output_dir: exportDir.trim() || undefined,
        compile_tex: exportCompile,
        export_kind: exportKind,
        export_mode: exportMode,
      });
      setExportResult(res);
      const kind = String(res.export_kind || exportKind);
      const emode = String(res.export_mode || exportMode);
      notify(
        res.success
          ? kind === 'verified'
            ? L(
                `Verified Release (${emode}) exported with cryptographic certificate!`,
                `已签章验证版（${emode === 'anonymous' ? '严格匿名' : '私有审计'}）无损导出成功！`,
              )
            : L(
                `Unverified Draft (${emode}) exported (see UNVERIFIED_DRAFT_WARNING.txt).`,
                `未验证草稿（${emode === 'anonymous' ? '严格匿名' : '私有审计'}）导出完成。`,
              )
          : L('Export blocked: inspect guard or release-certificate requirements.', '导出受阻：请查看科学守卫或签章要求。'),
        !res.success,
      );
    } catch (e: unknown) {
      notify((e as Error).message, true);
    }
  }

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

  function buildOriginalSegments(blk: MergedBlock): Array<{ text: string; proposal_ids: string[] }> {
    const orig = blk.original_text;
    const nodeStart = blk.anchor.utf16_start ?? blk.anchor.char_start;
    const nodeEnd = blk.anchor.utf16_end ?? blk.anchor.char_end;
    const spans: Array<{ lo: number; hi: number; pid: string }> = [];
    for (const p of proposals) {
      for (const a of p.source_anchors) {
        if (a.source_file_id !== blk.anchor.source_file_id) continue;
        if (a.occurrence_id && blk.anchor.occurrence_id && a.occurrence_id !== blk.anchor.occurrence_id) continue;
        const ancStart = a.utf16_start ?? a.char_start;
        const ancEnd = a.utf16_end ?? a.char_end;
        const overlaps = ancStart < nodeEnd && ancEnd > nodeStart;
        const sameNodePoint = a.node_id === blk.node_id && ancStart === ancEnd;
        if (!overlaps && !sameNodePoint) continue;
        const lo = Math.max(0, Math.min(orig.length, ancStart - nodeStart));
        const hi = Math.max(lo, Math.min(orig.length, ancEnd - nodeStart));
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
    const propMap = proposalByIdMap;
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
                  <MathText text={seg.text || '[anchor]'} renderMath={renderMath} />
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
      blockFirstProposalMap.get(blk.node_id);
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
            {blk.type} {changed ? L('· Revised', '· 已优化') : ''}
          </div>
        )}
        {changed && showDiff ? (
          <SemanticFocusDiff original={blk.original_text} revised={blk.text} renderMath={renderMath} variant="inline_reading" />
        ) : (
          <MathText text={blk.text} renderMath={renderMath} displayBlock={isEquation} />
        )}
      </div>
    );
  }

  const metrics = payload?.metrics ?? {};
  const analysis = payload?.analysis ?? null;
  const status = analysisStatus(analysis);
  const validation = payload?.state.validation ?? null;
  const acceptedCount = proposals.filter((p) => p.status === 'accept' || p.status === 'custom').length;
  const rejectedCount = proposals.filter((p) => p.status === 'reject').length;
  const warnCount = proposals.filter((p) => p.guard_status === 'WARN' || p.guard_status === 'BLOCK').length;
  const hasCompiler =
    Object.keys(((envInfo.environment as Record<string, unknown>)?.tex_compilers as Record<string, string>) || {}).length > 0;
  const revisedPdfStale = Boolean(payload?.state.revised_pdf_stale ?? payload?.revised_pdf_stale);
  const renderedProposalIds = payload?.state.rendered_proposal_ids ?? payload?.rendered_proposal_ids;
  const isComparison = payload?.pdf_digests?.after_role === 'comparison_reference'
    || (!payload?.pdf_digests?.after_role && payload?.state.project.format === 'pdf_compare');
  const renderedCompileMode = isComparison
    ? null
    : payload?.state.rendered_compile_mode ?? payload?.rendered_compile_mode ?? compileMode;

  // Auto-compile right-side 1:1 revised PDF whenever a LaTeX project has no right-side PDF yet
  // or becomes stale after analysis / proposal edits (guarded by revision key so failures never loop).
  useEffect(() => {
    if (!activeId || !payload || compilingPdf || analyzing || !hasCompiler) return;
    if (payload.state.project.format !== 'latex') return;
    const afterCount = payload.pdf_renders?.after?.length ?? 0;
    if (afterCount > 0 && !revisedPdfStale) return;
    const key = `${activeId}:${payload.state.project.version}:${compileMode}:${afterCount}:${revisedPdfStale ? 1 : 0}`;
    if (autoCompileKeyRef.current === key) return;
    autoCompileKeyRef.current = key;
    void handleCompilePdf(compileMode);
  }, [activeId, payload, compilingPdf, analyzing, hasCompiler, compileMode, revisedPdfStale]);

  function renderInspectorContent() {
    const curPos = activeProposal ? filteredProposals.findIndex((p) => p.id === activeProposal.id) : -1;
    const activeAudit = activeProposal ? semanticAuditByPid[activeProposal.id] : null;

    return (
      <>
        <div className="pane-header">
          <span className="pane-title">{L('Editorial Inspector & Guard', '精读诊断与科学核验')}</span>
          <span className="pill pill-blue bpl-mono">
            {activeProposal ? `#${String(proposalIndexMap.get(activeProposal.id)).padStart(2, '0')} / ${proposals.length}` : '0 / 0'}
          </span>
          <div className="spacer" />
          <button
            className="icon-btn"
            title={L('Previous (K)', '上一条 (K)')}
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
            title={L('Next (J)', '下一条 (J)')}
            disabled={filteredProposals.length <= 1}
            onClick={() => {
              if (!filteredProposals.length) return;
              const nextIdx = (curPos + 1) % filteredProposals.length;
              scrollToProposal(filteredProposals[nextIdx].id);
            }}
          >
            <ChevronRight size={14} />
          </button>
          <button className="btn btn-sm" onClick={() => setShowIssueList((v) => !v)}>
            {showIssueList ? L('Hide List', '收起清单') : L(`List (${filteredProposals.length})`, `清单 (${filteredProposals.length})`)}
          </button>
        </div>

        <div className="inspector-scroll">
          {showIssueList && proposals.length > 0 && (
            <div className="card" style={{ padding: '10px 12px' }}>
              <div className="filter-row">
                {[
                  ['all', `${L('All', '全部')} ${proposals.length}`],
                  ['pending', `${L('Pending', '待确认')} ${proposals.filter((p) => p.status === 'pending').length}`],
                  ['accept', `${L('Accepted', '已采纳')} ${acceptedCount}`],
                  ['reject', `${L('Kept', '保留')} ${rejectedCount}`],
                  ['warn', `${L('Guard', '守卫')} ${warnCount}`],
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
                  const stLbl = STATUS_LABELS[p.status] ? (isEn ? STATUS_LABELS[p.status].en : STATUS_LABELS[p.status].zh) : p.status;
                  return (
                    <button
                      key={p.id}
                      className={`prop-item ${activeProposal?.id === p.id ? 'active' : ''}`}
                      onClick={() => scrollToProposal(p.id)}
                    >
                      <span className="prop-idx">#{String(proposalIndexMap.get(p.id)).padStart(2, '0')}</span>
                      <span className="prop-title">{p.title || p.category}</span>
                      {pg && <span className="pill">P.{pg}</span>}
                      <span className={`guard-dot dot-${p.guard_status}`} title={`Guard: ${p.guard_status}`} />
                      <span className="pill">{stLbl}</span>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {!activeProposal ? (
            <div className="card">
              <p className="diag-body">
                {L(
                  'No diagnosis run yet. Click "Analyze" in the top bar to launch Gate 1 Diagnosis or Full Optimization.',
                  '当前论文尚未运行诊断。请点击顶部「分析」启动科学诊断与全文优化。',
                )}
              </p>
            </div>
          ) : (() => {
            const activeMeta = classifyProposal(activeProposal);
            const isCopiedHere = copiedItemPid === activeProposal.id;
            const curReadStatus = activeProposal.reading_status ?? 'unread';
            return (
              <div className="card">
                <div className="card-header">
                  <span className={`dim-tag dim-tone-${activeMeta.tone}`} style={{ fontSize: 12 }}>
                    <i className={`mini-dot dot-tone-${activeMeta.tone}`} />
                    {getDimensionGlyph(activeMeta, lang)} · {getDimensionLabel(activeMeta, lang)}
                  </span>
                  {activeProposal.source_anchors[0]?.pdf_page && (
                    <span className="pill">P.{activeProposal.source_anchors[0].pdf_page}</span>
                  )}
                  {activeProposal.bundle_id && (
                    <span className="pill pill-purple" title={L('Atomic cross-section upgrade bundle', '跨节原子联动改造包')}>
                      Bundle {activeProposal.bundle_id}
                    </span>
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
                      ? L('Guard PASS', '科学等价')
                      : activeProposal.guard_status === 'WARN'
                        ? L('Verify', '需核对')
                        : activeProposal.guard_status === 'BLOCK'
                          ? L('BLOCK', '红线告警')
                          : L('Unverified', '待核验')}
                  </span>
                </div>

                <div style={{ fontWeight: 600, fontSize: 14.8, lineHeight: 1.45, marginBottom: 8 }}>
                  {activeProposal.title || activeProposal.category}
                </div>

                {/* v15 Separated 4-State & Dependency Kind Strip */}
                {(activeProposal.preview_status || activeProposal.author_decision || activeProposal.dependency_kind) && (
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 5, marginBottom: 8, fontSize: 11 }}>
                    {activeProposal.preview_status && (
                      <span className="pill">Preview: {activeProposal.preview_status}</span>
                    )}
                    {activeProposal.author_decision && (
                      <span className="pill">Author: {activeProposal.author_decision}</span>
                    )}
                    {activeProposal.verification_status && (
                      <span className="pill">Verify: {activeProposal.verification_status}</span>
                    )}
                    {activeProposal.dependency_kind && (
                      <span className="pill">Dep: {activeProposal.dependency_kind}</span>
                    )}
                  </div>
                )}

                {/* Researcher Reading Status Pills */}
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6, marginBottom: 9, flexWrap: 'wrap' }}>
                  <span style={{ fontSize: 11, color: 'var(--ink-muted)' }}>{L('Reading note:', '阅读进度：')}</span>
                  <div className="reading-status-row">
                    {READING_STATUS_ITEMS.map((rs) => (
                      <button
                        key={rs.key}
                        type="button"
                        className={`rs-pill ${curReadStatus === rs.key ? 'active' : ''}`}
                        onClick={() => handleSetReadingStatus(activeProposal, rs.key)}
                      >
                        {isEn ? rs.en : rs.zh}
                      </button>
                    ))}
                  </div>
                </div>

                {/* PRIMARY ACTION: One-Click Copy Agent Revision Prompt */}
                <div style={{ display: 'flex', gap: 6, marginBottom: 11 }}>
                  <button
                    type="button"
                    className={`btn btn-ink btn-sm ${isCopiedHere ? 'is-copied' : ''}`}
                    style={{ flex: 1, justifyContent: 'center' }}
                    onClick={() => handleCopyProposalPrompt(activeProposal)}
                  >
                    {isCopiedHere ? <Check size={13} /> : <Copy size={13} />}
                    <span>
                      {isCopiedHere
                        ? L('Copied — paste to Agent', '已复制，可直接交给 Agent 执行')
                        : L('Copy Agent Revision Prompt', '复制给 Agent 改稿指令')}
                    </span>
                  </button>
                </div>

                {activeProposal.what_changed_summary && (
                  <div className="hover-outcome-box" style={{ marginBottom: 10 }}>
                    <div className="hover-kicker" style={{ color: 'var(--emerald)' }}>
                      {L('What Changed & Scientific Payoff', '改后核心变化与科学趣味增益')}
                    </div>
                    <div className="hover-prose" style={{ color: 'var(--ink)' }}>
                      <MathText text={activeProposal.what_changed_summary} renderMath={true} />
                    </div>
                  </div>
                )}

                {activeProposal.scientific_charm_hook && (
                  <div className="hover-charm-line" style={{ marginBottom: 10 }}>
                    <div className="hover-kicker">{L('Epistemic Curiosity Hook', '科学趣味与记忆点目标')}</div>
                    <div className="hover-prose">
                      <MathText text={activeProposal.scientific_charm_hook} renderMath={true} />
                    </div>
                  </div>
                )}

                {/* Non-Compensable Per-Channel Review Panel (Single Composite Total Score Disabled in v13) */}
                {(() => {
                  const editScore = payload?.per_edit_scores?.by_proposal_id?.[activeProposal.id];
                  const semAudit = payload?.analysis?.pipeline_trace?.semantic_audit_by_proposal?.[activeProposal.id];
                  if (!editScore && !semAudit) return null;
                  const modeBadge = editScore
                    ? payload?.per_edit_scores?.harness_count === 2
                      ? L('Dual-Harness Isolated Review (Separate Channels)', '双 Harness 独立上下文评审（分通道）')
                      : L('Single-Harness Isolated Review (Separate Channels)', '单 Harness 独立上下文评审（分通道）')
                    : L('Stage 6 Isolated Semantic Audit', '阶段 6 独立上下文复核');
                  const dims = editScore?.consensus_dimensions;
                  const isCustomStale = activeProposal.status === 'custom';
                  const fidelityPass = editScore
                    ? editScore.scientific_fidelity_pass_all
                    : semAudit?.verdict === 'EQUIVALENT';
                  return (
                    <div
                      style={{
                        border: '1px solid var(--border)',
                        borderRadius: 7,
                        padding: '8px 10px',
                        marginBottom: 10,
                        background: 'var(--surface-subtle)',
                        fontSize: 12,
                      }}
                    >
                      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', marginBottom: 5, gap: 6, flexWrap: 'wrap' }}>
                        <span style={{ fontWeight: 600, color: 'var(--ink)' }}>{modeBadge}</span>
                        <span className={`pill bpl-mono ${isCustomStale ? 'pill-warn' : fidelityPass ? 'pill-ok' : 'pill-red'}`}>
                          {isCustomStale
                            ? L('Custom Edit · Re-check', '已手改 · 待重核')
                            : fidelityPass
                              ? L('Fidelity PASS', '科学保真 PASS')
                              : L('Fidelity FAIL', '科学保真阻断')}
                        </span>
                      </div>
                      {dims && (
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginBottom: 5, fontSize: 11, color: 'var(--ink-muted)' }}>
                          <span>{L('Fidelity', '保真')} <b>{dims.scientific_fidelity.toFixed(1)}</b></span>
                          <span>{L('Curiosity', '好奇心')} <b>{dims.curiosity_and_pull.toFixed(1)}</b></span>
                          <span>{L('Coherence', '连贯')} <b>{dims.coherence_fit.toFixed(1)}</b></span>
                          <span>{L('Voice', '自然度')} <b>{dims.voice_naturalness.toFixed(1)}</b></span>
                          {editScore.harness_score_gap > 0 && (
                            <span style={{ color: editScore.harness_score_gap >= 2 ? 'var(--crimson)' : 'var(--ink-muted)' }}>
                              {L('Gap', '分差')} {editScore.harness_score_gap.toFixed(1)}
                            </span>
                          )}
                        </div>
                      )}
                      {editScore
                        ? Object.entries(editScore.scores_by_harness).map(([hName, hRec]) => (
                            <div key={hName} style={{ fontSize: 11.5, lineHeight: 1.5, color: 'var(--ink-secondary)', marginTop: 3 }}>
                              <span style={{ fontWeight: 600, color: 'var(--ink)' }}>{hName}</span> ({hRec.verdict}):{' '}
                              {hRec.rationale || hRec.rationale_zh}
                            </div>
                          ))
                        : Boolean(semAudit?.explanation) && (
                            <div style={{ fontSize: 11.5, lineHeight: 1.5, color: 'var(--ink-secondary)' }}>
                              {String(semAudit?.explanation ?? '')}
                            </div>
                          )}
                    </div>
                  );
                })()}

                {/* Explicit Explanation When Blocked / Skipped From Auto-Apply */}
                {(activeProposal.guard_status === 'BLOCK' || activeProposal.severity.toLowerCase() === 'block') && (
                  <div className="dep-alert" data-testid="proposal-not-auto-applied-note" style={{ marginBottom: 10 }}>
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, marginBottom: 3 }}>
                      <ShieldAlert size={14} />{' '}
                      {L(
                        'Not Auto-Applied: Blocking Guard or High-Risk Severity',
                        '未自动应用原因：存在红线阻断或高风险约束',
                      )}
                    </div>
                    <div style={{ fontSize: 12 }}>
                      {L(
                        'Paper Studio v13 forbids auto-applying BLOCK proposals into executable patches. Inspect the guard checks below or rollback this item.',
                        'Paper Studio v13 严禁将 BLOCK 级建议自动写入可执行补丁。请逐项核验下方守卫证据，或使用单条回滚保持原稿。',
                      )}
                    </div>
                  </div>
                )}

                {/* Cross-Proposal Dependency Warning */}
                {missingPrereqs.length > 0 && (
                  <div className="dep-alert">
                    <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, marginBottom: 4 }}>
                      <AlertTriangle size={14} /> {L('Cross-Section Dependency Alert', '跨段依赖预警（防止部分采纳造成逻辑断裂）')}
                    </div>
                    {missingPrereqs.map(({ dep, target }) => (
                      <div key={target.id} style={{ marginBottom: 4 }}>
                        {L('Requires ', '本条依赖前置批注 ')}
                        <b>#{proposalIndexMap.get(target.id)} {target.title || target.category}</b>
                        {dep.term ? ` (${dep.term})` : ''}. {dep.reason}
                      </div>
                    ))}
                    <div className="action-row" style={{ marginTop: 6 }}>
                      <button
                        className="btn btn-sm btn-primary"
                        onClick={() =>
                          handleAcceptGroup([
                            activeProposal.id,
                            ...missingPrereqs.map((m) => m.target.id),
                          ])
                        }
                      >
                        {L('Accept Dependency Group Atomically', '按依赖组原子采纳（含全部前置）')}
                      </button>
                    </div>
                  </div>
                )}

                {/* Semantic Focus Diff Card (also shown for pure delete!) */}
                {activeProposal.kind !== 'keep' &&
                  activeProposal.kind !== 'scientific_gap' &&
                  (activeSpanTexts.isPureDelete || Boolean(activeSpanTexts.revised)) && (
                  <div className="compare-card">
                    <div className="compare-card-head">
                      <span>{L('Sentence Diff', '逐句对照')}</span>
                      <div style={{ display: 'flex', gap: 4 }}>
                        {(
                          [
                            ['diff', L('Diff', '逐句对照')],
                            ['clean', L('Clean', '改后纯净')],
                            ['raw', 'LaTeX'],
                          ] as const
                        ).map(([mKey, mLbl]) => (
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

                {(activeProposal.reader_expectation_before || activeProposal.reader_takeaway_after) && (
                  <div className="expectation-box">
                    {activeProposal.reader_expectation_before && (
                      <div>
                        <b>{L('Before: ', '读前预期：')}</b>
                        <MathText text={activeProposal.reader_expectation_before} renderMath={true} />
                      </div>
                    )}
                    {activeProposal.reader_expectation_gap && (
                      <div>
                        <b>{L('Gap: ', '预期缺口：')}</b>
                        <MathText text={activeProposal.reader_expectation_gap} renderMath={true} />
                      </div>
                    )}
                    {activeProposal.reader_takeaway_after && (
                      <div>
                        <b>{L('After: ', '改后收获：')}</b>
                        <MathText text={activeProposal.reader_takeaway_after} renderMath={true} />
                      </div>
                    )}
                  </div>
                )}

                <div className="diag-section">
                  <div className="diag-label">{L('Why Hard to Read', '为什么这里难读')}</div>
                  <p className="diag-body">
                    <MathText text={activeProposal.why_hard_to_read || '—'} renderMath={true} />
                  </p>
                </div>

                {activeProposal.reader_misconception && (
                  <div className="diag-section">
                    <div className="diag-label">{L('Likely Reader Misconception', '读者容易产生的误解')}</div>
                    <p className="diag-body">
                      <MathText text={activeProposal.reader_misconception} renderMath={true} />
                    </p>
                  </div>
                )}

                <div className="diag-section">
                  <div className="diag-label">{L('How Revised & Scientific Rationale', '具体改法与科学理由')}</div>
                  <p className="diag-body">
                    <MathText text={activeProposal.how_revised || '—'} renderMath={true} />
                  </p>
                </div>

                {activeProposal.tradeoff_cost && (
                  <div className="diag-section">
                    <div className="diag-label">{L('Reason to Keep Original / Tradeoff', '保留原文的理由与修改权衡')}</div>
                    <p className="diag-body">
                      <MathText text={activeProposal.tradeoff_cost} renderMath={true} />
                    </p>
                  </div>
                )}

                {/* Inner Logic Panel */}
                <div className="inner-logic-panel">
                  <button type="button" className="inner-logic-toggle" onClick={() => setShowInnerLogic((v) => !v)}>
                    <span style={{ display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                      <Cpu size={14} /> {L('Inspect Guard Tokens, Semantic Audit, Claims & Exemplars', '透视内部逻辑（科学守卫词元 · 独立语义复核 · 主张账本 · 范例依据）')}
                    </span>
                    {showInnerLogic ? <ChevronUp size={15} /> : <ChevronDown size={15} />}
                  </button>

                  {showInnerLogic && (
                    <div className="inner-logic-body">
                      <div className={`guard-box guard-${activeProposal.guard_status}`} style={{ margin: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, marginBottom: 4 }}>
                          {activeProposal.guard_status === 'BLOCK' ? <ShieldAlert size={14} /> : <ShieldCheck size={14} />}
                          <span>
                            {L('Deterministic Guard · ', '确定性科学守卫 · ')}
                            {CHANGE_LABELS[activeProposal.change_class]
                              ? isEn
                                ? CHANGE_LABELS[activeProposal.change_class].en
                                : CHANGE_LABELS[activeProposal.change_class].zh
                              : activeProposal.change_class}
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
                          <div style={{ fontSize: 12, color: 'var(--emerald)' }}>
                            {L(
                              'All math symbols, numbers, units, denominators, quantifiers, negation polarity, and citations match.',
                              '所有数学符号、数值、单位、分母、量词顺序、否定极性与引用键均完整保持一致。',
                            )}
                          </div>
                        ) : (
                          <div style={{ borderTop: '1px solid var(--border)', paddingTop: 6, display: 'flex', flexDirection: 'column', gap: 6 }}>
                            {activeProposal.guard_checks.map((c, i) => {
                              const desc = describeGuardCheck(c.code, c.message, c.details, lang);
                              return (
                                <div key={i}>
                                  <div>
                                    <b>[{c.status}] {desc.title}</b>
                                    {Boolean(c.details?.author_acknowledged) && (
                                      <span className="pill pill-ok" style={{ marginLeft: 6 }}>
                                        {L('Author Signed Off', '作者已签核')}
                                      </span>
                                    )}
                                  </div>
                                  <div style={{ fontSize: 12, color: 'var(--ink-secondary)', marginTop: 2 }}>{desc.explain}</div>
                                  {(desc.beforeTokens.length > 0 || desc.afterTokens.length > 0) && (
                                    <div className="token-diff-row">
                                      <span style={{ color: 'var(--ink-muted)' }}>{L('Tokens:', '词元比对：')}</span>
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
                          <div style={{ marginTop: 8, fontSize: 12, color: 'var(--emerald)', fontWeight: 600 }}>
                            ✓ {L('Author Sign-Off: ', '作者已科学签核：')}
                            {activeProposal.author_signoff.reason} (<code>{activeProposal.author_signoff.pair_sha256.slice(0, 10)}</code>)
                          </div>
                        )}

                        {activeProposal.guard_status === 'BLOCK' && (
                          <div style={{ marginTop: 8 }}>
                            {!ackOpen ? (
                              <button className="btn btn-sm" onClick={() => handleOpenAck(activeProposal)}>
                                <ShieldCheck size={13} /> {L('Sign Off Verified Heuristic Alert', '作者已核实科学等价，签署放行')}
                              </button>
                            ) : (
                              <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                                {signoffPreflight && signoffPreflight.hard_blockers.length > 0 && (
                                  <div style={{ fontSize: 11.5, color: 'var(--crimson)' }}>
                                    {L(
                                      `Hard structural blocker(s) cannot be signed off: ${signoffPreflight.hard_blockers.join(', ')}. Fix the edit text first.`,
                                      `存在硬性结构拦截（${signoffPreflight.hard_blockers.join(', ')}），无法签核放行，请先修正改稿文本。`,
                                    )}
                                  </div>
                                )}
                                {signoffPreflight && signoffPreflight.missing_dependencies.length > 0 && (
                                  <div style={{ fontSize: 11.5, color: 'var(--warn)' }}>
                                    {L(
                                      `Sign-off will also accept ${signoffPreflight.missing_dependencies.length} co-required prerequisite(s).`,
                                      `确认签核时将一并采纳 ${signoffPreflight.missing_dependencies.length} 条联动前置依赖。`,
                                    )}
                                  </div>
                                )}
                                <input
                                  type="text"
                                  className="inline-input"
                                  placeholder={L('State why scientific scope/quantifiers are preserved…', '填写核实说明（例：仅新增范围澄清句，未改变量词）')}
                                  value={ackReason}
                                  onChange={(e) => setAckReason(e.target.value)}
                                />
                                <div className="action-row" style={{ marginTop: 2 }}>
                                  <button
                                    className="btn btn-sm btn-primary"
                                    disabled={Boolean(signoffPreflight && (signoffPreflight.hard_blockers.length > 0 || !signoffPreflight.can_sign_with_dependencies))}
                                    onClick={() => handleAcknowledge(activeProposal)}
                                  >
                                    {L('Confirm Sign-Off', '确认科学签核')}
                                  </button>
                                  <button className="btn btn-sm" onClick={() => setAckOpen(false)}>
                                    {L('Cancel', '取消')}
                                  </button>
                                </div>
                              </div>
                            )}
                          </div>
                        )}
                      </div>

                      {activeAudit && (
                        <div style={{ padding: '9px 11px', borderRadius: 7, background: 'var(--violet-bg)', border: '1px solid var(--violet-border)' }}>
                          <div style={{ display: 'flex', alignItems: 'center', gap: 6, fontWeight: 600, color: 'var(--violet)', marginBottom: 3 }}>
                            <Sparkles size={13} /> {L('Stage 6 Semantic Audit:', '阶段 6 独立对抗语义复核：')}
                            <span className="pill pill-purple">{activeAudit.verdict}</span>
                          </div>
                          <div style={{ fontSize: 12.2, color: 'var(--ink-secondary)', lineHeight: 1.5 }}>{activeAudit.explanation}</div>
                          {activeAudit.missing_condition && (
                            <div style={{ fontSize: 12, color: 'var(--warn)', marginTop: 3 }}>
                              <b>{L('Missing Condition: ', '缺失条件提醒：')}</b>
                              {activeAudit.missing_condition}
                            </div>
                          )}
                        </div>
                      )}

                      {activeLinkedClaims.length > 0 && (
                        <div>
                          <div className="diag-label">{L(`Linked Claims (${activeLinkedClaims.length})`, `关联的科学主张账本 (${activeLinkedClaims.length} 条)`)}</div>
                          {activeLinkedClaims.map((cl) => (
                            <div
                              key={cl.id}
                              style={{
                                padding: '7px 10px',
                                borderRadius: 6,
                                border: '1px solid var(--border)',
                                background: 'var(--surface-subtle)',
                                fontSize: 12,
                                marginBottom: 5,
                              }}
                            >
                              <MathText text={cl.text} renderMath={true} />
                            </div>
                          ))}
                        </div>
                      )}

                      {activeProposal.exemplar_ids.length > 0 && (
                        <div>
                          <div className="diag-label">{L('Matched Primary-Source Exemplars', '参考顶级原论文范例（附失效边界）')}</div>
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
                                    “{ex.verified_quote}” {ex.quote_page ? `(p. ${ex.quote_page})` : ''}
                                  </blockquote>
                                )}
                                <div>
                                  <b>{L('Move: ', '可迁移动作：')}</b>
                                  {ex.transferable_move}
                                </div>
                                <div style={{ color: 'var(--warn)', marginTop: 2 }}>
                                  <b>{L('When it fails: ', '何时不要照搬：')}</b>
                                  {ex.when_it_fails}
                                </div>
                              </div>
                            );
                          })}
                        </div>
                      )}
                    </div>
                  )}
                </div>

                {editingPid === activeProposal.id && (
                  <div style={{ marginTop: 12 }}>
                    <div className="diag-label">
                      {L(
                        'Actual Replacement Text (strictly separated from rationale & edit instruction; recomputes guard)',
                        '实际替换文本（与修改理由和编辑指令严格隔离；保存后立即重算科学守卫）',
                      )}
                    </div>
                    <textarea className="edit-area" value={editDraft} onChange={(e) => setEditDraft(e.target.value)} />
                    <div className="action-row">
                      <button className="btn btn-sm btn-primary" onClick={() => handleSaveCustomEdit(activeProposal)}>
                        <Check size={13} /> {L('Save & Verify', '保存手改并核验')}
                      </button>
                      <button className="btn btn-sm" onClick={() => setEditingPid(null)}>
                        {L('Cancel', '取消')}
                      </button>
                    </div>
                  </div>
                )}

                {regenOpen && (
                  <div style={{ marginTop: 12 }}>
                    <div className="diag-label">{L('Regenerate with Custom Instruction', '按您的要求重新生成替代改写')}</div>
                    <input
                      type="text"
                      className="inline-input"
                      placeholder={L('e.g., Keep original symbols; add one intuition sentence before Eq. (2)…', '例：保留原有术语，仅在公式前补一句自然语言动机…')}
                      value={regenInstruction}
                      onChange={(e) => setRegenInstruction(e.target.value)}
                    />
                    <div className="action-row">
                      <button className="btn btn-sm btn-primary" disabled={analyzing} onClick={() => handleRegenerate(activeProposal)}>
                        <Sparkles size={13} /> {L('Regenerate', '生成替代方案')}
                      </button>
                      <button className="btn btn-sm" onClick={() => setRegenOpen(false)}>
                        {L('Cancel', '取消')}
                      </button>
                    </div>
                  </div>
                )}

                {/* Local Direct Accept / Reject / Custom Edit Tools */}
                <div className="optional-local-box">
                  <button type="button" className="optional-local-toggle" onClick={() => setLocalToolsOpen((v) => !v)}>
                    <span>
                      {L('Local Edit & Decision Controls', '本地直接改稿与标记')} ·{' '}
                      {STATUS_LABELS[activeProposal.status]
                        ? isEn
                          ? STATUS_LABELS[activeProposal.status].en
                          : STATUS_LABELS[activeProposal.status].zh
                        : activeProposal.status}
                    </span>
                    {localToolsOpen ? <ChevronUp size={13} /> : <ChevronDown size={13} />}
                  </button>
                  {localToolsOpen && (
                    <div className="optional-local-body">
                      {activeProposal.kind !== 'keep' && activeProposal.kind !== 'scientific_gap' && (
                        activeProposal.status === 'custom' ? (
                          <>
                            <span className="pill pill-ok">
                              <Check size={11} /> {L('Custom Edit Accepted', '已手改采纳')}
                            </span>
                            <button
                              className="btn btn-sm"
                              onClick={() => handleDecide(activeProposal, 'accept', [], true)}
                            >
                              <RotateCcw size={12} /> {L('Restore AI Suggestion', '恢复 AI 建议')}
                            </button>
                          </>
                        ) : (
                          <button
                            className={`btn btn-sm ${activeProposal.status === 'accept' ? 'btn-ok' : ''}`}
                            onClick={() => handleDecide(activeProposal, 'accept')}
                          >
                            <Check size={12} /> {activeProposal.status === 'accept' ? L('Unaccept', '撤销采纳') : L('Accept', '本地采纳')}
                          </button>
                        )
                      )}
                      <button
                        className={`btn btn-sm ${activeProposal.status === 'reject' ? 'btn-danger' : ''}`}
                        onClick={() => handleDecide(activeProposal, 'reject')}
                      >
                        <X size={12} /> {activeProposal.status === 'reject' ? L('Undo Keep', '撤销保留') : L('Keep Original', '保留原文')}
                      </button>
                      <button
                        className="btn btn-sm"
                        onClick={() => {
                          const ops = getEffectiveOps(activeProposal);
                          const nonDeleteOp = ops.find((o) => o.op !== 'delete' && o.new_text);
                          setEditDraft(nonDeleteOp?.new_text ?? activeSpanTexts.revised ?? activeSpanTexts.original);
                          setEditBaseVersion(payload?.state.project.version ?? null);
                          setEditingPid(activeProposal.id);
                        }}
                      >
                        <Edit3 size={12} /> {L('Custom Edit', '手改')}
                      </button>
                      {(activeProposal.custom_ops.length > 0 || activeProposal.status !== 'pending') && (
                        <button
                          className="btn btn-sm"
                          onClick={() => handleResetSuggestion(activeProposal)}
                          title={L('Rollback this single item to its original pending state', '单条回滚至未修改原态')}
                        >
                          <RotateCcw size={12} /> {L('Rollback Item', '单条回滚')}
                        </button>
                      )}
                      <button className="btn btn-sm" onClick={() => setRegenOpen((v) => !v)}>
                        <RefreshCw size={12} /> {L('Regenerate', '重写建议')}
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

  function renderRationaleOverview() {
    return (
      <div className="inspector-scroll">
        {/* Compact 2-Line Expandable Macro Summary so Proposal #1 is ALWAYS visible above the fold! */}
        {analysis && (
          <div className="macro-summary-compact">
            <button type="button" className="macro-summary-toggle" onClick={() => setMacroExpanded((v) => !v)}>
              <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                {L('Core Question: ', '核心科学问题：')}
                {analysis.narrative.core_scientific_question?.slice(0, 72) || '—'}
              </span>
              {macroExpanded ? <ChevronUp size={14} /> : <ChevronDown size={14} />}
            </button>

            {macroExpanded && (
              <div style={{ marginTop: 8, paddingTop: 8, borderTop: '1px solid var(--border)' }}>
                <div style={{ fontSize: 12.8, fontWeight: 600, color: 'var(--ink)', lineHeight: 1.5, marginBottom: 7 }}>
                  <MathText text={analysis.narrative.core_scientific_question || '—'} renderMath={true} />
                </div>
                {analysis.narrative.signature_analogy_or_paradox && (
                  <div className="hover-charm-line" style={{ marginBottom: 7 }}>
                    <div className="hover-kicker">{L('Core Mental Model / Paradox', '核心心智类比 / 反直觉张力')}</div>
                    <div className="hover-prose">
                      <MathText text={analysis.narrative.signature_analogy_or_paradox} renderMath={true} />
                    </div>
                  </div>
                )}
                {analysis.narrative.lunch_retell_three_sentences.length > 0 && (
                  <div style={{ fontSize: 11.8, color: 'var(--ink-secondary)', lineHeight: 1.55, marginTop: 5 }}>
                    <div className="diag-label">{L('3-Sentence Lunch Retell', '午饭三句话复述')}</div>
                    <ol style={{ margin: '2px 0 0', paddingLeft: 17 }}>
                      {analysis.narrative.lunch_retell_three_sentences.map((s, i) => (
                        <li key={i} style={{ marginBottom: 3 }}>
                          <MathText text={s} renderMath={true} />
                        </li>
                      ))}
                    </ol>
                  </div>
                )}
                {analysis.narrative.next_day_lab_question && (
                  <div style={{ fontSize: 11.8, color: 'var(--ink-secondary)', marginTop: 6 }}>
                    <b>{L('Next-Day Lab Question: ', '回实验室可追问：')}</b>
                    <MathText text={analysis.narrative.next_day_lab_question} renderMath={true} />
                  </div>
                )}
              </div>
            )}

            <div style={{ marginTop: 8, display: 'flex', gap: 5, flexWrap: 'wrap' }}>
              <button
                type="button"
                className={`btn btn-ink btn-sm ${copiedWhole ? 'is-copied' : ''}`}
                style={{ flex: 1, justifyContent: 'center' }}
                onClick={handleCopyWholePaperPrompt}
              >
                {copiedWhole ? <Check size={12} /> : <Copy size={12} />}
                <span>{copiedWhole ? L('Copied Full Brief', '已复制整篇指令') : L('Copy Full Brief', '复制整篇指令')}</span>
              </button>
              {proposals.some((p) => p.status === 'pending' && p.kind !== 'keep' && p.kind !== 'scientific_gap') && (
                <button type="button" className="btn btn-sm" onClick={handleBatchAcceptPass} title={L('Accept all PASS edits in one undoable step', '一键采纳所有通过守卫的修改')}>
                  <CheckCircle2 size={12} /> {L('Accept PASS', '全采纳 PASS')}
                </button>
              )}
            </div>
          </div>
        )}

        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 6 }}>
          <span className="diag-label" style={{ margin: 0 }}>
            {activeDimFilter === 'all'
              ? L(`All ${filteredProposals.length} Annotations`, `全部 ${filteredProposals.length} 处修改思路`)
              : L(`Filtered: ${filteredProposals.length} / ${proposals.length}`, `已筛选 ${filteredProposals.length} / ${proposals.length} 处`)}
          </span>
          {activeDimFilter !== 'all' && (
            <button type="button" className="quiet-btn" onClick={() => setActiveDimFilter('all')}>
              {L('Clear filter', '清除筛选')}
            </button>
          )}
        </div>

        {filteredProposals.map((p) => {
          const idx = proposalIndexMap.get(p.id) ?? 0;
          const meta = classifyProposal(p);
          const pg = p.source_anchors.find((a) => a.pdf_page)?.pdf_page;
          const isCopied = copiedItemPid === p.id;
          const editScore = payload?.per_edit_scores?.by_proposal_id?.[p.id];
          const semItem = payload?.analysis?.pipeline_trace?.semantic_audit_by_proposal?.[p.id];
          const channelTag =
            p.status === 'custom' && (editScore || semItem)
              ? L('Re-check', '待重核')
              : editScore
                ? editScore.scientific_fidelity_pass_all
                  ? `${payload?.per_edit_scores?.harness_count === 2 ? '2H' : '1H'} PASS`
                  : `${payload?.per_edit_scores?.harness_count === 2 ? '2H' : '1H'} BLOCK`
                : semItem?.verdict
                  ? semItem.verdict
                  : null;
          const channelOk = p.status !== 'custom' && (editScore ? editScore.scientific_fidelity_pass_all : semItem?.verdict === 'EQUIVALENT');
          return (
            <div
              key={`rat-${p.id}`}
              className={`rationale-card tone-${meta.tone} ${activeProposal?.id === p.id ? 'active' : ''}`}
            >
              <div className="rationale-card-head">
                <label
                  style={{ display: 'inline-flex', alignItems: 'center', gap: 5, cursor: 'pointer' }}
                  title={L('Select edits to refine or roll back as a group', '勾选多处以联合精修或整组回退')}
                  onClick={(e) => e.stopPropagation()}
                >
                  <input
                    type="checkbox"
                    checked={selectedRefineIds.has(p.id)}
                    onChange={() => toggleRefineSelect(p.id)}
                    style={{ margin: 0, cursor: 'pointer' }}
                  />
                  <span className={`dim-tag dim-tone-${meta.tone}`}>
                    <i className={`mini-dot dot-tone-${meta.tone}`} />
                    {getDimensionGlyph(meta, lang)}{String(idx).padStart(2, '0')} · {getDimensionShortLabel(meta, lang)}
                  </span>
                </label>
                {pg && <span className="pill bpl-mono">P{pg}</span>}
                {channelTag && (
                  <span className={`pill bpl-mono ${channelOk ? 'pill-ok' : 'pill-red'}`}>
                    {channelTag}
                  </span>
                )}
                {p.reading_status && p.reading_status !== 'unread' && (
                  <span className="pill">
                    {READING_STATUS_ITEMS.find((r) => r.key === p.reading_status)?.[isEn ? 'en' : 'zh']}
                  </span>
                )}
                <span className={`guard-dot dot-${p.guard_status}`} style={{ marginLeft: 'auto' }} title={`Guard: ${p.guard_status}`} />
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
                <span style={{ color: 'var(--ink-muted)' }}>{L('Issue: ', '问题：')}</span>
                <MathText text={safeSnippetSlice(p.why_hard_to_read, 100)} renderMath={true} />
              </div>
              <div className="rationale-card-row" style={{ color: 'var(--emerald)' }}>
                <span style={{ fontWeight: 600 }}>{L('After: ', '改后：')}</span>
                <MathText
                  text={safeSnippetSlice(p.what_changed_summary || p.how_revised, 112)}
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
                  <span>{isCopied ? L('Copied', '已复制') : L('Copy Prompt', '复制指令')}</span>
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
                  {L('Inspect', '定位细读')}
                </button>
              </div>
            </div>
          );
        })}
      </div>
    );
  }

  function renderOutlineTab() {
    return (
      <div className="inspector-scroll">
        <div className="diag-label">
          {L(`Section Outline (${sectionOutline.length} sections)`, `论文章节目录（共 ${sectionOutline.length} 节）`)}
        </div>
        {sectionOutline.length === 0 ? (
          <p className="diag-body">{L('No section headings parsed.', '未解析到独立章节标题。')}</p>
        ) : (
          <div className="toc-list">
            {sectionOutline.map((sec) => (
              <button
                key={sec.nodeId}
                type="button"
                className="toc-item"
                onClick={() => {
                  if (sec.proposalIds.length > 0) {
                    scrollToProposal(sec.proposalIds[0]);
                  } else {
                    jumpToNode(sec.nodeId);
                  }
                }}
              >
                <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{sec.title}</span>
                <span style={{ display: 'inline-flex', gap: 4, flexShrink: 0 }}>
                  {sec.page && <span className="pill bpl-mono">P{sec.page}</span>}
                  <span className={`pill bpl-mono ${sec.proposalIds.length > 0 ? 'pill-blue' : ''}`}>{sec.proposalIds.length}</span>
                </span>
              </button>
            ))}
          </div>
        )}
      </div>
    );
  }

  const nextTheme = (): ReadingTheme => (theme === 'paper' ? 'warm' : theme === 'warm' ? 'dark' : 'paper');

  return (
    <LatexMacroContext.Provider value={payload?.latex_macros ?? {}}>
      <div
        className="app-shell"
        onClick={() => {
          if (moreMenuOpen) setMoreMenuOpen(false);
          if (exportMenuOpen) setExportMenuOpen(false);
        }}
      >
        {/* Project navigation and responsive actions */}
        <header className="topbar">
          <div className="brand">
            <span>Paper Studio</span>
          </div>

          <select
            className="project-select"
            value={activeId || ''}
            onChange={(e) => setActiveId(e.target.value || null)}
            aria-label={L('Switch manuscript project', '切换论文项目')}
          >
            {projects.length === 0 && <option value="">{L('Select paper', '选择论文')}</option>}
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>

          <nav className="nav-inline" aria-label={L('Primary navigation', '主导航')}>
            <button className={`nav-link ${tab === 'workbench' ? 'active' : ''}`} onClick={() => setTab('workbench')}>
              {L('Workbench', '精读')} <span className="nav-count">{proposals.length}</span>
            </button>
            <button className={`nav-link ${tab === 'overview' ? 'active' : ''}`} onClick={() => setTab('overview')}>
              {L('Curiosity', '科学魅力')}
            </button>
            <button className={`nav-link ${tab === 'claims' ? 'active' : ''}`} onClick={() => setTab('claims')}>
              {L('Guard', '主张守卫')} <span className="nav-count">{claims.length}</span>
            </button>
            <button className={`nav-link ${tab === 'citations' ? 'active' : ''}`} onClick={() => setTab('citations')}>
              {L('Citations', '引用核查')}
              {citationAudit &&
                citationAudit.suspect_hallucination_count + citationAudit.mismatch_count + citationAudit.undefined_keys.length > 0 && (
                  <span className="nav-count" style={{ color: 'var(--crimson)', fontWeight: 700 }}>
                    {citationAudit.suspect_hallucination_count + citationAudit.mismatch_count + citationAudit.undefined_keys.length}
                  </span>
                )}
            </button>
            <button className={`nav-link ${tab === 'corpus' ? 'active' : ''}`} onClick={() => setTab('corpus')}>
              {L('Exemplars', '范例库')}
            </button>
            <button className={`nav-link ${tab === 'blind' ? 'active' : ''}`} onClick={() => setTab('blind')}>
              {L('Blind Lab', '盲读')}
            </button>
          </nav>

          <div className="spacer" />

          {/* Hidden File Inputs */}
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
          <input
            ref={syncSourceInputRef}
            type="file"
            accept=".tex,.md,.txt,.bib,.tikz,.csv,.pdf,.png,.jpg,.jpeg,.eps,.svg,.webp"
            style={{ display: 'none' }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleSyncSourceFile(f);
              e.target.value = '';
            }}
          />
          <input
            ref={importPlanInputRef}
            type="file"
            accept=".json"
            style={{ display: 'none' }}
            onChange={(e) => {
              const f = e.target.files?.[0];
              if (f) handleImportApprovalJson(f);
              e.target.value = '';
            }}
          />

          <div className="topbar-actions">
            {/* Compact Search, Theme & EN/中文 Toggle */}
            <div className="lang-theme-pills">
              {activeId && (
                <button
                  type="button"
                  className={`quiet-icon-btn ${searchOpen ? 'btn-soft-active' : ''}`}
                  title={L('Search manuscript & annotations (Ctrl+F)', '全文与批注搜索 (Ctrl+F)')}
                  onClick={() => {
                    setSearchOpen((v) => !v);
                    window.setTimeout(() => searchInputRef.current?.focus(), 30);
                  }}
                >
                  <Search size={14} />
                </button>
              )}
              <button
                type="button"
                className="quiet-icon-btn"
                title={L(`Theme: ${theme} (click to cycle Paper / Warm / Dark)`, `切换阅读主题（当前：${theme}）`)}
                onClick={() => setTheme(nextTheme())}
              >
                {theme === 'dark' ? <Moon size={14} /> : <Sun size={14} />}
              </button>
              <button
                type="button"
                className="lang-toggle-btn"
                onClick={() => setLang(isEn ? 'zh' : 'en')}
                title={L('Switch UI language (EN / 中文)', '切换界面语言（EN / 中文）')}
              >
                {isEn ? 'EN / 中' : '中 / EN'}
              </button>
            </div>

            <button className="btn btn-ghost btn-sm" onClick={() => setShowImport(true)}>
              <FolderOpen size={13} /> {L('Import', '导入')}
            </button>

            {activeId && !hasPdfPages && (
              <button
                className="btn btn-ghost btn-sm"
                disabled={attachingPdf}
                onClick={() => quickPdfInputRef.current?.click()}
              >
                <FileUp size={13} /> {attachingPdf ? L('Attaching…', '绑定中…') : L('PDF', '绑定 PDF')}
              </button>
            )}

            <button className="btn btn-ghost btn-sm" disabled={!activeId || analyzing} onClick={() => setShowAnalyze(true)}>
              <RefreshCw size={13} className={analyzing ? 'spin-icon' : ''} /> {analyzing ? L('Running…', '分析中…') : L('Analyze', '分析')}
            </button>

            {activeId && payload && (
              <>
                <div className="more-menu-wrap" onClick={(e) => e.stopPropagation()}>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => {
                      setExportMenuOpen((v) => !v);
                      setMoreMenuOpen(false);
                    }}
                  >
                    <Download size={13} />
                    <span>{L('Bundles', '审阅包')}</span>
                  </button>
                  {exportMenuOpen && (
                    <div className="more-dropdown" style={{ width: 288 }}>
                      <div className="field" style={{ margin: '6px 10px' }}>
                        <label htmlFor="bundle-privacy">{L('Download privacy', '下载隐私模式')}</label>
                        <select id="bundle-privacy" value={downloadMode} onChange={(e) => setDownloadMode(e.target.value === 'private_audit' ? 'private_audit' : 'anonymous')}>
                          <option value="anonymous">{L('Anonymous', '匿名分享')}</option>
                          <option value="private_audit">{L('Private audit', '私有审计')}</option>
                        </select>
                        {downloadMode === 'private_audit' && (
                          <div role="alert" className="disclosure-box">{L('Private files may identify authors and reveal deleted text. Keep them local.', '私有文件可能包含作者身份与已删除内容，请仅在本地使用。')}</div>
                        )}
                      </div>
                      <div className="more-section-label">{L('Gate 1 · Pre-Edit Diagnosis Approval', 'Gate 1 · 修改前问题清单审批')}</div>
                      <button
                        className="more-item"
                        onClick={() => {
                          setExportMenuOpen(false);
                          setApprovalDraftIssues(payload?.diagnosis_plan?.issues ?? []);
                          setShowApprovalModal(true);
                        }}
                      >
                        <ClipboardCheck size={13} /> {L('Open Gate 1 Approval Checklist', '打开问题审批清单 (Gate 1)')}
                      </button>
                      <button
                        type="button"
                        className="more-item"
                        onClick={() => handleReviewDownload('diagnosis-bundle.zip')}
                      >
                        <Download size={13} /> {L('Diagnosis Approval Bundle (.zip)', '问题审批包 (.zip)')}
                      </button>
                      <div className="more-divider" />
                      <div className="more-section-label">{L('Gate 2/3 · Review files', 'Gate 2/3 · 审阅文件')}</div>
                      <button
                        type="button"
                        className="more-item"
                        onClick={() => handleReviewDownload('review-bundle.zip')}
                      >
                        <Download size={13} /> {downloadMode === 'anonymous' ? L('Anonymous review bundle (.zip)', '匿名审阅包 (.zip)') : L('Private review bundle (.zip)', '私有审阅包 (.zip)')}
                      </button>
                      <button
                        type="button"
                        className="more-item"
                        onClick={() => handleReviewDownload('review-brief.md')}
                      >
                        <FileText size={13} /> {L('Single-File Markdown Brief (.md)', '单文件 Markdown 审阅稿 (.md)')}
                      </button>
                      <a
                        href={reviewDownloadUrl(activeId, 'report.html', lang, compileMode, downloadMode)}
                        target="_blank"
                        rel="noreferrer"
                        className="more-item"
                        style={{ textDecoration: 'none' }}
                        onClick={() => setExportMenuOpen(false)}
                      >
                        <BookOpen size={13} /> {L('Offline HTML Report ↗', '离线 HTML 审阅报告 ↗')}
                      </a>
                      <div className="more-divider" />
                      <button
                        className="more-item"
                        onClick={() => {
                          setExportMenuOpen(false);
                          openExportModal();
                        }}
                      >
                        <FolderOpen size={13} /> {L('Lossless Export to Local Directory…', '无损导出 LaTeX 源码到本地目录…')}
                      </button>
                    </div>
                  )}
                </div>

                {selectedRefineIds.size > 0 ? (
                  <div style={{ display: 'inline-flex', alignItems: 'center', gap: 3 }}>
                    <button
                      type="button"
                      className={`btn btn-sm ${copiedMulti ? 'btn-ok' : 'btn-ink'}`}
                      style={{ background: copiedMulti ? undefined : 'var(--emerald)', borderColor: 'var(--emerald)', color: '#fff' }}
                      onClick={handleCopyMultiRefinePrompt}
                    >
                      {copiedMulti ? <Check size={13} /> : <Copy size={13} />}
                      <span>
                        {copiedMulti
                          ? L('Copied Multi', '已复制多选')
                          : L(`Refine ${selectedRefineIds.size}`, `精修已选 ${selectedRefineIds.size} 处`)}
                      </span>
                    </button>
                    <button
                      type="button"
                      className="btn btn-sm"
                      disabled={rollingBack || !payload}
                      onClick={() => previewRollback('group')}
                    >
                      <RotateCcw size={13} /> {L('Roll back group…', '整组回退…')}
                    </button>
                    <button
                      type="button"
                      className="btn btn-ghost btn-sm"
                      style={{ padding: '0 4px' }}
                      title={L('Clear selection', '清空多选')}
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
                  >
                    {copiedWhole ? <Check size={13} /> : <Copy size={13} />}
                    <span>{copiedWhole ? L('Copied', '已复制') : L('Copy Agent', '复制指令')}</span>
                  </button>
                )}
              </>
            )}

            <div className="more-menu-wrap" onClick={(e) => e.stopPropagation()}>
              <button
                type="button"
                className="quiet-icon-btn"
                title={L('Views, Scoring, Sync & History', '更多视图、独立打分、源码同步与历史')}
                onClick={() => {
                  setMoreMenuOpen((v) => !v);
                  setExportMenuOpen(false);
                }}
              >
                <MoreHorizontal size={16} />
              </button>
              {moreMenuOpen && (
                <div className="more-dropdown">
                  <div className="more-section-label">{L('Reading Layouts', '阅读视图')}</div>
                  <button
                    className={`more-item ${layoutMode === 'dual_pdf' ? 'is-active' : ''}`}
                    disabled={!hasPdfPages}
                    onClick={() => {
                      setTab('workbench');
                      setLayoutMode('dual_pdf');
                      setMoreMenuOpen(false);
                    }}
                  >
                    <BookOpen size={13} /> {L('1:1 Dual-PDF Spread', '1:1 双 PDF 对照')}
                  </button>
                  <button
                    className={`more-item ${layoutMode === 'pdf' ? 'is-active' : ''}`}
                    disabled={!hasPdfPages}
                    onClick={() => {
                      setTab('workbench');
                      setLayoutMode('pdf');
                      setMoreMenuOpen(false);
                    }}
                  >
                    <FileText size={13} /> {L('Margin Proof PDF', '单页页边批注')}
                  </button>
                  <button
                    className={`more-item ${layoutMode === 'split' ? 'is-active' : ''}`}
                    onClick={() => {
                      setTab('workbench');
                      setLayoutMode('split');
                      setMoreMenuOpen(false);
                    }}
                  >
                    <Columns size={13} /> {L('Typeset 3-Pane Split', '源码排版三栏对照')}
                  </button>
                  <div className="more-divider" />
                  <div className="more-section-label">{L('Closed-Loop Actions', '闭环工具')}</div>
                  <button
                    className="more-item"
                    disabled={!activeId || scoringEdits || proposals.length === 0}
                    onClick={() => {
                      setMoreMenuOpen(false);
                      handleScoreEdits();
                    }}
                  >
                    <Sparkles size={13} /> {scoringEdits ? L('Scoring…', '打分中…') : L('Run Gate 3 Per-Edit Scoring', '运行 Gate 3 独立逐条打分')}
                  </button>
                  <button
                    className="more-item"
                    disabled={!activeId || syncingSource}
                    onClick={() => {
                      setMoreMenuOpen(false);
                      syncSourceInputRef.current?.click();
                    }}
                  >
                    <Upload size={13} /> {syncingSource ? L('Syncing…', '同步中…') : L('Sync source or figure', '同步源码或配图')}
                  </button>
                  <button
                    className="more-item"
                    disabled={!activeId || proposals.length === 0}
                    onClick={() => {
                      setMoreMenuOpen(false);
                      handleBatchAcceptPass();
                    }}
                  >
                    <CheckCircle2 size={13} /> {L('Batch Accept All PASS Edits', '一键采纳全部通过守卫的修改')}
                  </button>
                  <button
                    className="more-item"
                    disabled={!activeId}
                    onClick={() => {
                      setMoreMenuOpen(false);
                      openExportModal();
                    }}
                  >
                    <Download size={13} /> {L('Verify & Export Source…', '核验并导出无损源码…')}
                  </button>
                  <button
                    className="more-item"
                    disabled={!payload || rollingBack}
                    onClick={() => {
                      setMoreMenuOpen(false);
                      previewRollback('tree');
                    }}
                  >
                    <RotateCcw size={13} /> {rollingBack ? L('Rolling back…', '全树回退中…') : L('Preview full rollback and file hashes…', '预览全量回退与文件哈希…')}
                  </button>
                  <div className="more-divider" />
                  <div className="more-section-label">{L('History', '历史记录')}</div>
                  <button
                    className="more-item"
                    disabled={!payload?.state.can_undo}
                    onClick={async () => {
                      if (!activeId) return;
                      setMoreMenuOpen(false);
                      try {
                        await api.undo(activeId);
                        await refreshActive(activeId);
                        notify(L('Undid last change.', '已撤销上一步'));
                      } catch (e: unknown) {
                        notify((e as Error).message, true);
                      }
                    }}
                  >
                    <Undo2 size={13} /> {L('Undo (Ctrl+Z)', '撤销 (Ctrl+Z)')}
                  </button>
                  <button
                    className="more-item"
                    disabled={!payload?.state.can_redo}
                    onClick={async () => {
                      if (!activeId) return;
                      setMoreMenuOpen(false);
                      try {
                        await api.redo(activeId);
                        await refreshActive(activeId);
                        notify(L('Redid change.', '已重做'));
                      } catch (e: unknown) {
                        notify((e as Error).message, true);
                      }
                    }}
                  >
                    <Redo2 size={13} /> {L('Redo (Ctrl+Y)', '重做 (Ctrl+Y)')}
                  </button>
                  <button
                    className="more-item"
                    disabled={!activeId}
                    onClick={async () => {
                      if (!activeId) return;
                      setMoreMenuOpen(false);
                      if (!window.confirm(L('Reset all decisions back to original manuscript? (Undoable)', '确认重置本地全部标记并回到原稿吗？（可通过撤销恢复）'))) return;
                      try {
                        await api.restore(activeId);
                        await refreshActive(activeId);
                        notify(L('Restored to original state.', '已恢复至原稿状态'));
                      } catch (e: unknown) {
                        notify((e as Error).message, true);
                      }
                    }}
                  >
                    <RotateCcw size={13} /> {L('Restore Original', '恢复原稿状态')}
                  </button>
                </div>
              )}
            </div>
          </div>
        </header>

        {resumeNotice && resumeNotice.projectId === activeId && (
          <div className="progress-strip" role="alert" style={{ color: 'var(--warn)', background: 'var(--warn-bg)' }}>
            <AlertTriangle size={15} style={{ flexShrink: 0 }} />
            <span style={{ flex: 1, overflowWrap: 'anywhere' }}>
              {L(
                resumeNotice.warning || 'The selected manuscript differs from the saved source. Paper Studio reopened the existing project without importing the selected file. Upload the manuscript to import it separately.',
                '所选稿件与已保存的原稿不同。已恢复现有项目，未导入所选文件。如需单独导入，请选择「上传文件 / 多文件 ZIP」。',
              )}{' '}
              {L('Saved', '已保存')} <code title={resumeNotice.existing}>{resumeNotice.existing.slice(0, 12)}</code>
              {' · '}{L('Selected', '所选文件')} <code title={resumeNotice.incoming}>{resumeNotice.incoming.slice(0, 12)}</code>
            </span>
            <button
              type="button"
              className="quiet-icon-btn"
              aria-label={L('Dismiss notice', '关闭提示')}
              onClick={() => setResumeNotice(null)}
            >
              <X size={14} />
            </button>
          </div>
        )}

        {/* In-App Full-Text Search Bar */}
        {searchOpen && activeId && (
          <div className="global-search-bar">
            <Search size={14} style={{ color: 'var(--ink-muted)' }} />
            <input
              ref={searchInputRef}
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={L('Search annotations, theorems, or manuscript text…', '搜索批注标题、诊断原因或论文正文…')}
            />
            <span className="bpl-muted bpl-mono">{searchResults.length} {L('hits', '处')}</span>
            <div className="global-search-hits">
              {searchResults.slice(0, 6).map((hit, hi) => (
                <button
                  key={`${hit.kind}-${hit.id}-${hi}`}
                  type="button"
                  className="filter-pill"
                  onClick={() => {
                    if (hit.kind === 'proposal') {
                      scrollToProposal(hit.id);
                      setDrawerOpen(true);
                      setDrawerTab('detail');
                    } else {
                      jumpToNode(hit.id);
                    }
                  }}
                >
                  {hit.label.slice(0, 32)}
                </button>
              ))}
            </div>
            <button type="button" className="quiet-icon-btn" onClick={() => setSearchOpen(false)} aria-label="Close search">
              <X size={14} />
            </button>
          </div>
        )}

        {/* Live SSE Progress Strip */}
        {analyzeProgress && (
          <div className="progress-strip">
            <RefreshCw size={13} className="spin-icon" />
            <span>{analyzeProgress.msg}</span>
            <div className="progress-track">
              <div className="progress-fill" style={{ width: `${analyzeProgress.pct}%` }} />
            </div>
            <strong className="bpl-mono">{analyzeProgress.pct}%</strong>
          </div>
        )}

        {!analyzing && status && status !== 'complete' && (
          <div className="progress-strip" role="alert" style={{ color: 'var(--warn)', background: 'var(--warn-bg)', flexWrap: 'wrap' }}>
            <AlertTriangle size={14} />
            <strong>{status}</strong>
            <span>{analysisWarning(status, isEn)}</span>
            {!!analysis?.truncated_stages?.length && <span>{L('Truncated stages', '截断阶段')} · {analysis.truncated_stages.join(', ')}</span>}
            {analysis?.uncovered_units && (
              <span>{L('Submitted', '已提交')} {analysis.submitted_units?.length ?? '—'} · {L('Evaluated', '已评估')} {analysis.evaluated_units?.length ?? '—'} · {L('Uncovered', '未覆盖')} {analysis.uncovered_units.length}</span>
            )}
          </div>
        )}

        {/* Empty Hero */}
        {(!activeId || !payload) && tab !== 'corpus' && (
          <div className="empty-hero">
            <div className="empty-hero-card">
              <h1>Paper Studio</h1>
              <p>
                {L(
                  'Import a LaTeX, Markdown, or PDF manuscript to inspect whole-paper epistemic elevation, side-by-side 1:1 PDF overlays, Scientific Claim Guard verification, and lossless source export.',
                  '导入论文源码（LaTeX / Markdown）或编译版 PDF，在 1:1 真实双栏页面上直观查看全文好奇心架构、科学守卫核验与无损源码回写。',
                )}
              </p>
              <div style={{ display: 'flex', gap: 10, justifyContent: 'center', flexWrap: 'wrap' }}>
                <button className="btn btn-ink" onClick={() => setShowImport(true)}>
                  <Upload size={14} /> {L('Import Manuscript', '导入论文')}
                </button>
                <button className="btn" onClick={() => setTab('corpus')}>
                  <BookOpen size={14} /> {L('Browse 194-Paper Exemplar Library', '浏览 194 篇精选范例库')}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* TAB 1: WORKBENCH — Mode 0: TRUE 1:1 SIDE-BY-SIDE DUAL PDF BOOK STUDIO */}
        {activeId && payload && merged && tab === 'workbench' && layoutMode === 'dual_pdf' && hasPdfPages && (
          <main className="workbench-dual-wrap">
            <DualPdfCompareStudio
              beforePages={payload.pdf_renders.before}
              afterPages={payload.pdf_renders.after}
              beforeFileRole={
                payload.state.project.format === 'pdf_compare'
                  ? L('Original PDF (Read-Only)', '原稿 PDF（只读基准）')
                  : L('Original Source PDF', '原稿编译 PDF')
              }
              beforeSha256={payload.pdf_digests?.before ?? null}
              afterFileRole={
                isComparison
                  ? L('Comparison Reference PDF (Read-Only)', '对照参考 PDF（只读·与根编辑隔离）')
                  : payload.pdf_digests?.after_role === 'compiled_accepted'
                    ? L('Compiled Approved PDF', '已采纳编译 PDF')
                    : payload.pdf_digests?.after_role === 'compiled_preview'
                      ? L('Compiled Preview PDF', '候选预览编译 PDF')
                      : compileMode === 'accepted'
                        ? L('Compiled Approved PDF', '已采纳编译 PDF')
                        : L('Compiled Preview PDF', '候选预览编译 PDF')
              }
              afterSha256={payload.pdf_digests?.after ?? null}
              proposals={statusFilteredProposals}
              projectProposals={proposals}
              activeProposalId={activeProposal?.id ?? null}
              proposalIndexMap={proposalIndexMap}
              nodeMap={nodeMap}
              exemplars={payload.exemplars}
              semanticAuditByPid={semanticAuditByPid}
              perEditScoresByPid={payload.per_edit_scores?.by_proposal_id}
              revisedPdfStale={revisedPdfStale}
              renderedProposalIds={renderedProposalIds}
              renderedCompileMode={renderedCompileMode}
              activeDimFilter={activeDimFilter}
              onChangeDimFilter={setActiveDimFilter}
              jumpTargetPage={jumpTargetPage}
              onVisiblePageChange={(left, right) => {
                visiblePagesRef.current = { left, right };
              }}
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
              onDecideProposal={(pid, dec) => {
                const target = proposals.find((x) => x.id === pid);
                if (target) handleDecide(target, dec);
              }}
              onRollbackProposal={(pid) => {
                const target = proposals.find((x) => x.id === pid);
                if (target) handleResetSuggestion(target);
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
              <>
                <div
                  className={`drawer-resize-handle ${isResizingDrawer ? 'is-dragging' : ''}`}
                  onMouseDown={() => setIsResizingDrawer(true)}
                  title={L('Drag to resize panel', '拖动调整侧栏宽度')}
                />
                <aside className="dual-drawer" style={{ width: drawerWidth }}>
                  <div className="drawer-subtabs">
                    <button
                      className={`drawer-subtab ${drawerTab === 'rationale' ? 'active' : ''}`}
                      onClick={() => setDrawerTab('rationale')}
                    >
                      {L(`Rationale (${filteredProposals.length})`, `修改思路 (${filteredProposals.length})`)}
                    </button>
                    <button
                      className={`drawer-subtab ${drawerTab === 'detail' ? 'active' : ''}`}
                      onClick={() => setDrawerTab('detail')}
                    >
                      {L('Inspector', '当前精读')}
                    </button>
                    <button
                      className={`drawer-subtab ${drawerTab === 'outline' ? 'active' : ''}`}
                      onClick={() => setDrawerTab('outline')}
                    >
                      <List size={12} style={{ verticalAlign: -2, marginRight: 3 }} />
                      {L('Outline', '目录')}
                    </button>
                  </div>
                  {drawerTab === 'rationale'
                    ? renderRationaleOverview()
                    : drawerTab === 'outline'
                      ? renderOutlineTab()
                      : renderInspectorContent()}
                </aside>
              </>
            )}
          </main>
        )}

        {/* TAB 1: WORKBENCH — Mode A: Original PDF + Margin Callouts */}
        {activeId && payload && merged && tab === 'workbench' && layoutMode === 'pdf' && hasPdfPages && (
          <main className="workbench-pdf">
            <PdfProofCanvas
              pages={payload.pdf_renders.before}
              proposals={filteredProposals}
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
                  {payload.state.project.format === 'latex' && hasCompiler
                    ? L(
                        'Typeset view active. A local LaTeX compiler is available — click to compile 1:1 Original + Revised PDFs!',
                        '当前为洁净排版视图。本机已检测到 LaTeX 编译器，一键即可 1:1 编译左右对照原版与新版 PDF！',
                      )
                    : L(
                        'Typeset view active. Upload a compiled PDF to enable 1:1 page overlays.',
                        '当前为洁净排版视图。上传编译版原版 PDF 即可开启 1:1 页面圈注对照。',
                      )}
                </span>
                <div style={{ display: 'flex', gap: 8 }}>
                  {payload.state.project.format === 'latex' && hasCompiler && (
                    <button
                      className="btn btn-sm btn-primary"
                      disabled={compilingPdf}
                      onClick={() => handleCompilePdf(compileMode)}
                    >
                      <RefreshCw size={13} className={compilingPdf ? 'spin-icon' : ''} />
                      {compilingPdf ? L('Compiling…', '编译中…') : L('Compile 1:1 Dual PDF', '一键编译 1:1 双 PDF')}
                    </button>
                  )}
                  <button className="btn btn-sm" disabled={attachingPdf} onClick={() => quickPdfInputRef.current?.click()}>
                    <FileUp size={13} /> {attachingPdf ? L('Attaching…', '绑定中…') : L('Upload Original PDF', '上传原版 PDF')}
                  </button>
                </div>
              </div>
            )}
            <main className="workbench-split">
              <section className="pane">
                <div className="pane-header">
                  <span className="pane-title">{L('Original', '原始论文')}</span>
                  <span className="pill">{payload.state.project.format.toUpperCase()}</span>
                  <div className="spacer" />
                  <button className="btn btn-sm" onClick={() => setShowPreamble((v) => !v)}>
                    {showPreamble ? L('Hide Preamble', '隐藏导言') : L('Preamble', '导言')}
                  </button>
                  <button className="btn btn-sm" onClick={() => setRenderMath((v) => !v)}>
                    <FileCode2 size={13} /> {renderMath ? L('Source', '看源码') : L('Typeset', '洁净排版')}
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

              <section className="pane">{renderInspectorContent()}</section>

              <section className="pane">
                <div className="pane-header">
                  <span className="pane-title">{L('Revised', '优化后论文')}</span>
                  <div className="spacer" />
                  <button
                    className={`btn btn-sm ${rightMode === 'preview' ? 'btn-soft-active' : ''}`}
                    onClick={() => setRightMode(rightMode === 'preview' ? 'accepted' : 'preview')}
                  >
                    {rightMode === 'preview' ? L('Preview All', '预览含待确认') : L('Accepted Only', '仅看已采纳')}
                  </button>
                  <button className={`btn btn-sm ${showDiff ? 'btn-soft-active' : ''}`} onClick={() => setShowDiff((v) => !v)}>
                    {showDiff ? L('Inline Diff: On', '行内对照: 开') : L('Clean Read', '干净阅读')}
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

        {/* TAB 2: Claim Ledger & Whole-Manuscript Guard */}
        {activeId && payload && tab === 'claims' && (
          <main className="page-scroll">
            <div className="card" style={{ marginBottom: 16 }}>
              <div className="card-header">
                <ShieldCheck size={18} />
                <strong>{L('Whole-Manuscript Deterministic Scientific Claim Guard', '整稿合并后确定性科学守卫报告')}</strong>
                <span
                  className={`pill ${
                    validation?.status === 'BLOCK' ? 'pill-red' : validation?.status === 'WARN' ? 'pill-warn' : 'pill-ok'
                  }`}
                >
                  {validation?.status ?? '—'}
                </span>
                <div className="spacer" />
                <button
                  className="btn btn-sm"
                  onClick={async () => {
                    try {
                      await api.validate(activeId, rightMode);
                      await refreshActive(activeId);
                      notify(L('Scientific Claim Guard refreshed.', '整稿科学守卫已刷新'));
                    } catch (e: unknown) {
                      notify((e as Error).message, true);
                    }
                  }}
                >
                  <RefreshCw size={13} /> {L('Re-Verify Merged Draft', '重新校验合并稿')}
                </button>
              </div>
              {validation?.checks?.length ? (
                <div className="table-scroll-x">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th style={{ width: 80 }}>{L('Status', '级别')}</th>
                        <th style={{ width: 220 }}>{L('Check', '核验项目')}</th>
                        <th>{L('Explanation & Token Diff', '透明核验说明与词元比对')}</th>
                        <th style={{ width: 100 }}>{L('Locate', '定位')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {validation.checks.map((c, idx) => {
                        const desc = describeGuardCheck(c.code, c.message, c.details, lang);
                        return (
                          <tr key={idx}>
                            <td>
                              <span className={`pill ${c.status === 'BLOCK' ? 'pill-red' : c.status === 'WARN' ? 'pill-warn' : 'pill-ok'}`}>
                                {c.status}
                              </span>
                            </td>
                            <td>
                              <b>{desc.title}</b>
                              <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}><code>{c.code}</code></div>
                            </td>
                            <td>
                              <div>{desc.explain}</div>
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
                            <td>
                              {c.proposal_id ? (
                                <button
                                  type="button"
                                  className="btn btn-sm"
                                  onClick={() => {
                                    scrollToProposal(c.proposal_id!);
                                    setDrawerOpen(true);
                                    setDrawerTab('detail');
                                  }}
                                >
                                  <ArrowUpRight size={12} /> {L('Jump', '定位')}
                                </button>
                              ) : c.anchor?.node_id ? (
                                <button type="button" className="btn btn-sm" onClick={() => jumpToNode(c.anchor!.node_id!)}>
                                  <ArrowUpRight size={12} /> {L('Node', '定位')}
                                </button>
                              ) : (
                                '—'
                              )}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <p className="diag-body">
                  {L('No structural breaks or unresolved high-risk scientific drift detected.', '当前合并稿未发现硬性损坏或未解决的高风险科学漂移。')}
                </p>
              )}
            </div>

            <div className="card">
              <h3 style={{ marginTop: 0 }}>{L(`Scientific Claim Ledger (${claims.length})`, `科学主张账本 (${claims.length} 条)`)}</h3>
              {claims.length === 0 ? (
                <p className="diag-body">{L('Run analysis to extract claims, metrics, units, and boundaries.', '运行分析后将自动抽取每条科学主张、关系数值与不可丢失边界。')}</p>
              ) : (
                <div className="table-scroll-x">
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th style={{ width: 56 }}>ID</th>
                        <th>{L('Claim & Must-Preserve Boundary', '科学主张与必须保留边界')}</th>
                        <th>{L('Structured Relations', '结构化关系')}</th>
                        <th style={{ width: 92 }}>{L('Locate', '定位')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {claims.map((c, i) => (
                        <tr key={c.id}>
                          <td className="bpl-mono"><b>C{String(i + 1).padStart(2, '0')}</b></td>
                          <td><MathText text={c.text} renderMath={true} /></td>
                          <td>
                            {c.relations.length
                              ? c.relations.map((r, ri) => (
                                  <div key={ri} style={{ marginBottom: 4 }}>
                                    <b>{r.subject || 'Subject'}</b> {r.metric} = <code>{r.value} {r.unit}</code>{' '}
                                    {r.direction && `(${r.direction})`} {r.baseline && `vs ${r.baseline}`} {r.condition && `[${r.condition}]`}
                                  </div>
                                ))
                              : '—'}
                          </td>
                          <td>
                            {c.anchors[0]?.node_id ? (
                              <button type="button" className="btn btn-sm" onClick={() => jumpToNode(c.anchors[0].node_id!)}>
                                <ArrowUpRight size={12} /> {L('Locate', '定位')}
                              </button>
                            ) : (
                              '—'
                            )}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </main>
        )}

        {/* TAB 2B: Anti-Hallucination Citation Verification */}
        {activeId && payload && tab === 'citations' && (
          <main className="page-scroll">
            <div className="card" style={{ marginBottom: 16 }}>
              <div className="card-header">
                <strong>{L('Anti-Hallucination Bibliography Verification (Local BibTeX + CrossRef / OpenAlex / arXiv)', '防幻觉参考文献核查（本地 BibTeX + CrossRef / OpenAlex / arXiv 权威反查）')}</strong>
                <div className="spacer" />
                <button className="btn btn-sm" disabled={verifyingCitations} onClick={() => handleVerifyCitations(false)}>
                  <RefreshCw size={12} className={verifyingCitations ? 'spin-icon' : ''} /> {L('Local Check', '本地体检')}
                </button>
                <button className="btn btn-ink btn-sm" disabled={verifyingCitations} onClick={() => handleVerifyCitations(true)}>
                  <Search size={12} /> {verifyingCitations ? L('Verifying Online…', '正在联网反查…') : L('Verify All Online', '联网反查全部引用')}
                </button>
                {citationAudit && (
                  <button className="btn btn-sm" onClick={handleCopyCitationFixPrompt}>
                    <Copy size={12} /> {L('Copy Fix Prompt', '复制引用修复指令')}
                  </button>
                )}
              </div>

              {citationAudit ? (
                <>
                  <div className="grid-6" style={{ marginTop: 10 }}>
                    {[
                      [L('BibTeX Entries', 'BibTeX 条目总数'), citationAudit.total_bib_entries, ''],
                      [L('Cited in Body', '正文引用文献数'), citationAudit.total_cited_keys, ''],
                      [L('Verified Online', '权威库已核实'), citationAudit.verified_count, 'var(--emerald)'],
                      [L('Metadata Mismatches', '字段偏差'), citationAudit.mismatch_count, citationAudit.mismatch_count > 0 ? 'var(--warn)' : ''],
                      [L('Suspect Hallucinations', '高度疑似幻觉'), citationAudit.suspect_hallucination_count, citationAudit.suspect_hallucination_count > 0 ? 'var(--crimson)' : ''],
                      [L('Undefined Keys', '未定义引用键'), citationAudit.undefined_keys.length, citationAudit.undefined_keys.length > 0 ? 'var(--crimson)' : ''],
                    ].map(([lbl, val, col]) => (
                      <div key={String(lbl)} className="metric-tile">
                        <small>{String(lbl)}</small>
                        <strong style={col ? { color: String(col) } : undefined}>{String(val)}</strong>
                      </div>
                    ))}
                  </div>

                  <div className="filter-row" style={{ marginBottom: 10 }}>
                    {(
                      [
                        ['all', `${L('All', '全部')} (${citationAudit.entries.length})`],
                        [
                          'flagged',
                          `${L('Flagged', '存在风险 / 待修')} (${citationAudit.entries.filter((e) => (e.verification_status !== 'VERIFIED' && e.verification_status !== 'UNVERIFIED_OFFLINE') || e.local_issues.length > 0).length})`,
                        ],
                        ['verified', `${L('Verified', '已权威核实')} (${citationAudit.verified_count})`],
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
                  </div>

                  <div className="table-scroll-x">
                    <table className="data-table">
                      <thead>
                        <tr>
                          <th style={{ width: 130 }}>{L('Key & Count', '引用键 & 次数')}</th>
                          <th style={{ width: 140 }}>{L('Status', '核查结论')}</th>
                          <th>{L('BibTeX Record', 'BibTeX 原记录')}</th>
                          <th>{L('Registry Match & Notes', '权威库比对与差异说明')}</th>
                          <th style={{ width: 88 }}>{L('Locate', '定位')}</th>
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
                                e.verification_status === 'NO_CONFIDENT_MATCH' ||
                                e.local_issues.length > 0
                              );
                            }
                            return true;
                          })
                          .map((e) => {
                            const localIssues = (isEn && e.local_issues_en?.length ? e.local_issues_en : e.local_issues).map((x) =>
                              localizeCitationNote(x, isEn),
                            );
                            const mismatches = (isEn && e.mismatches_en?.length ? e.mismatches_en : e.mismatches).map((x) =>
                              localizeCitationNote(x, isEn),
                            );
                            const expl = isEn && e.explanation_en ? e.explanation_en : e.explanation;
                            const citedNode =
                              e.cited_node_ids?.[0] ??
                              payload.state.nodes.find((n) => n.text.includes(e.key))?.id ??
                              null;
                            return (
                              <tr key={e.key}>
                                <td>
                                  <code>{e.key}</code>
                                  <div style={{ fontSize: 11, color: 'var(--ink-muted)' }}>
                                    {e.cited_in_body ? L(`Cited ${e.cite_count}×`, `正文引用 ${e.cite_count} 次`) : L('Unused', '未在正文引用')}
                                  </div>
                                </td>
                                <td>
                                  <span
                                    className={`pill ${
                                      e.verification_status === 'VERIFIED'
                                        ? 'pill-ok'
                                        : e.verification_status === 'SUSPECT_HALLUCINATION' || e.verification_status === 'UNDEFINED_KEY'
                                          ? 'pill-red'
                                          : e.verification_status === 'METADATA_MISMATCH' || e.verification_status === 'NO_CONFIDENT_MATCH'
                                            ? 'pill-warn'
                                            : ''
                                    }`}
                                  >
                                    {e.verification_status}
                                  </span>
                                </td>
                                <td>
                                  <div style={{ fontWeight: 600 }}>
                                    {decodeBibtexLatex(e.raw_title) || L('(missing title)', '（无标题记录）')}
                                  </div>
                                  <div style={{ fontSize: 11.5, color: 'var(--ink-muted)' }}>
                                    {decodeBibtexLatex(e.raw_authors)} {e.raw_year ? `(${e.raw_year})` : ''}{' '}
                                    {e.raw_venue ? `· ${decodeBibtexLatex(e.raw_venue)}` : ''}
                                  </div>
                                  {localIssues.length > 0 && (
                                    <div style={{ fontSize: 11, color: 'var(--warn)', marginTop: 2 }}>{localIssues.join(' · ')}</div>
                                  )}
                                </td>
                                <td>
                                  {e.matched_title && (
                                    <div style={{ fontSize: 12 }}>
                                      <b>{e.matched_source.toUpperCase()}</b>: {e.matched_title} ({e.matched_year})
                                      {e.matched_url && (
                                        <>
                                          {' '}
                                          <a href={e.matched_url} target="_blank" rel="noreferrer" style={{ color: 'var(--link)' }}>
                                            Record ↗
                                          </a>
                                        </>
                                      )}
                                    </div>
                                  )}
                                  {mismatches.length > 0 && (
                                    <div style={{ fontSize: 11.5, color: 'var(--crimson)', marginTop: 2 }}>{mismatches.join('; ')}</div>
                                  )}
                                  {expl && (!isEn || !/[\u4e00-\u9fff]/.test(expl)) && (
                                    <div style={{ fontSize: 11.5, color: 'var(--ink-muted)', marginTop: 2 }}>{expl}</div>
                                  )}
                                </td>
                                <td>
                                  {citedNode ? (
                                    <button type="button" className="btn btn-sm" onClick={() => jumpToNode(citedNode)}>
                                      <ArrowUpRight size={12} /> {L('Locate', '定位')}
                                    </button>
                                  ) : (
                                    '—'
                                  )}
                                </td>
                              </tr>
                            );
                          })}
                      </tbody>
                    </table>
                  </div>
                </>
              ) : (
                <p className="diag-body">
                  {L('Click "Local Check" or "Verify All Online" to audit every citation key and .bib entry.', '点击右上角「本地体检」或「联网反查全部引用」逐条核查文献真实性。')}
                </p>
              )}
            </div>
          </main>
        )}

        {/* TAB 3: Whole-Paper Curiosity Lab & Narrative Arc */}
        {activeId && payload && tab === 'overview' && (
          <main className="page-scroll">
            <V15AuditAndMetricsPanel
              metrics={v15Metrics}
              loading={loadingV15Metrics}
              analysisBinding={payload.state.analysis_binding ?? null}
              signoffsTop={payload.state.signoffs_top}
              invalidation={payload.state.invalidation ?? null}
              onRefreshMetrics={() => activeId && void loadV15Metrics(activeId, compileMode)}
              onRollbackAll={() => previewRollback('tree')}
              rollingBack={rollingBack}
              onJumpPage={(pg) => {
                setLayoutMode('dual_pdf');
                setTab('workbench');
                setJumpTargetPage({ origPage: pg, revPage: pg, seq: Date.now() });
              }}
            />
            <V14ResearchAndCoherencePanel
              projectId={activeId}
              projectVersion={payload.state.project.version}
              onProjectChanged={() => { void refreshActive(activeId).catch((e: Error) => notify(e.message, true)); }}
              bundle={v14ResearchBundle}
              loading={loadingV14Research}
              onRefresh={() => activeId && loadV14Research(activeId)}
              onJumpNode={(nid) => {
                const nd = payload.state.nodes.find((n) => n.id === nid);
                const pg = nd?.anchor?.pdf_page;
                if (pg) {
                  setTab('workbench');
                  setLayoutMode('dual_pdf');
                  setJumpTargetPage({ origPage: pg, revPage: pg, seq: Date.now() });
                } else {
                  jumpToNode(nid);
                }
              }}
              onSimulatePropagation={async (evidenceId, dryRun = true) => {
                if (!activeId) return;
                try {
                  const res = await api.runResearchPropagation(activeId, {
                    trigger_table: evidenceId.startsWith('MH-') ? 'mechanism_hypotheses' : 'descriptive_style_stats',
                    changed_evidence_ids: [evidenceId],
                    freeze_on_conflict: !dryRun,
                    dry_run: dryRun,
                  });
                  if (activeIdRef.current !== activeId) return;
                  setV14ResearchBundle(res.bundle);
                  setV14PropagationSummary(res.impact);
                  notify(
                    dryRun
                      ? L('Dry-run dispute impact previewed (project not locked).', '已预演上游勘误影响（未锁定项目）。')
                      : L('Upstream evidence freeze applied (use "Clear / Unfreeze All" to lift).', '已应用上游证据冻结（可随时点击解除冻结）。'),
                  );
                } catch (e: unknown) {
                  notify((e as Error).message, true);
                }
              }}
              onClearFreezes={async () => {
                if (!activeId) return;
                try {
                  await api.clearResearchFreezes(activeId);
                  if (activeIdRef.current !== activeId) return;
                  await loadV14Research(activeId);
                  setV14PropagationSummary(null);
                  notify(L('Cleared all upstream evidence freezes.', '已解除全部上游证据冻结！'));
                } catch (e: unknown) {
                  notify((e as Error).message, true);
                }
              }}
              propagationSummary={v14PropagationSummary}
            />
            <V13KnowledgeAndAuditPanel
              tables={v13KnowledgeTables}
              loading={loadingV13Tables}
              error={v13TablesError}
            />
            {payload.v11_snapshot && (
              <V11StudioWorkbench
                data={payload.v11_snapshot}
                onJumpPage={(pg) => {
                  setLayoutMode('dual_pdf');
                  setTab('workbench');
                  setJumpTargetPage({ origPage: pg, revPage: pg, seq: Date.now() });
                }}
              />
            )}
            <V10RationaleLedgerPanel
              assessment={payload.v10_assessment ?? null}
              ledger={payload.v10_rationale_ledger ?? null}
              calibration={payload.v10_calibration ?? null}
              certifying={certifyingRelease}
              onCertifyRelease={async () => {
                if (!activeId) return;
                setCertifyingRelease(true);
                try {
                  await api.certifyRelease(activeId, payload.v10_assessment?.candidate_hash);
                  await refreshActive(activeId);
                  notify(L('Release certificate issued for accepted candidate!', '已为当前已采纳候选签发验证版证书！'));
                } catch (e: unknown) {
                  notify((e as Error).message, true);
                } finally {
                  setCertifyingRelease(false);
                }
              }}
            />
            <V9SemanticAuditPanel
              projectId={activeId}
              projectVersion={payload.state.project.version}
              initialTrack={analysis?.narrative.detected_paper_type || 'theory'}
            />
            {(payload.v8_tournament ||
              payload.v8_discovery_workbench ||
              (payload.v8_alignment_edges && payload.v8_alignment_edges.length > 0) ||
              payload.v8_release_certificate) && (
              <V8TournamentPanel
                routes={
                  payload.v8_tournament?.routes && payload.v8_tournament.routes.length > 0
                    ? payload.v8_tournament.routes
                    : [
                        ...(payload.v8_tournament?.admissible_routes ?? []),
                        ...(payload.v8_tournament?.eliminated_routes ?? []),
                      ]
                }
                recommendedRouteId={payload.v8_tournament?.recommended_route_id}
                selectedRouteId={payload.v8_tournament?.selected_route_id}
                onSelectRoute={async (routeId) => {
                  if (!activeId) return;
                  const resp = await fetch(`/api/projects/${activeId}/v8/tournament/select`, {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ route_id: routeId }),
                  });
                  if (resp.ok) {
                    await refreshActive(activeId);
                    notify(L(`Authorized route ${routeId}`, `已授权架构路线 ${routeId}`));
                  } else {
                    const txt = await resp.text().catch(() => '');
                    notify(L(`Route authorization failed: ${txt || `HTTP ${resp.status}`}`, `路线授权失败：${txt || `HTTP ${resp.status}`}`), true);
                  }
                }}
                discoveryBlueprints={payload.v8_discovery_workbench?.blueprints ?? []}
                alignmentEdges={payload.v8_alignment_edges ?? []}
                releaseCertificate={payload.v8_release_certificate ?? null}
                currentCandidateHash={payload.v10_assessment?.candidate_hash ?? null}
                onJumpToPage={(origPage, revPage) => {
                  const lp = origPage ?? revPage ?? 1;
                  const rp = revPage ?? origPage ?? lp;
                  setLayoutMode('dual_pdf');
                  setTab('workbench');
                  setJumpTargetPage({ origPage: lp, revPage: rp, seq: Date.now() });
                }}
              />
            )}
            {payload.best_paper_audit && (
              <BestPaperCuriosityLab
                audit={payload.best_paper_audit}
                coherence={payload.coherence_audit}
                analysis={analysis}
                projectName={payload.state.project.name}
                onJumpToNode={jumpToNode}
                onCopyStandardPrompt={async () => {
                  try {
                    const pType = analysis?.narrative.detected_paper_type || 'overall';
                    const res = await api.corpusStandard(pType);
                    if (!res.prompt_constitution) return false;
                    return await copyTextToClipboard(res.prompt_constitution);
                  } catch {
                    notify(L('Failed to copy writing standard.', '复制写作标准失败'), true);
                    return false;
                  }
                }}
              />
            )}

            <div className="channel-banner ch-computed" style={{ marginTop: 16 }}>
              {L('Channel 1 · Deterministic Text Metrics (Computed · 100% Offline Reproducible)', '通道 1 · 程序直接计算基础文本指标 (Computed · 离线 100% 可复现)')}
            </div>
            <div className="grid-4">
              {[
                [L('Word Count', '总词数估算'), metrics.word_count],
                [L('Avg Sentence (w)', '平均句长 (词)'), metrics.avg_sentence_words],
                [L('Sentence CV', '句长节奏波动 (CV)'), metrics.sentence_rhythm_cv],
                [L('Sentences ≥30w', '≥30词长句数'), metrics.long_sentences_30plus],
                [L('Dense Paras ≥180w', '≥180词密集段'), metrics.dense_paragraphs_180plus],
                [L('Eq / Thm Count', '公式 / 定理数'), `${metrics.equation_count ?? 0} / ${metrics.theorem_count ?? 0}`],
                [L('Figs / Tables', '配图 / 表格数'), `${metrics.figure_count ?? 0} / ${metrics.table_count ?? 0}`],
                [L('Intro Words (%)', '引言词数 / 占比'), metrics.intro_word_count ? `${metrics.intro_word_count} (${metrics.intro_share_pct ?? 0}%)` : '—'],
                [L('Defensive Hedges', '过度防御/空转词'), metrics.hedge_or_filler_count],
                [L('Empty Superlatives', '无对照空泛评价'), metrics.vague_superlative_count],
                [L('Complex Formulas', '高复杂度公式数'), metrics.complex_formula_count ?? 0],
                [L('Repetition Pairs', '跨段反复重复对'), metrics.repetition_pairs ?? 0],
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
                  {analysis?.narrative.evidence_source === 'model'
                    ? L('Channel 2 · Model Reading-Experience Diagnosis', '通道 2 · 模型阅读体验诊断 (Model Inference)')
                    : L('Channel 2 · Offline Structural Summary', '通道 2 · 离线结构摘要 (Computed)')}
                </div>
                {analysis ? (
                  <>
                    <p className="diag-body" style={{ marginBottom: 10 }}>
                      <b>{L('Type / Domain / Venue: ', '识别论文类型 / 领域 / 会刊：')}</b>
                      <span className="pill pill-blue" style={{ marginLeft: 4 }}>{analysis.narrative.detected_paper_type}</span>{' '}
                      <span className="pill">{analysis.narrative.detected_domain}</span>{' '}
                      <span className="pill">{analysis.narrative.target_venue}</span>
                    </p>
                    <div className="diag-section">
                      <div className="diag-label">{L('Core Scientific Question', '核心科学问题')}</div>
                      <p className="diag-body"><MathText text={analysis.narrative.core_scientific_question} renderMath={true} /></p>
                    </div>
                    {analysis.narrative.signature_analogy_or_paradox && (
                      <div className="diag-section">
                        <div className="diag-label">{L('Core Mental Model / Paradox (with Boundary)', '核心心智类比与反直觉张力（含边界）')}</div>
                        <p className="diag-body"><MathText text={analysis.narrative.signature_analogy_or_paradox} renderMath={true} /></p>
                      </div>
                    )}
                    {analysis.narrative.figure_audit_summary && (
                      <div className="diag-section">
                        <div className="diag-label">{L('Figure & Visual Narrative Audit', '全篇配图、表格与视觉叙事审计')}</div>
                        <p className="diag-body"><MathText text={cleanNarrativeDisplay(analysis.narrative.figure_audit_summary)} renderMath={true} /></p>
                      </div>
                    )}
                    {analysis.narrative.lunch_retell_three_sentences.length > 0 && (
                      <div className="diag-section">
                        <div className="diag-label">{L('3-Sentence Lunch Retell (Model Draft — Verify with Humans)', '午饭三句话复述（模型拟稿，需真人盲读验证）')}</div>
                        <ol style={{ margin: '6px 0', paddingLeft: 20, lineHeight: 1.65 }}>
                          {analysis.narrative.lunch_retell_three_sentences.map((s, i) => (
                            <li key={i} style={{ marginBottom: 4 }}><MathText text={s} renderMath={true} /></li>
                          ))}
                        </ol>
                      </div>
                    )}
                    {analysis.narrative.scientific_gaps.length > 0 && (
                      <div className="dep-alert">
                        <b>{L('Honest Scientific Gaps (cannot be fixed by prose alone):', '诚实科学缺口（写作润色无法替代的证据缺口）：')}</b>
                        <ul style={{ margin: '5px 0', paddingLeft: 18 }}>
                          {analysis.narrative.scientific_gaps.map((g, i) => (
                            <li key={i}><MathText text={g} renderMath={true} /></li>
                          ))}
                        </ul>
                      </div>
                    )}
                  </>
                ) : (
                  <p className="diag-body">{L('Pipeline not run yet.', '尚未运行分析流水线。')}</p>
                )}
              </div>

              <div className="card">
                <div className="channel-banner ch-human">
                  {L('Channels 3 & 4 · Pipeline Trace & Human Blind Boundary', '通道 3 & 4 · 内部执行链路与真人盲读边界')}
                </div>
                <p className="diag-body" style={{ marginBottom: 10 }}>
                  <b>{L('Author Progress: ', '作者审阅进度：')}</b>
                  {L(
                    `${acceptedCount} accepted · ${rejectedCount} kept · ${proposals.filter((p) => p.status === 'pending').length} pending · v${payload.state.project.version}`,
                    `已采纳 ${acceptedCount} 处 · 保留原文 ${rejectedCount} 处 · 待确认 ${proposals.filter((p) => p.status === 'pending').length} 处 · v${payload.state.project.version}`,
                  )}
                </p>

                {analysis?.pipeline_trace?.stages && analysis.pipeline_trace.stages.length > 0 && (
                  <div style={{ marginBottom: 12 }}>
                    <div className="diag-label">
                      {L(
                        `Execution Trace (${analysis.pipeline_trace.total_duration_sec ?? '—'}s · ${analysis.provider}/${analysis.model})`,
                        `内核执行链路（总耗时 ${analysis.pipeline_trace.total_duration_sec ?? '—'}s · ${analysis.provider}/${analysis.model}）`,
                      )}
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
                      {analysis.pipeline_trace.stages.map((st, idx) => (
                        <div key={idx} className="trace-step">
                          <CheckCircle2 size={14} style={{ color: 'var(--emerald)', flexShrink: 0, marginTop: 2 }} />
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

                <div className="disclosure-box">
                  <b>{L('Human Blind Study: Not yet recorded.', '真人盲读状态：尚未录入真人试读与 48–72 小时延迟记忆实测。')}</b>
                  <br />
                  {L(
                    'Paper Studio strictly separates model simulations from real human reader trials.',
                    'Paper Studio 严禁使用 AI 模型打分替代真实人类读者的理解与记忆曲线检验。',
                  )}
                </div>
                <button className="btn btn-primary" onClick={() => setTab('blind')}>
                  <FlaskConical size={14} /> {L('Open Blind Probe Lab', '前往盲读实验台')}
                </button>
              </div>
            </div>

            {analysis && analysis.narrative.checkpoints.length > 0 && (
              <div className="card">
                <div className="card-header">
                  <strong>{L('Reader Expectation Checkpoints (Stage 3)', '读者好奇心与预期转折时间线（Stage 3）')}</strong>
                  <span className="pill">{analysis.narrative.checkpoints.length}</span>
                </div>
                <div className="timeline">
                  {analysis.narrative.checkpoints.map((cp, idx) => (
                    <div key={idx} className="timeline-item">
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center', marginBottom: 4 }}>
                        <span className="pill pill-blue">{idx + 1}</span>
                        <b>{cp.section || cp.node_id}</b>
                        {cp.node_id && (
                          <button type="button" className="quiet-btn" style={{ marginLeft: 'auto' }} onClick={() => jumpToNode(cp.node_id)}>
                            <ArrowUpRight size={12} /> {L('Locate', '定位')}
                          </button>
                        )}
                      </div>
                      <div><b>{L('Knows now: ', '读者已知：')}</b><MathText text={cp.reader_knows_now} renderMath={true} /></div>
                      <div><b>{L('Expects next: ', '读者期待：')}</b><MathText text={cp.reader_expects_next} renderMath={true} /></div>
                      <div style={{ color: 'var(--crimson)' }}>
                        <b>{L('Gap: ', '预期断点：')}</b><MathText text={cleanNarrativeDisplay(cp.expectation_break_or_gap)} renderMath={true} />
                      </div>
                      <div style={{ color: 'var(--emerald)' }}>
                        <b>{L('Move: ', '建议动作：')}</b><MathText text={cleanNarrativeDisplay(cp.recommended_move)} renderMath={true} />
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </main>
        )}

        {/* TAB 4: Curated Exemplar Library */}
        {tab === 'corpus' && (
          <main className="page-scroll">
            <V13KnowledgeAndAuditPanel
              tables={v13KnowledgeTables}
              loading={loadingV13Tables}
              error={v13TablesError}
            />
            <div className="card" style={{ marginBottom: 16 }}>
              <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <Search size={16} />
                <input
                  type="text"
                  style={{ flex: 1, minWidth: 220, padding: '7px 11px', borderRadius: 7, border: '1px solid var(--border-strong)', background: 'var(--surface)', color: 'var(--ink)' }}
                  placeholder={L('Search 194 primary-source exemplars (e.g., formula motivation, counterexample, FlashAttention, 2026)…', '检索 194 篇精选原论文库（例：公式动机、反例、FlashAttention、2026…）')}
                  value={corpusQuery}
                  onChange={(e) => setCorpusQuery(e.target.value)}
                  onKeyDown={(e) => e.key === 'Enter' && loadCorpus()}
                />
                <select className="project-select" value={corpusTier} onChange={(e) => setCorpusTier(e.target.value)}>
                  <option value="">{L('All Tiers', '全部分层')}</option>
                  <option value="curated_v4">{L('Dual-Verified 4-Pass Classics (134)', '双模型四遍精读经典 (134)')}</option>
                  <option value="legacy_v3_reading">{L('v3 Reading Classics (15)', 'v3 经典精读 (15)')}</option>
                  <option value="legacy_v3_award">{L('v3 Theory Cases (45)', 'v3 理论库 (45)')}</option>
                </select>
                <select className="project-select" value={corpusDomain} onChange={(e) => setCorpusDomain(e.target.value)}>
                  <option value="">{L('All Domains', '全部学科')}</option>
                  <option value="optimization">{L('Optimization & Theory', '优化与理论')}</option>
                  <option value="statistics">{L('Statistics & Causality', '统计学与因果')}</option>
                  <option value="information_theory">{L('Information Theory', '信息论')}</option>
                  <option value="vision">{L('Computer Vision', '计算机视觉')}</option>
                  <option value="generative">{L('Generative / Diffusion / Flow', '生成模型')}</option>
                  <option value="language">{L('LLMs', '大语言模型')}</option>
                  <option value="rl">{L('Reinforcement Learning', '强化学习')}</option>
                  <option value="systems">{L('AI Systems', 'AI 系统')}</option>
                  <option value="ai_for_science">AI for Science</option>
                </select>
                <button className="btn btn-primary" onClick={loadCorpus}>{L('Search', '检索')}</button>
              </div>
              {corpusStats && (
                <div style={{ marginTop: 10, fontSize: 12, color: 'var(--ink-muted)', display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span>
                    {L('Total indexed:', '收录总计：')} <b className="bpl-mono">{(corpusStats.index as Record<string, unknown>)?.total as number}</b>
                  </span>
                  {Object.entries(((corpusStats.index as Record<string, unknown>)?.by_tier as Record<string, number>) || {}).map(([tier, cnt]) => (
                    <span key={tier} className="pill bpl-mono">{tier}: {cnt}</span>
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
                    <span className={`pill ${ex.status === 'dual_verified' ? 'pill-ok' : 'pill-warn'}`}>{ex.status}</span>
                    <div className="spacer" />
                    <small className="bpl-mono" style={{ color: 'var(--ink-muted)' }}>{score}</small>
                  </div>
                  <div style={{ fontWeight: 600, fontSize: 14, marginBottom: 5 }}>{ex.title}</div>
                  {ex.verified_quote && (
                    <blockquote style={{ margin: '7px 0', paddingLeft: 10, borderLeft: '3px solid var(--cobalt-border)', fontSize: 12.4, color: 'var(--ink-secondary)', fontStyle: 'italic' }}>
                      “{ex.verified_quote}” {ex.quote_page ? `(p. ${ex.quote_page})` : ''}
                    </blockquote>
                  )}
                  {ex.transferable_move && (
                    <p className="diag-body" style={{ fontSize: 12.4 }}>
                      <b>{L('Transferable Move: ', '可迁移动作：')}</b>{ex.transferable_move}
                    </p>
                  )}
                  {ex.when_it_fails && (
                    <p className="diag-body" style={{ fontSize: 12.2, color: 'var(--warn)', marginTop: 4 }}>
                      <b>{L('When it fails: ', '失效边界：')}</b>{ex.when_it_fails}
                    </p>
                  )}
                  <div style={{ marginTop: 8, display: 'flex', gap: 5, flexWrap: 'wrap', alignItems: 'center' }}>
                    {ex.bottleneck_tags.slice(0, 4).map((t) => (
                      <span key={t} className="pill">{t}</span>
                    ))}
                    {ex.source_url && (
                      <a href={ex.source_url} target="_blank" rel="noreferrer" style={{ fontSize: 12, marginLeft: 'auto', color: 'var(--link)', fontWeight: 500 }}>
                        {L('Primary PDF ↗', '核验原论文 PDF ↗')}
                      </a>
                    )}
                  </div>
                </div>
              ))}
            </div>
          </main>
        )}

        {/* TAB 5: Bidirectional Blind Review + 11-Point Blind Reader Probe Lab */}
        {activeId && payload && tab === 'blind' && (
          <main className="page-scroll">
            {payload.blind_review_report && <BidirectionalBlindReportPanel report={payload.blind_review_report} />}
            <div className="card" style={{ marginBottom: 16 }}>
              <h3 style={{ marginTop: 0 }}>
                {L('11-Point Blind Reader Probe Generator (Masked Formula / Prefix / Retell / 48–72h Recall / P07 Structural Reconstruction)', '11 项盲读探针生成器（隔离遮式 / 遮段 / 午饭复述 / 48–72h 延迟记忆 / P07 结构重建）')}
              </h3>
              <p className="diag-body">
                {L(
                  'Strips LaTeX preambles, comments, and version identifiers to generate isolated per-trial reader packets (trials/) for independent blind readers while keeping moderator keys strictly private (private/; NEVER distribute moderator-only inputs/).',
                  '自动剔除 LaTeX 导言区、注释与版本标识，生成严格隔离的盲读试次包（trials/，分发给独立新读者）与主持人私有对照表（private/；严禁向读者分发主持人专用输入目录）。',
                )}
              </p>
              <div style={{ display: 'flex', gap: 8, marginTop: 12, flexWrap: 'wrap' }}>
                <select className="project-select" style={{ maxWidth: 440 }} value={probeNodeId} onChange={(e) => setProbeNodeId(e.target.value)}>
                  <option value="">{L('Auto-locate first key equation or theorem', '自动定位首个关键公式或定理')}</option>
                  {payload.state.nodes
                    .filter((n, idx) => {
                      if (n.type === 'comment' || n.type === 'other') return false;
                      if (firstBodyNodeIdx > 0 && idx < firstBodyNodeIdx) return false;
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
                    try {
                      const res = await api.generateProbe(activeId, probeNodeId || undefined);
                      setProbeData(res);
                      notify(L(`Generated ${Object.keys(res.probes).length} isolated blind probes.`, `已生成 ${Object.keys(res.probes).length} 份隔离盲读题签`));
                    } catch (e: unknown) {
                      notify((e as Error).message, true);
                    }
                  }}
                >
                  <Play size={14} /> {L('Generate Probe Pack', '生成盲读材料包')}
                </button>
              </div>
            </div>

            {probeData && (
              <div className="card">
                <div className="disclosure-box">
                  {L('Saved to: ', '已保存至：')}<code>{probeData.saved_dir}</code>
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
          </main>
        )}

        {/* Minimal Archival Footer */}
        <footer className="footerbar">
          <span>{APP_NAME_VERSION}</span>
          {payload && (
            <>
              <span>{payload.state.project.name}</span>
              <span className="bpl-mono">{proposals.length} {L('annotations', '处诊断')}</span>
              <span>{L('Guard', '守卫')} {validation?.status ?? '—'}</span>
              <span>
                {hasPdfPages
                  ? `PDF (${payload.pdf_renders.before.length}${payload.pdf_renders.after.length && payload.pdf_renders.after.length !== payload.pdf_renders.before.length ? `/${payload.pdf_renders.after.length}` : ''}p)`
                  : L('Source Mode', '源码模式')}
              </span>
            </>
          )}
          <div className="spacer" />
          <a
            href={activeId ? reviewDownloadUrl(activeId, 'report.html', lang, compileMode) : '#'}
            target="_blank"
            rel="noreferrer"
            style={{ pointerEvents: activeId ? 'auto' : 'none', opacity: activeId ? 1 : 0.4 }}
          >
            {L('Anonymous HTML report ↗', '匿名 HTML 审阅报告 ↗')}
          </a>
        </footer>

        {/* MODAL: Import Paper */}
        {showImport && (
          <div className="modal-backdrop" onClick={() => setShowImport(false)}>
            <div ref={importModalRef} tabIndex={-1} className="modal-box" role="dialog" aria-modal="true" aria-labelledby="modal-title-import" onClick={(e) => e.stopPropagation()}>
              <h2 id="modal-title-import">{L('Import Manuscript (Source + Optional Companion PDF)', '导入论文（支持同步绑定原版 PDF）')}</h2>
              <div style={{ display: 'flex', gap: 6, marginBottom: 14 }}>
                <button className={`btn btn-sm ${importMode === 'upload' ? 'btn-primary' : ''}`} onClick={() => setImportMode('upload')}>
                  {L('Upload File / Multi-File ZIP', '上传文件 / 多文件 ZIP')}
                </button>
                <button className={`btn btn-sm ${importMode === 'path' ? 'btn-primary' : ''}`} onClick={() => setImportMode('path')}>
                  {L('Open Local Path', '打开本机路径')}
                </button>
              </div>

              <div className="field">
                <label>{L('Project Name (optional)', '项目名称（可选）')}</label>
                <input type="text" value={importName} onChange={(e) => setImportName(e.target.value)} placeholder={L('Defaults to filename', '默认使用主文件名')} />
              </div>

              {importMode === 'upload' ? (
                <React.Fragment key="upload">
                  <div className="field">
                    <label>{L('Primary Manuscript (.tex / multi-file .zip / .md / .pdf)', '主论文文件 (.tex / 多文件 .zip / .md / .pdf)')}</label>
                    <input type="file" accept=".tex,.zip,.md,.txt,.pdf" onChange={(e) => setUploadFile(e.target.files?.[0] ?? null)} />
                  </div>
                  <div className="field">
                    <label>{L('Optional: Explicit .tex Entrypoint inside ZIP (e.g., main.tex)', '可选：多文件 ZIP 内指定主入口（例：main.tex，默认智能识别）')}</label>
                    <input type="text" value={importEntrypoint} onChange={(e) => setImportEntrypoint(e.target.value)} placeholder="main.tex" />
                  </div>
                  <div className="field">
                    <label>{L('Recommended: Companion Compiled Original PDF', '推荐：同时上传编译后的原版 PDF（开启 1:1 页面对照）')}</label>
                    <input type="file" accept=".pdf" onChange={(e) => setUploadCompanionPdf(e.target.files?.[0] ?? null)} />
                  </div>
                  <div className="field">
                    <label>{L('Optional: Second Comparison PDF', '可选：第二份对照 PDF')}</label>
                    <input type="file" accept=".pdf" onChange={(e) => setCompareFile(e.target.files?.[0] ?? null)} />
                  </div>
                </React.Fragment>
              ) : (
                <React.Fragment key="path">
                  <div className="field">
                    <label>{L('Local Entrypoint Path (.tex / .md / .pdf)', '本机主文件路径（支持包含 \\input 的 .tex 工程或 .pdf）')}</label>
                    <input type="text" value={importPath} onChange={(e) => setImportPath(e.target.value)} placeholder="./paper/main.tex" />
                  </div>
                  <div className="field">
                    <label>{L('Optional: Companion Original PDF Path', '可选：配套原版 PDF 路径（留空自动探测同名 PDF）')}</label>
                    <input type="text" value={importCompanionPdfPath} onChange={(e) => setImportCompanionPdfPath(e.target.value)} placeholder="./paper/main.pdf" />
                  </div>
                </React.Fragment>
              )}

              <div className="action-row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" onClick={() => setShowImport(false)}>{L('Cancel', '取消')}</button>
                <button className="btn btn-primary" onClick={handleImport}>{L('Import & Create Project', '导入并建立本地项目')}</button>
              </div>
            </div>
          </div>
        )}

        {/* MODAL: Run Analysis (Gate 1 Diagnose-Only OR Full Optimization, Strict Per-Provider Keys & Scoped Single-Run Consent!) */}
        {showAnalyze && (
          <div className="modal-backdrop" onClick={() => setShowAnalyze(false)}>
            <div ref={analyzeModalRef} tabIndex={-1} className="modal-box" role="dialog" aria-modal="true" aria-labelledby="modal-title-analyze" onClick={(e) => e.stopPropagation()}>
              <h2 id="modal-title-analyze">{L('Run Scientific Elevation & Guard Pipeline', '运行科学诊断与全文优化流水线')}</h2>

              <div className="grid-2" style={{ gap: 10 }}>
                <div className="field">
                  <label>{L('Workflow Gate', '工作流阶段（Two-Gate）')}</label>
                  <select
                    value={analyzeCfg.workflow_stage}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, workflow_stage: e.target.value as 'diagnose_only' | 'full_optimize' })}
                  >
                    <option value="diagnose_only">{L('Gate 1 · Diagnose Only (List Issues for Approval First)', 'Gate 1 · 仅列诊断问题清单（先审批，暂不改稿）')}</option>
                    <option value="full_optimize">{L('Gate 2 · Full Coherent Optimization', 'Gate 2 · 全稿连贯优化与守卫核验')}</option>
                  </select>
                </div>
                <div className="field">
                  <label>{L('Elevation Intensity', '全文拉升强度')}</label>
                  <select
                    value={analyzeCfg.elevation_intensity}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, elevation_intensity: e.target.value as 'auto' | 'architectural_lift' | 'surgical_polish' })}
                  >
                    <option value="auto">{L('Auto (Adaptive to Draft Maturity)', '自动适配原稿成熟度 (auto)')}</option>
                    <option value="architectural_lift">{L('Architectural Lift (Stiff/Dense Drafts)', '结构级跃升（适合公式密集/叙事僵硬初稿）')}</option>
                    <option value="surgical_polish">{L('Surgical Polish (Preserve Strong Voice)', '微创精修（适合已有强叙事的成熟稿）')}</option>
                  </select>
                </div>
              </div>

              <div className="field">
                <label>{L('Primary Inference Backend (never falls back silently)', '主推理后端（严禁静默切换或未经授权外发）')}</label>
                <select
                  value={analyzeCfg.provider}
                  onChange={(e) => {
                    const p = e.target.value;
                    const defaultModels: Record<string, string> = {
                      offline: 'offline',
                      ollama: 'qwen2.5:14b',
                      codex_cli: '',
                      openai_compat: 'gpt-4o-mini',
                      anthropic: 'claude-sonnet-4-20250514',
                      gemini: 'gemini-2.5-pro',
                    };
                    // Hard privacy lock: switching to offline ALWAYS clears external peer_provider!
                    setAnalyzeCfg({
                      ...analyzeCfg,
                      provider: p,
                      model: defaultModels[p] ?? '',
                      peer_provider: p === 'offline' ? 'none' : analyzeCfg.peer_provider,
                      peer_model: p === 'offline' ? '' : analyzeCfg.peer_model,
                      consent_granted: p === 'offline',
                    });
                  }}
                >
                  <option value="offline">{L('Offline Deterministic Engine (LOCAL_OFFLINE · 0 Traffic)', '本地离线确定性诊断 (LOCAL_OFFLINE · 0 外发)')}</option>
                  <option value="ollama">{L('Local Ollama (LOCAL_MODEL)', '本机 Ollama 模型 (LOCAL_MODEL)')}</option>
                  <option value="codex_cli">{L('Local Codex CLI (EXTERNAL_CLI · uses existing login)', '本地已登录 Codex CLI (EXTERNAL_CLI)')}</option>
                  <option value="openai_compat">OpenAI / DeepSeek / OpenRouter / vLLM API (EXTERNAL_API)</option>
                  <option value="anthropic">Anthropic Claude API (EXTERNAL_API)</option>
                  <option value="gemini">Google Gemini API (EXTERNAL_API)</option>
                </select>
              </div>

              {analyzeCfg.provider !== 'offline' && (
                <div className="grid-2" style={{ gap: 10 }}>
                  <div className="field">
                    <label>{L('Model Name', '模型名称')}</label>
                    <input
                      type="text"
                      value={analyzeCfg.model}
                      onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, model: e.target.value, consent_granted: false })}
                      placeholder={analyzeCfg.provider === 'codex_cli' ? L('Leave blank for Codex CLI default', '留空使用本地 Codex CLI 默认模型') : ''}
                    />
                  </div>
                  {(analyzeCfg.provider === 'openai_compat' || analyzeCfg.provider === 'ollama' || analyzeCfg.provider === 'anthropic' || analyzeCfg.provider === 'gemini') && (
                    <div className="field">
                      <label>{L('Base URL (optional)', '服务地址 Base URL（可选）')}</label>
                      <input
                        type="text"
                        value={baseUrlsByProvider[analyzeCfg.provider] ?? ''}
                        onChange={(e) => {
                          const val = e.target.value;
                          setBaseUrlsByProvider((prev) => ({ ...prev, [analyzeCfg.provider]: val }));
                          setAnalyzeCfg((prev) => ({ ...prev, base_url: val, consent_granted: false }));
                        }}
                        placeholder={analyzeCfg.provider === 'ollama' ? 'http://127.0.0.1:11434' : 'https://api.openai.com/v1'}
                      />
                    </div>
                  )}
                </div>
              )}

              {(analyzeCfg.provider === 'openai_compat' || analyzeCfg.provider === 'anthropic' || analyzeCfg.provider === 'gemini') && (
                <div className="field">
                  <label>{L('API Key (per-provider in memory only; reads env var if blank, never persisted)', 'API Key（按后端隔离且仅存内存；留空读本机环境变量，不写入数据库）')}</label>
                  <input
                    type="password"
                    value={apiKeysByProvider[analyzeCfg.provider] ?? ''}
                    onChange={(e) => {
                      const val = e.target.value;
                      setApiKeysByProvider((prev) => ({ ...prev, [analyzeCfg.provider]: val }));
                    }}
                    placeholder="sk-..."
                  />
                </div>
              )}

              <div className="grid-2" style={{ gap: 10 }}>
                <div className="field">
                  <label>{L('Review Depth', '审读深度')}</label>
                  <select value={analyzeCfg.analysis_depth} onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, analysis_depth: e.target.value })}>
                    <option value="exhaustive">{L('Exhaustive (Every Section, Figure & Formula)', '彻底逐节全篇精读 (exhaustive)')}</option>
                    <option value="standard">{L('Standard (Faster Overview)', '标准精读 (standard)')}</option>
                  </select>
                </div>
                <div className="field">
                  <label>{L('Second Peer Harness (Optional)', '双 Harness 协同复核（可选）')}</label>
                  <select
                    disabled={analyzeCfg.provider === 'offline'}
                    value={analyzeCfg.provider === 'offline' ? 'none' : analyzeCfg.peer_provider}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, peer_provider: e.target.value, consent_granted: false })}
                  >
                    <option value="none">{L('No second provider', '不调用第二个模型后端')}</option>
                    <option value="codex_cli">Codex CLI</option>
                    <option value="gemini">Google Gemini API</option>
                    <option value="anthropic">Anthropic API</option>
                    <option value="openai_compat">OpenAI-Compatible API</option>
                    <option value="ollama">Local Ollama</option>
                  </select>
                </div>
              </div>

              {analyzeCfg.provider !== 'offline' && analyzeCfg.peer_provider !== 'none' && (
                <div className="field">
                  <label>{L('Peer Harness Model Name', '第二 Harness 模型名称')}</label>
                  <input
                    type="text"
                    value={analyzeCfg.peer_model}
                    onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, peer_model: e.target.value, consent_granted: false })}
                    placeholder={L('e.g. gemini-2.5-pro / claude-sonnet-4-20250514', '留空使用该后端默认模型')}
                  />
                </div>
              )}

              <div className="grid-2" style={{ gap: 10 }}>
                <div className="field">
                  <label>{L('Paper Type', '论文类型')}</label>
                  <select value={analyzeCfg.paper_type} onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, paper_type: e.target.value })}>
                    <option value="auto">{L('Auto-Detect (auto)', '自动识别 (auto)')}</option>
                    <option value="theory">Theory & Proofs</option>
                    <option value="architecture">Architecture</option>
                    <option value="mechanism">Mechanism</option>
                    <option value="algorithm">Algorithm</option>
                    <option value="empirical">Empirical</option>
                    <option value="systems">AI Systems</option>
                    <option value="nature_science_ai4s">Nature / Science / AI4S</option>
                  </select>
                </div>
                <div className="field">
                  <label>{L('Target Venue', '目标会刊')}</label>
                  <select value={analyzeCfg.venue} onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, venue: e.target.value })}>
                    <option value="GENERAL">GENERAL</option>
                    <option value="ICLR">ICLR</option>
                    <option value="NeurIPS">NeurIPS</option>
                    <option value="ICML">ICML</option>
                    <option value="COLT">COLT / ALT</option>
                    <option value="CVPR">CVPR / ICCV</option>
                    <option value="ACL">ACL / EMNLP</option>
                    <option value="JMLR">JMLR / Annals</option>
                    <option value="NATURE_SCIENCE">Nature / Science</option>
                  </select>
                </div>
              </div>

              <div className="disclosure-box">
                <b>{PROVIDER_DISCLOSURES[analyzeCfg.provider]?.tier}</b>
                <br />
                {isEn ? PROVIDER_DISCLOSURES[analyzeCfg.provider]?.en : PROVIDER_DISCLOSURES[analyzeCfg.provider]?.zh}
                {analyzeCfg.provider !== 'offline' && analyzeCfg.peer_provider !== 'none' && (
                  <p>
                    <b>{L('Second provider', '第二个模型后端')} · {analyzeCfg.peer_provider}</b><br />
                    {isEn ? PROVIDER_DISCLOSURES[analyzeCfg.peer_provider]?.en : PROVIDER_DISCLOSURES[analyzeCfg.peer_provider]?.zh}
                  </p>
                )}
                {analyzeCfg.provider !== 'offline' && (
                  <label style={{ display: 'flex', alignItems: 'center', gap: 6, marginTop: 8, cursor: 'pointer', fontWeight: 600 }}>
                    <input
                      type="checkbox"
                      checked={analyzeCfg.consent_granted}
                      onChange={(e) => setAnalyzeCfg({ ...analyzeCfg, consent_granted: e.target.checked })}
                    />
                    {L('I understand the data flow & cost disclosure and authorize this run.', '我已确认上述数据去向与费用说明，授权本次分析调用该模型')}
                  </label>
                )}
              </div>

              <div className="action-row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" onClick={() => setShowAnalyze(false)}>{L('Cancel', '取消')}</button>
                <button className="btn btn-primary" onClick={handleRunAnalysis}>
                  {analyzeCfg.workflow_stage === 'diagnose_only' ? L('Run Gate 1 Diagnosis', '运行 Gate 1 问题诊断') : L('Run Full Optimization', '开始运行全稿优化')}
                </button>
              </div>
            </div>
          </div>
        )}

        {/* MODAL: Gate 1 Approval Checklist Workbench */}
        {showApprovalModal && (
          <div className="modal-backdrop" onClick={() => setShowApprovalModal(false)}>
            <div ref={approvalModalRef} tabIndex={-1} className="modal-box modal-wide" role="dialog" aria-modal="true" aria-labelledby="modal-title-approval" onClick={(e) => e.stopPropagation()}>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, marginBottom: 10 }}>
                <h2 id="modal-title-approval" style={{ margin: 0 }}>{L('Gate 1 · Diagnosis Approval Checklist', 'Gate 1 · 修改前问题审批清单')}</h2>
                <div style={{ display: 'flex', gap: 6 }}>
                  <button type="button" className="btn btn-sm" onClick={() => importPlanInputRef.current?.click()}>
                    <Upload size={12} /> {L('Import 01_APPROVAL_PLAN.json', '导入审批 JSON')}
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setApprovalDraftIssues((prev) => prev.map((it) => ({ ...it, approved: true })))}
                  >
                    {L('Approve All', '全选同意')}
                  </button>
                  <button
                    type="button"
                    className="btn btn-sm"
                    onClick={() => setApprovalDraftIssues((prev) => prev.map((it) => ({ ...it, approved: false })))}
                  >
                    {L('Clear All', '清空')}
                  </button>
                </div>
              </div>

              {approvalDraftIssues.length === 0 ? (
                <p className="diag-body">
                  {L(
                    'No Gate 1 Diagnosis Plan saved yet. Run "Analyze → Gate 1 Diagnose Only" or import an external 01_APPROVAL_PLAN.json file.',
                    '当前尚无 Gate 1 诊断审批计划。请先运行「分析 → Gate 1 仅列诊断问题清单」，或点击上方导入外部审批 JSON。',
                  )}
                </p>
              ) : (
                <div className="approval-list">
                  {approvalDraftIssues.map((it, idx) => (
                    <label key={it.issue_id || idx} className={`approval-item ${it.approved ? '' : 'is-skipped'}`}>
                      <input
                        type="checkbox"
                        checked={Boolean(it.approved)}
                        onChange={() =>
                          setApprovalDraftIssues((prev) =>
                            prev.map((x, xi) => (xi === idx ? { ...x, approved: !x.approved } : x)),
                          )
                        }
                        style={{ marginTop: 3 }}
                      />
                      <div style={{ flex: 1, minWidth: 0 }}>
                        <div style={{ display: 'flex', alignItems: 'center', gap: 6, flexWrap: 'wrap', marginBottom: 3 }}>
                          <span className="pill pill-blue bpl-mono">{it.issue_id}</span>
                          {it.severity && <span className={`pill ${it.severity === 'high' ? 'pill-red' : 'pill-warn'}`}>{it.severity}</span>}
                          <strong>{it.title || it.dimension}</strong>
                          {it.section_title && <span className="bpl-muted">· {it.section_title}</span>}
                        </div>
                        {it.why_hard_to_read && <div style={{ fontSize: 12, color: 'var(--ink-secondary)' }}>{it.why_hard_to_read}</div>}
                        {it.proposed_strategy && (
                          <div style={{ fontSize: 12, color: 'var(--emerald)', marginTop: 2 }}>
                            <b>{L('Strategy: ', '拟优化方向：')}</b>{it.proposed_strategy}
                          </div>
                        )}
                      </div>
                    </label>
                  ))}
                </div>
              )}

              <div className="action-row" style={{ justifyContent: 'flex-end', marginTop: 14 }}>
                <button className="btn" onClick={() => setShowApprovalModal(false)}>{L('Close', '关闭')}</button>
                {approvalDraftIssues.length > 0 && (
                  <>
                    <button className="btn" disabled={savingApproval} onClick={() => handleSaveApprovalAndRun(false)}>
                      {L('Save Selection', '仅保存审批')}
                    </button>
                    <button className="btn btn-primary" disabled={savingApproval} onClick={() => handleSaveApprovalAndRun(true)}>
                      <Play size={13} /> {L('Save & Run Approved Optimization', '确认审批并立即优化')}
                    </button>
                  </>
                )}
              </div>
            </div>
          </div>
        )}

        {/* MODAL: Export (with Preflight 0/N Warning, Gate 3 Blocker Status & One-Click Accept PASS!) */}
        {rollbackRequest && payload && rollbackRequest.projectId === activeId && (
          <RollbackDialog
            request={rollbackRequest}
            version={payload.state.project.version}
            busy={rollingBack}
            onCancel={() => setRollbackRequest(null)}
            onConfirm={confirmRollback}
          />
        )}
        {showExport && (
          <div className="modal-backdrop" onClick={() => setShowExport(false)}>
            <div ref={exportModalRef} tabIndex={-1} className="modal-box" role="dialog" aria-modal="true" aria-labelledby="modal-title-export" onClick={(e) => e.stopPropagation()}>
              <h2 id="modal-title-export">{L('Lossless Source Export & Final Guard Check', '无损回写导出与整稿科学核验')}</h2>
              <p className="diag-body" style={{ marginBottom: 12 }}>
                {L('Only accepted and custom edits are applied. ', '仅应用已采纳和已手改的修改。')}
                {exportMode === 'anonymous'
                  ? L('Anonymous exports exclude reversible patches and private reports.', '匿名导出排除可逆补丁和私有审阅报告。')
                  : L('Private audit files can reveal deleted text and author identities. Keep them local.', '私有审计文件可还原被删除的文本和作者身份，请仅在本地使用。')}
              </p>

              {loadingExportPreflight ? (
                <div className="guard-box guard-UNVERIFIED" style={{ marginBottom: 12 }}>
                  {L('Running export preflight checks…', '正在执行导出前整稿预检…')}
                </div>
              ) : exportPreflight ? (
                <div
                  className={
                    exportPreflight.can_export === false
                      ? 'guard-box guard-BLOCK'
                      : exportPreflight.accepted_count === 0 && exportPreflight.actionable_count > 0
                        ? 'dep-alert'
                        : 'guard-box'
                  }
                  style={{ marginBottom: 12 }}
                >
                  <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                    <span>
                      <b>
                        {L(
                          `Export Preflight: ${exportPreflight.accepted_count} / ${exportPreflight.actionable_count} actionable accepted (${exportPreflight.pending_count} pending · ${exportPreflight.effective_edit_count ?? exportPreflight.accepted_count} effective edits across ${exportPreflight.changed_file_count ?? 0} file(s))`,
                          `导出前检查：已采纳 ${exportPreflight.accepted_count} / ${exportPreflight.actionable_count} 处（${exportPreflight.pending_count} 待确认 · ${exportPreflight.effective_edit_count ?? exportPreflight.accepted_count} 处实质改动覆盖 ${exportPreflight.changed_file_count ?? 0} 个文件）`,
                        )}
                      </b>
                    </span>
                    {exportPreflight.accepted_count === 0 && exportPreflight.actionable_count > 0 && (
                      <button type="button" className="btn btn-sm btn-primary" onClick={handleBatchAcceptPass}>
                        <CheckCircle2 size={12} /> {L('Accept All PASS Edits Now', '立即一键采纳全部 PASS 修改')}
                      </button>
                    )}
                  </div>
                  {(exportPreflight.gate3_fail_count ?? 0) > 0 && (
                    <div style={{ fontSize: 12, marginTop: 4, color: 'var(--crimson)' }}>
                      {L(
                        `Blocked: ${exportPreflight.gate3_fail_count} accepted edit(s) failed Gate 3 isolated scientific fidelity verification. Reject, revise, or sign off before exporting.`,
                        `导出已拦截：有 ${exportPreflight.gate3_fail_count} 处已采纳修改未通过 Gate 3 独立科学保真核验，请先退回、手改或完成签核。`,
                      )}
                    </div>
                  )}
                  {exportPreflight.accepted_count === 0 && exportPreflight.actionable_count > 0 && (
                    <div style={{ fontSize: 12, marginTop: 4 }}>
                      {L(
                        'Warning: Exporting with 0 accepted edits will output a manuscript identical to the original.',
                        '提醒：当前已采纳 0 处修改，此时导出将生成与原稿完全一致的文件。',
                      )}
                    </div>
                  )}
                </div>
              ) : null}

              <div className="field">
                <label>{L('Export privacy', '导出隐私模式')}</label>
                <div className="seg-control">
                  <button
                    type="button"
                    className={exportMode === 'anonymous' ? 'active' : ''}
                    onClick={() => setExportMode('anonymous')}
                  >
                    {L('Anonymous share', '匿名分享')}
                  </button>
                  <button
                    type="button"
                    className={exportMode === 'private_audit' ? 'active' : ''}
                    onClick={() => setExportMode('private_audit')}
                  >
                    {L('Private Local Audit (Full Traceability)', '私有本地审计（保留完整追踪路径）')}
                  </button>
                </div>
              </div>

              <div className="field">
                <label>{L('Export Release Kind', '导出发布类型')}</label>
                <div className="seg-control">
                  <button
                    type="button"
                    className={exportKind === 'draft' ? 'active' : ''}
                    onClick={() => {
                      setExportKind('draft');
                      void openExportModal('draft');
                    }}
                  >
                    {L('Unverified Draft (explicitly watermarked)', '未验证草稿（附未验证声明）')}
                  </button>
                  <button
                    type="button"
                    className={exportKind === 'verified' ? 'active' : ''}
                    onClick={() => {
                      setExportKind('verified');
                      void openExportModal('verified');
                    }}
                  >
                    {L('Verified Release (requires certificate)', '签章验证版（需真实证书）')}
                  </button>
                </div>
              </div>

              <div className="field">
                <label>{L('Output Directory (blank = auto timestamped folder inside exports/)', '导出目录（留空则自动保存到项目 exports/ 下新目录）')}</label>
                <input type="text" value={exportDir} onChange={(e) => setExportDir(e.target.value)} placeholder={L('Auto-create safe new directory', '留空自动生成安全新目录')} />
              </div>
              <div className="field">
                <label style={{ display: 'flex', alignItems: 'center', gap: 6, cursor: 'pointer' }}>
                  <input type="checkbox" checked={exportCompile} onChange={(e) => setExportCompile(e.target.checked)} />
                  {L('Run safe local LaTeX compile check (shell-escape disabled)', '尝试使用本机 TeX 编译器安全编译检查（关闭 shell-escape）')}
                </label>
                <small style={{ color: 'var(--ink-muted)' }}>
                  {L('Detected compilers: ', '本机已检测 TeX 编译器：')}
                  {Object.keys(((envInfo.environment as Record<string, unknown>)?.tex_compilers as Record<string, string>) || {}).join(', ') ||
                    L('None (returns compiler_unavailable)', '未检测到（将诚实返回 compiler_unavailable）')}
                </small>
              </div>

              {exportResult && (
                <div
                  className={`guard-box guard-${
                    !exportResult.success ? 'BLOCK' : String(exportResult.export_kind || 'draft') === 'verified' ? 'PASS' : 'WARN'
                  }`}
                >
                  <b>
                    {!exportResult.success
                      ? L('✕ Export Blocked', '✕ 导出受阻')
                      : String(exportResult.export_kind || 'draft') === 'verified'
                        ? L('✓ Verified Release Export Succeeded', '✓ 已签章验证版导出成功')
                        : L('⚠ Unverified Draft Export Written (Not Certified)', '⚠ 已写入未验证草稿（非签章验证版）')}
                  </b>
                  <div style={{ marginTop: 4 }}>
                    Release Kind: <code>{String(exportResult.export_kind || exportKind)}</code>
                    {Boolean(exportResult.candidate_hash) && (
                      <> · H_C: <code>{String(exportResult.candidate_hash).slice(0, 12)}</code></>
                    )}
                  </div>
                  <div>Output: <code>{String(exportResult.output_dir || '')}</code></div>
                  <div>Compiler: <code>{String(exportResult.compiler_status || 'not_requested')}</code></div>
                  {Boolean(exportResult.compiled_pdf_path) && (
                    <div>Compiled PDF: <code>{String(exportResult.compiled_pdf_path)}</code></div>
                  )}
                  {Boolean(exportResult.html_report) && <div>Report: <code>{String(exportResult.html_report)}</code></div>}
                  {Array.isArray(exportResult.warnings) && exportResult.warnings.length > 0 && (
                    <div style={{ marginTop: 4, fontSize: 12 }}>
                      {exportResult.warnings.map((w: unknown, i: number) => (
                        <div key={i}>• {String(w)}</div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              <div className="action-row" style={{ justifyContent: 'flex-end' }}>
                <button className="btn" onClick={() => setShowExport(false)}>{L('Close', '关闭')}</button>
                <button
                  className="btn btn-ok"
                  disabled={loadingExportPreflight || exportPreflight?.can_export === false}
                  onClick={handleExport}
                >
                  {L('Verify & Export', '执行整稿核验并导出')}
                </button>
              </div>
            </div>
          </div>
        )}

        {toast && <div role={toast.error ? 'alert' : 'status'} className={`toast-bar ${toast.error ? 'error' : ''}`}>{toast.text}</div>}
      </div>
    </LatexMacroContext.Provider>
  );
}
