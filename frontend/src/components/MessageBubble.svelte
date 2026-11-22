<script lang="ts">
  import { renderMath } from "../lib/katex";
  import StemInlineCard from "./StemInlineCard.svelte";
  import AttachmentCard from "./AttachmentCard.svelte";
  import InlineArtifactPill from "./InlineArtifactPill.svelte";
  import { getAgentHost, getVigyanToken } from "../lib/ollama";
  import type { ToolResult } from "../lib/ollama";
  import type { Attachment, Digest, ReceiptStatus, ReceiptMeta } from "../lib/chatStore.svelte";
  import type { Artifact } from "../lib/artifactStore.svelte";

  interface Props {
    id?: string;
    role: "user" | "assistant";
    content: string;
    streaming?: boolean;
    toolResults?: ToolResult[];
    attachment?: Attachment;
    digest?: Digest;
    artifact?: Artifact;
    receiptStatus?: ReceiptStatus;
    receiptMeta?: ReceiptMeta;
    onAction?: (actionText: string) => void;
    onDelete?: (id: string) => void;
    onReceiptClick?: (meta: ReceiptMeta) => void;
  }
  let {
    id,
    role,
    content,
    streaming = false,
    toolResults = [],
    attachment,
    digest,
    artifact,
    receiptStatus,
    receiptMeta,
    onAction,
    onDelete,
    onReceiptClick,
  }: Props = $props();

  let copied = $state(false);
  let copiedLatex = $state(false);
  let showMenu = $state(false);

  const isUser = $derived(role === "user");

  const latexFormulas = $derived.by(() => {
    if (!content || isUser) return [];
    const formulas: string[] = [];
    const display = content.match(/\$\$([\s\S]+?)\$\$/g);
    if (display) formulas.push(...display.map((f) => f.slice(2, -2).trim()));
    const inline = content.match(/(?<!\$)\$([^\$\n]+?)\$(?!\$)/g);
    if (inline) formulas.push(...inline.map((f) => f.slice(1, -1).trim()));
    return formulas;
  });

  function handleCopy() {
    if (!content) return;
    try {
      navigator.clipboard.writeText(content);
      copied = true;
      setTimeout(() => {
        copied = false;
      }, 1500);
    } catch {}
  }

  function handleCopyLatex() {
    if (latexFormulas.length === 0) return;
    try {
      const textToCopy = latexFormulas.join("\n\n");
      navigator.clipboard.writeText(textToCopy);
      copiedLatex = true;
      setTimeout(() => {
        copiedLatex = false;
      }, 1500);
    } catch {}
  }

  let downloadingPdf = $state(false);

  async function handleDownloadPdf() {
    if (!receiptMeta || downloadingPdf) return;
    downloadingPdf = true;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      let res: Response;
      if (receiptMeta.filePath) {
        res = await fetch(
          `${host}/api/receipt/export-pdf?file_path=${encodeURIComponent(receiptMeta.filePath)}&token=${encodeURIComponent(token)}`,
          { signal: AbortSignal.timeout(10_000) }
        );
      } else if (receiptMeta.hash) {
        res = await fetch(
          `${host}/api/receipt/export-pdf?id=${encodeURIComponent(receiptMeta.hash)}&token=${encodeURIComponent(token)}`,
          { signal: AbortSignal.timeout(10_000) }
        );
      } else {
        res = await fetch(`${host}/api/receipt/export-pdf`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(token ? { "X-Vigyan-Token": token } : {})
          },
          body: JSON.stringify({ receipt: receiptMeta }),
          signal: AbortSignal.timeout(10_000)
        });
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const blob = await res.blob();
      const dispo = res.headers.get("Content-Disposition") || "";
      const name = dispo.match(/filename="([^"]+)"/)?.[1] || `receipt-${receiptMeta.hash?.replace("sha256:", "").slice(0, 12) || "export"}.pdf`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      console.error("PDF download failed", e);
    } finally {
      downloadingPdf = false;
    }
  }

  async function handleDownloadJson() {
    if (!receiptMeta) return;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      if (receiptMeta.filePath || receiptMeta.hash) {
        const query = receiptMeta.filePath 
          ? `file_path=${encodeURIComponent(receiptMeta.filePath)}` 
          : `id=${encodeURIComponent(receiptMeta.hash || "")}`;
        const a = document.createElement("a");
        a.href = `${host}/api/receipt/download?${query}&token=${encodeURIComponent(token)}`;
        a.download = (receiptMeta.filePath?.split("/").pop()) || `receipt-${receiptMeta.hash?.replace("sha256:", "").slice(0, 12) || "export"}.rcpt.json`;
        a.click();
      } else {
        const res = await fetch(`${host}/api/receipt/download`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(token ? { "X-Vigyan-Token": token } : {})
          },
          body: JSON.stringify({ receipt: receiptMeta })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `receipt-${receiptMeta.hash?.replace("sha256:", "").slice(0, 12) || "export"}.rcpt.json`;
        a.click();
        URL.revokeObjectURL(url);
      }
    } catch (e: any) {
      console.error("JSON download failed", e);
    }
  }

  // Render math in assistant messages
  const rendered = $derived(
    isUser ? content : renderMath(content)
  );
