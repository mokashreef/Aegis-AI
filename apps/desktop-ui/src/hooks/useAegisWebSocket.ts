import { useEffect, useRef, useState, useCallback } from "react";
import {
  AgentState,
  AgentStatus,
  ChatMessage,
  ConfirmationRequest,
  ReminderItem,
  ToolActivity,
} from "../types";

export type ConnectionState = "connecting" | "connected" | "disconnected";

let idCounter = 0;
const nextId = (prefix: string) => `${prefix}-${Date.now()}-${++idCounter}`;

/**
 * WebSocket channel to the local core (v2 contract).
 *
 * Inbound:  status / stream_start / token / stream_end / tool_start /
 *           tool_result / confirmation_required / cancelled / error
 *           (+ legacy reminder_alert / wake_word_triggered)
 * Outbound: user_message {content, user_confirmed?} / cancel / ping
 *
 * Unknown or missing events degrade gracefully: the UI derives its state
 * from stream/tool activity when the core sends no explicit status.
 */
export function useAegisWebSocket(
  sessionId: string,
  onStreamEnd?: (fullText: string) => void,
  onReminderAlert?: (reminder: ReminderItem) => void,
  onWakeWordTriggered?: (keyword: string) => void
) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeTools, setActiveTools] = useState<ToolActivity[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [connectionState, setConnectionState] = useState<ConnectionState>("connecting");
  const [agentStatus, setAgentStatus] = useState<AgentStatus>({ state: "idle" });
  const [pendingConfirmation, setPendingConfirmation] = useState<ConfirmationRequest | null>(null);
  const [lastLatencyMs, setLastLatencyMs] = useState<number | null>(null);
  const [lastUiAction, setLastUiAction] = useState<{action: string; at: number} | null>(null);
  const lastErrorRef = useRef("");

  const socketRef = useRef<WebSocket | null>(null);
  const pendingRef = useRef<string[]>([]);
  const everConnectedRef = useRef(false);
  const streamingIdRef = useRef<string | null>(null);
  const streamTextRef = useRef("");
  const lastUserMessageRef = useRef<string>("");
  const busyRef = useRef(false);

  const onStreamEndRef = useRef(onStreamEnd);
  onStreamEndRef.current = onStreamEnd;
  const onReminderAlertRef = useRef(onReminderAlert);
  onReminderAlertRef.current = onReminderAlert;
  const onWakeWordTriggeredRef = useRef(onWakeWordTriggered);
  onWakeWordTriggeredRef.current = onWakeWordTriggered;

  const isConnected = connectionState === "connected";
  /** Busy = a reply/tool run is in flight and can be cancelled. */
  const isBusy =
    isStreaming ||
    agentStatus.state === "thinking" ||
    agentStatus.state === "executing" ||
    activeTools.some((t) => t.status === "pending");
  busyRef.current = isBusy;

  const finishStreamingBubble = useCallback(
    (patch: Partial<ChatMessage>) => {
      const id = streamingIdRef.current;
      streamingIdRef.current = null;
      setIsStreaming(false);
      if (!id) return;
      setMessages((prev) =>
        prev.map((m) => (m.id === id ? { ...m, streaming: false, ...patch } : m))
      );
    },
    []
  );

  useEffect(() => {
    // The frozen core takes seconds to boot (PyInstaller unpack), so the
    // first connection attempt usually fails. Reconnect with backoff
    // forever instead of dying silently on the first close.
    let disposed = false;
    let reconnectTimer: number | undefined;
    let pingTimer: number | undefined;
    let backoffMs = 1000;

    const connect = () => {
      if (disposed) return;
      setConnectionState(everConnectedRef.current ? "disconnected" : "connecting");
      const ws = new WebSocket(`ws://127.0.0.1:8420/ws/chat/${sessionId}`);
      socketRef.current = ws;

      ws.onopen = () => {
        backoffMs = 1000;
        everConnectedRef.current = true;
        setConnectionState("connected");
        const queued = pendingRef.current.splice(0);
        queued.forEach((payload) => ws.send(payload));
        pingTimer = window.setInterval(() => {
          if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "ping" }));
        }, 25000);
      };

      ws.onclose = () => {
        if (pingTimer !== undefined) window.clearInterval(pingTimer);
        // A dropped socket mid-reply must not leave a forever-spinning UI.
        if (streamingIdRef.current) {
          finishStreamingBubble({});
          setAgentStatus({ state: "idle" });
        }
        if (!disposed) {
          setConnectionState(everConnectedRef.current ? "disconnected" : "connecting");
          reconnectTimer = window.setTimeout(connect, backoffMs);
          backoffMs = Math.min(backoffMs * 2, 5000);
        }
      };

      ws.onerror = () => {
        ws.close();
      };

      ws.onmessage = (event) => {
        let data: Record<string, unknown>;
        try {
          data = JSON.parse(event.data);
        } catch (err) {
          console.error("Failed to parse websocket message:", err);
          return;
        }

        switch (data.type) {
          case "status": {
            const state = data.state as AgentState;
            if (["idle", "listening", "thinking", "executing", "speaking"].includes(state)) {
              setAgentStatus({
                state,
                labelAr: typeof data.label_ar === "string" ? data.label_ar : undefined,
                labelEn: typeof data.label_en === "string" ? data.label_en : undefined,
              });
            }
            break;
          }
          case "stream_start": {
            const id = nextId("assistant");
            streamingIdRef.current = id;
            streamTextRef.current = "";
            setIsStreaming(true);
            setAgentStatus((s) => (s.state === "idle" ? { state: "thinking" } : s));
            setMessages((prev) => [
              ...prev,
              {
                id,
                role: "assistant",
                content: "",
                timestamp: new Date().toLocaleTimeString(),
                streaming: true,
              },
            ]);
            break;
          }
          case "token": {
            const delta = typeof data.delta === "string" ? data.delta : "";
            if (!delta) break;
            streamTextRef.current += delta;
            const id = streamingIdRef.current;
            if (!id) {
              // Token without stream_start (older core): open a bubble now.
              const newId = nextId("assistant");
              streamingIdRef.current = newId;
              setIsStreaming(true);
              setMessages((prev) => [
                ...prev,
                {
                  id: newId,
                  role: "assistant",
                  content: delta,
                  timestamp: new Date().toLocaleTimeString(),
                  streaming: true,
                  provider: typeof data.provider === "string" ? data.provider : undefined,
                  model: typeof data.model === "string" ? data.model : undefined,
                },
              ]);
              break;
            }
            setMessages((prev) =>
              prev.map((m) =>
                m.id === id
                  ? {
                      ...m,
                      content: m.content + delta,
                      provider:
                        typeof data.provider === "string" ? data.provider : m.provider,
                      model: typeof data.model === "string" ? data.model : m.model,
                    }
                  : m
              )
            );
            break;
          }
          case "stream_end": {
            const full =
              typeof data.full_content === "string" && data.full_content
                ? data.full_content
                : streamTextRef.current;
            const latencyMs =
              typeof data.latency_ms === "number" ? data.latency_ms : undefined;
            const firstTokenMs =
              typeof data.first_token_ms === "number" ? data.first_token_ms : undefined;
            if (latencyMs !== undefined) setLastLatencyMs(latencyMs);
            if (streamingIdRef.current) {
              finishStreamingBubble({
                ...(full ? { content: full } : {}),
                latencyMs,
                firstTokenMs,
              });
            } else if (full && full !== lastErrorRef.current) {
              setMessages((prev) => [
                ...prev,
                {
                  id: nextId("assistant"),
                  role: "assistant",
                  content: full,
                  timestamp: new Date().toLocaleTimeString(),
                  latencyMs,
                  firstTokenMs,
                },
              ]);
            }
            setIsStreaming(false);
            setAgentStatus((s) =>
              s.state === "thinking" || s.state === "executing" ? { state: "idle" } : s
            );
            if (full.trim() && onStreamEndRef.current) onStreamEndRef.current(full);
            streamTextRef.current = "";
            break;
          }
          case "tool_start": {
            setAgentStatus({ state: "executing" });
            setActiveTools((prev) => [
              ...prev,
              {
                id: nextId("tool"),
                toolName: String(data.tool_name ?? "tool"),
                arguments: (data.arguments as Record<string, unknown>) ?? {},
                status: "pending",
              },
            ]);
            break;
          }
          case "tool_result": {
            const result = (data.result as ToolActivity["result"]) ?? {};
            setActiveTools((prev) => {
              // Resolve the newest pending card for this tool.
              const idx = [...prev]
                .map((t, i) => ({ t, i }))
                .reverse()
                .find(
                  ({ t }) => t.toolName === data.tool_name && t.status === "pending"
                )?.i;
              if (idx === undefined) {
                return [
                  ...prev,
                  {
                    id: nextId("tool"),
                    toolName: String(data.tool_name ?? "tool"),
                    arguments: {},
                    status: result.success ? "success" : "error",
                    result,
                  },
                ];
              }
              return prev.map((t, i) =>
                i === idx
                  ? { ...t, status: result.success ? "success" : "error", result }
                  : t
              );
            });
            break;
          }
          case "confirmation_required": {
            setPendingConfirmation({
              toolName: String(data.tool_name ?? ""),
              arguments: (data.arguments as Record<string, unknown>) ?? {},
              messageAr: typeof data.message_ar === "string" ? data.message_ar : undefined,
              messageEn: typeof data.message_en === "string" ? data.message_en : undefined,
            });
            setAgentStatus({ state: "idle" });
            setIsStreaming(false);
            if (streamingIdRef.current) finishStreamingBubble({});
            break;
          }
          case "cancelled": {
            if (streamingIdRef.current) {
              finishStreamingBubble({ cancelled: true });
            }
            setIsStreaming(false);
            setAgentStatus({ state: "idle" });
            setActiveTools((prev) =>
              prev.map((t) => (t.status === "pending" ? { ...t, status: "cancelled" } : t))
            );
            streamTextRef.current = "";
            break;
          }
          case "error": {
            const message =
              typeof data.message === "string" && data.message
                ? data.message
                : "Unknown core error";
            if (streamingIdRef.current) finishStreamingBubble({});
            setIsStreaming(false);
            setAgentStatus({ state: "idle" });
            if (lastErrorRef.current === message) break;
            lastErrorRef.current = message;
            setMessages((prev) => [
              ...prev,
              {
                id: nextId("error"),
                role: "assistant",
                content: message,
                timestamp: new Date().toLocaleTimeString(),
                isError: true,
              },
            ]);
            break;
          }
          case "ui_action": {
            setLastUiAction({ action: String(data.action ?? ""), at: Date.now() });
            break;
          }
          case "reminder_alert": {
            if (onReminderAlertRef.current && data.reminder) {
              onReminderAlertRef.current(data.reminder as ReminderItem);
            }
            break;
          }
          case "wake_word_triggered": {
            if (onWakeWordTriggeredRef.current) {
              onWakeWordTriggeredRef.current(String(data.keyword || "hey_jarvis"));
            }
            break;
          }
          default:
            // pong and anything newer: ignore quietly.
            break;
        }
      };
    };

    connect();

    return () => {
      disposed = true;
      if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer);
      if (pingTimer !== undefined) window.clearInterval(pingTimer);
      socketRef.current?.close();
    };
  }, [sessionId, finishStreamingBubble]);

  const sendRaw = useCallback((payload: string) => {
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send(payload);
      return true;
    }
    pendingRef.current.push(payload);
    return false;
  }, []);

  /**
   * Send a user message. Returns false when it had to be queued because the
   * core is not connected yet, so the caller can tell the user honestly.
   */
  const sendMessage = useCallback(
    (content: string, confirmed = false, opts?: { echo?: boolean }) => {
      lastUserMessageRef.current = content;
      if (opts?.echo !== false) {
        // Tool cards belong to the previous turn; start the new one clean.
        setActiveTools([]);
        setMessages((prev) => [
          ...prev,
          {
            id: nextId("user"),
            role: "user",
            content,
            timestamp: new Date().toLocaleTimeString(),
          },
        ]);
      }
      setAgentStatus({ state: "thinking" });
      const payload = JSON.stringify({
        type: "user_message",
        content,
        ...(confirmed ? { user_confirmed: true } : {}),
      });
      return sendRaw(payload);
    },
    [sendRaw]
  );

  /** Instant cancel: tell the core and settle the UI immediately. */
  const cancel = useCallback(() => {
    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send(JSON.stringify({ type: "cancel" }));
    }
    // Drop anything queued so a stale request cannot fire after reconnect.
    pendingRef.current = pendingRef.current.filter((p) => {
      try {
        return JSON.parse(p).type !== "user_message";
      } catch {
        return true;
      }
    });
    if (streamingIdRef.current) finishStreamingBubble({ cancelled: true });
    setIsStreaming(false);
    setAgentStatus({ state: "idle" });
    setPendingConfirmation(null);
    setActiveTools((prev) =>
      prev.map((t) => (t.status === "pending" ? { ...t, status: "cancelled" } : t))
    );
    streamTextRef.current = "";
  }, [finishStreamingBubble]);

  /** Confirm a dangerous action: resend the last user message, confirmed. */
  const confirmPending = useCallback(() => {
    setPendingConfirmation(null);
    if (lastUserMessageRef.current) {
      sendMessage(lastUserMessageRef.current, true, { echo: false });
    }
  }, [sendMessage]);

  const dismissConfirmation = useCallback(() => {
    setPendingConfirmation(null);
    setAgentStatus({ state: "idle" });
  }, []);

  const clearMessages = useCallback(() => {
    setMessages([]);
    setActiveTools([]);
    setPendingConfirmation(null);
    setLastLatencyMs(null);
  }, []);

  /**
   * Replace the visible conversation (opening a stored session or
   * starting a new one). Any in-flight stream bubble is settled first so
   * tokens from the old session cannot land in the new view.
   */
  const loadConversation = useCallback((next: ChatMessage[]) => {
    streamingIdRef.current = null;
    streamTextRef.current = "";
    setIsStreaming(false);
    setAgentStatus({ state: "idle" });
    setPendingConfirmation(null);
    setActiveTools([]);
    setMessages(next.map((m) => ({ ...m, streaming: false })));
  }, []);

  return {
    messages,
    activeTools,
    isStreaming,
    isBusy,
    isConnected,
    connectionState,
    agentStatus,
    pendingConfirmation,
    lastLatencyMs,
    lastUiAction,
    sendMessage,
    cancel,
    confirmPending,
    dismissConfirmation,
    clearMessages,
    loadConversation,
  };
}
