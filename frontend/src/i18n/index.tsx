import React, { createContext, useContext, useEffect, useState } from 'react';

export type UiLang = 'en' | 'zh';
export type ReadingTheme = 'paper' | 'warm' | 'dark';

const EN_STRINGS = {
  appTitle: 'The Best Paper · Paper Studio',
  appSubtitle: 'Scientific Paper Elevation & Bilingual Visual Review Workbench',
  navRead: '1:1 PDF Read',
  navSplit: 'Split Diff',
  navCuriosity: '360° Standard & Lab',
  navClaims: 'Claims & Guard',
  navCitations: 'Citations',
  navBlind: 'Blind Review',
  navCorpus: 'Classics',
  navGate1: 'Gate 1 Approval',
  btnImport: 'Import',
  btnDiagnose: 'Diagnose (Gate 1)',
  btnAnalyze: 'Optimize',
  btnScoreEdits: 'Score Edits',
  btnExport: 'Export',
  btnMore: 'More',
  btnAcceptAllPass: 'Accept All PASS',
  btnCopyWholePrompt: 'Copy Whole-Paper Prompt',
  btnCopySelectedPrompt: 'Copy Selected Prompt',
  btnCopySinglePrompt: 'Copy Agent Refine Prompt',
  btnCopied: 'Copied to clipboard',
  btnCopyFailed: 'Clipboard copy failed — please copy manually',
  btnAccept: 'Accept',
  btnReject: 'Keep Original',
  btnDefer: 'Defer',
  btnCustomEdit: 'Custom Edit',
  btnPin: 'Pin card',
  btnUnpin: 'Unpin',
  btnClose: 'Close',
  btnJumpPdf: 'Jump to PDF',
  btnRefreshPdf: 'Refresh Revised PDF',
  pdfStaleBadge: 'PDF Outdated · Click to Recompile',
  pdfUnmatchedBanner: 'annotation(s) could not be boxed on PDF (view list)',
  pdfPageMovedTo: 'Revised moved to p.',
  pdfFlip: 'Flip',
  pdfScroll: 'Scroll',
  pdfAccentMode: 'Accent Bar',
  pdfFrameMode: 'Outer Frame',
  pdfInkMode: 'Ink Tint',
  pdfCleanMode: 'Clean',
  pdfPreviewAll: 'All Proposals',
  pdfAcceptedOnly: 'Accepted Only',
  searchPlaceholder: 'Search manuscript text or issues (Ctrl+F)...',
  outlineTitle: 'Paper Outline',
  drawerAllEdits: 'All Edits',
  drawerDetail: 'Selected Detail',
  drawerMacroSummary: 'Macro Elevation Summary',
  drawerExpandMacro: 'Expand Macro Audit',
  drawerCollapseMacro: 'Collapse',
  readingUnread: 'Unread',
  readingReviewed: 'Reviewed',
  readingQuestion: 'Doubt',
  readingDiscuss: 'Discuss AI',
  exportPreflightZero: 'Warning: 0 actionable edits are currently accepted. Exporting now will produce the unchanged original manuscript!',
  exportPreflightReady: 'Ready to export accepted revisions cleanly.',
  themePaper: 'Paper',
  themeWarm: 'Warm',
  themeDark: 'Dark',
  offlinePrivacyNote: 'Offline deterministic mode (0 external data transfer; peer harness automatically disabled).',
  approxMatchNote: 'Approximate PDF match — verify exact span',
  langToggle: '中文',
} as const;

export type I18nKey = keyof typeof EN_STRINGS;

