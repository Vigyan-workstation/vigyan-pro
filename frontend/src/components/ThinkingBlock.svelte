<script lang="ts">
  // ThinkingBlock — Collapsible Reasoning Drawer with live elapsed timer
  interface Props {
    text: string;
    streaming: boolean;
    done: boolean;
  }
  let { text, streaming, done }: Props = $props();

  let expanded = $state(true);
  let elapsedSec = $state(0);

  $effect(() => {
    if (!streaming) return;
    const start = Date.now();
    elapsedSec = 0;
    const id = setInterval(() => {
      elapsedSec = (Date.now() - start) / 1000;
    }, 100);
    return () => clearInterval(id);
  });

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
</script>

{#if cleanThinkingText || streaming}
  <div class="w-full my-2 animate-fade-up">
    {#if expanded}
      <!-- Expanded Drawer -->
      <div
        class="rounded-[var(--r)] border border-[var(--line)] bg-[var(--surface)] overflow-hidden shadow-xs transition-all duration-200"
        style="border-left: 2.5px solid var(--accent);"
      >
        <!-- Header -->
        <button
          onclick={() => (expanded = false)}
          class="w-full flex items-center justify-between px-4 py-2.5 bg-[var(--surface)] hover:bg-[var(--line-2)] transition-colors cursor-pointer select-none"
        >
          <div class="flex items-center gap-3">
            {#if streaming}
              <span class="orbital-loader" aria-label="Thinking">
                <span class="orbital-ring"></span>
                <span class="orbital-core"></span>
              </span>
            {:else}
              <span class="w-2 h-2 rounded-full bg-[var(--ok)]"></span>
            {/if}

            <span class="text-[13px] font-mono font-medium text-[var(--text)] tracking-tight tabular-nums">
              {streaming
                ? `Reasoning… ${elapsedSec.toFixed(1)}s`
                : `Thought Process · ${stepCount} steps`}
            </span>
          </div>

          <span class="text-[11.5px] font-mono text-[var(--text-3)] flex items-center gap-1">
            <span>Hide</span>
            <span>▴</span>
          </span>
        </button>

        <!-- Content -->
        <div class="px-4 py-3 text-[13px] font-mono text-[var(--text-2)] leading-relaxed whitespace-pre-wrap break-words max-h-60 overflow-y-auto bg-[var(--surface)] border-t border-[var(--line-2)]">
          {cleanThinkingText || "Analyzing equations and constraints…"}{#if streaming}<span class="animate-pulse text-[var(--accent)] ml-0.5">▋</span>{/if}
        </div>
      </div>
    {:else}
      <!-- Collapsed Pill -->
      <button
        onclick={() => (expanded = true)}
        class="flex items-center gap-2 px-3.5 py-1.5 rounded-[var(--r)] bg-[var(--surface-card)] border border-[var(--line)] hover:border-[var(--accent)]/40 text-[13px] font-mono text-[var(--text-2)] hover:text-[var(--text)] transition-all shadow-xs cursor-pointer"
      >
        <span class="w-2 h-2 rounded-full bg-[var(--accent)]"></span>
        <span class="font-medium">Thought Process · {stepCount} steps</span>
        <span class="text-xs text-[var(--text-3)]">▾</span>
      </button>
    {/if}
  </div>
{/if}

<style>
  .orbital-loader {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 16px;
    height: 16px;
  }
  .orbital-ring {
    position: absolute;
    inset: 0;
    border-radius: 9999px;
    border: 2px solid rgba(249, 115, 22, 0.22);
    border-top-color: var(--accent);
    animation: orbitalSpin 0.85s linear infinite;
  }
  .orbital-core {
    width: 5px;
    height: 5px;
    border-radius: 9999px;
    background: var(--accent);
    animation: orbitalPulse 1.2s ease-in-out infinite;
  }
  @keyframes orbitalSpin {
    to { transform: rotate(360deg); }
  }
  @keyframes orbitalPulse {
    0%, 100% { opacity: 0.45; transform: scale(0.8); }
    50%      { opacity: 1; transform: scale(1.15); }
  }
</style>
