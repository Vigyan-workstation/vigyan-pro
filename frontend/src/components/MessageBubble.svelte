<script lang="ts">
  import { renderMath } from "../lib/katex";
  import StemInlineCard from "./StemInlineCard.svelte";
  import AttachmentCard from "./AttachmentCard.svelte";
  import InlineArtifactPill from "./InlineArtifactPill.svelte";
  import ReceiptBadge from "./ReceiptBadge.svelte";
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
    sympyGrounding?: string;
    attachment?: Attachment;
    digest?: Digest;
    artifact?: Artifact;
    receiptStatus?: ReceiptStatus;
    receiptMeta?: ReceiptMeta;
    canTrimPrior?: boolean;
    onAction?: (actionText: string) => void;
    onDelete?: (id: string) => void;
    onTrimPrior?: (id: string) => void;
    onReceiptClick?: (meta: ReceiptMeta) => void;
  }
  let {
    id,
    role,
    content,
    streaming = false,
    toolResults = [],
    sympyGrounding,
    attachment,
    digest,
    artifact,
    receiptStatus,
    receiptMeta,
    canTrimPrior = false,
    onAction,
    onDelete,
    onTrimPrior,
    onReceiptClick,
  }: Props = $props();

  let copied = $state(false);
  let copiedLatex = $state(false);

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

  function truncatedHash(h?: string) {
    if (!h) return "—";
    const clean = h.replace(/^sha256:/, "");
    return clean.slice(0, 8) + "…" + clean.slice(-4);
  }

  // Render math in assistant messages
  const rendered = $derived(
    isUser ? content : renderMath(content)
  );
</script>

