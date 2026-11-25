<script lang="ts">
  import { renderMath } from "../lib/katex";
  import StemInlineCard from "./StemInlineCard.svelte";
  import AttachmentCard from "./AttachmentCard.svelte";
  import { getAgentHost, getVigyanToken } from "../lib/ollama";
  import type { ToolResult } from "../lib/ollama";
  import type { Attachment, Digest, ReceiptStatus, ReceiptMeta } from "../lib/chatStore.svelte";

  interface Props {
    id?: string;
    role: "user" | "assistant";
    content: string;
    streaming?: boolean;
    toolResults?: ToolResult[];
    attachment?: Attachment;
    digest?: Digest;
    artifact?: any;
    receiptStatus?: ReceiptStatus;
    receiptMeta?: ReceiptMeta;
    onAction?: (actionText: string) => void;
    onDelete?: (id: string) => void;
    onReceiptClick?: (meta: ReceiptMeta) => void;
    onOpenCanvas?: () => void;
  }
  let {
    id,
    role,
    content,
    streaming = false,
    toolResults = [],
    attachment,
    receiptStatus,
    receiptMeta,
    onDelete,
    onReceiptClick,
    onOpenCanvas,
  }: Props = $props();

  let copied = $state(false);
  let copiedLatex = $state(false);
  let downloadingPdf = $state(false);
  let savedPdfPath = $state<string | null>(null);
  let openingPdf = $state(false);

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

  async function handleDownloadPdf() {
    if (downloadingPdf) return;
    downloadingPdf = true;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/receipt/export-pdf`, {
        method: "POST",
        headers,
        body: JSON.stringify({
          receipt: receiptMeta,
          content: content,
          latex: latexFormulas[0] || "",
          question: "Mathematical Derivation & Analytical Solution",
          verified: receiptStatus === "verified",
          save_to_disk: true,
          format: "json"
        }),
        signal: AbortSignal.timeout(15_000)
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data = await res.json();
      if (data.file_path) {
        savedPdfPath = data.file_path;
      }
    } catch (e: any) {
      console.error("PDF export failed", e);
      alert(`PDF export failed: ${e?.message || e}`);
    } finally {
      downloadingPdf = false;
    }
  }

  async function handleOpenPdf() {
    if (!savedPdfPath || openingPdf) return;
    openingPdf = true;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      await fetch(`${host}/api/system/open-file`, {
        method: "POST",
        headers,
        body: JSON.stringify({ path: savedPdfPath }),
      });
    } catch (e: any) {
      console.error("Failed to open PDF", e);
    } finally {
      openingPdf = false;
    }
  }

  // Render math in assistant messages
  const rendered = $derived(
    isUser ? content : renderMath(content)
  );
</script>

{#if isUser}
  <!-- Clean Terminal User Query -->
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
        class="opacity-0 group-hover:opacity-100 text-[10px] font-mono text-[var(--text-3)] hover:text-rose-400 transition-opacity px-1 cursor-pointer"
      >
        ✕
      </button>
    {/if}
  </div>
{:else}
  <!-- Pure Linear Scientific Execution Card -->
  <div class="execution-card my-2.5 p-4 rounded-[var(--r)] bg-[var(--surface)] border border-[var(--line)] shadow-xs transition-all hover:border-[var(--line-2)] group">

    <!-- Interactive Plots / Tools -->
    {#if toolResults && toolResults.length > 0}
      <div class="mb-3 space-y-2">
        {#each toolResults as t}
          <StemInlineCard tool={t} />
        {/each}
      </div>
    {/if}

    <!-- Loading animation when evaluating in local memory -->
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

    <!-- Assistant text response with offline KaTeX typography -->
    {#if content}
      <div class="prose-vigyan text-[13.5px] select-text leading-relaxed">
        <!-- eslint-disable-next-line svelte/no-at-html-tags -->
        {@html rendered}
        {#if streaming}
          <span class="animate-blink text-[var(--accent)] ml-1">▋</span>
        {/if}
      </div>
    {/if}

    <!-- Minimal Subtle Action Bar (Export PDF, Copy LaTeX, Copy) -->
    {#if content && !streaming}
      <div class="mt-3 pt-2.5 border-t border-[var(--line-2)] flex items-center justify-between text-[11px] font-mono select-none">
        <div class="flex items-center gap-2 text-[var(--text-3)]">
          {#if receiptStatus === 'verified'}
            <button
              type="button"
              onclick={() => receiptMeta && onReceiptClick?.(receiptMeta)}
              class="inline-flex items-center gap-1.5 text-[var(--ok)] text-[10px] hover:underline cursor-pointer"
              title="Inspect cryptographic derivation receipt"
            >
              <span class="w-1.5 h-1.5 rounded-full bg-[var(--ok)]"></span>
              <span>CAS Verified</span>
            </button>
          {:else if receiptStatus === 'unable_to_check' && receiptMeta}
            <button
              type="button"
              onclick={() => receiptMeta && onReceiptClick?.(receiptMeta)}
              class="inline-flex items-center gap-1.5 text-amber-400 text-[10px] hover:underline cursor-pointer"
              title="Inspect symbolic verification status"
            >
              <span class="w-1.5 h-1.5 rounded-full bg-amber-400"></span>
              <span>Unable to Check</span>
            </button>
          {:else if receiptMeta}
            <button
              type="button"
              onclick={() => receiptMeta && onReceiptClick?.(receiptMeta)}
              class="inline-flex items-center gap-1.5 text-[var(--text-3)] text-[10px] hover:text-[var(--text)] hover:underline cursor-pointer"
              title="Inspect receipt"
            >
              <span class="w-1.5 h-1.5 rounded-full bg-zinc-400"></span>
              <span>Inspect Receipt</span>
            </button>
          {/if}
        </div>

        <div class="flex items-center gap-2">
          {#if role === "assistant" && onOpenCanvas}
            <button
              type="button"
              onclick={onOpenCanvas}
              class="px-2 py-0.5 rounded text-[10px] text-[var(--text-2)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer"
              title="Open LaTeX / Artifact Studio"
            >
              Open LaTeX
            </button>
          {/if}
          {#if latexFormulas.length > 0}
            <button
              type="button"
              onclick={handleCopyLatex}
              class="px-2 py-0.5 rounded text-[10px] text-[var(--text-2)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer"
              title="Copy LaTeX formula"
            >
              {copiedLatex ? "LaTeX Copied!" : "Copy LaTeX"}
            </button>
          {/if}

          <button
            type="button"
            onclick={handleCopy}
            class="px-2 py-0.5 rounded text-[10px] text-[var(--text-2)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer"
            title="Copy response text"
          >
            {copied ? "Copied!" : "Copy"}
          </button>

          <!-- 1-Click Export PDF Button & Saved Notification -->
          {#if savedPdfPath}
            <div class="flex items-center gap-1.5 px-2 py-0.5 rounded text-[10px] font-mono bg-[var(--surface-card)] text-[var(--ok)] border border-[var(--ok)]/30">
              <svg class="w-3 h-3 text-[var(--ok)] shrink-0" viewBox="0 0 20 20" fill="currentColor">
                <path fill-rule="evenodd" d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z" clip-rule="evenodd" />
              </svg>
              <span>Saved to ~/Downloads</span>
              <button
                type="button"
                onclick={handleOpenPdf}
                disabled={openingPdf}
                class="ml-1 text-[var(--accent)] hover:underline font-semibold cursor-pointer"
                title="Open in system PDF reader (Evince)"
              >
                [{openingPdf ? "Opening…" : "Open"}]
              </button>
            </div>
          {:else}
            <button
              type="button"
              onclick={handleDownloadPdf}
              disabled={downloadingPdf}
              class="px-2.5 py-0.5 rounded text-[10px] font-semibold bg-[var(--surface-card)] hover:bg-[var(--line)] text-[var(--accent)] border border-[var(--accent)]/30 hover:border-[var(--accent)]/60 transition-all cursor-pointer flex items-center gap-1 active:scale-95 disabled:opacity-50"
              title="Export publication PDF to ~/Downloads"
            >
              <svg class="w-3 h-3 text-[var(--accent)]" viewBox="0 0 20 20" fill="currentColor">
                <path fill-rule="evenodd" d="M4.5 2A1.5 1.5 0 003 3.5v13A1.5 1.5 0 004.5 18h11a1.5 1.5 0 001.5-1.5V7.621a1.5 1.5 0 00-.44-1.06l-4.12-4.122A1.5 1.5 0 0011.378 2H4.5zm4.75 6.75a.75.75 0 011.5 0v3.94l1.72-1.72a.75.75 0 111.06 1.06l-3 3a.75.75 0 01-1.06 0l-3-3a.75.75 0 111.06-1.06l1.72 1.72V8.75z" clip-rule="evenodd" />
              </svg>
              <span>{downloadingPdf ? "Exporting PDF…" : "Export PDF"}</span>
            </button>
          {/if}
        </div>
      </div>
    {/if}

  </div>
{/if}
