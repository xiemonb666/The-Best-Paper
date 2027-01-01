import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, expect, it, vi } from 'vitest';
import { BestPaperCuriosityLab } from '../components/BestPaperCuriosityLab';
import { I18nProvider, type UiLang } from '../i18n';
import type { BestPaperAuditReport, BestPaperMetricComparison } from '../types';

function metric(key: string, unit: string, original: number, revised: number): BestPaperMetricComparison {
  return {
    key, unit, label_zh: key, category: 'structure', polarity: 'balanced', status: 'in_band',
    user_value: original, revised_value: revised, target_q10: null, target_q25: 0, target_median: 1,
    target_q75: 4, target_q90: null, diagnosis_zh: '', action_zh: '',
  };
}

function renderLab(lang: UiLang) {
  vi.stubGlobal('localStorage', { getItem: (key: string) => key === 'paperstudio_ui_lang' ? lang : null });
  const audit: BestPaperAuditReport = {
    evidence_source: 'test', matched_group: 'overall', matched_group_label_zh: '全部',
    benchmark_sample_n: 4, overall_sample_n: 4, benchmark_available: true,
    profile: {
      measurement_source: 'test', metrics: {}, intro_slots_pct: {}, intro_slots_words: {},
      intro_found: false, visual_drought_spans: [], per_figure_details: [],
    },
    metric_comparisons: [
      metric('section_count_main', '节', 7, 1),
      metric('equation_count_main', '个', 1, 0),
    ],
    intro_slot_comparison: [], act_tension_comparison: [], dropoff_acts: [], layout_visual_blueprint: [],
    core_laws: [], sentence_xray: {
      sentences: [], summary: {
        total_sentences_audited: 0, pull_positive: 0, pull_neutral: 0, pull_drag: 0,
        pull_ratio_pct: 0, drag_ratio_pct: 0, intro_sentences_audited: 0, intro_pull_count: 0, intro_drag_count: 0,
      },
    },
  };
  return renderToStaticMarkup(
    <I18nProvider><BestPaperCuriosityLab audit={audit} analysis={null} projectName="paper" /></I18nProvider>,
  );
}

afterEach(() => vi.unstubAllGlobals());

it('localizes original and revised counts and range tooltips with English singulars and plurals', () => {
  const html = renderLab('en');
  expect(html).toContain('>7 sections<');
  expect(html).toContain('→ 1 section<');
  expect(html).toContain('>1 display<');
  expect(html).toContain('→ 0 displays<');
  expect(html).toContain('Classics IQR [0, 4] sections · Median 1 section"');
  expect(html).toContain('Classics IQR [0, 4] displays · Median 1 display"');
  expect(html).not.toMatch(/\d[节个]/);
});

it('keeps Chinese counters adjacent to the numbers', () => {
  const html = renderLab('zh');
  expect(html).toContain('>7节<');
  expect(html).toContain('→ 1节<');
  expect(html).toContain('>1个<');
  expect(html).toContain('→ 0个<');
  expect(html).toContain('佳作区间 [0, 4]节 · 中位 1节"');
  expect(html).toContain('佳作区间 [0, 4]个 · 中位 1个"');
});
