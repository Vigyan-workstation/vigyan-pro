<script lang="ts">
  // ReceiptInspector.svelte — 264px Receipt_Inspector (right column).
  // Shows the signed derivation receipt for the active message; re-runs
  // verification against the real POST /api/receipt/verify backend endpoint.
  import { getAgentHost, getVigyanToken } from "../lib/ollama";
  import type { ReceiptMeta } from "../lib/chatStore.svelte";

  interface Props {
    receipt: ReceiptMeta | null;
    onClose: () => void;
  }
  let { receipt, onClose }: Props = $props();

  let verifying = $state(false);
  let verifyResult = $state<{ valid: boolean; reason: string } | null>(null);
  let inspectorTab = $state<"receipt" | "parameters">("receipt");
  let parameters = $state<Record<string, string>>({});

  async function loadParameters() {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = {};
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/memory/parameters`, { headers });
      if (res.ok) {
        const data = await res.json();
        parameters = data.parameters || {};
      }
    } catch {}
  }

  async function deleteParameter(symbol: string) {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/memory/parameters`, {
        method: "POST",
        headers,
        body: JSON.stringify({ action: "delete", symbol })
      });
      if (res.ok) {
        const data = await res.json();
        parameters = data.parameters || {};
      }
    } catch {}
  }

  async function clearParameters() {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/memory/parameters`, {
        method: "POST",
        headers,
        body: JSON.stringify({ action: "clear" })
      });
      if (res.ok) {
        parameters = {};
      }
    } catch {}
  }

  async function rerunVerification() {
    if ((!receipt?.filePath && !receipt?.hash) || verifying) return;
    verifying = true;
    verifyResult = null;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/receipt/verify`, {
        method: "POST",
        headers,
        body: JSON.stringify({ id: receipt.hash, file_path: receipt.filePath, receipt }),
        signal: AbortSignal.timeout(10_000),
      });
      const data = await res.json();
      verifyResult = { valid: !!data.valid, reason: data.reason || (data.valid ? "verified" : "unverifiable") };
      if (receipt) {
        if (data.valid) {
          receipt.status = "verified";
        } else if (data.reason?.toLowerCase().includes("unable_to_check")) {
          receipt.status = "unable_to_check";
        } else {
          receipt.status = "unverified";
        }
      }
    } catch (e: any) {
      const timedOut = e?.name === "TimeoutError" || e?.name === "AbortError";
      verifyResult = { valid: false, reason: timedOut ? "Verification timed out" : String(e?.message || e) };
    } finally {
      verifying = false;
    }
  }

  async function copyLatex() {
    if (!receipt?.exactAnalytical) return;
    try {
      navigator.clipboard.writeText(receipt.exactAnalytical);
    } catch {}
  }

  async function downloadReceipt() {
    if (!receipt) return;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      if (receipt.filePath || receipt.hash) {
        const query = receipt.filePath 
          ? `file_path=${encodeURIComponent(receipt.filePath)}` 
          : `id=${encodeURIComponent(receipt.hash || "")}`;
        const res = await fetch(`${host}/api/receipt/download?${query}`, {
          headers: token ? { "X-Vigyan-Token": token } : {},
          signal: AbortSignal.timeout(10_000)
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = (receipt.filePath?.split("/").pop()) || `receipt-${receipt.hash?.replace("sha256:", "").slice(0, 12) || "export"}.rcpt.json`;
        a.click();
        URL.revokeObjectURL(url);
      } else {
        const res = await fetch(`${host}/api/receipt/download`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            ...(token ? { "X-Vigyan-Token": token } : {})
          },
          body: JSON.stringify({ receipt })
        });
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement("a");
        a.href = url;
        a.download = `receipt-${receipt.hash?.replace("sha256:", "").slice(0, 12) || "export"}.rcpt.json`;
        a.click();
        URL.revokeObjectURL(url);
      }
    } catch (e: any) {
      console.error("Receipt download failed", e);
    }
  }

  let exportingPdf = $state(false);
  let pdfError = $state<string | null>(null);

  async function exportPdf() {
    if (!receipt || exportingPdf) return;
    exportingPdf = true;
    pdfError = null;
    try {
      const host = getAgentHost();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      const token = getVigyanToken();
      if (token) headers["X-Vigyan-Token"] = token;
      
      let res: Response;
      if (receipt.filePath) {
        res = await fetch(
          `${host}/api/receipt/export-pdf?file_path=${encodeURIComponent(receipt.filePath)}`,
          { headers, signal: AbortSignal.timeout(10_000) }
        );
      } else if (receipt.hash) {
        res = await fetch(
          `${host}/api/receipt/export-pdf?id=${encodeURIComponent(receipt.hash)}`,
          { headers, signal: AbortSignal.timeout(10_000) }
        );
      } else {
        res = await fetch(
          `${host}/api/receipt/export-pdf`,
          {
            method: "POST",
            headers,
            body: JSON.stringify({ receipt }),
            signal: AbortSignal.timeout(10_000)
          }
        );
      }
      if (!res.ok) throw new Error(res.status === 403 ? "receipt not accessible" : `HTTP ${res.status}`);
      const blob = await res.blob();
      const dispo = res.headers.get("Content-Disposition") || "";
      const name = dispo.match(/filename="([^"]+)"/)?.[1] || `receipt-${receipt.hash?.replace("sha256:", "").slice(0, 12) || "export"}.pdf`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      a.click();
      URL.revokeObjectURL(url);
    } catch (e: any) {
      const timedOut = e?.name === "TimeoutError" || e?.name === "AbortError";
      pdfError = timedOut ? "Export timed out" : String(e?.message || e);
    } finally {
      exportingPdf = false;
    }
  }

  function truncatedHash(hash?: string): string {
    if (!hash) return "—";
    return hash.length > 24 ? hash.slice(0, 24) + "…" : hash;
  }
