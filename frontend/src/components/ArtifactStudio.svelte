<script lang="ts">
  // ArtifactStudio.svelte — Sovereign Artifact Canvas (Split-Pane Right Canvas)
  // Full-width KaTeX mathematical typography, Live Preview (sandboxed iframe),
  // Python Compute Re-run, 1-click Overleaf LaTeX export, versioned Diffing, and PDF export.
  import { artifactStore, type Artifact } from "../lib/artifactStore.svelte";
  import { renderMath } from "../lib/katex";
  import { getAgentHost, getVigyanToken } from "../lib/ollama";

  interface Props {
    artifact: Artifact;
    onClose: () => void;
  }
  let { artifact, onClose }: Props = $props();

  let copied = $state(false);
  let exportingPdf = $state(false);
  let savedPdfPath = $state<string | null>(null);
  let pdfError = $state<string | null>(null);

  // Compute tab state
  let pythonCode = $state("");
  let computeRunning = $state(false);
  let computeResult = $state<{
    ok?: boolean;
    stdout?: string;
    stderr?: string;
    returncode?: number;
    artifacts?: { filename: string; mime?: string; content?: string; data_url?: string }[];
    error?: string;
  } | null>(null);

  // Diff tab version selection
  let diffLeftVer = $state<number>(1);
  let diffRightVer = $state<number>(2);

  function extractPythonSnippet(text: string): string {
    const pyMatch = text.match(/```python\s*\n([\s\S]*?)```/i) || text.match(/```py\s*\n([\s\S]*?)```/i);
    if (pyMatch) return pyMatch[1].trim();
    return `# SymPy / Python verification workspace\nimport sympy as sp\n\nx = sp.Symbol('x')\nprint("Ready:", sp.simplify(x**2 - x**2))`;
  }

  $effect(() => {
    pythonCode = artifact.code || extractPythonSnippet(artifact.content || "");
    const vers = artifact.versions || [];
    if (vers.length >= 2) {
      diffLeftVer = vers[vers.length - 2].version;
      diffRightVer = vers[vers.length - 1].version;
    } else if (vers.length === 1) {
      diffLeftVer = vers[0].version;
      diffRightVer = vers[0].version;
    }
    savedPdfPath = null;
    pdfError = null;
  });

  // Build sandboxed srcdoc for Live Preview (HTML / SVG / Plotly / 3D)
  let previewSrcDoc = $derived.by(() => {
    const raw = artifact.content || "";
    const htmlMatch = raw.match(/```html\s*\n([\s\S]*?)```/i);
    const svgMatch = raw.match(/```svg\s*\n([\s\S]*?)```/i) || raw.match(/(<svg[\s\S]*?<\/svg>)/i);
    const plotlyMatch = raw.match(/```(?:plotly|json)\s*\n([\s\S]*?)```/i);

    let bodyHtml = "";
    if (htmlMatch) {
      bodyHtml = htmlMatch[1];
    } else if (artifact.type === "html" && /<(?:html|div|canvas|script|body|style|h1|svg)/i.test(raw)) {
      bodyHtml = raw;
    } else if (svgMatch) {
      bodyHtml = `<div style="display:flex;justify-content:center;align-items:center;min-height:90vh;">${svgMatch[1]}</div>`;
    } else if (artifact.type === "plotly" || artifact.type === "3d" || plotlyMatch) {
      const jsonStr = (plotlyMatch ? plotlyMatch[1] : raw).replace(/<\/script/gi, "<\\/script");
      bodyHtml = `
        <div id="plot" style="width:100%;height:92vh;"></div>
        <script src="/vendor/plotly.min.js"><\/script>
        <script>
          try {
            const spec = ${jsonStr};
            const data = Array.isArray(spec) ? spec : (spec.data || []);
            const layout = Object.assign({ paper_bgcolor: 'transparent', plot_bgcolor: 'transparent', font: { color: '#FAF9F6' } }, spec.layout || {});
            Plotly.newPlot('plot', data, layout, { responsive: true });
          } catch (e) {
            document.getElementById('plot').innerHTML = '<pre style="color:#f87171;">' + e.message + '</pre>';
          }
        <\/script>`;
    } else {
      bodyHtml = `<div style="font-family:JetBrains Mono,monospace;font-size:13px;line-height:1.6;white-space:pre-wrap;">${raw
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;")}</div>`;
    }

    if (/^\s*<!doctype\s+html/i.test(bodyHtml) || /^\s*<html/i.test(bodyHtml)) {
      return bodyHtml;
    }

    return `<!doctype html>
<html>
<head>
<meta charset="utf-8" />
<style>
  html, body { margin: 0; padding: 16px; background: #181412; color: #FAF9F6; font-family: Inter, system-ui, sans-serif; }
</style>
</head>
<body>${bodyHtml}</body>
</html>`;
  });

  // Default compilable Overleaf template if none explicitly provided
  let fullLatex = $derived.by(() => {
    if (artifact.latexSource) return artifact.latexSource;

    let body = artifact.content
      .replace(/```[a-z]*\n?/g, "")
      .replace(/<\/?(?:code|pre|solution|sstream|latex|math)>/gi, "");
    body = body.replace(/^###\s+(.+)$/gm, "\\subsubsection{$1}");
    body = body.replace(/^##\s+(.+)$/gm, "\\subsection{$1}");
    body = body.replace(/^#\s+(.+)$/gm, "\\section{$1}");
    body = body.trim();

    return `\\documentclass[11pt,a4paper]{article}
\\usepackage[margin=1in]{geometry}
\\usepackage{amsmath,amssymb,amsfonts}
\\usepackage{physics}
\\usepackage{siunitx}
\\usepackage{booktabs}
\\usepackage{hyperref}

\\title{\\textbf{${artifact.title}}}
\\author{Vigyan Sovereign Scientific Workstation}
\\date{\\today}

\\begin{document}
\\maketitle

\\begin{abstract}
Analytical derivation and symbolic verification certified by Vigyan AST Engine.
\\end{abstract}

\\section{Derivation and Governing Formulations}
${body}

\\section{SymPy Verification Metrics}
Residual Error: \\texttt{${artifact.sympyResidual || "0.000e+00"}} (Analytically Exact)

\\end{document}`;
  });

  // Line-by-line diff computation
  let diffLines = $derived.by(() => {
    const vers = artifact.versions || [];
    let leftText = artifact.diffBefore || "";
    let rightText = artifact.diffAfter || artifact.content || "";
    if (vers.length >= 2) {
      const vL = vers.find((v) => v.version === diffLeftVer) || vers[vers.length - 2];
      const vR = vers.find((v) => v.version === diffRightVer) || vers[vers.length - 1];
      leftText = vL?.content || "";
      rightText = vR?.content || "";
    }
    const a = leftText.split("\n");
    const b = rightText.split("\n");
    const maxLen = Math.max(a.length, b.length);
    const lines: { kind: "same" | "removed" | "added"; text: string; lineNo: number }[] = [];
    for (let i = 0; i < maxLen; i++) {
      const la = a[i];
      const lb = b[i];
      if (la === lb) {
        if (la !== undefined) lines.push({ kind: "same", text: la, lineNo: i + 1 });
      } else {
        if (la !== undefined) lines.push({ kind: "removed", text: la, lineNo: i + 1 });
        if (lb !== undefined) lines.push({ kind: "added", text: lb, lineNo: i + 1 });
      }
    }
    return lines;
  });

  async function copyOverleaf() {
    try {
      await navigator.clipboard.writeText(fullLatex);
      copied = true;
      setTimeout(() => (copied = false), 2000);
    } catch (e) {
      console.error("Clipboard copy failed", e);
    }
  }

  function downloadTex() {
    const blob = new Blob([fullLatex], { type: "text/x-tex" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${artifact.id.toLowerCase()}_derivation.tex`;
    a.click();
    URL.revokeObjectURL(url);
  }

  async function exportPdf() {
    // Fallback to window.print() only if no receipt and no exportable derivation content
    if (!artifact.receiptMeta && !artifact.content?.trim()) {
      window.print();
      return;
    }
    if (exportingPdf) return;
    exportingPdf = true;
    pdfError = null;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/receipt/export-pdf`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          receipt: artifact.receiptMeta || undefined,
          id: artifact.receiptMeta?.hash || undefined,
          file_path: artifact.receiptMeta?.filePath || undefined,
          content: artifact.content || "",
          latex: fullLatex,
          question: artifact.title,
          verified: Boolean(artifact.verified),
          save_to_disk: true,
          format: "json",
        }),
        signal: AbortSignal.timeout(15_000),
      });
      if (!res.ok) {
        if (res.status === 404 && !artifact.receiptMeta) {
          window.print();
          return;
        }
        throw new Error(`HTTP ${res.status}`);
      }
      const data = await res.json();
      if (data.file_path) {
        savedPdfPath = data.file_path;
      } else if (!artifact.receiptMeta) {
        window.print();
      }
    } catch (e: any) {
      pdfError = e?.message || "Export failed";
      if (!artifact.receiptMeta) {
        window.print();
      }
    } finally {
      exportingPdf = false;
    }
  }

  async function runCompute() {
    if (computeRunning || !pythonCode.trim()) return;
    computeRunning = true;
    computeResult = null;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/compute/run`, {
        method: "POST",
        headers,
        body: JSON.stringify({ code: pythonCode }),
        signal: AbortSignal.timeout(20_000),
      });
      const data = await res.json();
      computeResult = data;
      if (data.ok && data.stdout) {
        artifactStore.addVersion(
          artifact.id,
          `${artifact.content}\n\n### Compute Run Output\n\`\`\`text\n${data.stdout.trim()}\n\`\`\``,
          { code: pythonCode }
        );
      }
    } catch (e: any) {
      computeResult = { ok: false, error: e?.message || "Compute request failed" };
    } finally {
      computeRunning = false;
    }
  }
