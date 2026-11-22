<script lang="ts">
  // SettingsPanel.svelte — Sovereign Control Center (v5.0.8)
  // Radical 80% reduction: Pure 4-row tactile control center.
  // Dual-persisted (localStorage + ~/.vigyan/config.json).
  // Zero nerd clutter: No CPU core sliders, no HF token fields, no raw numbers.

  import { onMount } from "svelte";
  import { chatStore } from "../lib/chatStore.svelte";
  import { getAgentHost, getVigyanToken } from "../lib/ollama";

  interface Props {
    open: boolean;
    onClose: () => void;
    activeModelName?: string;
    onOpenModels?: () => void;
    onFontSizeChange?: (size: "sm" | "md" | "lg") => void;
  }

  let {
    open,
    onClose,
    activeModelName = "",
    onOpenModels,
    onFontSizeChange,
  }: Props = $props();

  // Pure 4-Row State
  let responseStyle = $state<"precise" | "balanced" | "creative">("precise");
  let fontSize = $state<"sm" | "md" | "lg">("md");

  // Edition & Licensing State
  let licenseTier = $state<"academic" | "enterprise">("academic");
  let licenseKey = $state<string>("");

  function saveLicenseKey() {
    if (!licenseKey.trim()) {
      licenseTier = "academic";
      try {
        localStorage.removeItem("vigyan_license_key");
      } catch {}
      showNotice("Reverted to Academic Edition");
      return;
    }
    try {
      localStorage.setItem("vigyan_license_key", licenseKey.trim());
    } catch {}
    licenseTier = "enterprise";
    showNotice("Enterprise Seat License Activated");
  }

  // Storage Stats
  let storageStats = $state<{
    models_formatted?: string;
    free_formatted?: string;
    total_formatted?: string;
    disk_percent?: number;
  } | null>(null);

  // Confirmations
  let confirmClearChat = $state<boolean>(false);
  let clearTimer: ReturnType<typeof setTimeout> | null = null;

  let confirmPurge = $state<boolean>(false);
  let purgeTimer: ReturnType<typeof setTimeout> | null = null;
  let isPurging = $state<boolean>(false);

  let statusNotice = $state<string | null>(null);
  let noticeTimer: ReturnType<typeof setTimeout> | null = null;

  function showNotice(msg: string) {
    statusNotice = msg;
    if (noticeTimer) clearTimeout(noticeTimer);
    noticeTimer = setTimeout(() => {
      statusNotice = null;
    }, 2800);
  }

  async function loadSettings() {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = {};
      if (token) headers["X-Vigyan-Token"] = token;

      // 1. Fetch settings from bridge
      const res = await fetch(`${host}/api/settings`, { headers });
      if (res.ok) {
        const data = await res.json();
        if (data.temperature !== undefined) {
          if (data.temperature <= 0.1) responseStyle = "precise";
          else if (data.temperature <= 0.5) responseStyle = "balanced";
          else responseStyle = "creative";
        }
        if (data.font_size) fontSize = data.font_size;
      }

      // 2. Fetch storage
      await refreshStorage();
    } catch {
      // Fallback to localStorage
      try {
        const localTemp = localStorage.getItem("vigyan_pref_temperature");
        if (localTemp) {
          const t = parseFloat(localTemp);
          if (t <= 0.1) responseStyle = "precise";
          else if (t <= 0.5) responseStyle = "balanced";
          else responseStyle = "creative";
        }
        const localFont = localStorage.getItem("vigyan_pref_font_size") as "sm" | "md" | "lg" | null;
        if (localFont) fontSize = localFont;
      } catch {}
    }

    try {
      const savedKey = localStorage.getItem("vigyan_license_key");
      if (savedKey) {
        licenseKey = savedKey;
        licenseTier = "enterprise";
      }
    } catch {}
  }

  async function refreshStorage() {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = {};
      if (token) headers["X-Vigyan-Token"] = token;
      const stRes = await fetch(`${host}/api/storage`, { headers });
      if (stRes.ok) {
        storageStats = await stRes.json();
      }
    } catch {}
  }

  async function setStyle(style: "precise" | "balanced" | "creative") {
    responseStyle = style;
    const tempMap = { precise: 0.0, balanced: 0.3, creative: 0.7 };
    const temp = tempMap[style];

    try {
      localStorage.setItem("vigyan_pref_temperature", String(temp));
    } catch {}

    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/settings`, {
        method: "POST",
        headers,
        body: JSON.stringify({ temperature: temp }),
      });
      showNotice(`Style set to ${style.charAt(0).toUpperCase() + style.slice(1)}`);
    } catch {}
  }

  async function setSize(size: "sm" | "md" | "lg") {
    fontSize = size;
    try {
      localStorage.setItem("vigyan_pref_font_size", size);
      if (onFontSizeChange) onFontSizeChange(size);
    } catch {}

    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/settings`, {
        method: "POST",
        headers,
        body: JSON.stringify({ font_size: size }),
      });
      showNotice(`Text size: ${size.toUpperCase()}`);
    } catch {}
  }

  async function handlePurgeStorage() {
    if (!confirmPurge) {
      confirmPurge = true;
      if (purgeTimer) clearTimeout(purgeTimer);
      purgeTimer = setTimeout(() => {
        confirmPurge = false;
      }, 4000);
      return;
    }

    confirmPurge = false;
    isPurging = true;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/models/purge`, {
        method: "POST",
        headers,
        body: JSON.stringify({}),
      });

      if (res.ok) {
        const data = await res.json();
        showNotice(`Reclaimed ${data.reclaimed_formatted || "disk space"}`);
        await refreshStorage();
      } else {
        showNotice("Could not purge storage");
      }
    } catch {
      showNotice("Network error while reclaiming space");
    } finally {
      isPurging = false;
    }
  }

  function handleResetChat() {
    if (!confirmClearChat) {
      confirmClearChat = true;
      if (clearTimer) clearTimeout(clearTimer);
      clearTimer = setTimeout(() => {
        confirmClearChat = false;
      }, 3500);
      return;
    }

    confirmClearChat = false;
    try {
      chatStore.clear();
      showNotice("Conversation cleared");
    } catch {
      showNotice("Reset failed");
    }
  }

  const handleClearChat = handleResetChat;

  $effect(() => {
    if (open) {
      loadSettings();
    }
  });

  onMount(() => {
    loadSettings();
  });
</script>

{#if open}
  <!-- Backdrop with tactile blur -->
  <div
    role="button"
    tabindex="0"
    aria-label="Close Settings Backdrop"
    onclick={onClose}
    onkeydown={(e) => (e.key === "Escape" || e.key === "Enter" || e.key === " ") && onClose()}
    class="fixed inset-0 bg-black/60 backdrop-blur-sm z-40 transition-opacity duration-300 cursor-pointer"
  ></div>
{/if}

<!-- Sovereign Preferences Drawer -->
<aside
  class="fixed top-0 right-0 h-full w-[380px] max-w-[92vw] bg-[var(--surface)] text-[var(--text)] border-l border-[var(--line)] z-50 flex flex-col shadow-2xl transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] {open ? 'translate-x-0' : 'translate-x-full'}"
  aria-label="Preferences Panel"
>
  <!-- Header -->
  <div class="px-6 py-5 border-b border-[var(--line)] flex items-center justify-between flex-shrink-0 bg-[var(--surface)]">
    <div class="space-y-0.5">
      <h2 class="text-sm font-semibold tracking-tight text-[var(--text)] flex items-center gap-2">
        <span>Preferences</span>
      </h2>
      <p class="text-[11px] font-mono text-[var(--text-3)]">Minimal workstation control</p>
    </div>
    <button
      onclick={onClose}
      class="w-7 h-7 rounded-full bg-[var(--line-2)] hover:bg-[var(--line)] text-[var(--text-3)] hover:text-[var(--text)] flex items-center justify-center transition-colors cursor-pointer"
      aria-label="Close preferences"
    >
      ✕
    </button>
  </div>

  <!-- Status Notification -->
  {#if statusNotice}
    <div class="px-6 py-2 bg-[var(--accent)] text-white text-xs font-mono font-medium tracking-tight text-center flex-shrink-0 transition-all">
      {statusNotice}
    </div>
  {/if}

  <!-- Body: Pure 4-Row Control Card -->
  <div class="flex-1 overflow-y-auto px-6 py-6 space-y-6">

    <!-- Row 1: Response Style -->
    <div class="space-y-2.5">
      <div class="flex items-center justify-between">
        <span class="text-xs font-medium text-[var(--text)]">Response Style</span>
        <span class="text-[11px] font-mono text-[var(--text-3)] capitalize">{responseStyle}</span>
      </div>
      <div class="grid grid-cols-3 gap-1.5 p-1 bg-[var(--surface-card)] border border-[var(--line)] rounded-[var(--r)]">
        <button
          onclick={() => setStyle("precise")}
          class="py-2 rounded-[4px] text-xs font-mono transition-all cursor-pointer {responseStyle === 'precise' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Precise
        </button>
        <button
          onclick={() => setStyle("balanced")}
          class="py-2 rounded-[4px] text-xs font-mono transition-all cursor-pointer {responseStyle === 'balanced' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Balanced
        </button>
        <button
          onclick={() => setStyle("creative")}
          class="py-2 rounded-[4px] text-xs font-mono transition-all cursor-pointer {responseStyle === 'creative' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Creative
        </button>
      </div>
    </div>

    <!-- Row 2: Text Size -->
    <div class="space-y-2.5">
      <div class="flex items-center justify-between">
        <span class="text-xs font-medium text-[var(--text)]">Text Size</span>
        <span class="text-[11px] font-mono text-[var(--text-3)] uppercase">{fontSize}</span>
      </div>
      <div class="grid grid-cols-3 gap-1.5 p-1 bg-[var(--surface-card)] border border-[var(--line)] rounded-[var(--r)]">
        <button
          onclick={() => setSize("sm")}
          class="py-2 rounded-[4px] text-xs font-mono transition-all cursor-pointer {fontSize === 'sm' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Small
        </button>
        <button
          onclick={() => setSize("md")}
          class="py-2 rounded-[4px] text-xs font-mono transition-all cursor-pointer {fontSize === 'md' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Medium
        </button>
        <button
          onclick={() => setSize("lg")}
          class="py-2 rounded-[4px] text-xs font-mono transition-all cursor-pointer {fontSize === 'lg' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Large
        </button>
      </div>
    </div>

    <!-- Row 3: Local Storage & Reclaim -->
    <div class="space-y-2.5 pt-2 border-t border-[var(--line)]">
      <div class="flex items-center justify-between">
        <span class="text-xs font-medium text-[var(--text)]">Local Model Storage</span>
        <span class="text-xs font-mono text-[var(--text-2)]">{storageStats?.models_formatted || "0 MB"} Used</span>
      </div>
      
      {#if storageStats?.free_formatted}
        <div class="flex items-center justify-between text-[11px] font-mono text-[var(--text-3)]">
          <span>Available on Disk</span>
          <span>{storageStats.free_formatted}</span>
        </div>
      {/if}

      <button
        onclick={handlePurgeStorage}
        disabled={isPurging}
        class="w-full py-2.5 px-4 rounded-[var(--r)] text-xs font-mono transition-all border cursor-pointer flex items-center justify-center gap-2 {confirmPurge
          ? 'bg-rose-500 text-white border-rose-500 font-semibold animate-pulse'
          : 'bg-[var(--surface-card)] border-[var(--line)] text-[var(--text-2)] hover:text-[var(--text)] hover:border-[var(--text-3)]/40'}"
      >
        {#if isPurging}
          <span>Reclaiming disk space…</span>
        {:else if confirmPurge}
          <span>Click again to delete models & free space</span>
        {:else}
          <span>Reclaim Storage Space</span>
        {/if}
      </button>
    </div>

    <!-- Row 4: Clear Conversation -->
    <div class="space-y-2.5 pt-2 border-t border-[var(--line)]">
      <span class="text-xs font-medium text-[var(--text)] block">Conversation History</span>
      <button
        onclick={handleClearChat}
        class="w-full py-2.5 px-4 rounded-[var(--r)] text-xs font-mono transition-all border cursor-pointer {confirmClearChat
          ? 'bg-rose-500 text-white border-rose-500 font-semibold'
          : 'bg-[var(--surface-card)] border-[var(--line)] text-[var(--text-2)] hover:text-[var(--text)] hover:border-[var(--text-3)]/40'}"
      >
        {confirmClearChat ? "Click again to confirm reset" : "Clear Conversation History"}
      </button>
    </div>

    <!-- Row 5: Edition & Commercial Licensing -->
    <div class="space-y-2.5 pt-2 border-t border-[var(--line)]">
      <div class="flex items-center justify-between">
        <span class="text-xs font-medium text-[var(--text)]">Workstation Edition</span>
        <span class="text-[10px] font-mono px-2 py-0.5 rounded-full {licenseTier === 'enterprise' ? 'bg-[var(--accent)]/15 text-[var(--accent)] border border-[var(--accent)]/30' : 'bg-[var(--ok)]/15 text-[var(--ok)] border border-[var(--ok)]/30'}">
          {licenseTier === 'enterprise' ? 'Enterprise Seat' : 'Academic & Research'}
        </span>
      </div>

      <div class="p-3 bg-[var(--surface-card)] border border-[var(--line)] rounded-[var(--r)] space-y-2 text-xs">
        <div class="text-[11px] text-[var(--text-2)] leading-relaxed font-mono">
          {#if licenseTier === 'enterprise'}
            <p class="text-[var(--accent)] font-medium">✓ Enterprise Workstation Activated</p>
            <p class="text-[10px] text-[var(--text-3)] mt-0.5">Multi-seat model cache, remote Slurm HPC dispatch, and priority enterprise support enabled.</p>
          {:else}
            <p class="text-[var(--text-2)]">100% Free &amp; Open Verification Edition. For institutional multi-seat licenses or HPC cluster dispatch, enter your license key.</p>
          {/if}
        </div>

        <div class="flex items-center gap-2 pt-1">
          <input
            type="text"
            bind:value={licenseKey}
            placeholder="Enter Workstation Seat Key..."
            class="flex-1 bg-[var(--surface)] border border-[var(--line)] rounded-[var(--r)] px-3 py-1.5 text-xs text-[var(--text)] placeholder-[var(--text-3)] outline-none focus:border-[var(--accent)] font-mono"
          />
          <button
            onclick={saveLicenseKey}
            class="px-3 py-1.5 rounded-[var(--r)] text-xs font-mono font-medium bg-[var(--text)] text-[var(--bg)] hover:opacity-90 transition-all cursor-pointer flex-shrink-0"
          >
            Apply
          </button>
        </div>
      </div>
    </div>

  </div>

  <!-- Minimal Executive Footer -->
  <div class="px-6 py-4 border-t border-white/[0.08] bg-[#040608] flex items-center justify-between text-[11px] text-neutral-400 flex-shrink-0">
    <div class="flex items-center gap-2">
      <span class="font-medium text-white">Vigyan Pro</span>
      <span class="bg-white/10 px-2 py-0.5 rounded-full text-[10px] text-white">v5.0.8</span>
    </div>
    <span>100% Offline • Zero Cloud Egress</span>
  </div>
</aside>
