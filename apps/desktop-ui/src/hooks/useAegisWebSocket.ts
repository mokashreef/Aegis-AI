import { useEffect, useRef, useState, useCallback } from "react";
import { ChatMessage, ToolActivity, ReminderItem } from "../types";

export function useAegisWebSocket(
  sessionId: string,
  onStreamEnd?: (fullText: string) => void,
  onReminderAlert?: (reminder: ReminderItem) => void,
  onWakeWordTriggered?: (keyword: string) => void
) {
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [activeTools, setActiveTools] = useState<ToolActivity[]>([]);
  const [isStreaming, setIsStreaming] = useState(false);
  const [isConnected, setIsConnected] = useState(false);
  const socketRef = useRef<WebSocket | null>(null);
  const pendingRef = useRef<string[]>([]);
  const onStreamEndRef = useRef(onStreamEnd);
  onStreamEndRef.current = onStreamEnd;
  const onReminderAlertRef = useRef(onReminderAlert);
  onReminderAlertRef.current = onReminderAlert;
  const onWakeWordTriggeredRef = useRef(onWakeWordTriggered);
  onWakeWordTriggeredRef.current = onWakeWordTriggered;
  const lastAssistantTextRef = useRef<string>("");

  useEffect(() => {
    // The frozen core takes seconds to boot (PyInstaller unpack), so the
    // first connection attempt usually fails. Reconnect with backoff
    // forever instead of dying silently on the first close.
    let disposed = false;
    let reconnectTimer: number | undefined;
    let backoffMs = 1000;

    const connect = () => {
      if (disposed) return;
      const wsUrl = `ws://127.0.0.1:8420/ws/chat/${sessionId}`;
      const ws = new WebSocket(wsUrl);
      socketRef.current = ws;

      ws.onopen = () => {
        backoffMs = 1000;
        setIsConnected(true);
        const queued = pendingRef.current.splice(0);
        queued.forEach((payload) => ws.send(payload));
      };

      ws.onclose = () => {
        setIsConnected(false);
        if (!disposed) {
          reconnectTimer = window.setTimeout(connect, backoffMs);
          backoffMs = Math.min(backoffMs * 2, 5000);
        }
      };

      ws.onerror = () => {
        setIsConnected(false);
        ws.close();
      };

      ws.onmessage = (event) => {
      try {
        const data = JSON.parse(event.data);

        if (data.type === "stream_start") {
          setIsStreaming(true);
          setMessages((prev) => [
            ...prev,
            {
              id: Date.now().toString(),
              role: "assistant",
              content: "",
              timestamp: new Date().toLocaleTimeString(),
            },
          ]);
        } else if (data.type === "token") {
          lastAssistantTextRef.current += data.delta || "";
          setMessages((prev) => {
            if (prev.length === 0) return prev;
            const updated = [...prev];
            const last = updated[updated.length - 1];
            if (last.role === "assistant") {
              last.content += data.delta;
              if (data.provider) last.provider = data.provider;
              if (data.model) last.model = data.model;
            }
            return updated;
          });
        } else if (data.type === "tool_start") {
          setActiveTools((prev) => [
            ...prev,
            {
              toolName: data.tool_name,
              arguments: data.arguments,
              status: "pending",
            },
          ]);
        } else if (data.type === "tool_result") {
          setActiveTools((prev) =>
            prev.map((t) =>
              t.toolName === data.tool_name
                ? {
                    ...t,
                    status: data.result.success ? "success" : "error",
                    result: data.result,
                  }
                : t
            )
          );
        } else if (data.type === "stream_end") {
          setIsStreaming(false);
          if (lastAssistantTextRef.current && onStreamEndRef.current) {
            onStreamEndRef.current(lastAssistantTextRef.current);
          }
          lastAssistantTextRef.current = "";
        } else if (data.type === "reminder_alert") {
          if (onReminderAlertRef.current && data.reminder) {
            onReminderAlertRef.current(data.reminder);
          }
        } else if (data.type === "wake_word_triggered") {
          if (onWakeWordTriggeredRef.current) {
            onWakeWordTriggeredRef.current(data.keyword || "hey_jarvis");
          }
        }
        } catch (err) {
          console.error("Failed to parse websocket message:", err);
        }
      };
    };

    connect();

    return () => {
      disposed = true;
      if (reconnectTimer !== undefined) window.clearTimeout(reconnectTimer);
      socketRef.current?.close();
    };
  }, [sessionId]);

  const sendMessage = useCallback((content: string, confirmed = false) => {
    // Add user message to UI immediately
    setMessages((prev) => [
      ...prev,
      {
        id: Date.now().toString(),
        role: "user",
        content,
        timestamp: new Date().toLocaleTimeString(),
      },
    ]);

    const payload = JSON.stringify({
      type: "user_message",
      content,
      user_confirmed: confirmed,
    });

    if (socketRef.current?.readyState === WebSocket.OPEN) {
      socketRef.current.send(payload);
    } else {
      // Core still booting or restarting: queue instead of silently
      // dropping, and tell the user what is happening.
      pendingRef.current.push(payload);
      setMessages((prev) => [
        ...prev,
        {
          id: `${Date.now()}-offline`,
          role: "assistant",
          content:
            "النواة غير متصلة بعد (قيد التشغيل أو إعادة التشغيل). رسالتك محفوظة وستُرسل تلقائياً عند الاتصال. إذا استمر هذا، أعد تشغيل التطبيق وتحقق من سجل logs/core.log في بيانات التطبيق.",
          timestamp: new Date().toLocaleTimeString(),
        },
      ]);
    }
  }, []);

  const clearMessages = useCallback(() => {
    setMessages([]);
    setActiveTools([]);
  }, []);

  return {
    messages,
    activeTools,
    isStreaming,
    isConnected,
    sendMessage,
    clearMessages,
  };
}

