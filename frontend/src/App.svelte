<script lang="ts">
  // App.svelte — Root ExperimentLab Frame (v5.0.8)
  // 3-column grid: Session_Rail (220px) | Chat_View (flex-1) | Receipt_Inspector (264px, collapsible)
  // 100% Offline, Zero Cloud Egress, Air-Gapped STEM Workstation.
  import { onMount } from "svelte";
  import Chat from "./components/Chat.svelte";
  import SettingsPanel from "./components/SettingsPanel.svelte";
  import ModelsDrawer, { type DownloadInfo } from "./components/ModelsDrawer.svelte";
  import ArtifactStudio from "./components/ArtifactStudio.svelte";
  import ChatHistory from "./components/ChatHistory.svelte";
  import ReceiptInspector from "./components/ReceiptInspector.svelte";
  import ReceiptsArchive from "./components/ReceiptsArchive.svelte";
  import CommandPalette from "./components/CommandPalette.svelte";
  import { checkOllamaStatus, fetchTelemetry, DEFAULT_MODEL, getAgentHost, getVigyanToken } from "./lib/ollama";
  import { chatStore, type ReceiptMeta } from "./lib/chatStore.svelte";
  import { sessionStore } from "./lib/sessionStore.svelte";
  import { artifactStore } from "./lib/artifactStore.svelte";

  let settingsOpen = $state(false);
  let modelsOpen = $state(false);
  let paletteOpen = $state(false);
  let activeView = $state<"workbench" | "receipts" | "settings">("workbench");
  let ollamaConnected = $state(false);
  let model = $state(DEFAULT_MODEL);
  let activeModelName = $state<string>("");
  let fontSize = $state<"sm" | "md" | "lg">("md");

  // Licence acceptance (blocking first-run modal)
  let licenceAccepted = $state(true);

  // Theme state: "dark" (Pitch-Black Obsidian) | "light" (Academic Paper)
  let theme = $state<"dark" | "light">((typeof window !== "undefined" && (localStorage.getItem("vigyan_theme") as "dark" | "light")) || "dark");

  function toggleTheme() {
    theme = theme === "dark" ? "light" : "dark";
    if (typeof window !== "undefined") {
      localStorage.setItem("vigyan_theme", theme);
      document.documentElement.setAttribute("data-theme", theme);
    }
  }

  $effect(() => {
    if (typeof window !== "undefined") {
      document.documentElement.setAttribute("data-theme", theme);
    }
  });

  // Session rail state
  let sessionId = $state<string>(Math.random().toString(36).slice(2, 12));

  // Receipt inspector state
  let activeReceipt = $state<ReceiptMeta | null>(null);

  // Proportional Zoom Engine (0.7 - 1.8x)
  let zoomLevel = $state<number>(
    typeof window !== "undefined"
      ? parseFloat(localStorage.getItem("vigyan_zoom") || "1.0")
      : 1.0
  );
  let showZoomHud = $state(false);
  let zoomHudTimer: any = null;

  function triggerZoomHud() {
    showZoomHud = true;
    if (zoomHudTimer) clearTimeout(zoomHudTimer);
    zoomHudTimer = setTimeout(() => {
      showZoomHud = false;
    }, 1200);
  }

  function changeZoom(delta: number) {
    const next = Math.round((zoomLevel + delta) * 10) / 10;
    zoomLevel = Math.max(0.7, Math.min(1.8, next));
    if (typeof window !== "undefined") {
      localStorage.setItem("vigyan_zoom", zoomLevel.toFixed(1));
    }
    triggerZoomHud();
  }

  function resetZoom() {
    zoomLevel = 1.0;
    if (typeof window !== "undefined") {
      localStorage.setItem("vigyan_zoom", "1.0");
    }
    triggerZoomHud();
  }

  let modelsDrawerRef = $state<any>(null);
  let installedCount = $state<number>(1);
  let activeDownload = $state<DownloadInfo | null>(null);

  // Telemetry preserved for diagnostics & tooltip inspections
  let ramUsedGb = $state<number>(1.8);
  let ramTotalGb = $state<number>(7.0);
  let ramPercent = $state<number>(26);
  let initialCheckDone = false;

  async function handlePauseDownload(dl: any) {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/models/download/pause`, {
        method: "POST",
        headers,
        body: JSON.stringify({ tag: dl.tag || dl.filename })
      });
    } catch (e) {}
  }

  async function handleResumeDownload(dl: any) {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/models/download/resume`, {
        method: "POST",
        headers,
        body: JSON.stringify({ tag: dl.tag || dl.filename })
      });
    } catch (e) {}
  }

  async function handleSegmentClick(fname: string) {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/models/swap`, {
        method: "POST",
        headers,
        body: JSON.stringify({ filename: fname })
      });
      if (res.ok) {
        const data = await res.json();
        activeModelName = data.active_model || fname;
        model = activeModelName;
      } else {
        // Model not installed or RAM exceeded: open drawer to let user download or view guidance
        modelsOpen = true;
      }
    } catch {
      modelsOpen = true;
    }
  }

  async function handleCancelDownload(dl: any) {
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/models/download/cancel`, {
        method: "POST",
        headers,
        body: JSON.stringify({ tag: dl.tag || dl.filename, remove_part: true })
      });
    } catch (e) {}
  }

  function openReceipt(meta: ReceiptMeta) {
    activeReceipt = meta;
  }

  async function acceptLicence() {
    licenceAccepted = true;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      await fetch(`${host}/api/config`, {
        method: "POST",
        headers,
        body: JSON.stringify({ licence_accepted: true, accepted_at: new Date().toISOString() }),
        signal: AbortSignal.timeout(4000),
      });
    } catch {}
  }

  function newChat() {
    sessionStore.newSession(sessionId, chatStore.messages);
    sessionId = Math.random().toString(36).slice(2, 12);
    chatStore.clear();
    activeReceipt = null;
  }

  function restoreSession(id: string) {
    const msgs = sessionStore.switchSession(id);
    if (msgs) {
      chatStore.messages = msgs;
      chatStore.save();
      activeReceipt = null;
    }
  }

  const paletteCommands = $derived([
    { label: "New Chat", shortcut: "⌘N", action: newChat },
    { label: "Intelligence Models", shortcut: "⌘⇧M", action: () => (modelsOpen = true) },
    { label: "Settings", shortcut: "⌘,", action: () => (settingsOpen = true) },
    ...(activeReceipt
      ? [{ label: "Re-run Verification", shortcut: "", action: () => openReceipt(activeReceipt!) }]
      : []),
  ]);
  // Keep the session rail in sync with the live message array.
  $effect(() => {
    if (chatStore.messages.length > 0 && sessionId) {
      sessionStore.recordSession(sessionId, chatStore.messages);
    }
  });

  onMount(() => {
    try {
      const urlParams = new URLSearchParams(window.location.search);
      if (urlParams.get("open") === "models") {
        modelsOpen = true;
      } else if (urlParams.get("open") === "settings") {
        settingsOpen = true;
      }
    } catch (e) {}

    const handleGlobalKeydown = (e: KeyboardEvent) => {
      const isMeta = e.metaKey || e.ctrlKey;
      if (isMeta && (e.key === "=" || e.key === "+")) {
        e.preventDefault();
        changeZoom(0.1);
      } else if (isMeta && (e.key === "-" || e.key === "_")) {
        e.preventDefault();
        changeZoom(-0.1);
      } else if (isMeta && e.key === "0") {
        e.preventDefault();
        resetZoom();
      } else if (isMeta && e.key === "1") {
        e.preventDefault();
        activeView = "workbench";
      } else if (isMeta && (e.key === "2" || (e.shiftKey && e.key.toLowerCase() === "r"))) {
        e.preventDefault();
        activeView = "receipts";
      } else if (isMeta && e.key.toLowerCase() === "k") {
        e.preventDefault();
        paletteOpen = !paletteOpen;
      } else if (isMeta && e.key.toLowerCase() === "n" && !e.shiftKey) {
        e.preventDefault();
        newChat();
      } else if (isMeta && (e.key.toLowerCase() === "o" || (e.shiftKey && e.key.toLowerCase() === "m"))) {
        e.preventDefault();
        modelsOpen = !modelsOpen;
      } else if (isMeta && e.key === ",") {
        e.preventDefault();
        settingsOpen = !settingsOpen;
      } else if (isMeta && e.key.toLowerCase() === "w") {
        if (modelsOpen || settingsOpen || paletteOpen || artifactStore.activeArtifact) {
          e.preventDefault();
          if (modelsOpen) modelsOpen = false;
          if (settingsOpen) settingsOpen = false;
          if (paletteOpen) paletteOpen = false;
          if (artifactStore.activeArtifact) artifactStore.closeArtifact();
        }
      } else if (e.key === "Escape") {
        if (paletteOpen) paletteOpen = false;
        if (modelsOpen) modelsOpen = false;
        if (settingsOpen) settingsOpen = false;
        if (artifactStore.activeArtifact) artifactStore.closeArtifact();
      }
    };
    window.addEventListener("keydown", handleGlobalKeydown);

    // Licence acceptance gate (personal non-commercial free tier)
    (async () => {
      try {
        const host = getAgentHost();
        const token = getVigyanToken();
        const headers: Record<string, string> = {};
        if (token) headers["X-Vigyan-Token"] = token;
        const res = await fetch(`${host}/api/config`, { headers, signal: AbortSignal.timeout(4000) });
        if (res.ok) {
          const cfg = await res.json();
          licenceAccepted = !!cfg.licence_accepted;
        }
      } catch {}
    })();

    const check = async () => {
      ollamaConnected = await checkOllamaStatus();
      const tel = await fetchTelemetry();
      if (tel) {
        const ramP = tel.ram_used_pct ?? tel.ram_pct;
        if (ramP !== undefined) ramPercent = Math.round(ramP);
        if (tel.ram_total_gb) ramTotalGb = Math.round(tel.ram_total_gb * 10) / 10;
        if (tel.ram_avail_gb) {
          ramUsedGb = Math.round((ramTotalGb - tel.ram_avail_gb) * 10) / 10;
        }
      }

      // Check models catalog and first-run state
      try {
        const host = getAgentHost();
        const token = getVigyanToken();
        const headers: Record<string, string> = {};
        if (token) headers["X-Vigyan-Token"] = token;
        const catRes = await fetch(`${host}/api/models/catalog`, { headers, signal: AbortSignal.timeout(2000) });
        if (catRes.ok) {
          const catData = await catRes.json();
          installedCount = catData.installed_count ?? 1;
          if (catData.active_filename) {
            activeModelName = catData.active_filename;
          }
          if (catData.downloads) {
            const dl = Object.values(catData.downloads as Record<string, DownloadInfo>).find(
              d => d.status === "downloading" || d.status === "starting"
            );
            activeDownload = dl || null;
          }
          // First-run auto-open drawer if 0 models installed
          if (!initialCheckDone) {
            initialCheckDone = true;
            if (catData.installed_count === 0) {
              modelsOpen = true;
            }
          }
        }
      } catch {}
    };
    check();
    const interval = setInterval(check, 4_000);
    return () => {
      clearInterval(interval);
      window.removeEventListener("keydown", handleGlobalKeydown);
    };
  });
