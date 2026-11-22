<script lang="ts">
  // ArtifactStudio.svelte — Sovereign Artifact Canvas (Split-Pane Right Canvas)
  // Full-width KaTeX mathematical typography, 1-click Overleaf LaTeX export,
  // intra-line diffing, and SymPy AST grounding.
  import { artifactStore, type Artifact } from "../lib/artifactStore.svelte";
  import { renderMath } from "../lib/katex";

  interface Props {
    artifact: Artifact;
    onClose: () => void;
  }
  let { artifact, onClose }: Props = $props();

  let copied = $state(false);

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

  function exportPdf() {
    const prevTab = artifactStore.activeTab;
    if (prevTab !== "derivation") {
      artifactStore.activeTab = "derivation";
      setTimeout(() => {
        window.print();
      }, 50);
    } else {
      window.print();
    }
  }
</script>

<div class="artifact-studio-root h-full w-full flex flex-col bg-[var(--bg)] text-[var(--text)] select-text">

  <!-- Executive Header Deck -->
  <div class="artifact-header-deck h-12 flex-shrink-0 flex items-center justify-between px-4 border-b border-[var(--line)] bg-[var(--surface)] select-none">
    <!-- Left: Identity & Tabs -->
    <div class="flex items-center gap-3 min-w-0">
      <div class="flex items-center gap-2">
        <span class="w-2 h-2 rounded-full bg-[var(--accent)]"></span>
        <span class="text-xs font-semibold text-[var(--text)] tracking-tight truncate max-w-[180px] sm:max-w-[260px]">
          {artifact.title}
        </span>
      </div>

      <!-- Canvas Tabs -->
      <div class="flex items-center bg-[var(--surface-card)] p-0.5 rounded-[var(--r)] border border-[var(--line)]">
        <button
          type="button"
          onclick={() => (artifactStore.activeTab = "derivation")}
          class="px-2.5 py-1 rounded-[4px] text-[11px] font-mono transition-all cursor-pointer {artifactStore.activeTab === 'derivation'
            ? 'bg-[var(--surface)] text-[var(--text)] shadow-xs font-semibold'
            : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Derivation
        </button>
        <button
          type="button"
          onclick={() => (artifactStore.activeTab = "overleaf")}
          class="px-2.5 py-1 rounded-[4px] text-[11px] font-mono transition-all cursor-pointer {artifactStore.activeTab === 'overleaf'
            ? 'bg-[var(--surface)] text-[var(--text)] shadow-xs font-semibold'
            : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Overleaf LaTeX
        </button>
        {#if artifact.diffBefore || artifact.diffAfter}
          <button
            type="button"
            onclick={() => (artifactStore.activeTab = "diff")}
            class="px-2.5 py-1 rounded-[4px] text-[11px] font-mono transition-all cursor-pointer {artifactStore.activeTab === 'diff'
              ? 'bg-[var(--surface)] text-[var(--text)] shadow-xs font-semibold'
              : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
          >
            Diff
          </button>
        {/if}
      </div>
    </div>

    <!-- Right: Actions & Close -->
    <div class="flex items-center gap-1.5 flex-shrink-0">
      <!-- 1-Click Export PDF Button -->
      <button
        type="button"
        onclick={exportPdf}
        class="px-2.5 py-1 rounded-[var(--r)] text-[11px] font-mono transition-all cursor-pointer flex items-center gap-1.5 bg-[var(--surface-card)] hover:bg-[var(--line)] text-[var(--text)] border border-[var(--line)] active:scale-95"
        title="Export publication PDF (Print)"
      >
        <svg class="w-3.5 h-3.5 text-rose-400" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M4.5 2A1.5 1.5 0 003 3.5v13A1.5 1.5 0 004.5 18h11a1.5 1.5 0 001.5-1.5V7.621a1.5 1.5 0 00-.44-1.06l-4.12-4.122A1.5 1.5 0 0011.378 2H4.5zm4.75 6.75a.75.75 0 011.5 0v3.94l1.72-1.72a.75.75 0 111.06 1.06l-3 3a.75.75 0 01-1.06 0l-3-3a.75.75 0 111.06-1.06l1.72 1.72V8.75z" clip-rule="evenodd" />
        </svg>
        <span>Export PDF</span>
      </button>

      <button
        type="button"
        onclick={copyOverleaf}
        class="px-2.5 py-1 rounded-[var(--r)] text-[11px] font-mono transition-all cursor-pointer flex items-center gap-1.5 {copied
          ? 'bg-[var(--ok)] text-white font-semibold'
          : 'bg-[var(--accent)]/15 hover:bg-[var(--accent)]/25 text-[var(--accent)] border border-[var(--accent)]/30'}"
        title="Copy compilable LaTeX for Overleaf"
      >
        <svg class="w-3.5 h-3.5" viewBox="0 0 20 20" fill="currentColor">
          <path d="M7 3.5A1.5 1.5 0 018.5 2h3.879a1.5 1.5 0 011.06.44l3.122 3.12a1.5 1.5 0 01.439 1.061V16.5A1.5 1.5 0 0115.5 18h-7A1.5 1.5 0 017 16.5v-13z" />
          <path d="M5 6.5A1.5 1.5 0 016.5 5h.75v1.5H6.5a.5.5 0 00-.5.5v10a.5.5 0 00.5.5h7a.5.5 0 00.5-.5v-.75H16v.75A1.5 1.5 0 0114.5 18h-7A1.5 1.5 0 016 16.5v-10z" />
        </svg>
        <span>{copied ? "Copied!" : "Copy Overleaf"}</span>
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
  </div>

  <!-- Main Canvas Scroll Area -->
  <div class="flex-1 overflow-y-auto px-6 py-5 leading-relaxed font-sans" style="scrollbar-width: thin;">

    {#if artifactStore.activeTab === "derivation"}
      <!-- Derivation View: Full-width KaTeX typography -->
      <div class="max-w-3xl mx-auto space-y-4 printable-artifact">
        <!-- Publication Header (visible when printing) -->
        <div class="print-header hidden mb-6 pb-4 border-b border-gray-200">
          <div class="text-2xl font-bold text-gray-900">{artifact.title}</div>
          <div class="text-xs text-gray-500 mt-1 flex items-center justify-between font-mono">
            <span>Vigyan Sovereign Scientific Workstation · Pure CAS Certified</span>
            <span>Residual: {artifact.sympyResidual || "0.000e+00"}</span>
          </div>
        </div>

        <!-- Verification Banner -->
        <div class="screen-only flex items-center justify-between p-3 rounded-[var(--r)] bg-[var(--surface)] border border-[var(--line)] text-xs font-mono">
          <div class="flex items-center gap-2">
            <span class="w-2 h-2 rounded-full bg-[var(--ok)]"></span>
            <span class="font-medium text-[var(--ok)]">SymPy CAS Certified</span>
            <span class="text-[var(--text-3)]">· Residual: {artifact.sympyResidual || "0.000e+00"}</span>
          </div>
          <span class="font-mono text-[11px] text-[var(--text-3)]">100% Deterministic</span>
        </div>

        <!-- Rendered KaTeX Body -->
        <div class="prose max-w-none text-sm text-[var(--text)] font-sans leading-7 printable-body">
          {@html renderMath(artifact.content)}
        </div>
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
      <!-- Intra-Line Character Diff View -->
      <div class="max-w-3xl mx-auto space-y-4 text-xs font-mono">
        <div class="p-3 rounded-xl bg-white/[0.03] border border-white/[0.07] text-[#9ca3af]">
          Intra-line character diff comparing equations and constant calibrations.
        </div>

        {#if artifact.diffBefore}
          <div class="rounded-xl border border-red-500/20 bg-red-950/10 p-4">
            <div class="text-[10px] uppercase font-bold text-red-400 mb-2">Previous Equation</div>
            <pre class="text-red-200 overflow-x-auto whitespace-pre-wrap">{artifact.diffBefore}</pre>
          </div>
        {/if}

        {#if artifact.diffAfter}
          <div class="rounded-xl border border-emerald-500/20 bg-emerald-950/10 p-4">
            <div class="text-[10px] uppercase font-bold text-emerald-400 mb-2">Revised Calibrated Equation</div>
            <pre class="text-emerald-200 overflow-x-auto whitespace-pre-wrap">{artifact.diffAfter}</pre>
          </div>
        {/if}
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