{#if isUser}
  <!-- Linear-Style Terminal Turn (User Prompt) -->
  <div class="turn-user w-full py-2.5 px-3 rounded-lg border border-[var(--line-2)] bg-[var(--surface-card-2)]/60 hover:border-[var(--line)] transition-all duration-150 group my-1.5 flex items-start gap-3 animate-linear-slide">
    <span class="text-[var(--accent)] font-mono text-[13px] select-none font-bold pt-0.5">&gt;</span>
    <div class="flex-1 min-w-0 select-text">
      {#if attachment}
        <div class="mb-2"><AttachmentCard {attachment} /></div>
      {/if}
      <p class="whitespace-pre-wrap text-[13.5px] font-normal leading-relaxed text-[var(--text)]">{content}</p>
    </div>
    {#if onDelete && id}
      <button
        type="button"
        onclick={() => onDelete?.(id)}
        title="Delete prompt"
        class="opacity-0 group-hover:opacity-100 linear-btn px-1.5 py-0.5 text-[10px] text-[var(--text-3)] hover:text-red-400 transition-opacity"
      >
        ✕
      </button>
    {/if}
  </div>
{:else}
  <!-- Linear-Style Execution Card (Assistant Derivation / Result) -->
  <div class="linear-card w-full rounded-xl overflow-hidden my-3 animate-linear-slide group">

    <!-- Card Top Telemetry & Micro-Actions Header -->
    <div class="border-b border-[var(--line-2)] px-4 py-2 flex items-center justify-between text-xs font-mono bg-black/[0.03] dark:bg-white/[0.015]">
      <!-- Left: Grounded Status Indicators -->
      <div class="flex items-center gap-3">
        {#if receiptStatus === "verified"}
          <button
            type="button"
            onclick={() => receiptMeta && onReceiptClick?.(receiptMeta)}
            class="flex items-center gap-1.5 text-[var(--ok)] text-[11px] font-medium cursor-pointer hover:underline"
            title="Verified by SymPy Computer Algebra System. Click to inspect receipt."
          >
            <span class="w-1.5 h-1.5 rounded-full bg-[var(--ok)] animate-linear-dot"></span>
            <span>CAS Verified</span>
          </button>
        {:else if receiptStatus === "unable_to_check"}
          <span class="flex items-center gap-1.5 text-[var(--text-3)] text-[11px]">
            <span class="w-1.5 h-1.5 rounded-full bg-[var(--text-3)]"></span>
            <span>Unable to Check</span>
          </span>
        {:else}
          <span class="flex items-center gap-1.5 text-[var(--warn)] text-[11px]">
            <span class="w-1.5 h-1.5 rounded-full bg-[var(--warn)]"></span>
            <span>Unverified (Heuristic)</span>
          </span>
        {/if}

        <span class="text-[var(--line)]">|</span>
        <span class="text-[var(--text-3)] text-[10.5px]">SymPy 1.14 AST</span>

        {#if receiptMeta?.residual}
          <span class="text-[var(--line)]">|</span>
          <span class="text-[var(--text-3)] text-[10.5px]">residual: {receiptMeta.residual}</span>
        {/if}
      </div>

      <!-- Right: Linear Micro-Actions -->
      <div class="flex items-center gap-1 opacity-70 group-hover:opacity-100 transition-opacity">
        <button
          type="button"
          onclick={handleCopy}
          title="Copy markdown text"
          class="linear-btn px-2 py-0.5 text-[10px]"
        >
          {copied ? "Copied" : "Copy"}
        </button>

        {#if latexFormulas.length > 0}
          <button
            type="button"
            onclick={handleCopyLatex}
            title="Copy LaTeX formulas"
            class="linear-btn px-2 py-0.5 text-[10px] text-emerald-400 hover:text-emerald-300"
          >
            {copiedLatex ? "LaTeX Copied" : "LaTeX"}
          </button>
        {/if}

        {#if receiptMeta}
          <button
            type="button"
            onclick={handleDownloadPdf}
            disabled={downloadingPdf}
            title="Export derivation receipt as a watermarked PDF"
            class="linear-btn px-2 py-0.5 text-[10px] text-sky-400 hover:text-sky-300 flex items-center gap-1"
          >
            {#if downloadingPdf}
              <span class="inline-block w-2 h-2 border border-sky-400 border-t-transparent rounded-full animate-spin"></span>
            {:else}
              <span>PDF</span>
            {/if}
          </button>
          <button
            type="button"
            onclick={handleDownloadJson}
            title="Download signed receipt JSON (.rcpt.json)"
            class="linear-btn px-2 py-0.5 text-[10px]"
          >
            JSON
          </button>
        {/if}

        {#if onDelete && id}
          <button
            type="button"
            onclick={() => onDelete?.(id)}
            title="Delete this result"
            class="linear-btn px-1.5 py-0.5 text-[10px] hover:text-red-400"
          >
            ✕
          </button>
        {/if}
      </div>
    </div>

    <!-- Card Body Area -->
    <div class="px-5 py-4 text-[var(--text)]">
      {#if digest}
        <div class="mb-3.5 p-3 rounded-lg bg-[var(--surface)] border border-[var(--line)] space-y-2.5">
          <div class="flex items-center justify-between text-xs">
            <span class="font-semibold text-[var(--text)] flex items-center gap-1.5">
              <span class="text-[var(--ok)]">⬡</span>
              <span>Engineering Digest: {digest.filename}</span>
            </span>
            <span class="text-[10px] font-mono text-[var(--ok)] px-1.5 py-0.5 rounded border border-[var(--ok)]/30 bg-[var(--ok)]/10">
              Document Analyzed
            </span>
          </div>

          <p class="text-xs text-[var(--text-2)] leading-relaxed select-text">
            {digest.summary}
          </p>

          {#if digest.metrics && digest.metrics.length > 0}
            <div class="flex flex-wrap gap-1.5 pt-1">
              {#each digest.metrics as m}
                <span class="text-[10.5px] font-mono bg-white/[0.04] border border-[var(--line)] text-[var(--text)] px-2 py-0.5 rounded select-text">
                  {m}
                </span>
              {/each}
            </div>
          {/if}

          {#if digest.actions && digest.actions.length > 0}
            <div class="pt-2 border-t border-[var(--line-2)] flex flex-wrap gap-2">
              {#each digest.actions as act}
                <button
                  type="button"
                  onclick={() => onAction?.(act)}
                  class="linear-btn px-2.5 py-1 text-xs font-medium text-[var(--text)]"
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
        <div class="mb-3">
          <InlineArtifactPill {artifact} />
        </div>
      {/if}

      <!-- Assistant text response with offline KaTeX typography -->
      {#if !content && streaming}
        <div class="flex items-center gap-3 py-2 select-none">
          <div class="flex items-center gap-[3px] h-3.5 px-1" aria-label="Computing derivation">
            {#each [0, 1, 2, 3, 4, 5, 6, 7] as i}
              <span
                class="linear-pulse-bar bg-[var(--text-2)] rounded-full"
                style="animation-delay: {i * 0.08}s;"
              ></span>
            {/each}
          </div>
          <span class="text-xs font-mono text-[var(--text-2)]">
            Executing deterministic derivation…
          </span>
        </div>
      {/if}

      {#if content}
        <div class="prose-vigyan text-[13.5px] leading-relaxed select-text font-normal">
          <!-- eslint-disable-next-line svelte/no-at-html-tags -->
          {@html rendered}{#if streaming}<span class="animate-pulse text-[var(--accent)] ml-1 font-mono">▋</span>{/if}
        </div>
      {/if}
    </div>

    <!-- Card Footer (Receipt Proof Link) -->
    {#if receiptMeta}
      <div class="px-4 py-2 border-t border-[var(--line-2)] bg-black/[0.02] dark:bg-white/[0.01] flex items-center justify-between text-[10.5px] font-mono text-[var(--text-3)] select-none">
        <div class="flex items-center gap-2">
          <span>SHA-256:</span>
          <span class="text-[var(--text-2)]">{truncatedHash(receiptMeta.hash)}</span>
          <span class="text-[var(--line)]">•</span>
          <span>Zero Network Egress</span>
        </div>
        <button
          type="button"
          onclick={() => receiptMeta && onReceiptClick?.(receiptMeta)}
          class="hover:text-[var(--text)] transition-colors cursor-pointer flex items-center gap-1 text-[var(--accent)] hover:underline"
        >
          <span>Inspect Full Proof</span>
          <span>→</span>
        </button>
      </div>
    {/if}

  </div>
{/if}

<style>
  @keyframes linearWave {
    0%, 100% {
      height: 3px;
      opacity: 0.3;
      transform: scaleY(1);
    }
    50% {
      height: 12px;
      opacity: 1;
      transform: scaleY(1.1);
    }
  }
  .linear-pulse-bar {
    width: 2px;
    min-height: 3px;
    animation: linearWave 0.9s cubic-bezier(0.16, 1, 0.3, 1) infinite;
  }
  :global(.prose-vigyan .katex) {
    font-size: 1.05em;
  }
  :global(.prose-vigyan .katex-display) {
    margin: 0.6em 0;
    overflow-x: auto;
    padding: 0.3em 0;
  }
  :global(.prose-vigyan pre) {
    background: var(--surface);
    border: 1px solid var(--line);
    border-radius: 6px;
    padding: 0.75rem 1rem;
    font-family: var(--mono);
    font-size: 12.5px;
    overflow-x: auto;
  }
  :global(.prose-vigyan code) {
    font-family: var(--mono);
    font-size: 0.9em;
    background: rgba(255, 255, 255, 0.05);
    border: 1px solid var(--line);
    border-radius: 4px;
    padding: 0.1em 0.35em;
  }
</style>
