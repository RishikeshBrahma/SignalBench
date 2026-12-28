import type {
  BacktestRequest,
  BacktestResponse,
  DataSummaryResponse,
  HealthResponse,
  SignalPreviewRequest,
  SignalPreviewResponse,
  SymbolsResponse,
} from "../types/api";

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || "")
  .replace(/\/$/, "");
const API_LOCATION = API_BASE_URL || "the local FastAPI service through the Vite proxy (127.0.0.1:8000)";

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      ...init,
      headers: {
        Accept: "application/json",
        ...(init?.body ? { "Content-Type": "application/json" } : {}),
        ...init?.headers,
      },
    });
  } catch {
    throw new Error(
      `Could not reach ${API_LOCATION}. Check that FastAPI is running and VITE_API_BASE_URL is correct.`,
    );
  }

  const payload: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail = payload && typeof payload === "object" && "detail" in payload
      ? (payload as { detail: unknown }).detail
      : null;
    const validationMessage = Array.isArray(detail)
      ? detail.map((item) => {
          if (item && typeof item === "object" && "msg" in item) {
            const field = "loc" in item && Array.isArray(item.loc)
              ? item.loc.slice(1).join(".")
              : "Request";
            return `${field}: ${String(item.msg)}`;
          }
          return String(item);
        }).join(" · ")
      : typeof detail === "string"
        ? detail
        : `Request failed with status ${response.status}.`;
    throw new Error(validationMessage);
  }
  return payload as T;
}

export const signalBenchApi = {
  getHealth: () => request<HealthResponse>("/api/v1/health"),
  getSymbols: () => request<SymbolsResponse>("/api/v1/symbols"),
  getDataSummary: () => request<DataSummaryResponse>("/api/v1/data/summary"),
  getLatestSignals: (input: SignalPreviewRequest, signal: AbortSignal) =>
    request<SignalPreviewResponse>("/api/v1/signals/latest", {
      method: "POST",
      body: JSON.stringify(input),
      signal,
    }),
  runBacktest: (input: BacktestRequest) =>
    request<BacktestResponse>("/api/v1/backtests", {
      method: "POST",
      body: JSON.stringify(input),
    }),
};