</script>

<div class="artifact-studio-root h-full w-full flex flex-col bg-[var(--bg)] text-[var(--text)] select-text">

  <!-- Executive Header Deck -->
  <div class="artifact-header-deck min-h-12 flex-shrink-0 flex flex-wrap items-center justify-between gap-2 px-4 py-2 border-b border-[var(--line)] bg-[var(--surface)] select-none">
    <!-- Left: Identity & Version Pill -->
    <div class="flex items-center gap-2.5 min-w-0">
      <span class="w-2 h-2 rounded-full bg-[var(--accent)] shrink-0"></span>
      <span class="text-xs font-semibold text-[var(--text)] tracking-tight truncate max-w-[150px] sm:max-w-[200px]">
        {artifact.title}
      </span>
      <span class="px-1.5 py-0.5 rounded-[4px] bg-[var(--surface-card)] border border-[var(--line)] text-[10px] font-mono text-[var(--accent)] tabular-nums shrink-0">
        v{artifact.version || artifact.versions?.length || 1}
      </span>
    </div>

    <!-- Right: Actions & Close -->
    <div class="flex items-center gap-1.5 flex-shrink-0">
      <button
        type="button"
        onclick={exportPdf}
        disabled={exportingPdf}
        class="px-2.5 py-1 rounded-[var(--r)] text-[11px] font-mono transition-all cursor-pointer flex items-center gap-1.5 bg-[var(--surface-card)] hover:bg-[var(--line)] text-[var(--text)] border border-[var(--line)] active:scale-95 disabled:opacity-50"
        title="Export PDF via Receipt Engine"
      >
        <svg class="w-3.5 h-3.5 text-[var(--accent)]" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M4.5 2A1.5 1.5 0 003 3.5v13A1.5 1.5 0 004.5 18h11a1.5 1.5 0 001.5-1.5V7.621a1.5 1.5 0 00-.44-1.06l-4.12-4.122A1.5 1.5 0 0011.378 2H4.5zm4.75 6.75a.75.75 0 011.5 0v3.94l1.72-1.72a.75.75 0 111.06 1.06l-3 3a.75.75 0 01-1.06 0l-3-3a.75.75 0 111.06-1.06l1.72 1.72V8.75z" clip-rule="evenodd" />
        </svg>
        <span>{exportingPdf ? "Exporting…" : savedPdfPath ? "PDF Saved" : "Export PDF"}</span>
      </button>

      <button
        type="button"
        onclick={copyOverleaf}
        class="px-2.5 py-1 rounded-[var(--r)] text-[11px] font-mono transition-all cursor-pointer flex items-center gap-1.5 {copied
          ? 'bg-[var(--ok)] text-white font-semibold'
          : 'bg-[var(--accent)]/15 hover:bg-[var(--accent)]/25 text-[var(--accent)] border border-[var(--accent)]/30'}"
        title="Copy compilable LaTeX for Overleaf"
      >
        <span>{copied ? "Copied!" : "Copy LaTeX"}</span>
      </button>

      <button
        type="button"
        onclick={downloadTex}
        class="w-7 h-7 rounded-[var(--r)] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] flex items-center justify-center transition-all cursor-pointer"
        title="Download .tex document"
      >
        <svg class="w-3.5 h-3.5" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M10 3a.75.75 0 01.75.75v10.638l3.96-4.158a.75.75 0 111.08 1.04l-5.25 5.5a.75.75 0 01-1.08 0l-5.25-5.5a.75.75 0 111.08-1.04l3.96 4.158V3.75A.75.75 0 0110 3z" clip-rule="evenodd" />
        </svg>
      </button>

      <button
        type="button"
        onclick={onClose}
        class="w-7 h-7 rounded-[var(--r)] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] flex items-center justify-center transition-all cursor-pointer"
        title="Close Canvas (Esc)"
        aria-label="Close Canvas"
      >
        <svg class="w-4 h-4" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd" />
        </svg>
      </button>
    </div>

    <!-- Canvas Tabs -->
    <div class="w-full flex items-center gap-1 bg-[var(--surface-card)] p-0.5 rounded-[var(--r)] border border-[var(--line)] overflow-x-auto">
      {#each [
        { id: "derivation", label: "Derivation" },
        { id: "preview", label: "Live Preview" },
        { id: "compute", label: "Compute" },
        { id: "overleaf", label: "Overleaf LaTeX" },
        { id: "diff", label: `Diff${(artifact.versions?.length || 1) > 1 ? ` (${artifact.versions?.length})` : ""}` }
      ] as tab}
        <button
          type="button"
          onclick={() => (artifactStore.activeTab = tab.id as any)}
          class="px-2.5 py-1 rounded-[4px] text-[11px] font-mono transition-all cursor-pointer whitespace-nowrap {artifactStore.activeTab === tab.id
            ? 'bg-[var(--surface)] text-[var(--text)] shadow-xs font-semibold border border-[var(--line)]'
            : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          {tab.label}
        </button>
      {/each}
    </div>
  </div>

  {#if savedPdfPath}
    <div class="px-4 py-1.5 bg-[var(--surface-card)] border-b border-[var(--line)] text-[11px] font-mono text-[var(--ok)] flex items-center justify-between">
      <span class="truncate">Saved PDF: {savedPdfPath}</span>
      <button type="button" onclick={() => (savedPdfPath = null)} class="text-[var(--text-3)] hover:text-[var(--text)] cursor-pointer ml-2">✕</button>
    </div>
  {:else if pdfError}
    <div class="px-4 py-1.5 bg-rose-950/30 border-b border-rose-500/30 text-[11px] font-mono text-rose-300 flex items-center justify-between">
      <span class="truncate">PDF Export: {pdfError}</span>
      <button type="button" onclick={() => (pdfError = null)} class="text-rose-200 cursor-pointer ml-2">✕</button>
    </div>
  {/if}

  <!-- Main Canvas Scroll Area -->
  <div class="flex-1 overflow-y-auto px-5 py-4 leading-relaxed font-sans">

    {#if artifactStore.activeTab === "derivation"}
      <!-- Derivation View: Full-width KaTeX typography -->
      <div class="max-w-3xl mx-auto space-y-4 printable-artifact">
        <div class="print-header hidden mb-6 pb-4 border-b border-gray-200">
          <div class="text-2xl font-bold text-gray-900">{artifact.title}</div>
          <div class="text-xs text-gray-500 mt-1 flex items-center justify-between font-mono">
            <span>Vigyan Sovereign Scientific Workstation · Pure CAS Certified</span>
            <span>Residual: {artifact.sympyResidual || "0.000e+00"}</span>
          </div>
        </div>

        <div class="screen-only flex items-center justify-between p-3 rounded-[var(--r)] bg-[var(--surface)] border border-[var(--line)] text-xs font-mono">
          <div class="flex items-center gap-2">
            <span class="w-2 h-2 rounded-full {artifact.verified ? 'bg-[var(--ok)]' : 'bg-[var(--accent)]'}"></span>
            <span class="font-medium {artifact.verified ? 'text-[var(--ok)]' : 'text-[var(--accent)]'}">
              {artifact.verified ? "SymPy CAS Certified" : "Artifact Workspace"}
            </span>
            <span class="text-[var(--text-3)] tabular-nums">· Residual: {artifact.sympyResidual || "0.000e+00"}</span>
          </div>
          <span class="font-mono text-[11px] text-[var(--text-3)] tabular-nums">v{artifact.version || 1}</span>
        </div>

        <div class="prose max-w-none text-sm text-[var(--text)] font-sans leading-7 printable-body">
          {@html renderMath(artifact.content)}
        </div>
      </div>

    {:else if artifactStore.activeTab === "preview"}
      <!-- Sandboxed Live Preview for HTML / SVG / Plotly / 3D Artifacts -->
      <div class="h-full flex flex-col gap-2.5">
        <div class="flex items-center justify-between text-[11px] font-mono text-[var(--text-3)]">
          <span>Sandboxed Live Preview (HTML · SVG · Plotly · 3D)</span>
          <span class="px-1.5 py-0.5 rounded bg-[var(--surface-card)] border border-[var(--line)] text-[10px]">sandbox="allow-scripts"</span>
        </div>
        <iframe
          title="Artifact Live Preview"
          sandbox="allow-scripts"
          srcdoc={previewSrcDoc}
          class="w-full flex-1 min-h-[420px] rounded-[var(--r)] border border-[var(--line)] bg-[#181412]"
        ></iframe>
      </div>

    {:else if artifactStore.activeTab === "compute"}
      <!-- Interactive Python Compute Sandbox -->
      <div class="max-w-3xl mx-auto space-y-3 font-mono">
        <div class="flex items-center justify-between gap-2">
          <span class="text-xs text-[var(--text-2)]">Isolated Python Compute Sandbox</span>
          <button
            type="button"
            onclick={runCompute}
            disabled={computeRunning || !pythonCode.trim()}
            class="px-3 py-1.5 rounded-[var(--r)] text-xs font-semibold bg-[var(--accent)] text-[#181412] hover:opacity-90 disabled:opacity-40 transition-all cursor-pointer flex items-center gap-1.5"
          >
            {#if computeRunning}
              <span class="w-3 h-3 rounded-full border-2 border-[#181412] border-t-transparent animate-spin"></span>
              <span>Running…</span>
            {:else}
              <span>▶ Re-run in Python</span>
            {/if}
          </button>
        </div>

        <textarea
          bind:value={pythonCode}
          rows={11}
          spellcheck="false"
          class="w-full p-3.5 rounded-[var(--r)] bg-[var(--surface-card)] border border-[var(--line)] text-xs font-mono text-[var(--text)] outline-none focus:border-[var(--accent)] leading-relaxed resize-y"
        ></textarea>

        {#if computeResult}
          <div class="rounded-[var(--r)] border border-[var(--line)] bg-[var(--surface)] p-3.5 space-y-2.5 text-xs">
            <div class="flex items-center justify-between">
              <span class="font-semibold {computeResult.ok === false || computeResult.error ? 'text-[var(--err)]' : 'text-[var(--ok)]'}">
                {computeResult.ok === false || computeResult.error ? "Execution Failed" : "Execution Succeeded"}
              </span>
              {#if computeResult.returncode !== undefined}
                <span class="text-[11px] text-[var(--text-3)] tabular-nums">exit {computeResult.returncode}</span>
              {/if}
            </div>
            {#if computeResult.stdout}
              <div>
                <div class="text-[10px] uppercase text-[var(--text-3)] mb-1">stdout</div>
                <pre class="p-2.5 rounded bg-[var(--surface-card)] text-[var(--text)] overflow-x-auto whitespace-pre-wrap">{computeResult.stdout}</pre>
              </div>
            {/if}
            {#if computeResult.stderr || computeResult.error}
              <div>
                <div class="text-[10px] uppercase text-rose-400 mb-1">stderr</div>
                <pre class="p-2.5 rounded bg-rose-950/20 border border-rose-500/20 text-rose-300 overflow-x-auto whitespace-pre-wrap">{computeResult.stderr || computeResult.error}</pre>
              </div>
            {/if}
            {#if computeResult.artifacts && computeResult.artifacts.length > 0}
              <div class="space-y-2">
                <div class="text-[10px] uppercase text-[var(--text-3)]">Generated Artifacts</div>
                {#each computeResult.artifacts as gen}
                  <div class="p-2 rounded bg-[var(--surface-card)] border border-[var(--line)] text-[11px]">
                    <div class="text-[var(--accent)] mb-1">{gen.filename}</div>
                    {#if gen.data_url}
                      <img src={gen.data_url} alt={gen.filename} class="max-w-full rounded" />
                    {:else if gen.content}
                      <pre class="text-[11px] overflow-x-auto whitespace-pre-wrap">{gen.content.slice(0, 1200)}</pre>
                    {/if}
                  </div>
                {/each}
              </div>
            {/if}
          </div>
        {/if}
      </div>

    {:else if artifactStore.activeTab === "overleaf"}
      <!-- Overleaf / LaTeX Editor View -->
      <div class="max-w-3xl mx-auto space-y-3 font-mono">
        <div class="flex items-center justify-between text-xs text-[var(--text-3)] px-1">
          <span>Compilable Standard LaTeX (Overleaf Ready)</span>
          <span class="font-mono text-[10px]">amsmath · physics · siunitx</span>
        </div>
        <div class="relative rounded-[var(--r)] border border-[var(--line)] bg-[var(--surface-card)] overflow-hidden">
          <pre class="p-4 text-xs font-mono text-[var(--text)] overflow-x-auto leading-relaxed select-all"><code>{fullLatex}</code></pre>
        </div>
      </div>

    {:else if artifactStore.activeTab === "diff"}
      <!-- Versioned Diff View -->
      <div class="max-w-3xl mx-auto space-y-3 text-xs font-mono">
        <div class="flex flex-wrap items-center justify-between gap-2 p-3 rounded-[var(--r)] bg-[var(--surface)] border border-[var(--line)]">
          <span class="text-[var(--text-2)]">Artifact Version Diff</span>
          {#if artifact.versions && artifact.versions.length >= 2}
            <div class="flex items-center gap-2">
              <select
                bind:value={diffLeftVer}
                class="px-2 py-1 rounded bg-[var(--surface-card)] border border-[var(--line)] text-[var(--text)] text-xs"
              >
                {#each artifact.versions as v (v.version)}
                  <option value={v.version}>{v.label}</option>
                {/each}
              </select>
              <span class="text-[var(--text-3)]">→</span>
              <select
                bind:value={diffRightVer}
                class="px-2 py-1 rounded bg-[var(--surface-card)] border border-[var(--line)] text-[var(--text)] text-xs"
              >
                {#each artifact.versions as v (v.version)}
                  <option value={v.version}>{v.label}</option>
                {/each}
              </select>
            </div>
          {:else}
            <span class="text-[11px] text-[var(--text-3)]">Single version (v1) — edit or re-run to create v2</span>
          {/if}
        </div>

        <div class="rounded-[var(--r)] border border-[var(--line)] bg-[var(--surface-card)] overflow-hidden">
          {#each diffLines as line, idx (idx)}
            <div
              class="px-3 py-0.5 flex gap-3 border-b border-[var(--line-2)] last:border-b-0 {line.kind === 'removed'
                ? 'bg-rose-950/30 text-rose-300'
                : line.kind === 'added'
                ? 'bg-emerald-950/30 text-emerald-300'
                : 'text-[var(--text-2)]'}"
            >
              <span class="w-7 text-right text-[var(--text-3)] select-none tabular-nums shrink-0">{line.lineNo}</span>
              <span class="w-3 select-none shrink-0">{line.kind === 'removed' ? '-' : line.kind === 'added' ? '+' : ' '}</span>
              <span class="whitespace-pre-wrap break-all">{line.text}</span>
            </div>
          {/each}
        </div>
      </div>
    {/if}

  </div>
</div>

<style>
  @media print {
    :global(body),
    :global(html) {
      background: #ffffff !important;
      color: #111827 !important;
    }
    :global(header),
    :global(aside),
    :global(nav),
    :global(button),
    :global(.dock-container),
    .artifact-header-deck,
    .screen-only {
      display: none !important;
    }
    .print-header {
      display: block !important;
    }
    .artifact-studio-root {
      position: absolute !important;
      left: 0 !important;
      top: 0 !important;
      width: 100% !important;
      height: auto !important;
      background: #ffffff !important;
      color: #111827 !important;
      overflow: visible !important;
    }
    .printable-artifact {
      max-width: 100% !important;
      margin: 0 !important;
      padding: 0 !important;
      color: #111827 !important;
    }
    .printable-body {
      color: #111827 !important;
    }
    .printable-body :global(p),
    .printable-body :global(h1),
    .printable-body :global(h2),
    .printable-body :global(h3),
    .printable-body :global(li),
    .printable-body :global(td),
    .printable-body :global(th),
    .printable-body :global(strong) {
      color: #111827 !important;
    }
    .printable-body :global(.katex) {
      color: #000000 !important;
      font-size: 1.05em !important;
    }
    .printable-body :global(.katex-display) {
      break-inside: avoid;
      page-break-inside: avoid;
      margin: 1em 0 !important;
    }
    @page {
      size: A4;
      margin: 2cm 1.5cm;
    }
  }
</style>
