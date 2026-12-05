import type {
  CollectionRequest,
  CollectionSummary,
  SourceInfo,
  SearchRequest,
  SearchResponse,
  NlpAnalysis,
  VisualAnalysis,
} from "./types";

const BASE_URL = (
  process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number | null;
  timedOut: boolean;

  constructor(message: string, status: number | null = null, timedOut = false) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.timedOut = timedOut;
  }
}

type RequestOptions = RequestInit & { timeoutMs?: number };

async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { timeoutMs = 30_000, headers, ...rest } = options;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), timeoutMs);

  try {
    const response = await fetch(`${BASE_URL}${path}`, {
      ...rest,
      signal: controller.signal,
      headers: {
        Accept: "application/json",
        ...headers,
      },
    });

    if (!response.ok) {
      let detail = "";
      try {
        const payload = (await response.json()) as { detail?: unknown };
        if (typeof payload.detail === "string") {
          detail = payload.detail;
        } else if (Array.isArray(payload.detail)) {
          detail = payload.detail
            .map((item) =>
              typeof item === "object" && item && "msg" in item
                ? String((item as { msg: unknown }).msg)
                : String(item),
            )
            .join("; ");
        }
      } catch {
        detail = "";
      }
      throw new ApiError(detail || `Request failed (${response.status})`, response.status);
    }

    if (response.status === 204) {
      return undefined as T;
    }

    return (await response.json()) as T;
  } catch (error) {
    if (error instanceof ApiError) {
      throw error;
    }
    const aborted =
      (error instanceof DOMException && error.name === "AbortError") ||
      (error instanceof Error && error.name === "AbortError");
    if (aborted) {
      throw new ApiError("Request timed out", null, true);
    }
    throw new ApiError("Network request failed");
  } finally {
    clearTimeout(timer);
  }
}

export const api = {
  analyzeImage: (image_key: string) => request<VisualAnalysis>("/api/v1/vision/analyze", {
    method: "POST", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ image_key }), timeoutMs: 60_000,
  }),
  analysisStatus: () => request<{ status: string; reason?: string | null }>("/api/v1/analysis/status"),
  readArticleAnalysis: (id: number) => request<NlpAnalysis>(`/api/v1/analysis/article/${id}`),
  analyzeArticle: (id: number) => request<NlpAnalysis>(`/api/v1/analysis/article/${id}`, {
    method: "POST", timeoutMs: 120_000,
  }),
  readLiveAnalysis: (item: { key: string; title: string; content?: string | null; excerpt?: string | null; extracted_text?: string | null; language: string }) =>
    request<NlpAnalysis>("/api/v1/analysis/live/read", {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(item),
    }),
  analyze: (items: { key: string; title: string; content?: string | null; excerpt?: string | null; extracted_text?: string | null; language: string }[]) =>
    request<{ results: NlpAnalysis[] }>("/api/v1/analysis/live", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items }), timeoutMs: 300_000,
    }),
  baseUrl: BASE_URL,
  listSources: () => request<SourceInfo[]>("/api/v1/search/sources"),
  search: (body: SearchRequest) =>
    request<SearchResponse>("/api/v1/search", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      timeoutMs: 60_000,
    }),
  collect: (body: CollectionRequest) =>
    request<CollectionSummary>("/api/v1/ingestion/collect", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      timeoutMs: 600_000,
    }),
};
