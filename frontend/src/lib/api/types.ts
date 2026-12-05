export type LocaleCode = "ar" | "en";

export type SourceType = "gdelt" | "rss" | "website" | "web_search";

export type ContentType = "full" | "excerpt" | "metadata";

export type SourceRunStatus = "success" | "partial" | "failed" | "skipped";

export type CollectionRunStatus = "completed" | "partial" | "failed" | "already_running";

export interface FreshArticle {
  visual?: VisualAnalysis | null;
  image_source?: string | null;
  analysis?: NlpAnalysis | null;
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
  extracted_text?: string | null;
  main_image_url?: string | null;
  extracted_text_complete?: boolean;
  content_source?: "rss" | "web_scraping" | "search_snippet";
  scraping_status?: "pending" | "success" | "failed" | "skipped";
  scraping_error?: string | null;
  matched_query?: string | null;
  date_source?: "rss" | "publisher" | "search" | "search_relative" | "unknown";
  date_precision?: "timestamp" | "day" | "hour" | "minute" | "unknown";
  date_is_estimated?: boolean;
  date_original_text?: string | null;
  date_observed_at?: string | null;
  modified_at?: string | null;
}

export interface VisualAnalysis {
  status: string;
  reason?: string | null;
  image_key?: string | null;
  image_hash?: string | null;
  image_source?: string | null;
  validation: { status?: string; width?: number; height?: number; format?: string; flags?: string[]; reason?: string | null };
  sentiment?: "positive" | "neutral" | "negative" | null;
  similarities: Record<string, number>;
  themes: string[];
  theme_scores: Record<string, number>;
  image_type?: string | null;
  suitable?: boolean | null;
  face_count?: number | null;
  face_status: string;
  model_version?: string | null;
  thresholds_provisional: boolean;
  scene?: string | null;
  scene_scores?: Record<string, number>;
  image_type_scores?: Record<string, number>;
  model_info?: { name?: string; revision?: string; runtime?: string; runtime_version?: string; precision?: string; device?: string; prompt_version?: string; prompt_sha256?: string };
  preprocessing?: { mode?: string; input_size?: number[]; original_size?: number[]; resized_size?: number[]; source_region?: number[]; retained_fraction?: number; interpolation?: string; mean?: number[]; std?: number[] };
  face_detector?: { name?: string; cascade?: string; opencv_version?: string; strategy?: string; scale_factor?: number; min_neighbors?: number; min_size?: number[]; detection_size?: number[]; raw_detection_count?: number; weak_detection_eye_check?: boolean };
  timings?: Record<string, number>;
  metrics?: Record<string, number | boolean>;
  decision_policy?: { sentiment_margin?: number; theme_threshold?: number; theme_margin?: number; theme_baseline?: string; scene_threshold?: number; scene_margin?: number };
  sentiment_ranking?: string[];
  analyzed_at?: string | null;
}

export interface NlpAnalysis {
  key?: string;
  fingerprint?: string | null;
  input_snapshot?: string | null;
  stored_result?: Record<string, unknown> | null;
  result_source?: "archive" | "cache" | "inference" | null;
  status: string;
  reason?: string | null;
  text_scope?: string | null;
  sentiment?: { label: "positive" | "neutral" | "negative"; confidence: number; scores: Record<string, number> } | null;
  entities: { text: string; label: "PER" | "ORG" | "LOC" | "MISC"; confidence: number; start_char: number; end_char: number }[];
  word_entities?: NlpAnalysis["entities"] | null;
  entity_groups?: EntityGroup[];
  processing_version?: string | null;
  entity_processing?: { source_spans: number; rejected_spans: number; duplicate_spans: number; valid_mentions: number };
  task_errors?: Record<string, string>;
  model_version?: string | null;
  analyzed_at?: string | null;
}

export interface EntityGroup {
  text: string;
  label: "PER" | "ORG" | "LOC" | "MISC";
  normalized_text: string;
  mention_count: number;
  confidence: number;
  variants: string[];
  mentions?: NlpAnalysis["entities"];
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
  topic?: string;
  keywords: string[];
  sources: Exclude<SourceType, "gdelt">[];
  match_mode: MatchMode;
  expand_query?: boolean;
  last_week?: boolean;
}

export interface SearchResponse {
  status: "completed" | "partial" | "failed";
  keywords: string[];
  articles: FreshArticle[];
  source_results: SourceResult[];
  archive_refreshing: boolean;
  archive_broadened: boolean;
  last_week: boolean;
  duration_seconds: number;
  original_topic: string;
  queries_used: string[];
  expansion: {
    status: "used" | "disabled" | "skipped" | "unavailable" | "no_suggestions";
    queries: string[];
    reason: string | null;
    cached: boolean;
  };
  discovery_cache_hit: boolean;
  enrichment_counts: Record<string, number>;
}
