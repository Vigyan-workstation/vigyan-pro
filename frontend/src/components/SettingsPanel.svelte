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
    onFontSizeChange?: (size: "sm" | "md" | "lg") => void;
  }

  let {
    open,
    onClose,
    onFontSizeChange,
  }: Props = $props();

  // Pure Control State
  let responseStyle = $state<"precise" | "balanced" | "creative">("precise");
  let fontSize = $state<"sm" | "md" | "lg">("md");
  let modelLoadMode = $state<"on_demand" | "on_launch">("on_demand");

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
        if (data.model_load_mode === "on_launch" || data.model_load_mode === "on_demand") {
          modelLoadMode = data.model_load_mode;
        }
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

  async function setLoadMode(mode: "on_demand" | "on_launch") {
    modelLoadMode = mode;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/settings`, {
        method: "POST",
        headers,
        body: JSON.stringify({ model_load_mode: mode }),
      });
      showNotice(mode === "on_demand" ? "Model loads on first message" : "Model loads on app launch");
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

<!-- Preferences Drawer -->
<aside
  class="fixed top-0 right-0 h-full w-[420px] max-w-[92vw] bg-[var(--surface)] text-[var(--text)] border-l border-[var(--line)] z-50 flex flex-col shadow-2xl transition-transform duration-300 ease-[cubic-bezier(0.16,1,0.3,1)] {open ? 'translate-x-0' : 'translate-x-full'}"
  aria-label="Preferences Panel"
>
  <!-- Header -->
  <div class="px-6 py-5 border-b border-[var(--line)] flex items-center justify-between flex-shrink-0 bg-[var(--surface)]">
    <h2 class="text-[15px] font-semibold tracking-tight text-[var(--text)]">Preferences</h2>
    <button
      onclick={onClose}
      class="w-8 h-8 rounded-full bg-[var(--line-2)] hover:bg-[var(--line)] text-[var(--text-3)] hover:text-[var(--text)] flex items-center justify-center transition-colors cursor-pointer text-sm"
      aria-label="Close preferences"
    >
      ✕
    </button>
  </div>

  <!-- Status Notification -->
  {#if statusNotice}
    <div class="px-6 py-2.5 bg-[var(--accent)] text-white text-[13px] font-mono font-medium tracking-tight text-center flex-shrink-0 transition-all">
      {statusNotice}
    </div>
  {/if}

  <!-- Body: Pure 4-Row Control Card -->
  <div class="flex-1 overflow-y-auto px-6 py-6 space-y-6">

    <!-- Row 1: Response Style -->
    <div class="space-y-2.5">
      <div class="flex items-center justify-between">
        <span class="text-[13.5px] font-medium text-[var(--text)]">Response Style</span>
        <span class="text-xs font-mono text-[var(--text-3)] capitalize">{responseStyle}</span>
      </div>
      <div class="grid grid-cols-3 gap-1.5 p-1 bg-[var(--surface-card)] border border-[var(--line)] rounded-[var(--r)]">
        <button
          onclick={() => setStyle("precise")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {responseStyle === 'precise' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Precise
        </button>
        <button
          onclick={() => setStyle("balanced")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {responseStyle === 'balanced' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Balanced
        </button>
        <button
          onclick={() => setStyle("creative")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {responseStyle === 'creative' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Creative
        </button>
      </div>
    </div>

    <!-- Row 2: Text Size -->
    <div class="space-y-2.5">
      <div class="flex items-center justify-between">
        <span class="text-[13.5px] font-medium text-[var(--text)]">Text Size</span>
        <span class="text-xs font-mono text-[var(--text-3)] uppercase">{fontSize}</span>
      </div>
      <div class="grid grid-cols-3 gap-1.5 p-1 bg-[var(--surface-card)] border border-[var(--line)] rounded-[var(--r)]">
        <button
          onclick={() => setSize("sm")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {fontSize === 'sm' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Small
        </button>
        <button
          onclick={() => setSize("md")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {fontSize === 'md' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Medium
        </button>
        <button
          onclick={() => setSize("lg")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {fontSize === 'lg' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          Large
        </button>
      </div>
    </div>

    <!-- Row 3: Model Startup -->
    <div class="space-y-2.5">
      <div class="flex items-center justify-between">
        <span class="text-[13.5px] font-medium text-[var(--text)]">Model Startup</span>
        <span class="text-xs font-mono text-[var(--text-3)]">{modelLoadMode === "on_demand" ? "First Message" : "On Launch"}</span>
      </div>
      <div class="grid grid-cols-2 gap-1.5 p-1 bg-[var(--surface-card)] border border-[var(--line)] rounded-[var(--r)]">
        <button
          onclick={() => setLoadMode("on_demand")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {modelLoadMode === 'on_demand' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          First Message
        </button>
        <button
          onclick={() => setLoadMode("on_launch")}
          class="py-2.5 rounded-[4px] text-[13px] font-mono transition-all cursor-pointer {modelLoadMode === 'on_launch' ? 'bg-[var(--text)] text-[var(--bg)] shadow-xs font-semibold' : 'text-[var(--text-3)] hover:text-[var(--text)]'}"
        >
          On Launch
        </button>
      </div>
    </div>

    <!-- Row 4: Local Storage & Reclaim -->
    <div class="space-y-3 pt-3 border-t border-[var(--line)]">
      <div class="flex items-center justify-between">
        <span class="text-[13.5px] font-medium text-[var(--text)]">Local Model Storage</span>
        <span class="text-[13px] font-mono text-[var(--text-2)]">{storageStats?.models_formatted || "0 MB"} Used</span>
      </div>
      
      {#if storageStats?.free_formatted}
        <div class="flex items-center justify-between text-xs font-mono text-[var(--text-3)]">
          <span>Available on Disk</span>
          <span>{storageStats.free_formatted}</span>
        </div>
      {/if}

      <button
        onclick={handlePurgeStorage}
        disabled={isPurging}
        class="w-full py-2.5 px-4 rounded-[var(--r)] text-[13px] font-mono transition-all border cursor-pointer flex items-center justify-center gap-2 {confirmPurge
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
    <div class="space-y-3 pt-3 border-t border-[var(--line)]">
      <span class="text-[13.5px] font-medium text-[var(--text)] block">Conversation History</span>
      <button
        onclick={handleResetChat}
        class="w-full py-2.5 px-4 rounded-[var(--r)] text-[13px] font-mono transition-all border cursor-pointer {confirmClearChat
          ? 'bg-rose-500 text-white border-rose-500 font-semibold'
          : 'bg-[var(--surface-card)] border-[var(--line)] text-[var(--text-2)] hover:text-[var(--text)] hover:border-[var(--text-3)]/40'}"
      >
        {confirmClearChat ? "Click again to confirm reset" : "Clear Conversation History"}
      </button>
    </div>

    <!-- Row 5: Universal OS Uninstall -->
    <div class="space-y-2 pt-3 border-t border-[var(--line)]">
      <span class="text-[13.5px] font-medium text-[var(--text)] block">Uninstall / Purge Software</span>
      <p class="text-[11px] text-[var(--text-3)] leading-relaxed">
        Cleanly remove Vigyan Pro on Linux/macOS (<code class="font-mono text-[var(--text-2)]">./uninstall.sh --purge</code>) or Windows (<code class="font-mono text-[var(--text-2)]">.\uninstall.ps1 -Purge</code>).
      </p>
    </div>

  </div>

  <!-- Minimal Executive Footer -->
  <div class="px-6 py-4 border-t border-[var(--line)] bg-[var(--surface-card)] flex items-center justify-between text-xs text-[var(--text-3)] flex-shrink-0">
    <span class="font-medium text-[var(--text)]">Vigyan Pro</span>
    <span class="bg-[var(--line-2)] px-2.5 py-0.5 rounded-full text-[11px] font-mono text-[var(--text-2)]">v6.1.0</span>
  </div>
</aside>
