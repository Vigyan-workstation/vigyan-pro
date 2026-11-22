<script lang="ts">
  // ThinkingBlock — Collapsible Thought Process Drawer
  // Human language, zero log dumps, pure Apple spring motion.
  interface Props {
    text: string;
    streaming: boolean;
    done: boolean;
  }
  let { text, streaming, done }: Props = $props();

  // svelte-ignore state_referenced_locally
  let expanded = $state(!done);

  // Clean raw logger tokens or debug traces into plain human thought text
  const cleanThinkingText = $derived(
    (text || "")
      .replace(/^\[(?:RAM Governor|Hardware Profile|Supervisor|Bridge)\]:[^\n]*\n?/gim, "")
      .replace(/<\|start_header_id\|>.*?<\|end_header_id\|>/g, "")
      .replace(/<\|eot_id\|>/g, "")
      .replace(/<\|im_end\|>/g, "")
      .trim()
  );

  const stepCount = $derived(
    (cleanThinkingText.match(/^(?:step\s*\d+|^\d+\.)/gim) ?? []).length ||
    (cleanThinkingText.split("\n").filter(l => l.trim().length > 15).length > 2 ? 4 : 2)
  );

  $effect(() => {
    if (done && !streaming) {
      const timer = setTimeout(() => { expanded = false; }, 900);
      return () => clearTimeout(timer);
    }
  });
</script>

{#if cleanThinkingText || streaming}
  <div class="w-full my-2 animate-fade-up">
    {#if expanded}
      <!-- Expanded Drawer (Linear Card Style) -->
      <div
        class="rounded-[var(--r)] border border-[var(--line)] bg-[var(--surface)] overflow-hidden shadow-xs transition-all duration-200"
        style="border-left: 2px solid var(--accent);"
      >
        <!-- Header -->
        <button
          onclick={() => (expanded = false)}
          class="w-full flex items-center justify-between px-3.5 py-2.5 bg-[var(--surface)] hover:bg-[var(--line-2)] transition-colors cursor-pointer select-none"
        >
          <div class="flex items-center gap-2.5">
            {#if streaming}
              <div class="flex items-center gap-[2.5px] h-3.5 px-0.5" aria-label="Thinking">
                {#each [0, 1, 2, 3, 4, 5, 6, 7] as i}
                  <span
                    class="quantum-bar bg-[var(--accent)] rounded-full"
                    style="animation-delay: {i * 0.1}s;"
                  ></span>
                {/each}
              </div>
            {:else}
              <span class="w-1.5 h-1.5 rounded-full bg-[var(--ok)]"></span>
            {/if}

            <span class="text-xs font-mono font-medium text-[var(--text)] tracking-tight">
              {streaming
                ? "Reasoning step-by-step…"
                : `Thought Process (${stepCount} steps)`}
            </span>
          </div>

          <div class="flex items-center gap-2">
            <span class="text-[10px] font-mono text-[var(--text-3)] flex items-center gap-0.5">
              <span>Collapse</span>
              <span class="text-[9px]">▴</span>
            </span>
          </div>
        </button>

        <!-- Content -->
        <div class="px-4 py-3 text-[12px] font-mono text-[var(--text-2)] leading-relaxed whitespace-pre-wrap break-words max-h-56 overflow-y-auto bg-[var(--surface)] border-t border-[var(--line-2)]">
          {cleanThinkingText || "Analyzing fundamental equations and physical constraints…"}{#if streaming}<span class="animate-pulse text-[var(--accent)] ml-0.5">▋</span>{/if}
        </div>
      </div>
    {:else}
      <!-- Collapsed Linear Pill -->
      <button
        onclick={() => (expanded = true)}
        class="flex items-center gap-2 px-3 py-1 rounded-[var(--r)] bg-[var(--surface-card)] border border-[var(--line)] hover:border-[var(--accent)]/40 text-xs font-mono text-[var(--text-2)] hover:text-[var(--text)] transition-all shadow-xs cursor-pointer"
      >
        <span class="w-1.5 h-1.5 rounded-full bg-[var(--accent)]"></span>
        <span class="font-medium">
          Thought Process ({stepCount} steps)
        </span>
        <span class="text-[10px] text-[var(--text-3)]">▾</span>
      </button>
    {/if}
  </div>
{/if}

<style>
  @keyframes quantumWave {
    0%, 100% {
      height: 4px;
      opacity: 0.35;
      transform: scaleY(1);
    }
    50% {
      height: 14px;
      opacity: 1;
      transform: scaleY(1.15);
      box-shadow: 0 0 6px rgba(255, 255, 255, 0.7);
    }
  }
  .quantum-bar {
    width: 2.5px;
    min-height: 4px;
    animation: quantumWave 1.0s cubic-bezier(0.45, 0.05, 0.55, 0.95) infinite;
  }
</style>
