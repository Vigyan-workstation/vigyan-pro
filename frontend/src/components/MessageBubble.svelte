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

  // Render math in assistant messages
  const rendered = $derived(
    isUser ? content : renderMath(content)
  );
</script>

<div class="flex w-full animate-fade-in {isUser ? 'justify-end' : 'justify-start'} my-2 group">
  <div
    class="
      max-w-[90%] leading-relaxed break-words relative
      {isUser
        ? 'bg-[#0e121a] border border-white/[0.08] text-[#f3f4f6] px-4 py-3 rounded-2xl rounded-tr-sm font-normal shadow-sm'
        : 'bg-[#030508] border border-white/[0.05] text-[#e2e8f0] px-5 py-4 rounded-xl shadow-sm w-full'}
    "
  >
    {#if isUser}
      {#if attachment}
        <AttachmentCard {attachment} />
      {/if}
      {#if content}
        <p class="whitespace-pre-wrap text-[14px] leading-relaxed select-text">{content}</p>
      {/if}
    {:else}

      {#if digest}
        <div class="mb-3 p-3.5 rounded-xl bg-[#0c0e14] border border-white/10 space-y-3">
          <div class="flex items-center justify-between text-xs">
            <span class="font-semibold text-white flex items-center gap-1.5">
              <span class="text-[#10b981]">⬡</span>
              <span>Engineering Digest: {digest.filename}</span>
            </span>
            <span class="text-[10px] text-[#10b981] bg-[#10b981]/10 px-2 py-0.5 rounded border border-[#10b981]/20 font-mono">
              Document Analyzed
            </span>
          </div>

          <p class="text-xs text-[#9ca3af] leading-relaxed select-text">
            {digest.summary}
          </p>

          {#if digest.metrics && digest.metrics.length > 0}
            <div class="flex flex-wrap gap-1.5 pt-1">
              {#each digest.metrics as m}
                <span class="text-[11px] font-mono bg-white/[0.05] border border-white/10 text-white px-2 py-0.5 rounded select-text">
                  {m}
                </span>
              {/each}
            </div>
          {/if}

          {#if digest.actions && digest.actions.length > 0}
            <div class="pt-2 border-t border-white/[0.06] flex flex-wrap gap-2">
              {#each digest.actions as act}
                <button
                  type="button"
                  onclick={() => onAction?.(act)}
                  class="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-white text-black hover:bg-slate-200 text-xs font-semibold shadow transition-all cursor-pointer"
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
        <InlineArtifactPill {artifact} />
      {/if}

      <!-- Assistant text response with offline KaTeX typography -->
      {#if !content && streaming}
        <div class="flex items-center gap-3 py-1.5 select-none">
          <div class="flex items-center gap-[3px] h-4 px-1" aria-label="Generating animation">
            {#each [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11] as i}
              <span
                class="quantum-bar bg-white rounded-full"
                style="animation-delay: {i * 0.08}s;"
              ></span>
            {/each}
          </div>
          <span class="text-xs font-mono text-neutral-300 font-medium">
            Generating sovereign response…
          </span>
        </div>
      {/if}
      <!-- eslint-disable-next-line svelte/no-at-html-tags -->
      {#if content}
        <div class="prose-vigyan text-[14px] select-text">{@html rendered}{#if streaming}<span class="animate-blink text-white ml-1 drop-shadow-[0_0_8px_rgba(255,255,255,0.8)]">▋</span>{/if}</div>
      {/if}

      <!-- CAS Verification Badge & Quick Export Actions -->
      {#if !isUser && receiptStatus}
        <div class="mt-2.5 flex items-center flex-wrap gap-2">
          <ReceiptBadge
            status={receiptStatus}
            onClick={() => receiptMeta && onReceiptClick?.(receiptMeta)}
          />
          {#if receiptMeta}
            <button
              type="button"
              onclick={handleDownloadPdf}
              disabled={downloadingPdf}
              title="Export derivation receipt as a watermarked PDF (https://experimentlab.in)"
              class="px-2 py-0.5 rounded text-[10px] font-mono bg-[#38bdf8]/10 hover:bg-[#38bdf8]/20 text-[#38bdf8] border border-[#38bdf8]/25 transition-all cursor-pointer flex items-center gap-1 disabled:opacity-40"
            >
              {#if downloadingPdf}
                <span class="inline-block w-2.5 h-2.5 border-2 border-[#38bdf8] border-t-transparent rounded-full animate-spin"></span>
                <span>Exporting…</span>
              {:else}
                <span>📄 PDF</span>
              {/if}
            </button>
            <button
              type="button"
              onclick={handleDownloadJson}
              title="Download signed derivation receipt JSON (.rcpt.json)"
              class="px-2 py-0.5 rounded text-[10px] font-mono bg-white/[0.04] hover:bg-white/[0.1] text-[var(--text-2)] hover:text-white border border-white/[0.08] transition-all cursor-pointer"
            >
              📥 JSON
            </button>
          {/if}
        </div>
      {/if}
    {/if}

    <!-- Discreet Hover Micro-Toolbar for Context Actions -->
    {#if !streaming && id}
      <div
        class="
          opacity-0 group-hover:opacity-100 transition-opacity duration-150
          flex items-center gap-1.5 mt-2.5 pt-2 border-t border-white/[0.06] text-[11px] text-[#9ca3af]
          {isUser ? 'justify-end' : 'justify-start'}
        "
      >
        <button
          type="button"
          onclick={handleCopy}
          title="Copy content"
          class="px-2 py-0.5 rounded bg-white/[0.04] hover:bg-white/[0.1] hover:text-white border border-white/[0.08] transition-colors cursor-pointer"
        >
          {copied ? "Copied" : "Copy"}
        </button>
        {#if latexFormulas.length > 0}
          <button
            type="button"
            onclick={handleCopyLatex}
            title="Copy mathematical LaTeX equations to clipboard"
            class="px-2 py-0.5 rounded bg-white/[0.04] hover:bg-[#10b981]/20 hover:text-[#10b981] hover:border-[#10b981]/30 border border-white/[0.08] transition-colors cursor-pointer text-[10px] font-mono"
          >
            {copiedLatex ? "LaTeX Copied" : "Copy LaTeX"}
          </button>
        {/if}
        {#if !isUser && receiptMeta}
          <button
            type="button"
            onclick={handleDownloadPdf}
            disabled={downloadingPdf}
            title="Download watermarked receipt PDF"
            class="px-2 py-0.5 rounded bg-[#38bdf8]/10 hover:bg-[#38bdf8]/20 text-[#38bdf8] hover:border-[#38bdf8]/40 border border-[#38bdf8]/20 transition-colors cursor-pointer text-[10px] font-mono flex items-center gap-1 disabled:opacity-40"
          >
            {#if downloadingPdf}
              <span class="inline-block w-2 h-2 border border-[#38bdf8] border-t-transparent rounded-full animate-spin"></span>
            {:else}
              <span>📄 PDF</span>
            {/if}
          </button>
          <button
            type="button"
            onclick={handleDownloadJson}
            title="Download signed receipt JSON (.rcpt.json)"
            class="px-2 py-0.5 rounded bg-white/[0.04] hover:bg-white/[0.1] hover:text-white border border-white/[0.08] transition-colors cursor-pointer text-[10px] font-mono"
          >
            📥 JSON
          </button>
        {/if}
        {#if canTrimPrior && onTrimPrior}
          <button
            type="button"
            onclick={() => onTrimPrior?.(id)}
            title="Trim prior conversation turns before this point"
            class="px-2 py-0.5 rounded bg-white/[0.04] hover:bg-amber-500/20 hover:text-amber-300 hover:border-amber-500/30 border border-white/[0.08] transition-colors cursor-pointer"
          >
            Trim Prior
          </button>
        {/if}
        {#if onDelete}
          <button
            type="button"
            onclick={() => onDelete?.(id)}
            title="Delete this message from context"
            class="px-2 py-0.5 rounded bg-white/[0.04] hover:bg-red-500/20 hover:text-red-300 hover:border-red-500/30 border border-white/[0.08] transition-colors cursor-pointer"
          >
            Delete
          </button>
        {/if}
      </div>
    {/if}
  </div>
</div>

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
    background: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.1);
    border-radius: 4px;
    padding: 0.15em 0.4em;
    color: #e2e8f0;
  }
</style>