const ZH_STRINGS: Record<I18nKey, string> = {
  appTitle: 'The Best Paper · Paper Studio',
  appSubtitle: '科研论文升维重构与双语可视化审阅工作台',
  navRead: '1:1 双 PDF 精读',
  navSplit: '双栏源码对照',
  navCuriosity: '360° 规律与魅力',
  navClaims: '主张与守卫',
  navCitations: '引用防幻觉',
  navBlind: '双向盲审',
  navCorpus: '经典范例库',
  navGate1: 'Gate 1 审批',
  btnImport: '导入论文',
  btnDiagnose: '先诊断 (Gate 1)',
  btnAnalyze: '运行优化',
  btnScoreEdits: '独立逐条打分',
  btnExport: '核验并导出',
  btnMore: '更多',
  btnAcceptAllPass: '一键采纳全部通过项',
  btnCopyWholePrompt: '复制整篇精修指令',
  btnCopySelectedPrompt: '复制多选精修指令',
  btnCopySinglePrompt: '复制单条精修指令',
  btnCopied: '已复制到剪贴板',
  btnCopyFailed: '剪贴板写入失败，请手动复制',
  btnAccept: '采纳改写',
  btnReject: '保留原文',
  btnDefer: '暂缓待议',
  btnCustomEdit: '手改文本',
  btnPin: '钉住浮卡',
  btnUnpin: '取消钉住',
  btnClose: '关闭',
  btnJumpPdf: '定位到 PDF',
  btnRefreshPdf: '刷新改后 PDF',
  pdfStaleBadge: '右侧 PDF 已过期 · 点此重编',
  pdfUnmatchedBanner: '条批注未在 PDF 上匹配到坐标（点击查看）',
  pdfPageMovedTo: '改后移至第',
  pdfFlip: '翻页',
  pdfScroll: '连读',
  pdfAccentMode: '侧条下划线',
  pdfFrameMode: '细外框',
  pdfInkMode: '变字色',
  pdfCleanMode: '纯净',
  pdfPreviewAll: '全部建议',
  pdfAcceptedOnly: '仅已采纳',
  searchPlaceholder: '站内检索论文段落或批注 (Ctrl+F)...',
  outlineTitle: '论文章节大纲',
  drawerAllEdits: '全部修改',
  drawerDetail: '当前详情',
  drawerMacroSummary: '整篇科学魅力与升维摘要',
  drawerExpandMacro: '展开整篇体检',
  drawerCollapseMacro: '收起',
  readingUnread: '未阅',
  readingReviewed: '已阅',
  readingQuestion: '存疑',
  readingDiscuss: '待与AI讨论',
  exportPreflightZero: '注意：当前已采纳 0 条实质修改！若现在导出，得到的将是“一字未改的原稿”。可先点“一键采纳全部通过项”。',
  exportPreflightReady: '已就绪，将按当前已采纳修改无损导出。',
  themePaper: '亮白纸面',
  themeWarm: '暖纸护眼',
  themeDark: '夜间暗色',
  offlinePrivacyNote: '本地离线确定性模式（0 外发；已自动禁用第二外部 Harness）。',
  approxMatchNote: '近似坐标命中 — 请核对精确范围',
  langToggle: 'EN',
};

interface I18nContextValue {
  lang: UiLang;
  setLang: (l: UiLang) => void;
  toggleLang: () => void;
  t: (key: I18nKey) => string;
  theme: ReadingTheme;
  setTheme: (th: ReadingTheme) => void;
}

const I18nContext = createContext<I18nContextValue>({
  lang: 'en',
  setLang: () => {},
  toggleLang: () => {},
  t: (k) => EN_STRINGS[k],
  theme: 'paper',
  setTheme: () => {},
});

function detectInitialLang(): UiLang {
  try {
    const saved = localStorage.getItem('paperstudio_ui_lang');
    if (saved === 'en' || saved === 'zh') return saved;
    return 'en';
  } catch {
    return 'en';
  }
}

function detectInitialTheme(): ReadingTheme {
  try {
    const saved = localStorage.getItem('paperstudio_reading_theme');
    if (saved === 'paper' || saved === 'warm' || saved === 'dark') return saved;
    return 'paper';
  } catch {
    return 'paper';
  }
}

export const I18nProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [lang, setLangState] = useState<UiLang>(detectInitialLang);
  const [theme, setThemeState] = useState<ReadingTheme>(detectInitialTheme);

  const setLang = (l: UiLang) => {
    setLangState(l);
    try {
      localStorage.setItem('paperstudio_ui_lang', l);
    } catch {
      // ignore storage failure
    }
  };

  const setTheme = (th: ReadingTheme) => {
    setThemeState(th);
    try {
      localStorage.setItem('paperstudio_reading_theme', th);
    } catch {
      // ignore storage failure
    }
  };

  useEffect(() => {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
    document.documentElement.dataset.theme = theme;
  }, [lang, theme]);

  const toggleLang = () => setLang(lang === 'zh' ? 'en' : 'zh');
  const t = (key: I18nKey) => (lang === 'en' ? EN_STRINGS[key] : ZH_STRINGS[key]);

  return (
    <I18nContext.Provider value={{ lang, setLang, toggleLang, t, theme, setTheme }}>
      {children}
    </I18nContext.Provider>
  );
};

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
