import type { ContentType, SourceType } from "@/lib/api/types";

export const SOURCE_TYPE_ORDER: SourceType[] = ["rss", "web_search", "website"];

export const SOURCE_META: Record<
  SourceType,
  { accent: string; soft: string; initial: string }
> = {
  gdelt: { accent: "#0b1f3a", soft: "#e9eef6", initial: "G" },
  rss: { accent: "#0fa3a3", soft: "#e4f7f5", initial: "R" },
  website: { accent: "#2f6fed", soft: "#e8efff", initial: "W" },
  web_search: { accent: "#7c5cff", soft: "#f0ebff", initial: "S" },
};

export const CONTENT_TYPE_ORDER: ContentType[] = ["full", "excerpt", "metadata"];

export function isSourceType(value: string): value is SourceType {
  return value === "gdelt" || value === "rss" || value === "website" || value === "web_search";
}

export function isContentType(value: string): value is ContentType {
  return value === "full" || value === "excerpt" || value === "metadata";
}

const PUBLISHER_PALETTE = [
  "#0b1f3a",
  "#0fa3a3",
  "#2f6fed",
  "#7c5cff",
  "#c2410c",
  "#0e7490",
  "#be185d",
  "#15803d",
];

function hashString(value: string): number {
  let hash = 0;
  for (let index = 0; index < value.length; index += 1) {
    hash = (hash * 31 + value.charCodeAt(index)) >>> 0;
  }
  return hash;
}

export function publisherColor(name: string): string {
  return PUBLISHER_PALETTE[hashString(name) % PUBLISHER_PALETTE.length];
}

export function publisherInitial(name: string): string {
  const clean = name.trim();
  if (!clean) {
    return "?";
  }
  return clean.slice(0, 1).toUpperCase();
}