</script>

<div
  class="h-screen w-screen bg-[var(--bg)] text-[var(--text)] overflow-hidden font-sans"
  style="zoom: {zoomLevel}; display: grid; grid-template-rows: 38px 1fr; grid-template-columns: 220px minmax(0, 1fr){activeReceipt ? ' 264px' : ''};"
>

  <!-- Transient Zoom Level HUD -->
  {#if showZoomHud}
    <div class="zoom-hud">
      Zoom: {Math.round(zoomLevel * 100)}%
    </div>
  {/if}

  <!-- Minimal Hardware Titlebar: 38px Clean Bar -->
  <header class="h-[38px] flex items-center justify-between px-4 border-b border-[var(--line)] bg-[var(--surface)] select-none text-xs font-mono" style="grid-column: 1 / -1;">

    <!-- Left: Minimal Monospace Brand with Warm Amber Dot -->
    <div class="flex items-center gap-2">
      <span class="text-[13px] font-semibold tracking-tight text-[var(--text)] font-sans">Vigyan Pro</span>
      <span class="w-1.5 h-1.5 rounded-full bg-[var(--accent)]" title="Air-gapped offline runtime"></span>
    </div>

    <!-- Center: Sleek Single-Pill Active Model Selector -->
    <div class="flex items-center">
      <button
        onclick={() => (modelsOpen = !modelsOpen)}
        class="flex items-center gap-1.5 px-3 py-1 rounded-[var(--r)] bg-[var(--surface-card)] hover:bg-[var(--line)] text-[11px] text-[var(--text-2)] hover:text-[var(--text)] border border-[var(--line)] transition-all cursor-pointer font-mono"
        title="Active computation model — click to switch or download"
      >
        <span>{activeModelName ? (activeModelName.toLowerCase().includes('7b') ? 'Gen 4 7B' : (activeModelName.toLowerCase().includes('4b') ? '4B Daily' : (activeModelName.toLowerCase().includes('12b') ? '12B Advanced' : activeModelName))) : 'Gen 4 7B'}</span>
        <span class="text-[9px] text-[var(--text-3)]">▾</span>
      </button>
    </div>

    <!-- Right: Minimal Theme & Settings -->
    <div class="flex items-center gap-1.5">
      <button
        type="button"
        onclick={toggleTheme}
        class="w-7 h-7 flex items-center justify-center rounded-[var(--r)] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer text-xs"
        title="Toggle light/dark theme"
      >
        {theme === "dark" ? "☼" : "🌙"}
      </button>

      <button
        onclick={() => (settingsOpen = !settingsOpen)}
        class="w-7 h-7 flex items-center justify-center rounded-[var(--r)] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer text-xs"
        aria-label="Preferences"
        title="Preferences (⌘,)"
      >
        ⚙
      </button>
    </div>
  </header>

  <!-- Main: Unified Centered Reading & STEM Proof Container (Supports Split Artifact Studio) -->
  <!-- Left: Session_Rail (220px, grid row 2, column 1) -->
  <div class="h-full min-h-0 overflow-hidden">
    <ChatHistory
      activeSessionId={sessionId}
      {activeView}
      onSelectView={(v) => (activeView = v)}
      onSelectSession={(id) => {
        activeView = "workbench";
        restoreSession(id);
      }}
      onNewChat={() => {
        activeView = "workbench";
        newChat();
      }}
    />
  </div>

  <!-- Center: Main Workspace (grid row 2, column 2) with optional split Artifact Studio -->
  <main class="min-h-0 min-w-0 overflow-hidden relative w-full h-full flex flex-row" style="grid-column: 2;">
    {#if activeView === "workbench"}
      <!-- Sovereign Dialogue Stream -->
      <div class="h-full flex-1 min-w-[360px] overflow-hidden transition-all duration-300">
        <Chat
          {model}
          {fontSize}
          {installedCount}
          {activeDownload}
          onSelectModel={(m) => {
            model = m;
            activeModelName = m;
          }}
          onStartDownload={() => {
            if (modelsDrawerRef?.downloadFlagship) {
              modelsDrawerRef.downloadFlagship();
            }
          }}
          onOpenModels={() => (modelsOpen = true)}
          onPauseDownload={handlePauseDownload}
          onResumeDownload={handleResumeDownload}
          onCancelDownload={handleCancelDownload}
          onReceiptReady={openReceipt}
        />
      </div>

      <!-- Sovereign Artifact Studio (Split Canvas) -->
      {#if artifactStore.activeArtifact}
        <div class="w-px bg-white/10 flex-shrink-0"></div>
        <div class="h-full w-[50%] min-w-[420px] max-w-[70%] flex-shrink-0 animate-in slide-in-from-right-4 duration-200">
          <ArtifactStudio
            artifact={artifactStore.activeArtifact}
            onClose={() => artifactStore.closeArtifact()}
          />
        </div>
      {/if}
    {:else if activeView === "receipts"}
      <!-- Persistent Receipts Archive Table View -->
      <div class="h-full flex-1 min-w-0 overflow-hidden">
        <ReceiptsArchive
          onInspectReceipt={(rcpt) => openReceipt(rcpt)}
        />
      </div>
    {/if}
  </main>

  <!-- Right: Receipt_Inspector (264px, grid row 2, column 3; collapses when no receipt) -->
  {#if activeReceipt}
    <div class="h-full min-h-0 overflow-hidden border-l border-[var(--line)] bg-[var(--surface)] spring-drawer-in">
      <ReceiptInspector
        receipt={activeReceipt}
        onClose={() => (activeReceipt = null)}
      />
    </div>
  {/if}

  <!-- Intelligence Models Slide-in Drawer -->
  <ModelsDrawer
    bind:this={modelsDrawerRef}
    open={modelsOpen}
    onClose={() => (modelsOpen = false)}
    onModelSwapped={(fname) => {
      model = fname;
      activeModelName = fname;
    }}
    onDownloadUpdate={(dl) => {
      activeDownload = dl;
    }}
    onCatalogUpdate={(cat) => {
      installedCount = cat.installedCount;
      if (cat.activeModelName) activeModelName = cat.activeModelName;
      if (cat.activeFilename) model = cat.activeFilename;
    }}
  />

  <!-- Settings Slide-in Drawer -->
  <SettingsPanel
    open={settingsOpen}
    onClose={() => (settingsOpen = false)}
    {activeModelName}
    onOpenModels={() => (modelsOpen = true)}
    onFontSizeChange={(size) => (fontSize = size)}
  />
  <!-- Command Palette (⌘K / Ctrl+K) -->
  <CommandPalette
    open={paletteOpen}
    onClose={() => (paletteOpen = false)}
    commands={paletteCommands}
  />

  <!-- Licence first-run gate (personal non-commercial free tier) -->
  {#if !licenceAccepted}
    <div class="fixed inset-0 z-50 flex items-center justify-center bg-black/80 backdrop-blur-sm">
      <div
        class="w-[440px] rounded-[var(--r)] bg-[var(--surface)] border border-[var(--line)] p-5 shadow-2xl"
        role="dialog"
        aria-modal="true"
        aria-labelledby="licence-title"
      >
        <h2 id="licence-title" class="text-[15px] font-semibold text-[var(--text)] mb-2">Licence — Personal, Non-Commercial Free Tier</h2>
        <p class="text-[12px] text-[var(--text-2)] leading-relaxed mb-4">
          This software runs 100% locally and never sends your queries or documents to the cloud.
          It is licensed for personal, non-commercial use. Downloading a model confirms you accept
          these terms and the upstream model licences.
        </p>
        <button
          onclick={acceptLicence}
          class="w-full py-2 rounded-[var(--r)] bg-[var(--accent)] text-black text-[12px] font-semibold hover:opacity-90 transition-all cursor-pointer"
        >
          I Understand
        </button>
      </div>
    </div>
  {/if}

</div>