</script>

<aside class="h-full flex flex-col bg-[var(--surface)] border-l border-[var(--line)] select-none" aria-label="Receipt Inspector">
  <div class="h-11 flex items-center justify-between px-3 border-b border-[var(--line)] flex-shrink-0">
    <span class="text-[11px] font-mono uppercase tracking-[0.12em] text-[var(--text-2)]">Inspector Deck</span>
    <button
      type="button"
      onclick={onClose}
      class="w-6 h-6 flex items-center justify-center rounded-[var(--r)] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-white/[0.06] transition-all cursor-pointer"
      aria-label="Close receipt inspector"
    >
      ✕
    </button>
  </div>

  <!-- Inspector Sub-Tabs -->
  <div class="h-9 flex items-center border-b border-[var(--line)] bg-[var(--surface-card)] px-2 gap-1 text-[11px] font-mono flex-shrink-0">
    <button
      type="button"
      onclick={() => (inspectorTab = "receipt")}
      class="flex-1 py-1 text-center rounded-[var(--r)] transition-all cursor-pointer {inspectorTab === 'receipt' ? 'bg-[var(--surface)] text-[var(--text)] font-semibold shadow-xs' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
    >
      Receipt
    </button>
    <button
      type="button"
      onclick={() => { inspectorTab = "parameters"; loadParameters(); }}
      class="flex-1 py-1 text-center rounded-[var(--r)] transition-all cursor-pointer {inspectorTab === 'parameters' ? 'bg-[var(--surface)] text-[var(--text)] font-semibold shadow-xs' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
    >
      Memory ({Object.keys(parameters).length})
    </button>
  </div>

  {#if inspectorTab === "parameters"}
    <div class="flex-1 overflow-y-auto p-3 space-y-3">
      <div class="flex items-center justify-between pb-2 border-b border-[var(--line-2)] text-[11px] font-mono">
        <span class="text-[var(--text-2)]">Symbolic Memory</span>
        {#if Object.keys(parameters).length > 0}
          <button
            type="button"
            onclick={clearParameters}
            class="text-[10px] text-rose-400 hover:text-rose-300 transition-colors cursor-pointer"
          >
            Clear All
          </button>
        {/if}
      </div>

      {#if Object.keys(parameters).length === 0}
        <div class="py-8 text-center text-xs text-[var(--text-3)] font-mono leading-relaxed px-4">
          No active parameters stored.<br />
          Mathematical definitions like <span class="text-[var(--accent)] font-mono">m = 2.5 kg</span> or <span class="text-[var(--accent)] font-mono">v = 15 m/s</span> will be held here across calculation turns.
        </div>
      {:else}
        <div class="space-y-1.5 font-mono text-xs">
          {#each Object.entries(parameters) as [sym, val]}
            <div class="flex items-center justify-between p-2 rounded-[var(--r)] bg-[var(--surface-card)] border border-[var(--line-2)]">
              <div class="flex items-center gap-2">
                <span class="text-[var(--accent)] font-semibold">{sym}</span>
                <span class="text-[var(--text-3)]">=</span>
                <span class="text-[var(--text)] select-text">{val}</span>
              </div>
              <button
                type="button"
                onclick={() => deleteParameter(sym)}
                class="w-5 h-5 flex items-center justify-center rounded text-[var(--text-3)] hover:text-rose-400 hover:bg-[var(--line-2)] transition-colors cursor-pointer"
                title="Remove parameter"
              >
                ✕
              </button>
            </div>
          {/each}
        </div>
      {/if}
    </div>
  {:else if !receipt}
    <div class="flex-1 flex items-center justify-center px-6">
      <p class="text-[11px] text-[var(--text-3)] text-center leading-relaxed">
        No receipt active. When a symbolic result is CAS-verified, its signed derivation receipt appears here — click the
        <span class="text-[var(--ok)] font-mono">✓ CAS Verified</span> badge on a reply.
      </p>
    </div>
  {:else}
    <div class="flex-1 overflow-y-auto p-3 space-y-3">
      <dl class="grid grid-cols-[74px_1fr] gap-x-2.5 gap-y-2.5 text-[11px]">
        <dt class="text-[var(--text-3)] font-mono pt-0.5">Problem</dt>
        <dd class="text-[var(--text)] font-mono bg-white/[0.04] border border-white/[0.06] rounded-[var(--r)] px-2 py-1.5 break-all select-text">
          {receipt.expression || receipt.question || "—"}
        </dd>

        <dt class="text-[var(--text-3)] font-mono pt-0.5">Exact Result</dt>
        <dd class="text-[var(--text)] font-mono bg-white/[0.04] border border-white/[0.06] rounded-[var(--r)] px-2 py-1.5 break-all select-text">
          {receipt.exactAnalytical || (receipt as any).result || "—"}
        </dd>

        <dt class="text-[var(--text-3)] font-mono pt-0.5">Status</dt>
        <dd class="text-[10px] font-mono py-0.5">
          {#if receipt.status === 'verified'}
            <span class="px-1.5 py-0.5 rounded bg-[var(--ok)]/15 text-[var(--ok)] border border-[var(--ok)]/30 font-semibold">
              ✓ CAS Verified
            </span>
          {:else if receipt.status === 'unable_to_check'}
            <span class="px-1.5 py-0.5 rounded bg-amber-500/15 text-amber-400 border border-amber-500/30 font-semibold">
              ⚠ Unable to Check
            </span>
          {:else}
            <span class="px-1.5 py-0.5 rounded bg-zinc-500/15 text-zinc-400 border border-zinc-500/30 font-semibold">
              ? Unverified
            </span>
          {/if}
        </dd>

        {#if receipt.casReason}
          <dt class="text-[var(--text-3)] font-mono pt-0.5">CAS Note</dt>
          <dd class="text-[10px] text-neutral-300 py-0.5 select-text font-mono leading-relaxed bg-white/[0.02] p-1 rounded border border-white/5">{receipt.casReason}</dd>
        {/if}

        <dt class="text-[var(--text-3)] font-mono pt-0.5">SymPy</dt>
        <dd class="text-[var(--text)] font-mono py-0.5 select-text">{receipt.sympyVersion || "—"}</dd>

        <dt class="text-[var(--text-3)] font-mono pt-0.5">Residual</dt>
        <dd class="text-[var(--ok)] font-mono py-0.5 select-text">{receipt.residual || "0.000e+00"}</dd>

        <dt class="text-[var(--text-3)] font-mono pt-0.5">Model</dt>
        <dd class="text-[var(--text)] font-mono py-0.5 truncate" title={receipt.modelName}>{receipt.modelName || "—"}</dd>

        <dt class="text-[var(--text-3)] font-mono pt-0.5">Signed</dt>
        <dd class="text-[var(--text)] font-mono py-0.5 select-text">
          {receipt.timestamp ? (isNaN(new Date(receipt.timestamp).getTime()) ? receipt.timestamp : new Date(receipt.timestamp).toLocaleString()) : "—"}
        </dd>

        <dt class="text-[var(--text-3)] font-mono pt-0.5">Hash</dt>
        <dd class="text-[var(--text-2)] font-mono py-0.5 break-all select-text" title={receipt.hash}>
          {truncatedHash(receipt.hash)}
        </dd>
      </dl>

      {#if verifyResult}
        <div
          class="text-[11px] font-mono px-2.5 py-2 rounded-[var(--r)] border {verifyResult.valid
            ? 'text-[var(--ok)] border-[var(--ok)]/30 bg-[var(--ok)]/10'
            : 'text-[var(--err)] border-[var(--err)]/30 bg-[var(--err)]/10'}"
          role="status"
        >
          {verifyResult.valid ? "✓ Re-verified" : "✗ Verification failed"}: {verifyResult.reason}
        </div>
      {/if}
    </div>

    <div class="p-2.5 border-t border-[var(--line)] space-y-2 flex-shrink-0">
      <button
        type="button"
        onclick={rerunVerification}
        disabled={verifying || (!receipt.filePath && !receipt.hash)}
        class="w-full py-1.5 rounded-[var(--r)] text-[11px] font-medium bg-white/[0.08] hover:bg-white/[0.14] text-[var(--text)] border border-white/[0.08] transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed flex items-center justify-center gap-2"
      >
        {#if verifying}
          <span class="w-3 h-3 border-2 border-[var(--text-3)] border-t-transparent rounded-full animate-spin"></span>
          Verifying…
        {:else}
          Re-run Verification
        {/if}
      </button>
      <div class="flex gap-2">
        <button
          type="button"
          onclick={copyLatex}
          class="flex-1 py-1.5 rounded-[var(--r)] text-[10px] font-mono bg-white/[0.04] hover:bg-white/[0.1] text-[var(--text-2)] hover:text-[var(--text)] border border-white/[0.06] transition-all cursor-pointer"
        >
          Copy Exact
        </button>
        <button
          type="button"
          onclick={downloadReceipt}
          disabled={!receipt}
          class="flex-1 py-1.5 rounded-[var(--r)] text-[10px] font-mono bg-white/[0.04] hover:bg-white/[0.1] text-[var(--text-2)] hover:text-[var(--text)] border border-white/[0.06] transition-all cursor-pointer disabled:opacity-40"
          title="Download signed receipt JSON (.rcpt.json)"
        >
          📥 JSON
        </button>
        <button
          type="button"
          onclick={exportPdf}
          disabled={exportingPdf || !receipt}
          class="flex-1 py-1.5 rounded-[var(--r)] text-[10px] font-mono bg-[#38bdf8]/10 hover:bg-[#38bdf8]/20 text-[#38bdf8] border border-[#38bdf8]/25 transition-all cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed flex items-center justify-center gap-1.5"
          title="Export derivation receipt as a watermarked PDF (https://experimentlab.in)"
        >
          {#if exportingPdf}
            <span class="inline-block w-2.5 h-2.5 border-2 border-[#38bdf8] border-t-transparent rounded-full animate-spin"></span>
            <span>Exporting…</span>
          {:else}
            <span>📄 PDF</span>
          {/if}
        </button>
      </div>
      {#if pdfError}
        <p class="text-[10px] font-mono text-[var(--err)]" role="alert">PDF export failed: {pdfError}</p>
      {/if}
    </div>
  {/if}
</aside>
