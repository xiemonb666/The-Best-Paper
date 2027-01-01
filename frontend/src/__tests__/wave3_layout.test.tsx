import { parse } from 'postcss';
import React from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it, vi } from 'vitest';
import App from '../App';
import { V17ResearchPanel } from '../components/V17ResearchPanel';

// Vitest stubs CSS imports. Read the source and include responsive overrides
// active at the reported 900px viewport.
const { readFileSync } = await vi.importActual<{
  readFileSync(path: URL, encoding: 'utf8'): string;
}>('node:fs');
const studio = parse(readFileSync(new URL('../styles.css', import.meta.url), 'utf8'));
const research = parse(readFileSync(new URL('../components/V17Research.css', import.meta.url), 'utf8'));

function styles(selector: string, sheet = studio) {
  const result: Record<string, string> = {};
  sheet.walkRules(rule => {
    if (!rule.selectors.includes(selector)) return;
    const parent = rule.parent;
    if (parent?.type === 'atrule') {
      const maxWidth = parent.params.match(/^\(max-width:\s*(\d+)px\)$/);
      if (!maxWidth || Number(maxWidth[1]) < 900) return;
    }
    rule.walkDecls(decl => { result[decl.prop] = decl.value; });
  });
  return result;
}

describe('narrow workbench layout', () => {
  it('lets the navigation, action group and long manuscript footer grow to fit their rows', () => {
    const html = renderToStaticMarkup(<App />);
    expect(html).toMatch(/class="topbar-actions".*Views, Scoring, Sync &amp; History/);
    for (const selector of ['.topbar', '.topbar-actions', '.nav-inline', '.footerbar']) {
      const box = styles(selector);
      expect(box['flex-wrap']).toBe('wrap');
      expect(box.height).toBeUndefined();
    }
    expect(styles('.more-dropdown')['overflow-y']).toBe('auto');
  });

  it('lets both PDF captions grow to fit the digest, page count and offset controls', () => {
    const caption = styles('.sheet-caption-bar');
    expect(caption['flex-wrap']).toBe('wrap');
    expect(caption['min-height']).toBeDefined();
    expect(caption.height).toBeUndefined();
    expect(caption.overflow).not.toBe('hidden');
    expect(styles('.sheet-caption-meta').overflow).not.toBe('hidden');
    expect(styles('.dual-headers-row')['flex-shrink']).toBe('0');
  });

  it('reserves space inside the research mode control for its centered chevron', () => {
    const html = renderToStaticMarkup(<V17ResearchPanel projectId="layout" />);
    expect(html).toMatch(/class="v17-inputs".*Research mode<select class="inline-input"/);
    const select = styles('.v17-inputs select.inline-input', research);
    expect(select.appearance).toBe('none');
    expect(select['background-image']).toBeTruthy();
    expect(select['background-position']).toMatch(/right \d+px center/);
    expect(parseFloat(select['padding-right'])).toBeGreaterThanOrEqual(24);
    const provider = styles('.v17-inputs label:has(select)', research);
    expect(parseFloat(provider['flex-basis']) - parseFloat(select['padding-right'])).toBeGreaterThanOrEqual(180);
  });

  it('keeps long compile errors and unbroken paths inside the viewport', () => {
    const toast = styles('.toast-bar');
    expect(toast['max-width']).toContain('100vw');
    expect(toast['overflow-wrap']).toBe('anywhere');
    expect(toast['overflow-y']).toBe('auto');
  });
});
