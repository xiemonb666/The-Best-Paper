import React, { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react';

export type UiLang = 'en' | 'zh';
export type ReadingTheme = 'paper' | 'warm' | 'dark';

const EN_STRINGS = {
  btnCopied: 'Copied to clipboard',
  btnAccept: 'Accept',
  btnCustomSaved: 'Custom ✓',
  btnRestoreSuggested: 'Restore AI Suggestion',
  btnReject: 'Keep Original',
  btnDefer: 'Defer',
  btnPin: 'Pin card',
  btnUnpin: 'Unpin',
  btnClose: 'Close',
  btnRefreshPdf: 'Refresh Revised PDF',
  pdfStaleBadge: 'PDF Outdated · Click to Recompile',
  pdfUnmatchedBanner: 'annotation(s) could not be boxed on PDF (view list)',
  pdfFlip: 'Flip',
  pdfScroll: 'Scroll',
  pdfAccentMode: 'Accent Bar',
  pdfFrameMode: 'Outer Frame',
  pdfInkMode: 'Ink Tint',
  pdfCleanMode: 'Clean',
  pdfPreviewAll: 'All Proposals',
  pdfAcceptedOnly: 'Accepted Only',
  approxMatchNote: 'Approximate PDF match — verify exact span',
} as const;

export type I18nKey = keyof typeof EN_STRINGS;

const ZH_STRINGS: Record<I18nKey, string> = {
  btnCopied: '已复制到剪贴板',
  btnAccept: '采纳改写',
  btnCustomSaved: '已手改采纳 ✓',
  btnRestoreSuggested: '恢复 AI 建议',
  btnReject: '保留原文',
  btnDefer: '暂缓待议',
  btnPin: '钉住浮卡',
  btnUnpin: '取消钉住',
  btnClose: '关闭',
  btnRefreshPdf: '刷新改后 PDF',
  pdfStaleBadge: '右侧 PDF 已过期 · 点此重编',
  pdfUnmatchedBanner: '条批注未在 PDF 上匹配到坐标（点击查看）',
  pdfFlip: '翻页',
  pdfScroll: '连读',
  pdfAccentMode: '侧条下划线',
  pdfFrameMode: '细外框',
  pdfInkMode: '变字色',
  pdfCleanMode: '纯净',
  pdfPreviewAll: '全部建议',
  pdfAcceptedOnly: '仅已采纳',
  approxMatchNote: '近似坐标命中 — 请核对精确范围',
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

  const setLang = useCallback((l: UiLang) => {
    setLangState(l);
    try {
      localStorage.setItem('paperstudio_ui_lang', l);
    } catch {
      // ignore storage failure
    }
  }, []);

  const setTheme = useCallback((th: ReadingTheme) => {
    setThemeState(th);
    try {
      localStorage.setItem('paperstudio_reading_theme', th);
    } catch {
      // ignore storage failure
    }
  }, []);

  useEffect(() => {
    document.documentElement.lang = lang === 'zh' ? 'zh-CN' : 'en';
    document.documentElement.dataset.theme = theme;
  }, [lang, theme]);

  const toggleLang = useCallback(() => {
    setLangState((prev) => {
      const next = prev === 'zh' ? 'en' : 'zh';
      try {
        localStorage.setItem('paperstudio_ui_lang', next);
      } catch {
        // ignore storage failure
      }
      return next;
    });
  }, []);

  const t = useCallback((key: I18nKey) => (lang === 'en' ? EN_STRINGS[key] : ZH_STRINGS[key]), [lang]);

  const value = useMemo(
    () => ({ lang, setLang, toggleLang, t, theme, setTheme }),
    [lang, setLang, toggleLang, t, theme, setTheme],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
};

export function useI18n(): I18nContextValue {
  return useContext(I18nContext);
}
