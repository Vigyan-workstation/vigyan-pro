<script lang="ts">
  // ThinkingBlock — Collapsible Thought Process Drawer
  // Linear-grade minimal sleek reasoning disclosure with crisp monospace accents.
  interface Props {
    text: string;
    streaming: boolean;
    done: boolean;
    sympyGrounding?: string;
  }
  let { text, streaming, done, sympyGrounding }: Props = $props();

  let expanded = $state(true);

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
      setTimeout(() => { expanded = false; }, 900);
    }
  });
</script>

{#if cleanThinkingText || streaming}
  <div class="w-full my-2 animate-linear-slide">
    {#if expanded}
      <!-- Expanded Drawer (Linear Card Style) -->
      <div class="linear-card rounded-xl overflow-hidden border border-[var(--line)] transition-all duration-150">
        <!-- Header -->
        <button
          type="button"
          onclick={() => (expanded = false)}
          class="w-full flex items-center justify-between px-3.5 py-2 bg-[var(--surface)] hover:bg-[var(--surface-hover)] border-b border-[var(--line-2)] transition-colors cursor-pointer select-none"
        >
          <div class="flex items-center gap-2.5">
            {#if streaming}
              <div class="flex items-center gap-[2.5px] h-3 px-0.5" aria-label="Thinking">
                {#each [0, 1, 2, 3, 4, 5] as i}
                  <span
                    class="think-bar bg-[var(--accent)] rounded-full"
                    style="animation-delay: {i * 0.09}s;"
                  ></span>
                {/each}
              </div>
            {:else}
              <span class="w-1.5 h-1.5 rounded-full bg-[var(--text-3)]"></span>
            {/if}

            <span class="text-[11.5px] font-mono font-medium text-[var(--text)] tracking-tight">
              {streaming
                ? "Deriving reasoning steps…"
                : `Thought Process (${stepCount} steps)`}
            </span>
          </div>

          <span class="text-[10px] font-mono text-[var(--text-3)] flex items-center gap-1">
            <span>Collapse</span>
            <span>▴</span>
          </span>
        </button>

        <!-- Content -->
        <div class="px-4 py-3 text-[12px] font-mono text-[var(--text-2)] leading-relaxed whitespace-pre-wrap break-words max-h-52 overflow-y-auto bg-[var(--surface-card)]">
          {cleanThinkingText || "Analyzing fundamental equations and physical constraints…"}{#if streaming}<span class="animate-pulse text-[var(--accent)] ml-0.5">▋</span>{/if}
        </div>
      </div>
    {:else}
      <!-- Collapsed Linear Pill -->
      <button
        type="button"
        onclick={() => (expanded = true)}
        class="linear-btn inline-flex items-center gap-2 px-3 py-1 text-[11px] font-mono shadow-xs"
      >
        <span class="w-1.5 h-1.5 rounded-full bg-[var(--accent)]"></span>
        <span class="text-[var(--text)] font-medium">
          Thought Process ({stepCount} steps)
        </span>
        <span class="text-[9.5px] text-[var(--text-3)]">▾</span>
      </button>
    {/if}
  </div>
{/if}

<style>
  @keyframes thinkWave {
    0%, 100% {
      height: 3px;
      opacity: 0.3;
      transform: scaleY(1);
    }
    50% {
      height: 11px;
      opacity: 1;
      transform: scaleY(1.1);
    }
  }
  .think-bar {
    width: 2px;
    min-height: 3px;
    animation: thinkWave 0.9s cubic-bezier(0.16, 1, 0.3, 1) infinite;
  }
</style>
