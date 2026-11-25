<script lang="ts">
  // DockedActionBar.svelte — Non-Blocking Action Deck
  // Pinned directly above the chat dock: non-blocking action cards.
  import { artifactStore } from "../lib/artifactStore.svelte";

  let card = $derived(artifactStore.dockedCard);
</script>

{#if card}
  <div
    class="w-full mb-2 px-3 py-2 rounded-xl bg-[var(--surface-card)] border border-[var(--line)] shadow-xl backdrop-blur-xl flex items-center justify-between gap-3 text-xs animate-in fade-in slide-in-from-bottom-2 duration-200"
    role="region"
    aria-label="Docked action card"
  >
    <!-- Left: Status & Identity -->
    <div class="flex items-center gap-2.5 min-w-0">
      <span
        class="w-2 h-2 rounded-full flex-shrink-0 {card.type === 'sympy' ? 'bg-[var(--ok)] shadow-[0_0_8px_var(--ok)]' : 'bg-[var(--accent)] shadow-[0_0_8px_var(--accent)]'}"
      ></span>
      <div class="flex items-center gap-2 min-w-0">
        <span class="font-semibold text-[var(--text)] tracking-tight truncate">{card.title}</span>
        {#if card.badge}
          <span class="px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--line)] font-mono text-[10px] text-[var(--text-3)] flex-shrink-0">
            {card.badge}
          </span>
        {/if}
        <span class="hidden md:inline text-[var(--text-3)] truncate text-[11px]">{card.description}</span>
      </div>
    </div>

    <!-- Right: Interactive Actions & Dismiss -->
    <div class="flex items-center gap-1.5 flex-shrink-0">
      {#each card.actions as action}
        <button
          type="button"
          onclick={action.onClick}
          class="px-2.5 py-1 rounded-md text-[11px] font-medium transition-all cursor-pointer {action.primary
            ? 'bg-[var(--accent)] text-white hover:opacity-90 font-semibold shadow-xs'
            : 'bg-[var(--surface)] text-[var(--text-2)] hover:bg-[var(--line-2)] hover:text-[var(--text)] border border-[var(--line)]'}"
        >
          {action.label}
        </button>
      {/each}

      <button
        type="button"
        onclick={() => artifactStore.dismissDockedCard()}
        class="w-6 h-6 rounded-md text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] flex items-center justify-center transition-all cursor-pointer ml-1"
        title="Dismiss card"
        aria-label="Dismiss action card"
      >
        <svg class="w-3.5 h-3.5" viewBox="0 0 20 20" fill="currentColor">
          <path fill-rule="evenodd" d="M4.293 4.293a1 1 0 011.414 0L10 8.586l4.293-4.293a1 1 0 111.414 1.414L11.414 10l4.293 4.293a1 1 0 01-1.414 1.414L10 11.414l-4.293 4.293a1 1 0 01-1.414-1.414L8.586 10 4.293 5.707a1 1 0 010-1.414z" clip-rule="evenodd" />
        </svg>
      </button>
    </div>
  </div>
{/if}
