import { useEffect, useRef, useState } from "react";

import { refreshSession, trackingWebSocketUrl } from "@/services/api";
import { getAccessToken, getRefreshToken, notifyUnauthorized } from "@/services/session";
import type { WsAlertMessage, WsPositionMessage } from "@/types/api";

export type SocketStatus = "connecting" | "live" | "reconnecting" | "forbidden" | "closed";

interface Options {
  enabled: boolean;
  companyId: string | null;
  vehicleIds: string[];
  onPosition: (message: WsPositionMessage) => void;
  onAlert: (message: WsAlertMessage) => void;
}

const HEARTBEAT_MS = 25000;
const MAX_RECONNECT_DELAY_MS = 30000;

export function useTrackingSocket({
  enabled,
  companyId,
  vehicleIds,
  onPosition,
  onAlert,
}: Options): SocketStatus {
  const [status, setStatus] = useState<SocketStatus>("connecting");

  const callbacksRef = useRef({ onPosition, onAlert });
  callbacksRef.current = { onPosition, onAlert };
  const vehicleIdsRef = useRef(vehicleIds);
  vehicleIdsRef.current = vehicleIds;
  const socketRef = useRef<WebSocket | null>(null);

  useEffect(() => {
    if (!enabled) {
      return;
    }
    let cancelled = false;
    let attempts = 0;
    let reconnectTimer: number | null = null;
    let heartbeatTimer: number | null = null;
    setStatus("connecting");

    const clearTimers = () => {
      if (reconnectTimer !== null) {
        window.clearTimeout(reconnectTimer);
        reconnectTimer = null;
      }
      if (heartbeatTimer !== null) {
        window.clearInterval(heartbeatTimer);
        heartbeatTimer = null;
      }
    };

    const scheduleReconnect = (delayMs: number) => {
      if (!cancelled) {
        reconnectTimer = window.setTimeout(() => {
          reconnectTimer = null;
          void connect();
        }, delayMs);
      }
    };

    const connect = async (): Promise<void> => {
      if (cancelled) {
        return;
      }
      if (!getAccessToken()) {
        setStatus("closed");
        return;
      }
      setStatus(attempts > 0 ? "reconnecting" : "connecting");
      const socket = new WebSocket(trackingWebSocketUrl());
      socketRef.current = socket;

      socket.onopen = () => {
        if (cancelled) {
          socket.close();
          return;
        }
        attempts = 0;
        setStatus("live");
        // The token is sent in the first message, never in the URL.
        socket.send(
          JSON.stringify({
            type: "auth",
            token: getAccessToken(),
            ...(companyId ? { company_id: companyId } : {}),
          }),
        );
        socket.send(JSON.stringify({ type: "subscribe", vehicle_ids: vehicleIdsRef.current }));
        heartbeatTimer = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "ping" }));
          }
        }, HEARTBEAT_MS);
      };

      socket.onmessage = (event: MessageEvent<string>) => {
        try {
          const data = JSON.parse(event.data) as { type?: string };
          if (data.type === "position") {
            callbacksRef.current.onPosition(data as WsPositionMessage);
          } else if (data.type === "alert") {
            callbacksRef.current.onAlert(data as WsAlertMessage);
          }
        } catch {
          // Ignore malformed server messages.
        }
      };

      socket.onclose = (event: CloseEvent) => {
        if (heartbeatTimer !== null) {
          window.clearInterval(heartbeatTimer);
          heartbeatTimer = null;
        }
        if (socketRef.current === socket) {
          socketRef.current = null;
        }
        if (cancelled) {
          return;
        }
        if (event.code === 4403) {
          setStatus("forbidden");
          return;
        }
        if (event.code === 4401) {
          if (!getRefreshToken()) {
            setStatus("closed");
            return;
          }
          setStatus("reconnecting");
          void (async () => {
            try {
              await refreshSession();
            } catch {
              if (!cancelled) {
                setStatus("closed");
                notifyUnauthorized();
              }
              return;
            }
            if (!cancelled) {
              scheduleReconnect(300);
            }
          })();
          return;
        }
        attempts = Math.min(attempts + 1, 6);
        setStatus("reconnecting");
        scheduleReconnect(Math.min(MAX_RECONNECT_DELAY_MS, 1000 * 2 ** (attempts - 1)));
      };
    };

    void connect();

    return () => {
      cancelled = true;
      clearTimers();
      const socket = socketRef.current;
      socketRef.current = null;
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onclose = null;
        socket.close();
      }
    };
  }, [enabled, companyId]);

  useEffect(() => {
    const socket = socketRef.current;
    if (!enabled || !socket || socket.readyState !== WebSocket.OPEN) {
      return;
    }
    socket.send(JSON.stringify({ type: "subscribe", vehicle_ids: vehicleIds }));
  }, [enabled, vehicleIds]);

  return status;
}
