<script lang="ts">
  // ModelsDrawer.svelte — Sovereign 4-Bit Model Vault (v6.0)
  // Single source of truth driven by GET /api/models/catalog:
  // Gemma 4 E2B (3.35 GB), Gemma 4 E4B (5.15 GB), Vigyan Gen 4 7B (4.47 GB).

  import { onMount, onDestroy } from "svelte";
  import { getAgentHost, getVigyanToken } from "../lib/ollama";

  interface Props {
    open: boolean;
    onClose: () => void;
    onModelSwapped?: (filename: string) => void;
    onDownloadUpdate?: (activeDownload: DownloadInfo | null) => void;
    onCatalogUpdate?: (info: {
      installedCount: number;
      activeFilename: string;
      activeModelName: string;
      recommendedLabel?: string;
    }) => void;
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
    key: string;
    title: string;
    subtitle: string;
    sizeFormatted: string;
    ramRequiredGb: number;
    filename: string;
    licenseLabel: string;
    isPersonal?: boolean;
    category: "fast" | "core" | "stem";
    rawItem?: any;
    isInstalled: boolean;
    isActive: boolean;
    isRecommended?: boolean;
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
  let recommendedFilename = $state<string>("gemma-4-E2B_q4_0-it.gguf");
  let hardware = $state<{ total_ram_gb?: number; gpu_backend?: string; gpu_name?: string }>({
    total_ram_gb: 8.0,
    gpu_backend: "cpu",
  });
  let filterMode = $state<"all" | "installed">("all");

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

  // Offline fallback matching backend 3-model 4-bit catalog exactly
  const FALLBACK_CARDS: Omit<CuratedCard, "isInstalled" | "isActive" | "downloadInfo">[] = [
    {
      key: "jigyassa:2b",
      title: "Jigyassa 2B (4-Bit)",
      subtitle: "Fastest everyday STEM & symbolic CAS tuned for 8 GB laptops.",
      sizeFormatted: "3.42 GB",
      ramRequiredGb: 4.0,
      filename: "jigyasaya-2b-Q4_K_M.gguf",
      licenseLabel: "ExperimentLab",
      isPersonal: true,
      category: "fast",
    },
    {
      key: "gemma:e2b",
      title: "Gemma 4 E2B (Unsloth IQ4_XS)",
      subtitle: "Lightweight 2.98 GB 4-bit Gemma 4 for low-RAM laptops.",
      sizeFormatted: "2.98 GB",
      ramRequiredGb: 3.4,
      filename: "gemma-4-E2B-it-IQ4_XS.gguf",
      licenseLabel: "Apache 2.0",
      category: "fast",
    },
    {
      key: "gemma:e4b",
      title: "Gemma 4 E4B (Unsloth IQ4_XS)",
      subtitle: "Lightweight 4.72 GB 4-bit multimodal reasoning & vision STEM.",
      sizeFormatted: "4.72 GB",
      ramRequiredGb: 4.5,
      filename: "gemma-4-E4B-it-IQ4_XS.gguf",
      licenseLabel: "Apache 2.0",
      category: "core",
    },
    {
      key: "vigyan:7b",
      title: "Vigyan Gen 4 7B (4-Bit)",
      subtitle: "Doctoral proofs, physics derivations, and symbolic CAS specialization.",
      sizeFormatted: "4.47 GB",
      ramRequiredGb: 6.5,
      filename: "vigyan-7b-stem-q4_k_m.gguf",
      licenseLabel: "Vigyan Research",
      isPersonal: true,
      category: "stem",
    },
  ];

  const CARD_META_BY_FILENAME = new Map(FALLBACK_CARDS.map(c => [c.filename, c]));

  const allCards = $derived<CuratedCard[]>(
    (rawModels.length > 0 ? rawModels : FALLBACK_CARDS.map(c => ({
      tag: c.key,
      name: c.title,
      domain: c.subtitle,
      size_formatted: c.sizeFormatted,
      ram_required_gb: c.ramRequiredGb,
      filename: c.filename,
      license: c.licenseLabel,
      is_installed: false,
      is_active: activeFilename === c.filename,
    }))).map((m: any) => {
      const meta = CARD_META_BY_FILENAME.get(m.filename);
      const key = meta?.key || m.tag || m.id || m.filename;
      const dl =
        downloads[m.filename] ||
        downloads[m.filename.replace(".gguf", "")] ||
        downloads[key] ||
        (m.tag ? downloads[m.tag] : undefined);
      return {
        key,
        title: meta?.title || m.name || m.filename,
        subtitle: meta?.subtitle || m.domain || "Local sovereign GGUF engine",
        sizeFormatted: m.size_formatted || meta?.sizeFormatted || "4.0 GB",
        ramRequiredGb: Number(m.ram_required_gb ?? meta?.ramRequiredGb ?? 4.0),
        filename: m.filename,
        licenseLabel: meta?.licenseLabel || m.license || "Local GGUF",
        isPersonal: meta?.isPersonal ?? m.filename.includes("vigyan"),
        category: meta?.category || "core",
        rawItem: m,
        isInstalled: Boolean(m.is_installed),
        isActive: Boolean(m.is_active || (activeFilename && activeFilename === m.filename)),
        isRecommended: m.filename === recommendedFilename,
        downloadInfo: dl,
      };
    })
  );

  const cards = $derived<CuratedCard[]>(
    filterMode === "installed" ? allCards.filter(c => c.isInstalled) : allCards
  );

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
        if (data.recommended_filename) {
          recommendedFilename = data.recommended_filename;
        }
        try {
          localStorage.setItem("vigyan_models_catalog", JSON.stringify(rawModels));
          localStorage.setItem("vigyan_active_filename", activeFilename);
        } catch {}
        if (data.hardware) {
          hardware = data.hardware;
        }

        const activeItem = rawModels.find(m => m.filename === activeFilename || m.is_active);
        const recItem = rawModels.find(m => m.filename === recommendedFilename) || rawModels[0];
        const installedCount = rawModels.filter(m => m.is_installed).length;
        if (onCatalogUpdate) {
          onCatalogUpdate({
            installedCount,
            activeFilename,
            activeModelName: activeItem ? activeItem.name : "",
            recommendedLabel: recItem ? `${recItem.name} (${recItem.size_formatted})` : undefined,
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
    const flagship =
      allCards.find(c => c.filename === recommendedFilename) ||
      allCards.find(c => c.filename === "gemma-4-E2B_q4_0-it.gguf") ||
      allCards[0];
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

  async function handleDownloadAction(action: "pause" | "resume" | "cancel", card: CuratedCard) {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/models/download/${action}`, {
        method: "POST",
        headers,
        body: JSON.stringify({ tag: card.key, filename: card.filename }),
      });
      await pollDownloads();
    } catch {}
  }

  function formatGb(bytes?: number): string {
    if (!bytes || bytes <= 0) return "0.00";
    return (bytes / (1024 * 1024 * 1024)).toFixed(2);
  }

  $effect(() => {
    if (open) {
      fetchCatalog();
      if (!pollInterval) {
        pollInterval = setInterval(pollDownloads, 400);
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

<!-- Minimalist Model Drawer -->
<aside
  class="fixed top-0 right-0 h-full w-[420px] max-w-[94vw] bg-[var(--surface)] text-[var(--text)] border-l border-[var(--line)] z-50 flex flex-col shadow-2xl transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] {open ? 'translate-x-0' : 'translate-x-full'}"
  aria-label="Models"
>
  <!-- Header -->
  <div class="px-6 py-5 border-b border-[var(--line)] flex items-center justify-between flex-shrink-0 bg-[var(--surface)]">
    <div class="flex items-center gap-2.5">
      <h2 class="text-[15px] font-semibold tracking-tight text-[var(--text)]">Models</h2>
      <span class="text-xs bg-[var(--surface-card)] text-[var(--text-2)] border border-[var(--line)] px-2 py-0.5 rounded-full font-mono">{allCards.length}</span>
    </div>
    <button
      onclick={onClose}
      class="w-8 h-8 rounded-full bg-[var(--line-2)] hover:bg-[var(--line)] text-[var(--text-3)] hover:text-[var(--text)] flex items-center justify-center transition-colors cursor-pointer text-sm"
      aria-label="Close models"
    >
      ✕
    </button>
  </div>

  <!-- Filter Strip -->
  <div class="px-6 py-2.5 border-b border-[var(--line-2)] flex items-center gap-2 bg-[var(--surface-card)] text-[13px] font-mono select-none">
    <button
      onclick={() => (filterMode = "all")}
      class="px-3 py-1 rounded-[var(--r)] transition-all cursor-pointer {filterMode === 'all' ? 'bg-[var(--line)] text-[var(--text)] font-semibold shadow-xs' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
    >
      All ({allCards.length})
    </button>
    <button
      onclick={() => (filterMode = "installed")}
      class="px-3 py-1 rounded-[var(--r)] transition-all cursor-pointer {filterMode === 'installed' ? 'bg-[var(--line)] text-[var(--text)] font-semibold shadow-xs' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
    >
      Installed ({allCards.filter(c => c.isInstalled).length})
    </button>
  </div>

  <!-- Status Notification -->
  {#if statusMessage}
    <div class="px-6 py-2.5 text-[13px] font-medium tracking-tight text-center flex-shrink-0 transition-all {statusMessage.error ? 'bg-rose-500 text-white' : 'bg-[var(--accent)] text-white'}">
      {statusMessage.text}
    </div>
  {/if}

  <!-- Body: Minimalist Model Cards -->
  <div class="flex-1 overflow-y-auto px-6 py-5 space-y-3.5">
    {#each cards as card}
      {@const dl = card.downloadInfo}
      {@const isStarting = startingKey === card.key || (dl && dl.status === "starting")}
      {@const isPaused = dl && dl.status === "paused"}
      {@const isDownloading = dl && (dl.status === "downloading" || dl.status === "starting" || dl.status === "paused")}
      {@const isError = dl && dl.status === "error"}

      <div class="p-4 rounded-[var(--r)] border transition-all duration-200 {card.isActive
        ? 'bg-[var(--surface-card)] border-[var(--accent)] shadow-md'
        : 'bg-[var(--surface)] border-[var(--line)] hover:border-[var(--text-3)]/30'}">

        <!-- Single Clean Row: Name + Size + Action -->
        <div class="flex items-center justify-between gap-3">
          <div class="min-w-0 flex items-center gap-2.5">
            {#if card.isActive}
              <span class="w-2 h-2 rounded-full bg-[var(--accent)] flex-shrink-0"></span>
            {:else if card.isInstalled}
              <span class="w-2 h-2 rounded-full bg-emerald-500/80 flex-shrink-0"></span>
            {/if}
            <div class="min-w-0">
              <h3 class="text-[14.5px] font-semibold text-[var(--text)] tracking-tight truncate">{card.title}</h3>
              <span class="text-xs font-mono text-[var(--text-3)]">{card.sizeFormatted}</span>
            </div>
          </div>

          <div class="flex items-center gap-2 flex-shrink-0">
            {#if isDownloading}
              <span class="text-xs font-mono font-semibold tabular-nums {isPaused ? 'text-amber-400' : 'text-[var(--accent)]'}">
                {isStarting ? "Connecting…" : `${(dl?.progress_pct || 0).toFixed(1)}%`}
              </span>
            {:else if card.isInstalled}
              <button
                onclick={() => handleDelete(card)}
                class="px-2.5 py-1.5 rounded-[var(--r)] text-xs font-mono transition-all cursor-pointer {confirmDeleteKey === card.key
                  ? 'bg-rose-500 text-white font-medium'
                  : 'text-[var(--text-3)] hover:text-rose-400 hover:bg-[var(--line-2)]'}"
                title="Delete model"
              >
                {confirmDeleteKey === card.key ? "Confirm" : "Delete"}
              </button>
              {#if card.isActive}
                <span class="text-xs font-mono font-semibold text-[var(--accent)] px-2.5 py-1">Active</span>
              {:else}
                <button
                  onclick={() => handleSwap(card)}
                  disabled={swappingKey !== null}
                  class="px-4 py-1.5 rounded-[var(--r)] text-[13px] font-semibold bg-[var(--text)] text-[var(--bg)] hover:opacity-90 transition-all cursor-pointer shadow-xs disabled:opacity-50"
                >
                  {swappingKey === card.key ? "Loading…" : "Use"}
                </button>
              {/if}
            {:else if isError}
              <button
                onclick={() => handleDownload(card)}
                class="px-3.5 py-1.5 rounded-[var(--r)] text-xs font-semibold bg-rose-500 hover:bg-rose-400 text-white transition-all cursor-pointer shadow-xs"
              >
                Retry ↺
              </button>
            {:else}
              <button
                onclick={() => handleDownload(card)}
                class="px-4 py-1.5 rounded-[var(--r)] text-[13px] font-semibold bg-[var(--text)] text-[var(--bg)] hover:opacity-90 transition-all cursor-pointer shadow-xs"
              >
                Download
              </button>
            {/if}
          </div>
        </div>

        <!-- Enhanced Live Download Progress Bar -->
        {#if isDownloading}
          <div class="mt-3.5 space-y-2 pt-3 border-t border-[var(--line-2)]">
            <div class="w-full h-2 bg-[var(--line-2)] rounded-full overflow-hidden">
              <div
                class="h-full rounded-full transition-all duration-300 {isPaused ? 'bg-amber-500' : 'progress-shimmer'}"
                style="width: {Math.max(4, Math.min(100, dl?.progress_pct || 4))}%"
              ></div>
            </div>
            <div class="flex items-center justify-between text-xs font-mono text-[var(--text-3)] tabular-nums">
              <span>
                {formatGb(dl?.downloaded_bytes)} / {card.sizeFormatted}
                {#if dl?.speed_mbps && !isPaused}
                  · {dl.speed_mbps.toFixed(1)} MB/s
                {/if}
                {#if dl?.eta_formatted && !isPaused && dl.eta_formatted !== "--:--"}
                  · {dl.eta_formatted}
                {/if}
              </span>
              <div class="flex items-center gap-1.5">
                {#if isPaused}
                  <button
                    onclick={() => handleDownloadAction("resume", card)}
                    class="px-2 py-0.5 rounded bg-[var(--accent)]/15 text-[var(--accent)] hover:bg-[var(--accent)]/25 cursor-pointer"
                  >
                    ▶ Resume
                  </button>
                {:else}
                  <button
                    onclick={() => handleDownloadAction("pause", card)}
                    class="px-2 py-0.5 rounded bg-[var(--surface-card)] text-[var(--text-2)] hover:bg-[var(--line)] cursor-pointer"
                  >
                    ⏸ Pause
                  </button>
                {/if}
                <button
                  onclick={() => handleDownloadAction("cancel", card)}
                  class="px-2 py-0.5 rounded bg-rose-500/10 text-rose-400 hover:bg-rose-500/20 cursor-pointer"
                  title="Cancel download"
                >
                  ✕
                </button>
              </div>
            </div>
          </div>
        {/if}

      </div>
    {/each}
  </div>
</aside>
