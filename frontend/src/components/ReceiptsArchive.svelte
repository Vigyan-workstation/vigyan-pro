<script lang="ts">
  // ReceiptsArchive.svelte — Linear-grade persistent on-disk receipts audit screen.
  // Displays every cryptographically verified derivation stored in ~/.vigyan/receipts.
  import { onMount } from "svelte";
  import { getAgentHost, getVigyanToken } from "../lib/ollama";
  import type { ReceiptMeta, ReceiptStatus } from "../lib/chatStore.svelte";

  interface Props {
    onInspectReceipt: (receipt: ReceiptMeta) => void;
  }

  let { onInspectReceipt }: Props = $props();

  interface ReceiptItem {
    id: string;
    timestamp: string;
    expression: string;
    result: string;
    status: string;
    engine: string;
    residual: number | string;
    hash: string;
    filePath: string;
    filename: string;
  }

  let receipts = $state<ReceiptItem[]>([]);
  let loading = $state(true);
  let searchQuery = $state("");
  let receiptsDir = $state("~/.vigyan/receipts");
  let dragActive = $state(false);
  let verifyInputRef = $state<HTMLInputElement | null>(null);
  let verifyResult = $state<{
    filename: string;
    valid: boolean;
    status: string;
    reason: string;
    auditSteps: string[];
    meta: ReceiptMeta;
  } | null>(null);
  let verifyError = $state<string | null>(null);

  async function verifyReceiptFile(file: File) {
    verifyError = null;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text);
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/receipt/verify`, {
        method: "POST",
        headers,
        body: JSON.stringify({ receipt: parsed }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) {
        verifyError = data.error || `Verification failed (${res.status})`;
        return;
      }
      const details = data.details || {};
      const checks = parsed.checks || {};
      const sym = parsed.sympy || {};
      const status = data.valid
        ? "verified"
        : checks.sympy === "unable_to_check"
          ? "unable_to_check"
          : "unverified";
      verifyResult = {
        filename: file.name,
        valid: Boolean(data.valid),
        status,
        reason: data.reason || (data.valid ? "Verified offline by SymPy AST." : "Verification failed"),
        auditSteps: details.audit_steps || [],
        meta: {
          hash: String(parsed.id || file.name).slice(0, 16),
          status: status as ReceiptStatus,
          expression: sym.expression || parsed.expression || parsed.question || "",
          exactAnalytical: sym.exact_result || parsed.result || "",
          residual: checks.sympy_residual || "0.000e+00",
          timestamp: parsed.created_at || new Date().toISOString(),
        },
      };
    } catch (err: any) {
      verifyError = err?.message || "Invalid receipt JSON file.";
    }
  }

  function handleDrop(e: DragEvent) {
    e.preventDefault();
    dragActive = false;
    const file = e.dataTransfer?.files?.[0];
    if (file) verifyReceiptFile(file);
  }

  async function loadReceipts() {
    loading = true;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const res = await fetch(`${host}/api/receipts/list`, {
        headers: token ? { "X-Vigyan-Token": token } : {}
      });
      if (res.ok) {
        const data = await res.json();
        receipts = data.receipts || [];
        if (data.dir) receiptsDir = data.dir;
      }
    } catch (e) {
      console.error("Failed to load receipts", e);
    } finally {
      loading = false;
    }
  }

  onMount(() => {
    loadReceipts();
  });

  const filtered = $derived(
    receipts.filter(r => {
      if (!searchQuery.trim()) return true;
      const q = searchQuery.toLowerCase();
      return (
        r.expression.toLowerCase().includes(q) ||
        r.result.toLowerCase().includes(q) ||
        r.hash.toLowerCase().includes(q)
      );
    })
  );

  async function _downloadWithAuth(url: string, fallbackName: string) {
    const token = getVigyanToken();
    const headers: Record<string, string> = {};
    if (token) headers["X-Vigyan-Token"] = token;
    const res = await fetch(url, { headers, signal: AbortSignal.timeout(15_000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const blob = await res.blob();
    const blobUrl = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = blobUrl;
    a.download = fallbackName;
    a.click();
    URL.revokeObjectURL(blobUrl);
  }

  async function exportPdf(item: ReceiptItem) {
    try {
      const host = getAgentHost();
      const query = item.filePath
        ? `file_path=${encodeURIComponent(item.filePath)}`
        : `id=${encodeURIComponent(item.id)}`;
      await _downloadWithAuth(`${host}/api/receipt/export-pdf?${query}`, `receipt-${item.hash}.pdf`);
    } catch (e) {
      console.error("PDF export failed", e);
    }
  }

  async function downloadJson(item: ReceiptItem) {
    try {
      const host = getAgentHost();
      const query = item.filePath
        ? `file_path=${encodeURIComponent(item.filePath)}`
        : `id=${encodeURIComponent(item.id)}`;
      await _downloadWithAuth(`${host}/api/receipt/download?${query}`, item.filename || `receipt-${item.hash}.rcpt.json`);
    } catch (e) {
      console.error("JSON download failed", e);
    }
  }
</script>

<div
  role="region"
  aria-label="Receipts Archive"
  ondragover={(e) => {
    e.preventDefault();
    dragActive = true;
  }}
  ondragleave={() => (dragActive = false)}
  ondrop={handleDrop}
  class="h-full w-full flex flex-col bg-[var(--bg)] text-[var(--text)] overflow-hidden font-sans select-text relative {dragActive ? 'ring-2 ring-inset ring-[var(--accent)]' : ''}"
>
  <input
    bind:this={verifyInputRef}
    type="file"
    accept=".json,.rcpt.json,.receipt.json"
    class="hidden"
    onchange={(e) => {
      const f = (e.currentTarget as HTMLInputElement).files?.[0];
      if (f) verifyReceiptFile(f);
      (e.currentTarget as HTMLInputElement).value = "";
    }}
  />

  <!-- Top Header Bar -->
  <div class="flex items-center justify-between px-6 py-4 border-b border-[var(--line)] bg-[var(--surface)] select-none">
    <div class="flex flex-col gap-0.5">
      <div class="flex items-center gap-2">
        <h1 class="text-sm font-semibold tracking-tight text-[var(--text)]">Receipts Archive</h1>
        <span class="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--ok)]/10 text-[var(--ok)] border border-[var(--ok)]/20">
          Air-Gapped Audit
        </span>
      </div>
      <p class="text-[11px] font-mono text-[var(--text-3)]">
        Every verified answer, stored on disk · Drop a <span class="text-[var(--text-2)]">.rcpt.json</span> to verify offline
      </p>
    </div>

    <div class="flex items-center gap-3">
      <!-- Search Input -->
      <div class="relative">
        <input
          type="text"
          bind:value={searchQuery}
          placeholder="Filter derivations…"
          class="w-48 sm:w-64 px-3 py-1 text-xs font-mono bg-white/[0.04] border border-[var(--line)] rounded-[var(--r)] text-[var(--text)] placeholder-[var(--text-3)] focus:border-[var(--accent)] outline-none transition-colors"
        />
        {#if searchQuery}
          <button
            onclick={() => (searchQuery = "")}
            class="absolute right-2 top-1/2 -translate-y-1/2 text-xs text-[var(--text-3)] hover:text-[var(--text)] cursor-pointer"
          >
            ✕
          </button>
        {/if}
      </div>

      <button
        onclick={() => verifyInputRef?.click()}
        class="flex items-center gap-1.5 px-3 py-1 rounded-[var(--r)] text-xs font-mono text-[var(--text-2)] hover:text-[var(--text)] bg-white/[0.04] hover:bg-white/[0.08] border border-[var(--line)] transition-colors cursor-pointer"
        title="Verify external .rcpt.json file offline"
      >
        <span>✓ Verify File</span>
      </button>

      <button
        onclick={loadReceipts}
        class="flex items-center gap-1.5 px-3 py-1 rounded-[var(--r)] text-xs font-mono text-[var(--text-2)] hover:text-[var(--text)] bg-white/[0.04] hover:bg-white/[0.08] border border-[var(--line)] transition-colors cursor-pointer"
        title="Reload receipts from disk"
      >
        <span>↻ Refresh</span>
      </button>
    </div>
  </div>

  {#if verifyError}
    <div class="mx-6 mt-3 px-4 py-2.5 rounded-[var(--r)] bg-rose-500/10 border border-rose-500/30 text-xs font-mono text-rose-400 flex items-center justify-between">
      <span>Verification error: {verifyError}</span>
      <button onclick={() => (verifyError = null)} class="text-rose-300 hover:text-white cursor-pointer">✕</button>
    </div>
  {/if}

  {#if verifyResult}
    <div class="mx-6 mt-3 px-4 py-3 rounded-[var(--r)] border text-xs font-mono flex items-center justify-between gap-3 {verifyResult.valid ? 'bg-[var(--ok)]/10 border-[var(--ok)]/30 text-[var(--ok)]' : 'bg-amber-500/10 border-amber-500/30 text-amber-400'}">
      <div class="min-w-0">
        <div class="font-semibold truncate">
          {verifyResult.valid ? "✓ Offline Audit Passed" : "⚠ Verification Check"} · {verifyResult.filename}
        </div>
        <div class="text-[11px] opacity-85 truncate">{verifyResult.reason}</div>
      </div>
      <div class="flex items-center gap-2 shrink-0">
        <button
          onclick={() => verifyResult && onInspectReceipt(verifyResult.meta)}
          class="px-2.5 py-1 rounded bg-white/10 hover:bg-white/20 text-[var(--text)] cursor-pointer"
        >
          Inspect
        </button>
        <button onclick={() => (verifyResult = null)} class="px-1.5 opacity-75 hover:opacity-100 cursor-pointer">✕</button>
      </div>
    </div>
  {/if}

  <!-- Table View Container -->
  <div class="flex-1 overflow-y-auto px-6 py-4" style="scrollbar-width: thin;">
    {#if loading}
      <div class="flex flex-col items-center justify-center h-64 gap-2 text-xs font-mono text-[var(--text-3)]">
        <span class="inline-block w-4 h-4 border-2 border-[var(--accent)] border-t-transparent rounded-full animate-spin"></span>
        <span>Scanning ~/.vigyan/receipts/…</span>
      </div>
    {:else if filtered.length === 0}
      <div class="flex flex-col items-center justify-center h-64 gap-2 text-center text-xs font-mono text-[var(--text-3)] select-none">
        <div class="w-10 h-10 rounded-full bg-white/[0.04] border border-[var(--line)] flex items-center justify-center text-base mb-1">
          ✓
        </div>
        {#if searchQuery}
          <p>No receipts match query "{searchQuery}".</p>
        {:else}
          <p>No cryptographic derivation receipts found on disk yet.</p>
          <p class="text-[11px] text-[var(--text-3)] max-w-sm leading-relaxed mt-1">
            Every exact mathematical calculation evaluated via SymPy CAS automatically seals a signed SHA-256 receipt here.
          </p>
        {/if}
      </div>
    {:else}
      <div class="w-full border border-[var(--line)] rounded-[var(--r)] overflow-hidden bg-[var(--surface)] shadow-xs">
        <table class="w-full text-left text-xs font-mono border-collapse">
          <thead>
            <tr class="border-b border-[var(--line)] bg-white/[0.02] text-[10.5px] text-[var(--text-3)] select-none uppercase tracking-wider">
              <th class="py-2.5 px-3.5 font-medium">When</th>
              <th class="py-2.5 px-3.5 font-medium">Expression</th>
              <th class="py-2.5 px-3.5 font-medium">Exact Result</th>
              <th class="py-2.5 px-3.5 font-medium">Residual</th>
              <th class="py-2.5 px-3.5 font-medium">Hash</th>
              <th class="py-2.5 px-3.5 font-medium text-center">Status</th>
              <th class="py-2.5 px-3.5 font-medium text-right">Actions</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-[var(--line-2)] text-[12px]">
            {#each filtered as item (item.id || item.filePath)}
              <tr class="hover:bg-white/[0.02] transition-colors group">
                <td class="py-2.5 px-3.5 whitespace-nowrap text-[11px] text-[var(--text-3)]">
                  {item.timestamp}
                </td>
                <td class="py-2.5 px-3.5 font-medium text-[var(--text)] max-w-[200px] truncate" title={item.expression}>
                  {item.expression}
                </td>
                <td class="py-2.5 px-3.5 text-[var(--text-2)] max-w-[220px] truncate" title={item.result}>
                  {item.result || "—"}
                </td>
                <td class="py-2.5 px-3.5 whitespace-nowrap text-[var(--ok)] font-semibold">
                  {item.residual}
                </td>
                <td class="py-2.5 px-3.5 whitespace-nowrap text-[11px] text-[var(--text-3)] font-mono">
                  {item.hash}…
                </td>
                <td class="py-2.5 px-3.5 whitespace-nowrap text-center">
                  {#if item.status === 'verified' || item.status === 'passed'}
                    <span class="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-[var(--ok)]/10 text-[var(--ok)] border border-[var(--ok)]/20">
                      <span>✓</span> Verified
                    </span>
                  {:else if item.status === 'unable_to_check'}
                    <span class="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-amber-500/10 text-amber-400 border border-amber-500/20">
                      <span>⚠</span> Unable to check
                    </span>
                  {:else}
                    <span class="inline-flex items-center gap-1 text-[10px] px-1.5 py-0.5 rounded bg-zinc-500/10 text-zinc-400 border border-zinc-500/20">
                      <span>?</span> Unverified
                    </span>
                  {/if}
                </td>
                <td class="py-2.5 px-3.5 whitespace-nowrap text-right select-none">
                  <div class="inline-flex items-center gap-1.5 text-[11px]">
                    <button
                      onclick={() => onInspectReceipt({
                        hash: item.id,
                        filePath: item.filePath,
                        exactAnalytical: item.result,
                        expression: item.expression,
                        question: item.expression,
                        residual: String(item.residual),
                        sympyVersion: item.engine,
                        timestamp: item.timestamp,
                        status: (item.status === 'verified' || item.status === 'passed' ? 'verified' : (item.status === 'unable_to_check' ? 'unable_to_check' : 'unverified'))
                      })}
                      class="px-2 py-0.5 rounded bg-white/[0.05] hover:bg-white/[0.1] hover:text-[var(--text)] border border-[var(--line)] transition-colors cursor-pointer"
                      title="Open in Inspector Drawer"
                    >
                      Inspect
                    </button>
                    <button
                      onclick={() => exportPdf(item)}
                      class="px-2 py-0.5 rounded text-sky-400 hover:bg-sky-400/10 border border-sky-400/20 transition-colors cursor-pointer"
                      title="Export watermarked PDF"
                    >
                      PDF
                    </button>
                    <button
                      onclick={() => downloadJson(item)}
                      class="px-2 py-0.5 rounded text-[var(--text-3)] hover:text-[var(--text)] hover:bg-white/[0.05] border border-[var(--line)] transition-colors cursor-pointer"
                      title="Download receipt JSON"
                    >
                      JSON
                    </button>
                  </div>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}
  </div>
</div>
