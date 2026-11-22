<script lang="ts">
  // ModelsDrawer.svelte — Sovereign Model Vault (v5.0.8)
  // 70% Decluttering: Pure 4 plain-English cards with Auto-Heal & Instant Activation.
  // Directly connects to Experimentlab public models and local ~/.vigyan/models/

  import { onMount, onDestroy } from "svelte";
  import { getAgentHost, getVigyanToken } from "../lib/ollama";

  interface Props {
    open: boolean;
    onClose: () => void;
    onModelSwapped?: (filename: string) => void;
    onDownloadUpdate?: (activeDownload: DownloadInfo | null) => void;
    onCatalogUpdate?: (info: { installedCount: number; activeFilename: string; activeModelName: string }) => void;
  }

  let { open, onClose, onModelSwapped, onDownloadUpdate, onCatalogUpdate }: Props = $props();

  export interface DownloadInfo {
    tag?: string;
    name?: string;
    filename?: string;
    status: "idle" | "starting" | "downloading" | "paused" | "ready" | "completed" | "error" | "cancelled";
    progress_pct: number;
    downloaded_bytes: number;
    total_bytes: number;
    speed_mbps: number;
    eta_formatted?: string;
    error?: string | null;
  }

  interface CuratedCard {
    key: "4b" | "7b" | "12b";
    title: string;
    subtitle: string;
    sizeFormatted: string;
    ramRequiredGb: number;
    filename: string;
    rawItem?: any;
    isInstalled: boolean;
    isActive: boolean;
    downloadInfo?: DownloadInfo;
  }

  function getCachedCatalog(): any[] {
    try {
      if (typeof window !== "undefined") {
        const c = localStorage.getItem("vigyan_models_catalog");
        if (c) return JSON.parse(c);
      }
    } catch {}
    return [];
  }

  function getCachedActiveFilename(): string {
    try {
      if (typeof window !== "undefined") {
        return localStorage.getItem("vigyan_active_filename") || "";
      }
    } catch {}
    return "";
  }

  let rawModels = $state<any[]>(getCachedCatalog());
  let downloads = $state<Record<string, DownloadInfo>>({});
  let activeFilename = $state<string>(getCachedActiveFilename());
  let hardware = $state<{ total_ram_gb?: number }>({ total_ram_gb: 7.0 });

  let startingKey = $state<string | null>(null);
  let swappingKey = $state<string | null>(null);
  let confirmDeleteKey = $state<string | null>(null);
  let statusMessage = $state<{ text: string; error?: boolean } | null>(null);
  let statusTimer: ReturnType<typeof setTimeout> | null = null;
  let pollInterval: ReturnType<typeof setInterval> | null = null;

  function showStatus(text: string, error = false) {
    statusMessage = { text, error };
    if (statusTimer) clearTimeout(statusTimer);
    statusTimer = setTimeout(() => {
      statusMessage = null;
    }, 3500);
  }

  // 3 Curated Cards: 4B Daily, 7B Production, 12B Advanced
  const cards = $derived<CuratedCard[]>([
    {
      key: "4b",
      title: "Gemma 4 E4B Daily",
      subtitle: "Fast math, physics, calculus & exact symbolic code",
      sizeFormatted: "2.50 GB",
      ramRequiredGb: 5.0,
      filename: "gemma-4-e4b-qat-q4-0.gguf",
      isInstalled: false,
      isActive: false,
    },
    {
      key: "7b",
      title: "Vigyan Gen 4 7B Production",
      subtitle: "Doctoral proofs, complex engineering & physical science (Gen 4)",
      sizeFormatted: "4.47 GB",
      ramRequiredGb: 8.0,
      filename: "vigyan-gen4-7b-q4_k_m.gguf",
      isInstalled: false,
      isActive: false,
    },
    {
      key: "12b",
      title: "Gemma 4 12B Advanced",
      subtitle: "Gemma 4 12B dense QAT deep step-by-step reasoning",
      sizeFormatted: "6.70 GB",
      ramRequiredGb: 13.4,
      filename: "gemma-4-12b-qat-q4-0.gguf",
      isInstalled: false,
      isActive: false,
    },
  ].map(card => {
    const raw = rawModels.find(m => m.filename === card.filename || (card.key === "7b" && (m.filename === "vigyan-gen4-7b-q4_k_m.gguf" || m.filename === "vigyan-7b-quad-master-q4_k_m.gguf")));
    const dl = downloads[card.filename] ||
               downloads[card.filename.replace(".gguf", "")] ||
               downloads[card.key] ||
               (raw ? (downloads[raw.tag] || downloads[raw.id]) : undefined);
    const isInst = raw ? Boolean(raw.is_installed) : false;
    const isAct = raw ? Boolean(raw.is_active) : (activeFilename === card.filename);
    return {
      ...card,
      rawItem: raw,
      isInstalled: isInst,
      isActive: isAct,
      downloadInfo: dl,
    };
  }));

  async function fetchCatalog() {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = {};
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/models/catalog`, { headers });
      if (res.ok) {
        const data = await res.json();
        rawModels = data.models || [];
        activeFilename = data.active_filename || "";
        try {
          localStorage.setItem("vigyan_models_catalog", JSON.stringify(rawModels));
          localStorage.setItem("vigyan_active_filename", activeFilename);
        } catch {}
        if (data.hardware) {
          hardware = data.hardware;
        }

        const activeItem = rawModels.find(m => m.filename === activeFilename || m.is_active);
        const installedCount = rawModels.filter(m => m.is_installed).length;
        if (onCatalogUpdate) {
          onCatalogUpdate({
            installedCount,
            activeFilename,
            activeModelName: activeItem ? activeItem.name : "Gemma 4 E4B",
          });
        }
      }
    } catch {
      // offline bridge fallback
    }
  }

  async function pollDownloads() {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = {};
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/models/download/status`, { headers });
      if (res.ok) {
        const data = await res.json();
        downloads = data;

        const activeList = Object.values(data).filter((d: any) =>
          d && (d.status === "downloading" || d.status === "starting")
        );
        if (onDownloadUpdate) {
          onDownloadUpdate(activeList.length > 0 ? (activeList[0] as DownloadInfo) : null);
        }

        const hasFinished = Object.values(data).some((d: any) => d && d.status === "ready");
        if (hasFinished) {
          startingKey = null;
          await fetchCatalog();
        }
      }
    } catch {}
  }

  async function handleDownload(card: CuratedCard) {
    startingKey = card.key;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      showStatus(`Connecting download for ${card.title}…`);
      const res = await fetch(`${host}/api/models/download`, {
        method: "POST",
        headers,
        body: JSON.stringify({ filename: card.filename }),
      });

      if (res.ok) {
        const data = await res.json().catch(() => ({}));
        if (data.status === "ready" || data.message?.includes("verified")) {
          showStatus(`${card.title} is verified and ready!`);
          startingKey = null;
          await fetchCatalog();
        } else {
          pollDownloads();
        }
      } else {
        const err = await res.json().catch(() => ({}));
        startingKey = null;
        showStatus(err.error || "Could not start download", true);
      }
    } catch {
      startingKey = null;
      showStatus("Network connection error", true);
    }
  }

  export function downloadFlagship() {
    const flagship = cards.find(c => c.key === "4b") || cards[0];
    if (flagship) {
      handleDownload(flagship);
    }
  }

  async function handleSwap(card: CuratedCard) {
    if (swappingKey) return;
    swappingKey = card.key;
    showStatus(`Activating ${card.title}…`);

    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/models/swap`, {
        method: "POST",
        headers,
        body: JSON.stringify({ filename: card.filename }),
      });

      if (res.ok) {
        activeFilename = card.filename;
        await fetchCatalog();
        if (onModelSwapped) onModelSwapped(card.filename);
        showStatus(`${card.title} is now active!`);
      } else {
        const err = await res.json().catch(() => ({}));
        showStatus(err.error || "Failed to switch model", true);
      }
    } catch {
      showStatus("Connection error during switch", true);
    } finally {
      swappingKey = null;
    }
  }

  async function handleDelete(card: CuratedCard) {
    if (confirmDeleteKey !== card.key) {
      confirmDeleteKey = card.key;
      setTimeout(() => {
        if (confirmDeleteKey === card.key) confirmDeleteKey = null;
      }, 3500);
      return;
    }

    confirmDeleteKey = null;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/models/delete`, {
        method: "POST",
        headers,
        body: JSON.stringify({ filename: card.filename }),
      });

      if (res.ok) {
        showStatus(`Deleted ${card.title}`);
        await fetchCatalog();
      } else {
        showStatus("Could not delete model", true);
      }
    } catch {
      showStatus("Failed to delete model", true);
    }
  }

  $effect(() => {
    if (open) {
      fetchCatalog();
      if (!pollInterval) {
        pollInterval = setInterval(pollDownloads, 1000);
      }
    } else {
      if (pollInterval) {
        clearInterval(pollInterval);
        pollInterval = null;
      }
    }
  });

  onDestroy(() => {
    if (pollInterval) clearInterval(pollInterval);
  });
