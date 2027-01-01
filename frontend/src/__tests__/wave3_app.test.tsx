import React, { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from '../App';
import { I18nProvider } from '../i18n';

// Vitest runs in Node. Mount the real hooks and effects, but capture App's JSX
// before its child views mount. Render the resulting UI to HTML for assertions.
let root: Root;
let tree: React.ReactElement;
function AppProbe() {
  tree = App();
  return null;
}

function elements(children: React.ReactNode): React.ReactElement[] {
  return React.Children.toArray(children).flatMap((child) =>
    React.isValidElement<{ children?: React.ReactNode }>(child) ? [child, ...elements(child.props.children)] : [],
  );
}

function control(tag: string, matches: (el: React.ReactElement) => boolean, description?: string) {
  const found = elements(tree).find((el) => el.type === tag && matches(el));
  if (!found) throw new Error(`Expected ${tag} in the current App view: ${description ?? matches}`);
  return found.props;
}

function textContent(children: React.ReactNode): string {
  return React.Children.toArray(children).map((child) =>
    React.isValidElement<{ children?: React.ReactNode }>(child) ? textContent(child.props.children) : String(child),
  ).join('');
}

async function click(label: string) {
  const button = control('button', (el) => el.props['aria-label'] === label ||
    textContent(el.props.children).trim() === label, label);
  expect(button.disabled).toBeFalsy();
  await act(async () => { await button.onClick(); });
}

async function openPath() {
  await click('Import');
  await click('Open Local Path');
  const input = control('input', (el) => el.props.placeholder === './paper/main.tex');
  await act(async () => { input.onChange({ target: { value: './incoming.tex' } }); });
  await click('Import & Create Project');
}

async function mount(options: { open?: object; compileLog?: string; download?: Response } = {}) {
  const anchor = { href: '', download: '', style: {}, click: vi.fn(), remove: vi.fn() };
  const doc = Object.assign(new EventTarget(), {
    documentElement: { dataset: {} },
    body: { appendChild: vi.fn() },
    createElement: vi.fn(() => anchor),
  });
  vi.stubGlobal('IS_REACT_ACT_ENVIRONMENT', true);
  vi.stubGlobal('document', doc);
  vi.stubGlobal('window', Object.assign(new EventTarget(), {
    document: doc, HTMLIFrameElement: class {}, setTimeout, clearTimeout,
    requestAnimationFrame: () => 1, cancelAnimationFrame: vi.fn(),
  }));
  vi.stubGlobal('localStorage', { getItem: () => null, setItem: vi.fn() });
  const createUrl = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:bundle');
  const revokeUrl = vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
  const project = { id: 'paper', name: 'Saved work', format: 'latex', version: 1 };
  const request = vi.fn(async (url: string, _init?: RequestInit) => {
    switch (url) {
      case '/api/health':
        return Response.json({ environment: { tex_compilers: options.compileLog ? { pdflatex: 'pdflatex' } : {} } });
      case '/api/projects': return Response.json({ projects: [project] });
      case '/api/projects/open': return Response.json({ project, ...options.open });
      case '/api/projects/paper/state':
        return Response.json({
          state: { project, proposals: [], claims: [], nodes: [] }, pdf_renders: { before: [], after: [] },
        });
      case '/api/projects/paper/merged?mode=preview': return Response.json({ blocks: [] });
      case '/api/projects/paper/research-analysis':
      case '/api/v14/knowledge-tables': return Response.json({});
      case '/api/projects/paper/compile-pdf?mode=preview':
        return Response.json({ status: 'failed', log: options.compileLog });
      default:
        if (options.download && url.includes('-bundle.zip?')) return options.download;
        throw new Error(`Unexpected request: ${url}`);
    }
  });
  vi.stubGlobal('fetch', request);
  const host = Object.assign(new EventTarget(), { nodeType: 1, tagName: 'DIV', ownerDocument: doc });
  root = createRoot(host as unknown as HTMLElement);
  await act(async () => { root.render(<I18nProvider><AppProbe /></I18nProvider>); });
  return { anchor, createUrl, revokeUrl, request };
}

afterEach(async () => {
  await act(async () => { root?.unmount(); });
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe('App bundle downloads', () => {
  it.each([
    ['Anonymous review bundle (.zip)', 'review-bundle.zip', 400, 'Anonymous export blocked by local identity.'],
    ['Diagnosis Approval Bundle (.zip)', 'diagnosis-bundle.zip', 503, 'Diagnosis service unavailable.'],
  ] as const)('shows HTTP errors for %s without downloading the error body', async (label, file, status, message) => {
    const detail = status === 400 ? message : { message };
    const { anchor, createUrl, request } = await mount({ download: Response.json({ detail }, { status }) });
    await click('Bundles');
    await click(label);
    expect(request.mock.calls.some(([url]) => url.includes(`/${file}?`) && url.includes('export_mode=anonymous'))).toBe(true);
    const html = renderToStaticMarkup(tree);
    expect(html).toContain('role="alert"');
    expect(html).toContain(message);
    expect(createUrl).not.toHaveBeenCalled();
    expect(anchor.click).not.toHaveBeenCalled();
  });

  it('keeps private audit selected through a language change and downloads the returned ZIP bytes', async () => {
    const bytes = new Uint8Array([80, 75, 3, 4, 0, 255]);
    const download = new Response(bytes, { headers: { 'Content-Disposition': 'attachment; filename="private.zip"' } });
    const { anchor, createUrl, request, revokeUrl } = await mount({ download });
    await click('Bundles');
    const privacy = () => control('select', (el) => el.props.id === 'bundle-privacy');
    expect(privacy().value).toBe('anonymous');
    await act(async () => { privacy().onChange({ target: { value: 'private_audit' } }); });
    // The language button is outside the dropdown. Its click bubbles to the shell.
    await act(async () => {
      control('button', (el) => el.props.className === 'lang-toggle-btn').onClick();
      control('div', (el) => el.props.className === 'app-shell').onClick();
    });
    await click('审阅包');
    expect(privacy().value).toBe('private_audit');
    await click('私有审阅包 (.zip)');
    const path = request.mock.calls.find(([url]) => url.includes('/review-bundle.zip?'))?.[0];
    const url = new URL(path ?? '', 'http://localhost');
    expect(url.pathname).toBe('/api/projects/paper/review-bundle.zip');
    expect(Object.fromEntries(url.searchParams)).toEqual({ mode: 'preview', export_mode: 'private_audit', lang: 'zh-CN' });
    expect(createUrl).toHaveBeenCalledOnce();
    const blob = createUrl.mock.calls[0][0] as Blob;
    expect(new Uint8Array(await blob.arrayBuffer())).toEqual(bytes);
    expect(anchor.href).toBe('blob:bundle');
    expect(anchor.download).toBe('private.zip');
    expect(anchor.click).toHaveBeenCalledOnce();
    expect(anchor.remove).toHaveBeenCalledOnce();
    await vi.waitFor(() => expect(revokeUrl).toHaveBeenCalledWith('blob:bundle'));
  });

  it('downloads the diagnosis archive under its fallback filename when no server filename was supplied', async () => {
    const { anchor, request, revokeUrl } = await mount({ download: new Response('PK') });
    await click('Bundles');
    await click('Diagnosis Approval Bundle (.zip)');
    const path = request.mock.calls.find(([url]) => url.includes('/diagnosis-bundle.zip?'))?.[0];
    const url = new URL(path ?? '', 'http://localhost');
    expect(Object.fromEntries(url.searchParams)).toEqual({ export_mode: 'anonymous', lang: 'en' });
    expect(anchor.download).toBe('diagnosis-bundle.zip');
    expect(anchor.click).toHaveBeenCalledOnce();
    await vi.waitFor(() => expect(revokeUrl).toHaveBeenCalledWith('blob:bundle'));
  });
});

describe('App project and compiler notices', () => {
  it('reports both digests when a local manuscript resumes different saved work', async () => {
    const warning = 'Existing project resumed. The selected manuscript was not imported.';
    const existing = 'a1'.repeat(32);
    const incoming = 'b2'.repeat(32);
    const { request } = await mount({
      open: {
        resumed_existing_project: true, existing_source_sha256: existing,
        incoming_source_sha256: incoming, warning,
      },
    });
    await openPath();
    expect(request).toHaveBeenCalledWith('/api/projects/open', expect.objectContaining({
      method: 'POST', body: JSON.stringify({ path: './incoming.tex' }),
    }));
    const html = renderToStaticMarkup(tree);
    expect(html).toContain('role="alert"');
    expect(html).toContain(warning);
    expect(html).toContain(existing);
    expect(html).toContain(incoming);
    expect(html).not.toContain('Manuscript imported!');
    const requestCount = request.mock.calls.length;
    await click('Dismiss notice');
    const dismissed = renderToStaticMarkup(tree);
    expect(dismissed).not.toContain(warning);
    expect(dismissed).toContain('Saved work');
    expect(request).toHaveBeenCalledTimes(requestCount);
  });

  it('distinguishes reopening the same manuscript from importing a new one', async () => {
    const digest = 'ac'.repeat(32);
    await mount({
      open: { resumed_existing_project: true, existing_source_sha256: digest, incoming_source_sha256: digest },
    });
    await openPath();
    const html = renderToStaticMarkup(tree);
    expect(html).toContain('Reopened the existing project.');
    expect(html).not.toContain('Manuscript imported!');
    expect(html).not.toContain('role="alert"');
  });

  it('keeps a successful import free of existing-project warnings', async () => {
    await mount();
    await openPath();
    const html = renderToStaticMarkup(tree);
    expect(html).toContain('Manuscript imported!');
    expect(html).not.toContain('role="alert"');
  });

  it('shows the complete leading word from the LaTeX diagnostic in the error toast', async () => {
    const diagnostic = 'No such file or directory: paper.cls';
    const preamble = 'Loading package...\n'.repeat(12);
    const { request } = await mount({ compileLog: `pdflatex (failed)\n${preamble}${diagnostic}\n` });
    expect(request.mock.calls.map(([url]) => url)).toContain('/api/projects/paper/compile-pdf?mode=preview');
    const html = renderToStaticMarkup(tree);
    expect(html).toContain('role="alert"');
    expect(html).toContain(diagnostic);
  });
});
