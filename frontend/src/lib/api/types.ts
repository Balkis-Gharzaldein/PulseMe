export type LocaleCode = "ar" | "en";

export type SourceType = "gdelt" | "rss" | "website" | "web_search";

export type ContentType = "full" | "excerpt" | "metadata";

export type SourceRunStatus = "success" | "partial" | "failed" | "skipped";

export type CollectionRunStatus = "completed" | "partial" | "failed" | "already_running";

export interface FreshArticle {
  id: number | null;
  is_new: boolean;
  title: string;
  content: string | null;
  excerpt: string | null;
  content_type: ContentType;
  source_name: string;
  source_url: string;
  canonical_url: string;
  published_at: string | null;
  language: string;
  author: string | null;
  search_keyword: string | null;
  source_type: SourceType;
  content_hash: string;
  origin?: "archive" | "live";
  relevance_score?: number;
  matched_in?: "title" | "excerpt" | "content" | "none";
}

export interface SourceResult {
  source: string;
  source_type: SourceType;
  status: SourceRunStatus;
  retrieved: number;
  stored: number;
  duplicates: number;
  skipped: number;
  errors: string[];
  duration_seconds: number;
}

export interface CollectionSummary {
  status: CollectionRunStatus;
  keywords: string[];
  retrieved_count: number;
  stored_count: number;
  duplicate_count: number;
  failed_source_count: number;
  skipped_source_count: number;
  source_results: SourceResult[];
  fresh_articles: FreshArticle[];
  errors: string[];
  started_at: string;
  finished_at: string;
  duration_seconds: number;
}

export interface SourceInfo {
  name: string;
  source_type: SourceType;
  enabled: boolean;
  configured: boolean;
  status: string;
  description: string;
  limitations: string[];
  details: Record<string, unknown>;
}

export interface CollectionRequest {
  keywords: string[];
  sources: SourceType[];
}

export type MatchMode = "topic" | "phrase";

export interface SearchRequest {
  keywords: string[];
  sources: Exclude<SourceType, "gdelt">[];
  match_mode: MatchMode;
}

export interface SearchResponse {
  status: "completed" | "partial" | "failed";
  keywords: string[];
  articles: FreshArticle[];
  source_results: SourceResult[];
  archive_refreshing: boolean;
  duration_seconds: number;
}