</script>

{#if open}
  <!-- Tactile backdrop -->
  <div
    role="button"
    tabindex="0"
    aria-label="Close Model Vault"
    onclick={onClose}
    onkeydown={(e) => (e.key === "Escape" || e.key === "Enter" || e.key === " ") && onClose()}
    class="fixed inset-0 bg-black/60 backdrop-blur-sm z-40 transition-opacity duration-300 cursor-pointer"
  ></div>
{/if}

<!-- Sovereign Model Drawer -->
<aside
  class="fixed top-0 right-0 h-full w-[440px] max-w-[94vw] bg-[var(--surface)] text-[var(--text)] border-l border-[var(--line)] z-50 flex flex-col shadow-2xl transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] {open ? 'translate-x-0' : 'translate-x-full'}"
  aria-label="Intelligence Vault"
>
  <!-- Header -->
  <div class="px-6 py-5 border-b border-[var(--line)] flex items-center justify-between flex-shrink-0 bg-[var(--surface)]">
    <div class="space-y-0.5">
      <h2 class="text-sm font-semibold tracking-tight text-[var(--text)] flex items-center gap-2">
        <span>Intelligence Models</span>
        <span class="text-[10px] bg-[var(--surface-card)] text-[var(--text-2)] border border-[var(--line)] px-2 py-0.5 rounded-full font-mono font-medium">3 Models</span>
      </h2>
      <p class="text-[11px] text-[var(--text-3)] font-mono">100% offline sovereign reasoning engines</p>
    </div>
    <button
      onclick={onClose}
      class="w-7 h-7 rounded-full bg-[var(--line-2)] hover:bg-[var(--line)] text-[var(--text-3)] hover:text-[var(--text)] flex items-center justify-center transition-colors cursor-pointer"
      aria-label="Close models"
    >
      ✕
    </button>
  </div>

  <!-- Status Notification -->
  {#if statusMessage}
    <div class="px-6 py-2 text-xs font-medium tracking-tight text-center flex-shrink-0 transition-all {statusMessage.error ? 'bg-rose-500 text-white' : 'bg-[var(--accent)] text-white'}">
      {statusMessage.text}
    </div>
  {/if}

  <!-- Body: Curated Plain-English Cards -->
  <div class="flex-1 overflow-y-auto px-6 py-5 space-y-4">
    {#each cards as card}
      {@const dl = card.downloadInfo}
      {@const isStarting = startingKey === card.key || (dl && dl.status === "starting")}
      {@const isDownloading = dl && (dl.status === "downloading" || dl.status === "starting")}
      {@const isError = dl && dl.status === "error"}
      {@const isOverRam = card.ramRequiredGb > (hardware.total_ram_gb || 7.0)}

      <div class="p-4 rounded-[var(--r)] border transition-all duration-200 {card.isActive
        ? 'bg-[var(--surface-card)] border-[var(--accent)] shadow-md'
        : 'bg-[var(--surface)] border-[var(--line)] hover:border-[var(--text-3)]/30'}">

        <!-- Card Top: Title, Size, and Active Badge -->
        <div class="flex items-start justify-between gap-3">
          <div class="space-y-1">
            <div class="flex items-center gap-2">
              <h3 class="text-sm font-semibold text-[var(--text)] tracking-tight">{card.title}</h3>
              <span class="text-[11px] font-mono text-[var(--text-3)] bg-[var(--surface-card)] border border-[var(--line-2)] px-2 py-0.5 rounded-md">{card.sizeFormatted}</span>
            </div>
            <p class="text-xs text-[var(--text-2)] leading-relaxed">{card.subtitle}</p>
          </div>

          {#if card.isActive}
            <span class="flex-shrink-0 text-[10px] font-semibold text-white bg-[var(--accent)] px-2.5 py-1 rounded-full uppercase tracking-wider shadow-xs">
              Active
            </span>
          {/if}
        </div>

        <!-- Download Progress Bar (When actively downloading) -->
        {#if isDownloading}
          <div class="mt-3.5 space-y-1.5 pt-3 border-t border-[var(--line-2)]">
            <div class="flex items-center justify-between text-[11px] font-mono text-[var(--text-3)]">
              <span class="text-[var(--text)] font-medium">{isStarting ? "Connecting to Hugging Face…" : `${dl?.progress_pct?.toFixed(1) || 0}%`}</span>
              <span>{dl?.speed_mbps ? `${dl.speed_mbps.toFixed(1)} MB/s` : ""}</span>
            </div>
            <div class="w-full h-1.5 bg-[var(--line-2)] rounded-full overflow-hidden">
              <div
                class="h-full bg-[var(--accent)] rounded-full transition-all duration-300"
                style="width: {Math.max(5, dl?.progress_pct || 5)}%"
              ></div>
            </div>
          </div>
        {/if}

        <!-- Card Bottom: Action Controls -->
        <div class="mt-3.5 pt-3 border-t border-[var(--line-2)] flex items-center justify-end gap-2">
          {#if isStarting}
            <div class="flex items-center gap-2 px-3 py-1.5 rounded-[var(--r)] bg-[var(--surface-card)] text-[var(--text)] text-xs font-mono border border-[var(--line)]">
              <span class="w-2 h-2 rounded-full bg-[var(--accent)] animate-ping"></span>
              <span>Connecting…</span>
            </div>
          {:else if isDownloading}
            <span class="text-xs text-[var(--text-3)] font-mono">Downloading…</span>
          {:else if card.isInstalled}
            <!-- Delete button -->
            <button
              onclick={() => handleDelete(card)}
              class="px-2.5 py-1.5 rounded-[var(--r)] text-xs transition-all cursor-pointer {confirmDeleteKey === card.key
                ? 'bg-rose-500 text-white font-medium'
                : 'text-[var(--text-3)] hover:text-rose-400 hover:bg-[var(--line-2)]'}"
              title="Delete model from disk"
            >
              {confirmDeleteKey === card.key ? "Confirm Delete" : "Delete"}
            </button>

            <!-- Switch / Use button -->
            {#if !card.isActive}
              <button
                onclick={() => handleSwap(card)}
                disabled={swappingKey !== null}
                class="px-4 py-1.5 rounded-[var(--r)] text-xs font-semibold bg-[var(--text)] text-[var(--bg)] hover:opacity-90 transition-all cursor-pointer shadow-xs disabled:opacity-50"
              >
                {swappingKey === card.key ? "Activating…" : "Use"}
              </button>
            {/if}
          {:else if isError}
            <!-- Tactile Error & 1-Click Retry Badge -->
            <div class="flex items-center gap-2">
              <span class="text-[11px] font-mono text-rose-400 bg-rose-500/10 border border-rose-500/25 px-2.5 py-1 rounded-lg" title={dl?.error || "Download error"}>
                {dl?.error ? (dl.error.length > 25 ? dl.error.slice(0, 22) + '…' : dl.error) : 'Interrupted'}
              </span>
              <button
                onclick={() => handleDownload(card)}
                class="px-3.5 py-1.5 rounded-[var(--r)] text-xs font-semibold bg-rose-500 hover:bg-rose-400 text-white transition-all cursor-pointer shadow-xs"
              >
                Retry ↺
              </button>
            </div>
          {:else if isOverRam}
            <!-- Hardware guidance for low-RAM laptops -->
            <div class="flex items-center gap-2">
              <span class="text-[11px] text-amber-400 bg-amber-500/10 border border-amber-500/20 px-2 py-1 rounded-lg">
                Requires 16GB+ RAM
              </span>
              <button
                onclick={() => {
                  const c4b = cards.find(c => c.key === "4b");
                  if (c4b) {
                    if (c4b.isInstalled) handleSwap(c4b);
                    else handleDownload(c4b);
                  }
                }}
                class="px-3 py-1.5 rounded-[var(--r)] text-xs font-medium text-[var(--text)] bg-[var(--line-2)] hover:bg-[var(--line)] transition-all cursor-pointer"
              >
                Use 4B Daily ›
              </button>
            </div>
          {:else}
            <!-- Clean 1-click Download button -->
            <button
              onclick={() => handleDownload(card)}
              class="px-4 py-1.5 rounded-[var(--r)] text-xs font-semibold bg-[var(--text)] text-[var(--bg)] hover:opacity-90 transition-all cursor-pointer shadow-xs flex items-center gap-1.5"
            >
              <span>Download</span>
              <span class="opacity-60 text-[10px]">({card.sizeFormatted})</span>
            </button>
          {/if}
        </div>

      </div>
    {/each}
  </div>

  <!-- Minimal Executive Footer -->
  <div class="px-6 py-3.5 border-t border-[var(--line)] bg-[var(--surface)] flex items-center justify-between text-[11px] font-mono text-[var(--text-3)] flex-shrink-0">
    <span>Public on Experimentlab</span>
    <span>Zero Token Required</span>
  </div>
</aside>
