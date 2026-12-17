<script lang="ts">
  // Chat.svelte — Sovereign Centered Reading Workspace with Floating Bottom Input
  // Obsidian Titanium monochrome styling for focused scientific derivation.
  import { onMount } from "svelte";
  import { DEFAULT_MODEL, stripTokens, getAgentHost, getVigyanToken, type ToolResult } from "../lib/ollama";
  import { compressContext, isCompressionEnabled } from "../lib/compression";
  import { chatStore, type ReceiptMeta } from "../lib/chatStore.svelte";
  import { artifactStore } from "../lib/artifactStore.svelte";
  import ThinkingBlock from "./ThinkingBlock.svelte";
  import MessageBubble, { type AgentStepItem, type PendingApproval } from "./MessageBubble.svelte";
  import DockedActionBar from "./DockedActionBar.svelte";

  interface Props {
    model: string;
    fontSize?: "sm" | "md" | "lg";
    installedCount?: number;
    recommendedLabel?: string;
    activeDownload?: {
      filename?: string;
      name?: string;
      status?: string;
      progress_pct: number;
      speed_mbps: number;
      eta_formatted?: string;
    } | null;
    onStartDownload?: () => void;
    onOpenModels?: () => void;
    onPauseDownload?: (dl: any) => void;
    onResumeDownload?: (dl: any) => void;
    onCancelDownload?: (dl: any) => void;
    onReceiptClick?: (meta: ReceiptMeta) => void;
    onOpenCanvas?: (msg: { id: string; content: string; receiptStatus?: string; receiptMeta?: ReceiptMeta }) => void;
  }
  let {
    model,
    fontSize = "md",
    installedCount = 1,
    recommendedLabel = "Jigyassa 2B (3.42 GB)",
    activeDownload = null,
    onStartDownload,
    onOpenModels,
    onPauseDownload,
    onResumeDownload,
    onCancelDownload,
    onReceiptClick,
    onOpenCanvas,
  }: Props = $props();

  let input = $state("");
  let isStreaming = $state(false);
  let userScrolledUp = $state(false);
  let abortController: AbortController | null = null;
  let scrollEl: HTMLElement | null = null;
  let textareaEl: HTMLTextAreaElement | null = $state(null);
  let isInputFocused = $state(false);
  let stepsByMsg = $state<Record<string, AgentStepItem[]>>({});
  let approvalsByMsg = $state<Record<string, PendingApproval[]>>({});
  let verificationByMsg = $state<Record<string, any>>({});
  const isMac = typeof navigator !== "undefined" && /Mac|iPod|iPhone|iPad/.test(navigator.platform || "");

  let scrollRafId: number | null = null;

  onMount(() => {
    scrollToBottom(true);
    let resizeObserver: ResizeObserver | null = null;
    if (typeof ResizeObserver !== "undefined" && scrollEl) {
      resizeObserver = new ResizeObserver(() => {
        if (!userScrolledUp) {
          scrollToBottom();
        }
      });
      resizeObserver.observe(scrollEl);
    }
    return () => {
      if (resizeObserver) resizeObserver.disconnect();
      if (scrollRafId) cancelAnimationFrame(scrollRafId);
    };
  });

  function autoResize() {
    if (!textareaEl) return;
    textareaEl.style.height = "auto";
    textareaEl.style.height = Math.min(textareaEl.scrollHeight, 140) + "px";
  }

  const STARTER_PROMPTS = [
    "integrate x^2 * exp(-x) from 0 to infinity",
    "derivative of x^3 * sin(x) with step-by-step proof",
    "derive step response for series RLC circuit"
  ];

  function handleStarterClick(prompt: string) {
    if (installedCount === 0) {
      if (onStartDownload) onStartDownload();
      else if (onOpenModels) onOpenModels();
      return;
    }
    send(prompt);
  }

  const fontClass: Record<"sm" | "md" | "lg", string> = {
    sm: "text-[13px]",
    md: "text-[15px]",
    lg: "text-[16px]",
  };

  function uid() {
    return Math.random().toString(36).slice(2, 10);
  }

  let touchStartY = 0;

  function scrollToBottom(force = false) {
    if (!force && userScrolledUp) return;
    if (scrollEl) {
      if (scrollRafId) cancelAnimationFrame(scrollRafId);
      scrollRafId = requestAnimationFrame(() => {
        if (scrollEl && (force || !userScrolledUp)) {
          scrollEl.scrollTop = scrollEl.scrollHeight;
        }
      });
    }
  }

  function onUserWheel(e: WheelEvent) {
    if (!scrollEl) return;
    if (e.deltaY < 0) {
      // User explicitly scrolled upward
      userScrolledUp = true;
    } else if (e.deltaY > 0) {
      const distFromBottom = scrollEl.scrollHeight - scrollEl.scrollTop - scrollEl.clientHeight;
      if (distFromBottom <= 30) {
        userScrolledUp = false;
      }
    }
  }

  function onUserTouchStart(e: TouchEvent) {
    if (e.touches && e.touches.length > 0) {
      touchStartY = e.touches[0].clientY;
    }
  }

  function onUserTouchMove(e: TouchEvent) {
    if (!scrollEl || !e.touches || e.touches.length === 0) return;
    const currentY = e.touches[0].clientY;
    if (currentY > touchStartY + 15) {
      // Swiping down (viewing older messages above)
      userScrolledUp = true;
    } else if (currentY < touchStartY - 15) {
      const distFromBottom = scrollEl.scrollHeight - scrollEl.scrollTop - scrollEl.clientHeight;
      if (distFromBottom <= 30) {
        userScrolledUp = false;
      }
    }
  }

  function onScrollEvent() {
    if (!scrollEl) return;
    const distFromBottom = scrollEl.scrollHeight - scrollEl.scrollTop - scrollEl.clientHeight;
    // Re-engage auto-scroll when near bottom
    if (distFromBottom <= 20) {
      userScrolledUp = false;
    }
  }

  let pendingAttachment = $state<import("../lib/chatStore.svelte").Attachment | null>(null);
  let isDraggingFile = $state(false);
  let fileInputEl: HTMLInputElement | undefined = $state();
  let isAttaching = $state(false);

  const ACCEPT_FORMATS =
    ".png,.jpg,.jpeg,.webp,.pdf,.txt,.md,.tex,.csv,.json,.py,.js,.ts,.rs,.c,.cpp,.yaml,.yml,.wav,.mp3,.ogg,.m4a,.flac";

  function readAsDataURL(file: File): Promise<string> {
    return new Promise((resolve, reject) => {
      const reader = new FileReader();
      reader.onload = () => resolve(String(reader.result || ""));
      reader.onerror = reject;
      reader.readAsDataURL(file);
    });
  }

  async function handleFileSelect(file: File) {
    if (!file || isAttaching) return;
    isAttaching = true;
    try {
      const name = file.name || "attachment";
      const ext = name.split(".").pop()?.toLowerCase() || "";
      const mime = file.type || "";

      if (mime.startsWith("image/") || ["png", "jpg", "jpeg", "webp"].includes(ext)) {
        const dataUrl = await readAsDataURL(file);
        pendingAttachment = { name, size: file.size, type: "image", mimeType: mime || `image/${ext}`, dataUrl };
      } else if (mime.startsWith("audio/") || ["wav", "mp3", "ogg", "m4a", "flac"].includes(ext)) {
        const dataUrl = await readAsDataURL(file);
        pendingAttachment = { name, size: file.size, type: "audio", mimeType: mime || `audio/${ext}`, dataUrl };
      } else if (ext === "pdf" || mime === "application/pdf") {
        const dataUrl = await readAsDataURL(file);
        const b64 = dataUrl.includes(",") ? dataUrl.split(",")[1] : dataUrl;
        let extractedText = "";
        try {
          const host = getAgentHost();
          const token = getVigyanToken();
          const headers: Record<string, string> = { "Content-Type": "application/json" };
          if (token) headers["X-Vigyan-Token"] = token;
          const res = await fetch(`${host}/api/ingest/file`, {
            method: "POST",
            headers,
            body: JSON.stringify({ filename: name, data: b64, type: "application/pdf" }),
          });
          if (res.ok) {
            const data = await res.json();
            extractedText = data.raw_text || data.summary || "";
          }
        } catch {}
        pendingAttachment = { name, size: file.size, type: "pdf", mimeType: "application/pdf", extractedText };
      } else {
        const extractedText = await file.text();
        pendingAttachment = { name, size: file.size, type: "document", mimeType: mime || "text/plain", extractedText };
      }
    } finally {
      isAttaching = false;
    }
  }

  function handlePaste(e: ClipboardEvent) {
    const items = e.clipboardData?.items;
    if (!items) return;
    for (const item of items) {
      if (item.kind === "file") {
        const f = item.getAsFile();
        if (f) {
          e.preventDefault();
          handleFileSelect(f);
          break;
        }
      }
    }
  }

  async function handleApproveTool(msgId: string, approvalId: string, approved: boolean) {
    const list = approvalsByMsg[msgId] || [];
    const target = list.find((a) => a.approval_id === approvalId);
    if (target) target.status = "submitting";

    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const res = await fetch(`${host}/api/agent/approve`, {
        method: "POST",
        headers,
        body: JSON.stringify({ approval_id: approvalId, approved }),
      });
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      if (target) target.status = approved ? "approved" : "denied";

      const steps = stepsByMsg[msgId] || [];
      const waitingStep = [...steps].reverse().find((s) => s.status === "waiting");
      if (waitingStep) {
        waitingStep.status = approved ? "done" : "error";
        waitingStep.detail = approved ? "Approved by user" : "Denied by user";
      }
    } catch (e: any) {
      if (target) {
        target.status = "error";
        target.error = e?.message || "Failed to submit approval";
      }
    }
  }

  async function send(text: string) {
    const trimmed = text.trim();
    const attached = pendingAttachment;
    if ((!trimmed && !attached) || isStreaming) return;
    const promptText = trimmed || (attached ? `Analyze attached ${attached.type}: ${attached.name}` : "");

    input = "";
    pendingAttachment = null;
    if (textareaEl) {
      textareaEl.style.height = "auto";
    }

    isStreaming = true;

    chatStore.messages.push({
      id: uid(),
      role: "user",
      content: promptText,
      thinking: "",
      thinkingDone: false,
      streaming: false,
      attachment: attached || undefined,
    });
    chatStore.save();

    const assistantId = uid();
    chatStore.messages.push({
      id: assistantId,
      role: "assistant",
      content: "",
      thinking: "",
      thinkingDone: false,
      streaming: true,
      toolResults: [],
    });
    stepsByMsg[assistantId] = [];
    approvalsByMsg[assistantId] = [];

    userScrolledUp = false;
    scrollToBottom(true);

    const history = chatStore.messages
      .filter((m) => m.role === "user" || (m.role === "assistant" && m.content))
      .slice(0, -1)
      .map((m) => ({
        role: m.role as "user" | "assistant" | "system",
        content: m.content,
      }));

    abortController = new AbortController();
    let pendingReceipt: any = null;

    const userMsgObj = {
      role: "user" as const,
      content: promptText,
    };

    const targetModel = model || DEFAULT_MODEL;
    const attachmentPayload = attached
      ? {
          type: attached.type,
          name: attached.name,
          mimeType: attached.mimeType,
          data: attached.dataUrl || "",
          dataUrl: attached.dataUrl,
          extractedText: attached.extractedText,
        }
      : undefined;

    let payloadMessages = [...history, userMsgObj];
    if (isCompressionEnabled() && payloadMessages.length > 6) {
      const { compressed } = compressContext(payloadMessages, 4);
      payloadMessages = compressed as any;
    }

    let userCtx = 4096;
    try {
      userCtx = parseInt(localStorage.getItem("vigyan_context_budget") || "4096", 10);
    } catch {}

    const handleSseEvent = (eventName: string, parsed: any) => {
      const idx = chatStore.messages.findIndex((m) => m.id === assistantId);
      if (idx === -1) return;

      if (eventName === "think") {
        chatStore.messages[idx].thinking += typeof parsed === "string" ? parsed : JSON.stringify(parsed);
        scrollToBottom();
      } else if (eventName === "tier_downgrade") {
        if (parsed?.reason) {
          chatStore.messages[idx].thinking += `[Model Router]: ${parsed.reason}\n`;
        }
      } else if (eventName === "ram_governor_trip") {
        if (parsed?.ram_percent) {
          chatStore.messages[idx].thinking += `[RAM Governor]: Memory threshold reached (${parsed.ram_percent}%). Model evicted to prevent OOM.\n`;
        }
      } else if (eventName === "step_start") {
        const stepNum = parsed?.step ?? (stepsByMsg[assistantId]?.length || 0) + 1;
        stepsByMsg[assistantId] = [
          ...(stepsByMsg[assistantId] || []),
          {
            id: uid(),
            kind: "step",
            step: stepNum,
            title: parsed?.label || `Step ${stepNum}${parsed?.max_steps ? ` / ${parsed.max_steps}` : ""}`,
            detail: parsed?.status || "Reasoning",
            status: "running",
            timestamp: Date.now(),
          },
        ];
        scrollToBottom();
      } else if (eventName === "tool_call") {
        const toolName = parsed?.name || parsed?.tool || "tool";
        stepsByMsg[assistantId] = [
          ...(stepsByMsg[assistantId] || []),
          {
            id: uid(),
            kind: "tool_call",
            step: parsed?.step,
            title: `Tool · ${toolName}`,
            detail: parsed?.args ? JSON.stringify(parsed.args).slice(0, 120) : "",
            status: "running",
            timestamp: Date.now(),
          },
        ];
        scrollToBottom();
      } else if (eventName === "approval_required") {
        const ap: PendingApproval = {
          approval_id: parsed?.approval_id || uid(),
          tool: parsed?.tool || parsed?.name || "mutating_action",
          args: parsed?.args || {},
          summary: parsed?.summary || "Agent requested permission to execute a Tier-2 action.",
          status: "pending",
        };
        approvalsByMsg[assistantId] = [...(approvalsByMsg[assistantId] || []), ap];
        stepsByMsg[assistantId] = [
          ...(stepsByMsg[assistantId] || []),
          {
            id: uid(),
            kind: "tool_call",
            title: `Awaiting Approval · ${ap.tool}`,
            detail: ap.summary,
            status: "waiting",
            timestamp: Date.now(),
          },
        ];
        scrollToBottom();
      } else if (eventName === "tool_result") {
        if (parsed && (parsed.render_type || parsed.data || parsed.expression || parsed.latex)) {
          if (!chatStore.messages[idx].toolResults) chatStore.messages[idx].toolResults = [];
          chatStore.messages[idx].toolResults!.push(parsed as ToolResult);
        }
        const tName = parsed?.tool || parsed?.name || "tool";
        const isErr = parsed?.ok === false || Boolean(parsed?.error);
        const steps = [...(stepsByMsg[assistantId] || [])];
        const lastRunning = [...steps].reverse().find((s) => s.kind === "tool_call" && s.status === "running");
        if (lastRunning) {
          lastRunning.status = isErr ? "error" : "done";
          lastRunning.detail = parsed?.error || (typeof parsed?.result === "string" ? parsed.result.slice(0, 120) : lastRunning.detail);
          stepsByMsg[assistantId] = steps;
        } else {
          stepsByMsg[assistantId] = [
            ...steps,
            {
              id: uid(),
              kind: "tool_result",
              title: `Result · ${tName}`,
              detail: parsed?.error || (typeof parsed?.result === "string" ? parsed.result.slice(0, 120) : "Completed"),
              status: isErr ? "error" : "done",
              timestamp: Date.now(),
            },
          ];
        }
        scrollToBottom();
      } else if (eventName === "verify") {
        verificationByMsg[assistantId] = parsed;
        stepsByMsg[assistantId] = [
          ...(stepsByMsg[assistantId] || []),
          {
            id: uid(),
            kind: "verify",
            title: "Verification Gate",
            detail: parsed?.groundedness !== undefined
              ? `Groundedness ${(parsed.groundedness * 100).toFixed(0)}%${parsed?.sympy_residual ? ` · Residual ${parsed.sympy_residual}` : ""}`
              : parsed?.status || "Verified",
            status: "done",
            timestamp: Date.now(),
          },
        ];
        scrollToBottom();
      } else if (eventName === "artifact") {
        const artId = parsed?.id || `art-${assistantId}-${uid()}`;
        const artType = parsed?.type || "derivation";
        artifactStore.openArtifact({
          id: artId,
          title: parsed?.title || "Generated Artifact",
          type: artType,
          content: parsed?.content || "",
          code: parsed?.code,
          latexSource: parsed?.latexSource || parsed?.latex,
          sympyResidual: parsed?.sympyResidual || parsed?.residual,
          verified: Boolean(parsed?.verified),
          createdAt: Date.now(),
        });
        stepsByMsg[assistantId] = [
          ...(stepsByMsg[assistantId] || []),
          {
            id: uid(),
            kind: "artifact",
            title: `Artifact · ${parsed?.title || artType}`,
            detail: `Opened in Studio (${artType})`,
            status: "done",
            timestamp: Date.now(),
          },
        ];
        scrollToBottom();
      } else if (eventName === "sympy") {
        const txt = typeof parsed === "string" ? parsed : JSON.stringify(parsed);
        chatStore.messages[idx].sympyGrounding = txt;
        if (!chatStore.messages[idx].thinking.includes("Symbolically Verified")) {
          chatStore.messages[idx].thinking = `[Symbolically Verified]: ${txt}\n` + chatStore.messages[idx].thinking;
        }
        scrollToBottom();
      } else if (eventName === "receipt_ready") {
        pendingReceipt = parsed;
        const status = (pendingReceipt?.status as import("../lib/chatStore.svelte").ReceiptStatus) ||
          (pendingReceipt?.verification?.status === "PASSED"
            ? "verified"
            : pendingReceipt?.verification?.status === "UNABLE_TO_CHECK"
            ? "unable_to_check"
            : "unverified");
        chatStore.messages[idx].receiptStatus = status;
        chatStore.messages[idx].receiptMeta = {
          hash: pendingReceipt?.id,
          sympyVersion: pendingReceipt?.toolchain?.sympy || pendingReceipt?.sympy_version || pendingReceipt?.engine || pendingReceipt?.cas_engine,
          filePath: pendingReceipt?.file || pendingReceipt?.file_path || pendingReceipt?.filePath,
          modelName: pendingReceipt?.planner?.model || pendingReceipt?.model_name || pendingReceipt?.model,
          timestamp: pendingReceipt?.created_at || pendingReceipt?.timestamp,
          expression: pendingReceipt?.derivation?.[0]?.expression || pendingReceipt?.expression || pendingReceipt?.question,
          question: pendingReceipt?.question || pendingReceipt?.expression,
          exactAnalytical: pendingReceipt?.derivation?.[0]?.exact_analytical || pendingReceipt?.exact_analytical || pendingReceipt?.exact_result,
          status,
          casReason: pendingReceipt?.cas_reason || pendingReceipt?.verification?.symbolic,
          residual: pendingReceipt?.residual || pendingReceipt?.verification?.residual_error,
        };
        scrollToBottom();
      } else if (eventName === "token") {
        if (!chatStore.messages[idx].thinkingDone) chatStore.messages[idx].thinkingDone = true;
        let tokenText = typeof parsed === "string" ? parsed : JSON.stringify(parsed);
        tokenText = tokenText.replace(/<\/?(?:code|pre|solution|sstream|latex|math)>/gi, "");
        if (tokenText) {
          chatStore.messages[idx].content += stripTokens(tokenText);
          scrollToBottom();
        }
      } else if (eventName === "done") {
        chatStore.messages[idx].thinkingDone = true;
        chatStore.messages[idx].streaming = false;
        if (!chatStore.messages[idx].receiptStatus) {
          chatStore.messages[idx].receiptStatus = "unverified";
        }
        // Mark any still-running steps as done
        if (stepsByMsg[assistantId]) {
          stepsByMsg[assistantId] = stepsByMsg[assistantId].map((s) =>
            s.status === "running" ? { ...s, status: "done" } : s
          );
        }
        chatStore.save();
        isStreaming = false;
      }
    };

    try {
      const host = getAgentHost();
      const token = getVigyanToken();
      const headers: Record<string, string> = { "Content-Type": "application/json" };
      if (token) headers["X-Vigyan-Token"] = token;

      const chatBody: any = {
        query: promptText,
        messages: payloadMessages,
        model: targetModel,
        num_ctx: userCtx,
      };
      if (attachmentPayload) chatBody.attachment = attachmentPayload;

      const resp = await fetch(`${host}/api/chat`, {
        method: "POST",
        headers,
        body: JSON.stringify(chatBody),
        signal: abortController.signal,
      });

      if (resp.ok && resp.body) {
        const reader = resp.body.getReader();
        const decoder = new TextDecoder();
        let buffer = "";
        let isStreamDone = false;

        try {
          while (true) {
            const { done, value } = await reader.read();
            if (done) break;
            buffer += decoder.decode(value, { stream: true });

            const blocks = buffer.split("\n\n");
            buffer = blocks.pop() ?? "";

            for (const block of blocks) {
              if (!block.trim()) continue;
              let eventName = "message";
              let dataStr = "";
              for (const line of block.split("\n")) {
                if (line.startsWith("event: ")) eventName = line.slice(7).trim();
                else if (line.startsWith("data: ")) dataStr = line.slice(6);
              }
              if (!dataStr) continue;

              try {
                const parsed = JSON.parse(dataStr);
                handleSseEvent(eventName, parsed);
                if (eventName === "done") {
                  isStreamDone = true;
                  break;
                }
              } catch {
                if (eventName === "token") {
                  handleSseEvent("token", dataStr);
                }
              }
            }
            if (isStreamDone) break;
          }
        } finally {
          reader.releaseLock();
        }
        if (!isStreamDone) handleSseEvent("done", {});
      } else {
        const idx = chatStore.messages.findIndex((m) => m.id === assistantId);
        if (idx !== -1) {
          chatStore.messages[idx].thinkingDone = true;
          chatStore.messages[idx].streaming = false;
          chatStore.messages[idx].content = "Unable to reach local intelligence engine. Please check that a model is installed in Models (Cmd+M) or try again.";
        }
      }
    } catch (err: unknown) {
      if (!(err instanceof Error && err.name === "AbortError")) {
        const idx = chatStore.messages.findIndex((m) => m.id === assistantId);
        if (idx !== -1) {
          chatStore.messages[idx].thinkingDone = true;
          chatStore.messages[idx].streaming = false;
          chatStore.messages[idx].content = "Unable to reach local intelligence engine. Please check that a model is installed in Models (Cmd+M) or try again.";
        }
      }
    }

    isStreaming = false;
    chatStore.save();
    try {
      const budget = parseInt(localStorage.getItem("vigyan_context_budget") || "2048", 10);
      chatStore.autoCompressIfNeeded(budget);
    } catch {}
    scrollToBottom();
  }

  function handleKeydown(e: KeyboardEvent) {
    if (e.isComposing) return;
    if (e.key === "Enter" && (!e.shiftKey || e.metaKey || e.ctrlKey)) {
      e.preventDefault();
      send(input);
    }
  }

  function stop() {
    abortController?.abort();
    isStreaming = false;
    const len = chatStore.messages.length;
    const last = len > 0 ? chatStore.messages[len - 1] : null;
    if (last && last.role === "assistant") {
      last.streaming = false;
      last.thinkingDone = true;
      if (!last.content) last.content = "Generation halted.";
      chatStore.save();
    }
  }
