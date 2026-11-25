<script lang="ts">
  // App.svelte — Root ExperimentLab Frame (v5.0.8)
  // 3-column grid: Session_Rail (220px) | Chat_View (flex-1) | Receipt_Inspector (264px, collapsible)
  // 100% Offline, Zero Cloud Egress, Air-Gapped STEM Workstation.
  import { onMount } from "svelte";
  import Chat from "./components/Chat.svelte";
  import SettingsPanel from "./components/SettingsPanel.svelte";
  import ModelsDrawer, { type DownloadInfo } from "./components/ModelsDrawer.svelte";
  import ChatHistory from "./components/ChatHistory.svelte";
  import ReceiptsArchive from "./components/ReceiptsArchive.svelte";
  import ReceiptInspector from "./components/ReceiptInspector.svelte";
  import ArtifactStudio from "./components/ArtifactStudio.svelte";
  import CommandPalette from "./components/CommandPalette.svelte";
  import { checkOllamaStatus, DEFAULT_MODEL, getAgentHost, getVigyanToken } from "./lib/ollama";
  import { chatStore, type ReceiptMeta } from "./lib/chatStore.svelte";
  import { sessionStore } from "./lib/sessionStore.svelte";
  import { artifactStore } from "./lib/artifactStore.svelte";

  let settingsOpen = $state(false);
  let modelsOpen = $state(false);
  let modelMenuOpen = $state(false);
  let paletteOpen = $state(false);
  let activeView = $state<"workbench" | "receipts" | "settings">("workbench");
  let model = $state(DEFAULT_MODEL);
  let activeModelName = $state<string>("");
  let fontSize = $state<"sm" | "md" | "lg">("md");
  let inspectedReceipt = $state<ReceiptMeta | null>(null);
  let recommendedLabel = $state<string>("Gemma 4 E2B (3.35 GB)");
  let catalogModels = $state<any[]>([]);
  let swappingModel = $state<string | null>(null);
  let llamaLoaded = $state(false);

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

  function newChat() {
    sessionStore.newSession(sessionId, chatStore.messages);
    sessionId = Math.random().toString(36).slice(2, 12);
    chatStore.clear();
  }

  function restoreSession(id: string) {
    const msgs = sessionStore.switchSession(id);
    if (msgs) {
      chatStore.messages = msgs;
      chatStore.save();
    }
  }

  const paletteCommands = $derived([
    { label: "New Chat", shortcut: "⌘N", action: newChat },
    { label: "Workbench", shortcut: "⌘1", action: () => (activeView = "workbench") },
    { label: "Receipts Archive", shortcut: "⌘2", action: () => (activeView = "receipts") },
    { label: "Intelligence Models", shortcut: "⌘⇧M", action: () => (modelsOpen = true) },
    { label: "Settings", shortcut: "⌘,", action: () => (settingsOpen = true) },
  ]);

  function openReceiptInspector(meta: ReceiptMeta) {
    artifactStore.closeArtifact();
    inspectedReceipt = meta;
  }

  function openCanvasFromMessage(msg: {
    id: string;
    content: string;
    receiptStatus?: string;
    receiptMeta?: ReceiptMeta;
  }) {
    inspectedReceipt = null;
    artifactStore.openArtifact({
      id: msg.id,
      title: msg.receiptMeta?.expression
        ? `Derivation · ${msg.receiptMeta.expression.slice(0, 32)}`
        : "STEM Derivation Studio",
      type: "derivation",
      content: msg.content,
      latexSource: msg.content,
      sympyResidual: msg.receiptMeta?.residual,
      verified: msg.receiptStatus === "verified",
      receiptStatus: (msg.receiptStatus as any) || "unverified",
      createdAt: Date.now(),
    });
  }

  async function quickSwapModel(filename: string) {
    modelMenuOpen = false;
    if (swappingModel) return;
    swappingModel = filename;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/models/swap`, {
        method: "POST",
        headers,
        body: JSON.stringify({ filename }),
      });
      if (res.ok) {
        model = filename;
        activeModelName = filename;
        llamaLoaded = true;
      }
    } catch {} finally {
      swappingModel = null;
    }
  }

  async function unloadActiveModel() {
    modelMenuOpen = false;
    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;
      const res = await fetch(`${host}/api/models/unload`, { method: "POST", headers, body: "{}" });
      if (res.ok) llamaLoaded = false;
    } catch {}
  }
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
        if (modelsOpen || settingsOpen || paletteOpen || modelMenuOpen || inspectedReceipt || artifactStore.activeArtifact) {
          e.preventDefault();
          if (modelsOpen) modelsOpen = false;
          if (settingsOpen) settingsOpen = false;
          if (paletteOpen) paletteOpen = false;
          if (modelMenuOpen) modelMenuOpen = false;
          if (inspectedReceipt) inspectedReceipt = null;
          if (artifactStore.activeArtifact) artifactStore.closeArtifact();
        }
      } else if (e.key === "Escape") {
        if (paletteOpen) paletteOpen = false;
        if (modelsOpen) modelsOpen = false;
        if (settingsOpen) settingsOpen = false;
        if (modelMenuOpen) modelMenuOpen = false;
        if (inspectedReceipt) inspectedReceipt = null;
        if (artifactStore.activeArtifact) artifactStore.closeArtifact();
      }
    };
    window.addEventListener("keydown", handleGlobalKeydown);

    const check = async () => {
      await checkOllamaStatus();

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
          catalogModels = catData.models || [];
          llamaLoaded = Boolean(catData.llama_loaded);
          if (catData.recommended_filename) {
            const recItem = catalogModels.find((m: any) => m.filename === catData.recommended_filename);
            if (recItem) {
              recommendedLabel = `${recItem.name} (${recItem.size_formatted})`;
            }
          }
          if (catData.active_filename) {
            activeModelName = catData.active_filename;
            model = catData.active_filename;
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

  function formatModelPill(name: string): string {
    if (!name) return installedCount === 0 ? "No Engine" : "Gemma 4 E2B";
    const low = name.toLowerCase();
    if (low.includes("e2b") || low.includes("2b")) return "Gemma 4 E2B";
    if (low.includes("e4b") || low.includes("4b")) return "Gemma 4 E4B";
    if (low.includes("vigyan") || low.includes("7b")) return "Vigyan 7B";
    return name.replace(".gguf", "");
  }
</script>

<div
  class="h-screen w-screen bg-[var(--bg)] text-[var(--text)] overflow-hidden font-sans"
  style="zoom: {zoomLevel}; display: grid; grid-template-rows: 44px 1fr; grid-template-columns: 260px minmax(0, 1fr);"
>

  <!-- Transient Zoom Level HUD -->
  {#if showZoomHud}
    <div class="zoom-hud">
      Zoom: {Math.round(zoomLevel * 100)}%
    </div>
  {/if}

  <!-- Minimal Hardware Titlebar: 44px Clean Bar -->
  <header class="h-[44px] flex items-center justify-between px-5 border-b border-[var(--line)] bg-[var(--surface)] select-none text-[13px] font-mono relative z-30" style="grid-column: 1 / -1;">

    <!-- Left: Minimal Brand with Warm Amber Dot -->
    <div class="flex items-center gap-2.5">
      <span class="text-[15px] font-semibold tracking-tight text-[var(--text)] font-sans">Vigyan Pro <span class="text-[11px] font-mono text-[var(--text-3)] font-normal">v6.0</span></span>
      <span class="w-1.5 h-1.5 rounded-full bg-[var(--accent)]" title="Local Engine Ready"></span>
    </div>

    <!-- Center: Sleek Single-Pill Active Model Switcher -->
    <div class="relative flex items-center">
      <button
        onclick={() => (modelMenuOpen = !modelMenuOpen)}
        class="flex items-center gap-2 px-3.5 py-1.5 rounded-[var(--r)] bg-[var(--surface-card)] hover:bg-[var(--line)] text-[13px] text-[var(--text-2)] hover:text-[var(--text)] border border-[var(--line)] transition-all cursor-pointer font-mono"
        title="Switch model"
      >
        {#if swappingModel}
          <span class="w-2.5 h-2.5 rounded-full border border-[var(--accent)] border-t-transparent animate-spin"></span>
          <span>Loading {formatModelPill(swappingModel)}…</span>
        {:else}
          <span class="w-1.5 h-1.5 rounded-full {llamaLoaded ? 'bg-[var(--accent)]' : 'bg-[var(--text-3)]/50'}"></span>
          <span>{formatModelPill(activeModelName)}</span>
          <span class="text-[10px] text-[var(--text-3)]">▾</span>
        {/if}
      </button>

      {#if modelMenuOpen}
        <div
          role="presentation"
          onclick={() => (modelMenuOpen = false)}
          class="fixed inset-0 z-30"
        ></div>
        <div class="absolute top-full left-1/2 -translate-x-1/2 mt-1.5 w-72 rounded-[var(--r)] bg-[var(--surface)] border border-[var(--line)] shadow-xl z-40 py-1.5 text-[13px] font-mono">
          {#each catalogModels as m (m.filename)}
            {@const isAct = m.is_active || m.filename === activeModelName}
            <button
              type="button"
              onclick={() => {
                if (m.is_installed) quickSwapModel(m.filename);
                else {
                  modelMenuOpen = false;
                  modelsOpen = true;
                }
              }}
              class="w-full px-3.5 py-2 text-left flex items-center justify-between hover:bg-[var(--line-2)] transition-colors cursor-pointer"
            >
              <span class="truncate {isAct ? 'text-[var(--text)] font-semibold' : 'text-[var(--text-2)]'}">{m.name}</span>
              <span class="text-[11px] shrink-0 ml-2 {isAct ? 'text-[var(--accent)]' : m.is_installed ? 'text-[var(--ok)]' : 'text-[var(--text-3)]'}">
                {isAct ? "Active" : m.is_installed ? "Use" : m.size_formatted}
              </span>
            </button>
          {/each}
          <div class="mt-1 pt-1 border-t border-[var(--line-2)] px-2 space-y-0.5">
            {#if llamaLoaded}
              <button
                type="button"
                onclick={unloadActiveModel}
                class="w-full px-2.5 py-2 rounded text-left text-[12.5px] text-[var(--text-2)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer"
              >
                Unload from RAM
              </button>
            {/if}
            <button
              type="button"
              onclick={() => {
                modelMenuOpen = false;
                modelsOpen = true;
              }}
              class="w-full px-2.5 py-2 rounded text-left text-[12.5px] text-[var(--accent)] hover:bg-[var(--line-2)] transition-colors cursor-pointer"
            >
              Manage Models (⌘O) →
            </button>
          </div>
        </div>
      {/if}
    </div>

    <!-- Right: Minimal Theme & Settings -->
    <div class="flex items-center gap-2">
      <button
        type="button"
        onclick={toggleTheme}
        class="w-8 h-8 flex items-center justify-center rounded-[var(--r)] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer text-sm"
        title="Toggle light/dark theme"
      >
        {theme === "dark" ? "☼" : "🌙"}
      </button>

      <button
        onclick={() => (settingsOpen = !settingsOpen)}
        class="w-8 h-8 flex items-center justify-center rounded-[var(--r)] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-colors cursor-pointer text-sm"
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

  <!-- Center: Main Workspace (grid row 2, column 2) -->
  <main class="min-h-0 min-w-0 overflow-hidden relative w-full h-full flex" style="grid-column: 2;">
    <div class="flex-1 min-w-0 h-full overflow-hidden flex flex-col">
      {#if activeView === "workbench"}
        <!-- Sovereign Dialogue Stream -->
        <div class="h-full w-full overflow-hidden">
          <Chat
            {model}
            {fontSize}
            {installedCount}
            {recommendedLabel}
            {activeDownload}
            onStartDownload={() => {
              if (modelsDrawerRef?.downloadFlagship) {
                modelsDrawerRef.downloadFlagship();
              }
            }}
            onOpenModels={() => (modelsOpen = true)}
            onPauseDownload={handlePauseDownload}
            onResumeDownload={handleResumeDownload}
            onCancelDownload={handleCancelDownload}
            onReceiptClick={openReceiptInspector}
            onOpenCanvas={openCanvasFromMessage}
          />
        </div>
      {:else if activeView === "receipts"}
        <!-- Persistent Receipts Archive Table View -->
        <div class="h-full flex-1 min-w-0 overflow-hidden">
          <ReceiptsArchive onInspectReceipt={openReceiptInspector} />
        </div>
      {/if}
    </div>

    <!-- Unified On-Demand Right Slide-Over: Overleaf Studio or Receipt Inspector -->
    {#if artifactStore.activeArtifact}
      <aside class="w-[420px] max-w-[46vw] h-full border-l border-[var(--line)] bg-[var(--surface)] flex-shrink-0 overflow-hidden">
        <ArtifactStudio
          artifact={artifactStore.activeArtifact}
          onClose={() => artifactStore.closeArtifact()}
        />
      </aside>
    {:else if inspectedReceipt}
      <aside class="w-[320px] max-w-[40vw] h-full border-l border-[var(--line)] bg-[var(--surface)] flex-shrink-0 overflow-hidden">
        <ReceiptInspector
          receipt={inspectedReceipt}
          onClose={() => (inspectedReceipt = null)}
        />
      </aside>
    {/if}
  </main>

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
      if (cat.recommendedLabel) recommendedLabel = cat.recommendedLabel;
    }}
  />

  <!-- Settings Slide-in Drawer -->
  <SettingsPanel
    open={settingsOpen}
    onClose={() => (settingsOpen = false)}
    onFontSizeChange={(size) => (fontSize = size)}
  />
  <!-- Command Palette (⌘K / Ctrl+K) -->
  <CommandPalette
    open={paletteOpen}
    onClose={() => (paletteOpen = false)}
    commands={paletteCommands}
  />
</div>
