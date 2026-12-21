import { useEffect, useState } from "react";
import {
  API_BASE_URL,
  fetchBackendHealth,
  type HealthResponse,
} from "../api/health";

type ConnectionState = "loading" | "connected" | "disconnected";

export function BackendStatus() {
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState<ConnectionState>("loading");
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [errorMessage, setErrorMessage] = useState<string | null>(null);

  useEffect(() => {
    const controller = new AbortController();

    fetchBackendHealth(controller.signal)
      .then((data) => {
        if (controller.signal.aborted) return;
        if (data.status === "ok") {
          setHealth(data);
          setErrorMessage(null);
          setState("connected");
        } else {
          setHealth(null);
          setErrorMessage(`Unexpected status: ${data.status}`);
          setState("disconnected");
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setHealth(null);
        setErrorMessage(
          err instanceof Error ? err.message : "Unable to reach backend",
        );
        setState("disconnected");
      });

    return () => controller.abort();
  }, [attempt]);

  const handleRetry = () => {
    setState("loading");
    setErrorMessage(null);
    setAttempt((n) => n + 1);
  };

  return (
    <section className="panel" aria-label="Backend connectivity status">
      <div className="status-row">
        <div>
          <h2 className="section-heading status-heading">Backend Status</h2>
          <p className="status-meta">
            Endpoint: <code>{API_BASE_URL}/api/health</code>
          </p>
        </div>

        <div className="status-actions">
          <span
            className={`conn-badge conn-badge--${state}`}
            role="status"
            aria-live="polite"
          >
            {state === "loading" && "Checking..."}
            {state === "connected" && "Connected"}
            {state === "disconnected" && "Disconnected"}
          </span>
          <button
            type="button"
            className="retry-button"
            onClick={handleRetry}
            disabled={state === "loading"}
          >
            Retry
          </button>
        </div>
      </div>

      {state === "connected" && health && (
        <p className="status-detail">
          Service: <code>{health.service}</code> (status: <code>{health.status}</code>)
        </p>
      )}
      {state === "disconnected" && errorMessage && (
        <p className="status-detail status-detail--error">
          Failed to connect: {errorMessage}
        </p>
      )}
    </section>
  );
}
