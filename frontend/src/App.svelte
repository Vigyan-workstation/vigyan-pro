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
      if (isMeta && e.key === "1") {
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
  style="display: grid; grid-template-rows: 44px 1fr; grid-template-columns: 220px minmax(0, 1fr){activeReceipt ? ' 264px' : ''};"
>

  <!-- Titlebar: 44px top-bar spanning the full grid width -->
  <header class="h-11 flex items-center justify-between px-4 border-b border-[var(--line)] bg-[var(--surface)] backdrop-blur-md z-30 select-none" style="grid-column: 1 / -1;">

    <!-- Left: Refined Brand Identity -->
    <div class="flex items-center gap-2.5">
      <div class="w-5 h-5 rounded bg-white/[0.06] border border-white/15 flex items-center justify-center shadow-inner">
        <svg class="w-3 h-3 text-[#10b981]" viewBox="0 0 100 100" fill="currentColor">
          <polygon points="50,90 20,20 38,20 50,65 62,20 80,20" />
        </svg>
      </div>
      <span class="text-[13px] font-semibold tracking-tight text-[var(--text)]">Vigyan Pro</span>
      <span class="text-[9px] font-mono px-1.5 py-0.5 rounded bg-white/[0.04] border border-white/10 text-emerald-400">v5.0.8</span>
    </div>

    <!-- Center: 3-Model Segmented Switcher & Live Engine Status -->
    <div class="hidden sm:flex items-center gap-2.5">
      <nav class="flex items-center p-0.5 rounded-full bg-[var(--surface)] border border-[var(--line)]" aria-label="Sovereign model switcher">
        {#each [
          { id: "4b", label: "4B Daily", fname: "gemma-4-e4b-qat-q4-0.gguf" },
          { id: "7b", label: "7B Production", fname: "vigyan-7b-quad-master-q4_k_m.gguf" },
          { id: "12b", label: "12B Advanced", fname: "gemma-4-12b-qat-q4-0.gguf" }
        ] as seg}
          {@const isActive = Boolean(activeModelName && (activeModelName.toLowerCase().includes(seg.id) || activeModelName.toLowerCase().includes(seg.fname.toLowerCase())))}
          <button
            onclick={() => handleSegmentClick(seg.fname)}
            class="px-2.5 py-0.5 rounded-full text-[11px] font-mono transition-all cursor-pointer {isActive
              ? 'bg-[var(--accent)]/15 text-[var(--accent)] font-medium shadow-sm'
              : 'text-[var(--text-3)] hover:text-[var(--text)] hover:bg-white/[0.05]'}"
            title="Switch to {seg.label} (Click to activate or download)"
          >
            {seg.label}
          </button>
        {/each}
      </nav>

      {#if activeDownload && (activeDownload.status === "downloading" || activeDownload.status === "starting")}
        <button
          onclick={() => (modelsOpen = true)}
          class="flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-sky-500/10 border border-sky-500/25 text-[10px] font-mono text-sky-400 cursor-pointer animate-pulse"
          title="Downloading {activeDownload.name || activeDownload.filename}: {activeDownload.progress_pct.toFixed(0)}%"
        >
          <span class="w-1.5 h-1.5 rounded-full bg-sky-400"></span>
          <span>⬇ {activeDownload.progress_pct.toFixed(0)}%</span>
        </button>
      {:else}
        <div
          class="flex items-center gap-1.5 px-2 py-0.5 rounded-full text-[10px] font-mono text-[var(--text-3)]"
          title="RAM: {ramUsedGb}G / {ramTotalGb}G ({ramPercent}%)"
        >
          <span
            class="w-1.5 h-1.5 rounded-full {ollamaConnected ? 'bg-emerald-400' : 'bg-amber-400 animate-pulse'}"
          ></span>
          <span>{ollamaConnected ? (activeModelName ? 'Offline' : 'No Model') : 'Connecting'}</span>
        </div>
      {/if}
    </div>

    <!-- Right: Frictionless Executive Actions -->
    <div class="flex items-center gap-1.5">
      {#if chatStore.messages.length > 0}
        <button
          onclick={newChat}
          class="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-mono text-[var(--text-2)] hover:text-[var(--text)] hover:bg-white/[0.05] transition-all cursor-pointer border border-transparent"
          title="Start fresh conversation (Cmd+N)"
        >
          <span>+ New</span>
        </button>
      {/if}

      <!-- Theme Switcher (☀️ Light / 🌙 Dark) -->
      <button
        type="button"
        onclick={toggleTheme}
        class="flex items-center gap-1 px-2.5 py-1 rounded-lg text-[11px] font-mono text-[var(--text-2)] hover:text-[var(--text)] hover:bg-white/[0.05] transition-all cursor-pointer border border-[var(--line)]"
        title="Switch theme ({theme === 'dark' ? 'Light mode' : 'Dark mode'})"
      >
        <span>{theme === "dark" ? "☀️ Light" : "🌙 Dark"}</span>
      </button>

      <!-- Direct Models Drawer Button -->
      <button
        onclick={() => (modelsOpen = !modelsOpen)}
        class="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-[11px] font-mono text-[var(--text-2)] hover:text-[var(--text)] hover:bg-white/[0.05] transition-all cursor-pointer border border-transparent"
        title="Intelligence Models (Cmd+Shift+M or Cmd+O)"
      >
        <svg class="w-3.5 h-3.5 text-sky-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
          <rect x="2" y="3" width="20" height="14" rx="2" ry="2"></rect>
          <line x1="8" y1="21" x2="16" y2="21"></line>
          <line x1="12" y1="17" x2="12" y2="21"></line>
        </svg>
        <span class="hidden md:inline">Models</span>
        {#if installedCount > 0}
          <span class="text-[9px] px-1 rounded-full bg-white/10 text-[var(--text-2)] font-mono">{installedCount}</span>
        {/if}
      </button>

      <button
        onclick={() => (settingsOpen = !settingsOpen)}
        class="w-7 h-7 flex items-center justify-center rounded-lg text-[var(--text-2)] hover:text-[var(--text)] hover:bg-white/[0.05] transition-all cursor-pointer"
        aria-label="Preferences"
        title="Preferences (Cmd+,)"
      >
        <svg viewBox="0 0 20 20" fill="currentColor" class="w-3.5 h-3.5">
          <path
            fill-rule="evenodd"
            d="M11.49 3.17c-.38-1.56-2.6-1.56-2.98 0a1.532 1.532 0 01-2.286.948c-1.372-.836-2.942.734-2.106 2.106.54.886.061 2.042-.947 2.287-1.561.379-1.561 2.6 0 2.978a1.532 1.532 0 01.947 2.287c-.836 1.372.734 2.942 2.106 2.106a1.532 1.532 0 012.287.947c.379 1.561 2.6 1.561 2.978 0a1.533 1.533 0 012.287-.947c1.372.836 2.942-.734 2.106-2.106a1.533 1.533 0 01.947-2.287c1.561-.379 1.561-2.6 0-2.978a1.532 1.532 0 01-.947-2.287c.836-1.372-.734-2.942-2.106-2.106a1.532 1.532 0 01-2.287-.947zM10 13a3 3 0 100-6 3 3 0 000 6z"
            clip-rule="evenodd"
          />
        </svg>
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
