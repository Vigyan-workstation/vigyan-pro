<script lang="ts">
  // ChatHistory.svelte — 220px Session_Rail (left column of the 3-column grid).
  // Lists past sessions grouped by recency; click to restore, ✕ to delete.
  import { sessionStore, type ChatSession } from "../lib/sessionStore.svelte";

  interface Props {
    activeSessionId: string;
    activeView?: "workbench" | "receipts" | "settings";
    onSelectView?: (view: "workbench" | "receipts" | "settings") => void;
    onSelectSession: (id: string) => void;
    onNewChat: () => void;
  }
  let {
    activeSessionId,
    activeView = "workbench",
    onSelectView,
    onSelectSession,
    onNewChat
  }: Props = $props();

  const isMac = typeof navigator !== "undefined" && /Mac|iPod|iPhone|iPad/.test(navigator.platform || "");

  function relTime(ts: number): string {
    const d = Date.now() - ts;
    const min = Math.floor(d / 60000);
    if (min < 1) return "now";
    if (min < 60) return `${min}m`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr}h`;
    return `${Math.floor(hr / 24)}d`;
  }

  // Recency buckets: Today / Yesterday / Earlier
  const groups = $derived.by(() => {
    const sorted = [...sessionStore.sessions].sort((a, b) => b.lastActivity - a.lastActivity);
    const startOfDay = new Date();
    startOfDay.setHours(0, 0, 0, 0);
    const dayMs = 86_400_000;
    const yStart = startOfDay.getTime() - dayMs;
    const buckets: Record<string, ChatSession[]> = { Today: [], Yesterday: [], Earlier: [] };
    for (const s of sorted) {
      if (s.lastActivity >= startOfDay.getTime()) buckets.Today.push(s);
      else if (s.lastActivity >= yStart) buckets.Yesterday.push(s);
      else buckets.Earlier.push(s);
    }
    return Object.entries(buckets).filter(([, list]) => list.length > 0);
  });

  function handleDelete(e: MouseEvent, id: string) {
    e.stopPropagation();
    sessionStore.deleteSession(id);
  }
</script>

<aside
  class="h-full flex flex-col bg-[var(--surface)] border-r border-[var(--line)] select-none"
  aria-label="Navigation rail"
>
  <!-- Linear-Style Navigation Strip -->
  <div class="p-3 pb-2 flex-shrink-0 flex flex-col gap-1 border-b border-[var(--line-2)]">
    <button
      type="button"
      onclick={() => onSelectView?.("workbench")}
      class="w-full flex items-center justify-between px-3 py-2 rounded-[var(--r)] text-[13.5px] font-medium transition-all cursor-pointer {activeView === 'workbench'
        ? 'bg-white/[0.08] text-[var(--text)] font-semibold shadow-xs'
        : 'text-[var(--text-3)] hover:text-[var(--text)] hover:bg-white/[0.04]'}"
      title="Calculation Workbench"
    >
      <div class="flex items-center gap-2.5">
        <span class="text-[15px] text-[var(--accent)]">∫</span>
        <span>Workbench</span>
      </div>
      <span class="text-[10.5px] font-mono text-[var(--text-3)]">⌘1</span>
    </button>

    <button
      type="button"
      onclick={() => onSelectView?.("receipts")}
      class="w-full flex items-center justify-between px-3 py-2 rounded-[var(--r)] text-[13.5px] font-medium transition-all cursor-pointer {activeView === 'receipts'
        ? 'bg-white/[0.08] text-[var(--text)] font-semibold shadow-xs'
        : 'text-[var(--text-3)] hover:text-[var(--text)] hover:bg-white/[0.04]'}"
      title="Receipts Archive"
    >
      <div class="flex items-center gap-2.5">
        <span class="text-[13px] text-[var(--ok)]">✓</span>
        <span>Receipts</span>
      </div>
      <span class="text-[10.5px] font-mono text-[var(--text-3)]">⌘2</span>
    </button>
  </div>

  <div class="p-3 flex-shrink-0">
    <button
      type="button"
      onclick={onNewChat}
      class="w-full flex items-center justify-center gap-2 py-2 px-3 rounded-[var(--r)] bg-[var(--surface-card)] hover:bg-[var(--line-2)] text-[13.5px] font-medium text-[var(--text)] transition-all cursor-pointer border border-[var(--line)]"
      title="Start a new derivation thread ({isMac ? '⌘' : 'Ctrl+'}N)"
    >
      <span class="text-[var(--accent)] leading-none text-base">+</span>
      New Derivation
      <span class="text-[10px] font-mono text-[var(--text-3)] border border-[var(--line)] rounded px-1.5 py-0.5">
        {isMac ? "⌘N" : "Ctrl+N"}
      </span>
    </button>
  </div>

  <div class="flex-1 overflow-y-auto px-3 pb-4">
    {#if groups.length === 0}
      <p class="text-[12.5px] text-[var(--text-3)] leading-relaxed px-1.5 pt-2">
        No past sessions yet. Conversations are saved here as you work.
      </p>
    {/if}

    {#each groups as [label, list]}
      <div class="mb-3.5">
        <div class="text-[10.5px] font-mono uppercase tracking-[0.12em] text-[var(--text-3)] px-1.5 py-1.5">{label}</div>
        {#each list as s (s.id)}
          <div
            role="button"
            tabindex="0"
            class="group flex items-center gap-2 px-2.5 py-2 rounded-[var(--r)] cursor-pointer transition-colors duration-[130ms] {s.id === activeSessionId
              ? 'bg-[var(--line-2)] text-[var(--text)] font-medium'
              : 'text-[var(--text-2)] hover:bg-[var(--line)] hover:text-[var(--text)]'}"
            onclick={() => onSelectSession(s.id)}
            onkeydown={(e) => (e.key === "Enter" || e.key === " ") && onSelectSession(s.id)}
            title={s.title}
          >
            <span class="min-w-0 flex-1 text-[13.5px] truncate">{s.title}</span>
            <span class="text-[10.5px] font-mono text-[var(--text-3)] flex-shrink-0 group-hover:hidden">{relTime(s.lastActivity)}</span>
            <button
              type="button"
              tabindex="-1"
              class="hidden group-hover:flex w-5 h-5 items-center justify-center rounded text-[var(--text-3)] hover:text-[var(--err)] hover:bg-[var(--line-2)] flex-shrink-0 cursor-pointer text-xs"
              onclick={(e) => handleDelete(e, s.id)}
              title="Delete session"
              aria-label="Delete session {s.title}"
            >
              ✕
            </button>
          </div>
        {/each}
      </div>
    {/each}
  </div>
</aside>