</script>

<div
  class="flex flex-col h-full bg-[var(--bg)] text-[var(--text)] {fontClass[fontSize]} relative {isDraggingFile ? 'ring-2 ring-inset ring-[var(--accent)]/60' : ''}"
  ondragover={(e) => {
    e.preventDefault();
    isDraggingFile = true;
  }}
  ondragleave={(e) => {
    if (e.currentTarget === e.target) isDraggingFile = false;
  }}
  ondrop={(e) => {
    e.preventDefault();
    isDraggingFile = false;
    const f = e.dataTransfer?.files?.[0];
    if (f) handleFileSelect(f);
  }}
  role="region"
  aria-label="Chat workspace"
>

  <!-- Centered Message Canvas (768px reading container) -->
  <div
    bind:this={scrollEl}
    role="region"
    aria-label="Conversation stream"
    class="flex-1 overflow-y-auto overscroll-contain px-4 py-6"
    onscroll={onScrollEvent}
    onwheel={onUserWheel}
    ontouchstart={onUserTouchStart}
    ontouchmove={onUserTouchMove}
  >
    <div class="max-w-[880px] mx-auto w-full flex flex-col gap-3.5">

      {#if chatStore.messages.length === 0}
        <!-- Pure Minimalist Empty State -->
        <div class="flex flex-col items-center justify-center min-h-[50vh] text-center gap-5 animate-fade-up select-none">
          <div class="flex flex-col items-center gap-1.5">
            <h1 class="text-2xl font-semibold tracking-tight text-[var(--text)]">Vigyan Pro</h1>
          </div>

          <!-- Clean Text Suggestions -->
          <div class="flex flex-col items-center gap-2 mt-1 max-w-lg w-full px-4">
            {#each STARTER_PROMPTS as prompt}
              <button
                type="button"
                onclick={() => handleStarterClick(prompt)}
                class="w-full text-left px-4 py-2.5 rounded-[var(--r)] bg-[var(--surface)] hover:bg-[var(--surface-card)] border border-[var(--line-2)] hover:border-[var(--line)] text-[13.5px] font-mono text-[var(--text-2)] hover:text-[var(--text)] transition-all cursor-pointer flex items-center justify-between group shadow-xs"
              >
                <span>&gt; {prompt}</span>
                <span class="text-xs text-[var(--accent)] opacity-0 group-hover:opacity-100 transition-opacity">↵</span>
              </button>
            {/each}
          </div>
        </div>
      {:else}
        <!-- Message Thread -->
        {#each chatStore.messages as msg, i (msg.id)}
          {#if msg.role === "user"}
            <MessageBubble
              id={msg.id}
              role="user"
              content={msg.content}
              attachment={msg.attachment}
              onDelete={(id) => chatStore.deleteMessage(id)}
            />
          {:else}
            <div class="flex flex-col gap-2">
              {#if msg.thinking || (msg.streaming && !msg.thinkingDone)}
                <ThinkingBlock
                  text={msg.thinking}
                  streaming={msg.streaming && !msg.thinkingDone}
                  done={msg.thinkingDone}
                />
              {/if}
              {#if msg.content || (msg.toolResults && msg.toolResults.length > 0) || (stepsByMsg[msg.id]?.length ?? 0) > 0 || (approvalsByMsg[msg.id]?.length ?? 0) > 0 || (msg.thinkingDone && msg.streaming) || msg.digest}
                <MessageBubble
                  id={msg.id}
                  role="assistant"
                  content={msg.content}
                  streaming={msg.streaming}
                  toolResults={msg.toolResults}
                  agentSteps={stepsByMsg[msg.id] || []}
                  pendingApprovals={approvalsByMsg[msg.id] || []}
                  verificationInfo={verificationByMsg[msg.id] || null}
                  digest={msg.digest}
                  receiptStatus={msg.receiptStatus}
                  receiptMeta={msg.receiptMeta}
                  onApproveTool={(approvalId, approved) => handleApproveTool(msg.id, approvalId, approved)}
                  onReceiptClick={(meta) => onReceiptClick?.(meta)}
                  onOpenCanvas={() => onOpenCanvas?.({
                    id: msg.id,
                    content: msg.content,
                    receiptStatus: msg.receiptStatus,
                    receiptMeta: msg.receiptMeta,
                  })}
                  onDelete={(id) => chatStore.deleteMessage(id)}
                />
              {/if}
            </div>
          {/if}
        {/each}
      {/if}

    </div>
  </div>

  <!-- Floating Bottom Input Dock -->
  <div
    class="px-5 pb-5 pt-2 flex-shrink-0 z-20 relative"
    role="region"
    aria-label="Chat input dock"
  >
    <div class="max-w-[800px] mx-auto w-full flex flex-col items-center">
      <!-- Non-Blocking Docked Action Card -->
      <DockedActionBar />

      {#if installedCount === 0}
        {#if activeDownload && (activeDownload.status === "downloading" || activeDownload.status === "starting" || activeDownload.status === "paused")}
          <!-- In-Dock Download Progress Deck -->
          <div class="w-full bg-[var(--surface)] border border-[var(--line)] rounded-[var(--r)] p-4 shadow-md space-y-3">
            <div class="flex items-center justify-between text-[13px] font-mono">
              <span class="flex items-center gap-2 {activeDownload.status === 'paused' ? 'text-amber-400' : 'text-[var(--accent)]'} font-medium truncate max-w-[260px]">
                {#if activeDownload.status === 'paused'}
                  <span>⏸ Paused · {activeDownload.name || 'Model'}</span>
                {:else}
                  <span class="w-2.5 h-2.5 rounded-full border-2 border-[var(--accent)] border-t-transparent animate-spin flex-shrink-0"></span>
                  <span class="truncate">Downloading {activeDownload.name || 'Model'}…</span>
                {/if}
              </span>
              <div class="flex items-center gap-2.5 flex-shrink-0 tabular-nums">
                <span class="text-[var(--text)] font-semibold">
                  {activeDownload.progress_pct.toFixed(1)}%
                </span>
                <span class="text-[var(--text-3)] text-xs">
                  {activeDownload.status === 'paused' ? '0.0 MB/s' : `${activeDownload.speed_mbps.toFixed(1)} MB/s`}
                </span>
                {#if activeDownload.eta_formatted && activeDownload.status !== 'paused'}
                  <span class="text-[var(--text-3)] text-xs hidden sm:inline">· {activeDownload.eta_formatted}</span>
                {/if}
                {#if onPauseDownload && (activeDownload.status === 'downloading' || activeDownload.status === 'starting')}
                  <button
                    onclick={() => onPauseDownload && onPauseDownload(activeDownload)}
                    class="px-2.5 py-1 rounded text-xs font-mono bg-[var(--surface-card)] hover:bg-[var(--line)] text-[var(--text-2)] hover:text-[var(--text)] cursor-pointer"
                    title="Pause download"
                  >
                    Pause
                  </button>
                {:else if onResumeDownload && activeDownload.status === 'paused'}
                  <button
                    onclick={() => onResumeDownload && onResumeDownload(activeDownload)}
                    class="px-2.5 py-1 rounded text-xs font-mono bg-[var(--accent)]/15 hover:bg-[var(--accent)]/25 text-[var(--accent)] border border-[var(--accent)]/30 cursor-pointer"
                    title="Resume download"
                  >
                    Resume
                  </button>
                {/if}
                {#if onCancelDownload}
                  <button
                    onclick={() => onCancelDownload && onCancelDownload(activeDownload)}
                    class="px-2 py-1 rounded text-xs font-mono bg-rose-500/10 hover:bg-rose-500/20 text-rose-400 hover:text-rose-300 cursor-pointer"
                    title="Cancel download"
                  >
                    ✕
                  </button>
                {/if}
              </div>
            </div>
            <div class="w-full h-2 bg-[var(--line-2)] rounded-full overflow-hidden border border-[var(--line-2)]">
              <div
                class="h-full transition-all duration-300 {activeDownload.status === 'paused' ? 'bg-amber-500' : 'progress-shimmer'}"
                style="width: {Math.max(2, Math.min(100, activeDownload.progress_pct))}%;"
              ></div>
            </div>
            {#if onOpenModels}
              <div class="flex items-center justify-end text-xs font-mono">
                <button onclick={onOpenModels} class="text-[var(--accent)] hover:underline cursor-pointer">
                  Open Models ›
                </button>
              </div>
            {/if}
          </div>
        {:else}
          <!-- In-Dock Actionable Locked Bar -->
          <div class="w-full bg-[var(--surface)] border border-[var(--line)] rounded-[var(--r)] px-5 py-4 shadow-md flex items-center justify-between gap-4">
            <div class="flex items-center gap-3 min-w-0">
              <span class="w-2.5 h-2.5 rounded-full bg-amber-400 animate-pulse flex-shrink-0"></span>
              <span class="text-[13.5px] text-[var(--text-2)] font-mono truncate">
                No model installed yet. Download a model to begin.
              </span>
            </div>
            <div class="flex items-center gap-2.5 flex-shrink-0">
              <button
                onclick={onStartDownload}
                class="px-4 py-2 rounded-[var(--r)] text-[13px] font-mono font-medium bg-[var(--accent)] hover:opacity-90 text-white shadow-xs transition-all cursor-pointer flex items-center gap-1.5"
              >
                <span>Download {recommendedLabel}</span>
              </button>
              {#if onOpenModels}
                <button
                  onclick={onOpenModels}
                  class="px-3 py-2 rounded-[var(--r)] text-[13px] font-mono text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] transition-all cursor-pointer"
                >
                  Browse
                </button>
              {/if}
            </div>
          </div>
        {/if}
      {:else}
        <!-- Compact Floating Progress Pill above Input if downloading in background -->
        {#if activeDownload && (activeDownload.status === "downloading" || activeDownload.status === "starting" || activeDownload.status === "paused")}
          <div class="w-full mb-2.5 bg-[var(--surface)]/95 backdrop-blur-md border border-[var(--line)] rounded-[var(--r)] px-4 py-2.5 flex flex-col gap-2 text-[13px] font-mono shadow-md">
            <div class="flex items-center justify-between gap-3">
              <div class="flex items-center gap-2.5 min-w-0">
                <span class="w-2 h-2 rounded-full {activeDownload.status === 'paused' ? 'bg-amber-400' : 'bg-[var(--accent)] animate-pulse'} flex-shrink-0"></span>
                <span class="text-[var(--text)] truncate">
                  {activeDownload.status === 'paused' ? 'Paused' : 'Downloading'} {activeDownload.name || 'Model'}
                </span>
              </div>
              <div class="flex items-center gap-2.5 flex-shrink-0 tabular-nums">
                <span class="text-[var(--accent)] font-semibold">
                  {activeDownload.progress_pct.toFixed(1)}%
                </span>
                {#if activeDownload.speed_mbps && activeDownload.status !== 'paused'}
                  <span class="text-[var(--text-3)] text-xs hidden sm:inline">{activeDownload.speed_mbps.toFixed(1)} MB/s</span>
                {/if}
                {#if activeDownload.eta_formatted && activeDownload.status !== 'paused'}
                  <span class="text-[var(--text-3)] text-xs hidden sm:inline">· {activeDownload.eta_formatted}</span>
                {/if}
                {#if onPauseDownload && (activeDownload.status === 'downloading' || activeDownload.status === 'starting')}
                  <button onclick={() => onPauseDownload && onPauseDownload(activeDownload)} class="px-2 py-0.5 rounded text-xs bg-[var(--surface-card)] hover:bg-[var(--line)] text-[var(--text-2)] cursor-pointer">
                    ⏸
                  </button>
                {:else if onResumeDownload && activeDownload.status === 'paused'}
                  <button onclick={() => onResumeDownload && onResumeDownload(activeDownload)} class="px-2 py-0.5 rounded text-xs bg-[var(--accent)]/15 hover:bg-[var(--accent)]/25 text-[var(--accent)] cursor-pointer">
                    ▶
                  </button>
                {/if}
                {#if onCancelDownload}
                  <button onclick={() => onCancelDownload && onCancelDownload(activeDownload)} class="px-2 py-0.5 rounded text-xs text-rose-400 hover:text-rose-300 cursor-pointer">
                    ✕
                  </button>
                {/if}
              </div>
            </div>
            <div class="w-full h-1.5 bg-[var(--line-2)] rounded-full overflow-hidden">
              <div
                class="h-full transition-all duration-300 {activeDownload.status === 'paused' ? 'bg-amber-500' : 'progress-shimmer'}"
                style="width: {Math.max(2, Math.min(100, activeDownload.progress_pct))}%;"
              ></div>
            </div>
          </div>
        {/if}

        {#if userScrolledUp && isStreaming}
          <div class="w-full flex justify-center mb-2.5">
            <button
              onclick={() => { userScrolledUp = false; scrollToBottom(true); }}
              class="px-4 py-1.5 rounded-full bg-[var(--text)] text-[var(--bg)] text-[13px] font-mono font-medium shadow-2xl flex items-center gap-1.5 hover:opacity-90 transition-all cursor-pointer animate-bounce z-30"
              title="Jump to latest generation"
            >
              <span>↓ Live output streaming • Jump to bottom</span>
            </button>
          </div>
        {/if}

        <!-- Linear-Grade Expandable Modal Command Bar -->
        <div class="w-full bg-[var(--surface)] border border-[var(--line)] rounded-[var(--r)] shadow-xs focus-within:border-[var(--accent)]/50 focus-within:shadow-md transition-all modal-bar-expand">
          {#if pendingAttachment}
            <div class="px-4 pt-2.5 flex items-center justify-between gap-2">
              <div class="inline-flex items-center gap-2 px-2.5 py-1 rounded-[4px] bg-[var(--surface-card)] border border-[var(--line)] text-xs font-mono text-[var(--text-2)] max-w-full">
                <span class="text-[var(--accent)] uppercase">{pendingAttachment.type}</span>
                <span class="truncate max-w-[260px] text-[var(--text)]">{pendingAttachment.name}</span>
                <button
                  type="button"
                  onclick={() => (pendingAttachment = null)}
                  class="text-[var(--text-3)] hover:text-[var(--text)] cursor-pointer ml-1"
                  title="Remove attachment"
                >
                  ✕
                </button>
              </div>
            </div>
          {/if}

          <input
            bind:this={fileInputEl}
            type="file"
            accept={ACCEPT_FORMATS}
            class="hidden"
            onchange={(e) => {
              const inputEl = e.currentTarget as HTMLInputElement;
              const f = inputEl.files?.[0];
              if (f) handleFileSelect(f);
              inputEl.value = "";
            }}
          />

          <!-- Textarea Input Area -->
          <div class="flex items-start gap-3 px-4 pt-3 pb-2.5">
            <button
              type="button"
              onclick={() => fileInputEl?.click()}
              disabled={isStreaming || isAttaching}
              class="flex-shrink-0 w-7 h-7 rounded-[4px] text-[var(--text-3)] hover:text-[var(--text)] hover:bg-[var(--line-2)] flex items-center justify-center transition-colors cursor-pointer disabled:opacity-30 mt-0.5"
              title="Attach image, PDF, document, or audio"
              aria-label="Attach file"
            >
              <svg viewBox="0 0 20 20" fill="currentColor" class="w-4 h-4">
                <path fill-rule="evenodd" d="M15.621 4.379a3 3 0 00-4.242 0l-7 7a3 3 0 004.241 4.243h.001l.497-.5a.75.75 0 011.064 1.057l-.498.501-.002.002a4.5 4.5 0 01-6.364-6.364l7-7a4.5 4.5 0 016.368 6.36l-3.455 3.553A2.625 2.625 0 119.52 9.52l3.45-3.451a.75.75 0 111.061 1.06l-3.45 3.451a1.125 1.125 0 001.587 1.595l3.454-3.553a3 3 0 000-4.242z" clip-rule="evenodd"/>
              </svg>
            </button>
            <textarea
              bind:this={textareaEl}
              bind:value={input}
              onfocus={() => (isInputFocused = true)}
              onblur={() => (isInputFocused = Boolean(input.trim()))}
              oninput={autoResize}
              onkeydown={handleKeydown}
              onpaste={handlePaste}
              placeholder="Ask a scientific question, attach files, or type / for tools…"
              rows={isInputFocused || input.trim() ? 3 : 2}
              disabled={isStreaming}
              class="flex-1 bg-transparent text-[var(--text)] placeholder-[var(--text-3)] outline-none resize-none leading-relaxed disabled:opacity-50 max-h-44 overflow-y-auto text-[14.5px] font-mono"
            ></textarea>

            {#if isStreaming}
              <button
                type="button"
                onclick={stop}
                class="flex-shrink-0 w-8 h-8 rounded-[5px] bg-white/10 hover:bg-white/20 text-[var(--text)] flex items-center justify-center transition-all cursor-pointer"
                title="Halt derivation (Escape)"
              >
                <span class="w-3 h-3 bg-white rounded-xs block"></span>
              </button>
            {:else}
              <button
                type="button"
                onclick={() => send(input)}
                disabled={!input.trim() && !pendingAttachment}
                class="flex-shrink-0 w-8 h-8 rounded-[5px] bg-[var(--accent)] text-white flex items-center justify-center disabled:opacity-20 hover:opacity-90 active:scale-95 transition-all cursor-pointer font-bold shadow-xs"
                title="Send derivation (Enter)"
              >
                <svg viewBox="0 0 20 20" fill="currentColor" class="w-4 h-4 translate-y-[-0.5px]">
                  <path fill-rule="evenodd" d="M10 17a.75.75 0 01-.75-.75V5.612L5.29 9.77a.75.75 0 01-1.08-1.04l5.25-5.5a.75.75 0 011.08 0l5.25 5.5a.75.75 0 11-1.08 1.04l-3.96-4.158V16.25A.75.75 0 0110 17z" clip-rule="evenodd"/>
                </svg>
              </button>
            {/if}
          </div>

          <!-- Bottom Action Row: Tools + Keyboard Hints -->
          <div class="flex items-center justify-between px-4 py-2 border-t border-[var(--line-2)] text-[12px] font-mono text-[var(--text-3)] select-none">
            <div class="flex items-center gap-2 overflow-x-auto py-0.5">
              {#if isInputFocused || input.includes('/')}
                {#each [
                  { label: "∫ /int", snippet: "integrate " },
                  { label: "d/dx /diff", snippet: "derivative of " },
                  { label: "lim /lim", snippet: "limit as x approaches 0 of " },
                  { label: "⚗ /solve", snippet: "solve " },
                  { label: "📈 /plot", snippet: "plot " },
                  { label: "⚛ /physics", snippet: "derive step response for " }
                ] as tool}
                  <button
                    type="button"
                    onclick={() => {
                      input = tool.snippet + input.replace(/^\//, '');
                      isInputFocused = true;
                      if (textareaEl) {
                        textareaEl.focus();
                        autoResize();
                      }
                    }}
                    class="px-2.5 py-1 rounded-[4px] bg-white/[0.04] hover:bg-white/[0.08] hover:text-[var(--text)] border border-[var(--line-2)] transition-all cursor-pointer whitespace-nowrap active:scale-95"
                    title="Insert {tool.label}"
                  >
                    {tool.label}
                  </button>
                {/each}
              {:else}
                <span class="text-[11.5px] text-[var(--text-3)]">Type <code class="text-[var(--accent)]">/</code> for tools</span>
              {/if}
            </div>

            <div class="flex items-center gap-2 flex-shrink-0 pl-2">
              <span class="border border-[var(--line-2)] px-2 py-0.5 rounded text-[11px]">↵ send · ⇧↵ newline</span>
            </div>
          </div>
        </div>
      {/if}
    </div>
  </div>

</div>