</script>

{#if isUser}
  <!-- Linear-Style Terminal User Query -->
  <div class="turn group flex items-start gap-2.5 py-2 px-3 rounded-[var(--r)] hover:bg-[var(--line-2)] transition-colors border border-transparent hover:border-[var(--line-2)] my-1.5 select-text">
    <span class="text-[var(--accent)] font-mono text-[14px] font-bold select-none leading-none pt-0.5">&gt;</span>
    <div class="flex-1 min-w-0">
      {#if attachment}
        <div class="mb-2"><AttachmentCard {attachment} /></div>
      {/if}
      <div class="text-[13.5px] font-mono text-[var(--text)] leading-relaxed whitespace-pre-wrap">{content}</div>
    </div>
    {#if onDelete && id}
      <button
        type="button"
        onclick={() => onDelete?.(id)}
        title="Delete this query from context"
        class="opacity-0 group-hover:opacity-100 text-[10px] font-mono text-[var(--text-3)] hover:text-[var(--err)] transition-opacity px-1 cursor-pointer"
      >
        ✕
      </button>
    {/if}
  </div>
{:else}
  <!-- Linear-Style Scientific Execution Card -->
  <div class="execution-card my-2.5 p-4 rounded-[var(--r)] bg-[var(--surface)] border border-[var(--line)] shadow-xs transition-all hover:border-[var(--text-3)]/30 spring-card-in group">
    <!-- Meta Bar with CAS Status & Stealth Micro-Actions -->
    <div class="flex items-center justify-between pb-2 mb-2.5 border-b border-[var(--line-2)] text-[11px] font-mono select-none">
      <div class="flex items-center gap-2">
        <span class="w-2 h-2 rounded-full {receiptStatus === 'verified' ? 'bg-[var(--accent)] cas-seal-pulse' : (receiptStatus === 'unverified' ? 'bg-amber-400' : 'bg-[var(--accent)]')}"></span>
        <span class="font-medium text-[var(--text-2)]">
          {receiptStatus === 'verified' ? 'CAS Verified · Residual 0' : (receiptStatus === 'unverified' ? 'Unverified Computation' : 'Deterministic CAS AST')}
        </span>
      </div>

      <!-- Stealth Micro-Actions on Card Hover -->
      <div class="flex items-center gap-1.5 opacity-0 group-hover:opacity-100 transition-opacity">
        {#if receiptMeta}
          <button
            type="button"
            onclick={() => onReceiptClick?.(receiptMeta)}
            class="text-[10px] font-mono text-[var(--accent)] hover:underline cursor-pointer px-1 py-0.5"
            title="Inspect derivation receipt details"
          >
            #{receiptMeta.hash?.replace('sha256:', '').slice(0, 8) || 'CAS'}
          </button>
        {/if}

        <button
          type="button"
          onclick={handleCopy}
          class="px-1.5 py-0.5 rounded text-[10px] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer"
          title="Copy calculation output"
        >
          {copied ? "Copied" : "Copy"}
        </button>

        <!-- Discreet 3-dot More Menu -->
        <div class="relative">
          <button
            type="button"
            onclick={(e) => { e.stopPropagation(); showMenu = !showMenu; }}
            class="w-5 h-5 flex items-center justify-center rounded text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer text-[12px] leading-none"
            title="Actions (Export PDF, JSON, LaTeX)"
          >
            ···
          </button>

          {#if showMenu}
            <div
              class="fixed inset-0 z-30 cursor-default"
              onclick={() => (showMenu = false)}
              onkeydown={(e) => e.key === "Escape" && (showMenu = false)}
              role="button"
              tabindex="0"
              aria-label="Dismiss menu"
            ></div>
            <div
              class="absolute right-0 top-6 z-40 w-36 bg-[var(--surface-card)] border border-[var(--line)] rounded-[var(--r)] shadow-xl py-1 text-[11px] font-mono select-none"
            >
              {#if latexFormulas.length > 0}
                <button
                  type="button"
                  onclick={() => { showMenu = false; handleCopyLatex(); }}
                  class="w-full text-left px-3 py-1.5 hover:bg-[var(--line-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                >
                  {copiedLatex ? "LaTeX Copied" : "Copy LaTeX"}
                </button>
              {/if}
              {#if receiptMeta}
                <button
                  type="button"
                  onclick={() => { showMenu = false; handleDownloadPdf(); }}
                  disabled={downloadingPdf}
                  class="w-full text-left px-3 py-1.5 hover:bg-[var(--line-2)] hover:text-[var(--text)] transition-colors cursor-pointer text-[var(--accent)]"
                >
                  {downloadingPdf ? "Generating PDF…" : "Export PDF"}
                </button>
                <button
                  type="button"
                  onclick={() => { showMenu = false; handleDownloadJson(); }}
                  class="w-full text-left px-3 py-1.5 hover:bg-[var(--line-2)] hover:text-[var(--text)] transition-colors cursor-pointer"
                >
                  Download JSON
                </button>
              {/if}
              {#if onDelete && id}
                <div class="border-t border-[var(--line-2)] my-1"></div>
                <button
                  type="button"
                  onclick={() => { showMenu = false; onDelete?.(id); }}
                  class="w-full text-left px-3 py-1.5 hover:bg-red-500/10 text-red-400 hover:text-red-300 transition-colors cursor-pointer"
                >
                  Delete
                </button>
              {/if}
            </div>
          {/if}
        </div>
      </div>
    </div>

    {#if digest}
      <div class="mb-3 p-3 rounded-[var(--r)] bg-[var(--surface-card)] border border-[var(--line)] space-y-2">
        <div class="flex items-center justify-between text-xs">
          <span class="font-semibold text-[var(--text)] flex items-center gap-1.5">
            <span class="text-[var(--ok)]">⬡</span>
            <span>Engineering Digest: {digest.filename}</span>
          </span>
          <span class="text-[10px] text-[var(--ok)] bg-[var(--ok)]/10 px-2 py-0.5 rounded border border-[var(--ok)]/20 font-mono">
            Document Analyzed
          </span>
        </div>

        <p class="text-xs text-[var(--text-2)] leading-relaxed select-text">
          {digest.summary}
        </p>

        {#if digest.metrics && digest.metrics.length > 0}
          <div class="flex flex-wrap gap-1.5 pt-1">
            {#each digest.metrics as m}
              <span class="text-[11px] font-mono bg-[var(--surface)] border border-[var(--line)] text-[var(--text)] px-2 py-0.5 rounded select-text">
                {m}
              </span>
            {/each}
          </div>
        {/if}

        {#if digest.actions && digest.actions.length > 0}
          <div class="pt-2 border-t border-[var(--line)] flex flex-wrap gap-2">
            {#each digest.actions as act}
              <button
                type="button"
                onclick={() => onAction?.(act)}
                class="flex items-center gap-1.5 px-3 py-1 rounded bg-[var(--text)] text-[var(--bg)] hover:opacity-90 text-xs font-semibold shadow-xs transition-all cursor-pointer"
              >
                <span>⬡</span>
                <span>{act}</span>
              </button>
            {/each}
          </div>
        {/if}
      </div>
    {/if}

    <!-- Compact Reference Pills for Engineering Artifacts -->
    {#if toolResults && toolResults.length > 0}
      <div class="mb-3 space-y-2">
        {#each toolResults as t}
          <StemInlineCard tool={t} />
        {/each}
      </div>
    {/if}

    <!-- Sovereign Artifact Reference Pill (Click-to-Open) -->
    {#if artifact}
      <div class="mb-3"><InlineArtifactPill {artifact} /></div>
    {/if}

    <!-- Assistant text response with offline KaTeX typography -->
    {#if !content && streaming}
      <div class="flex items-center gap-3 py-2 select-none">
        <div class="flex items-center gap-[3px] h-4 px-1" aria-label="Generating animation">
          {#each [0, 1, 2, 3, 4, 5, 6, 7] as i}
            <span
              class="quantum-bar bg-[var(--accent)] rounded-full"
              style="animation-delay: {i * 0.08}s;"
            ></span>
          {/each}
        </div>
        <span class="text-xs font-mono text-[var(--text-2)]">
          Evaluating symbolic AST in local memory…
        </span>
      </div>
    {/if}

    <!-- eslint-disable-next-line svelte/no-at-html-tags -->
    {#if content}
      <div class="prose-vigyan text-[13.5px] select-text leading-relaxed">{@html rendered}{#if streaming}<span class="animate-blink text-[var(--accent)] ml-1">▋</span>{/if}</div>
    {/if}
  </div>
{/if}

<style>
  @keyframes quantumWave {
    0%, 100% {
      height: 4px;
      opacity: 0.35;
      transform: scaleY(1);
    }
    50% {
      height: 15px;
      opacity: 1;
      transform: scaleY(1.15);
      box-shadow: 0 0 8px rgba(255, 255, 255, 0.7);
    }
  }
  .quantum-bar {
    width: 2.5px;
    min-height: 4px;
    animation: quantumWave 1.05s cubic-bezier(0.45, 0.05, 0.55, 0.95) infinite;
  }
  :global(.prose-vigyan .katex) {
    font-size: 1.08em;
  }
  :global(.prose-vigyan .katex-display) {
    margin: 0.8em 0;
    overflow-x: auto;
    padding: 0.4em 0;
  }
  :global(.prose-vigyan .inline-code) {
    font-family: "SF Mono", "Cascadia Code", "Fira Code", monospace;
    font-size: 0.88em;
    background: var(--surface-card);
    border: 1px solid var(--line);
    border-radius: 4px;
    padding: 0.15em 0.4em;
    color: var(--text);
  }
</style>
