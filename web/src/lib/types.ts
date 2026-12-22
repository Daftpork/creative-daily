export type MediaType = 'article' | 'video';

export interface GalleryItem {
  id: string;
  url: string;
  title_zh: string;
  title_en: string;
  summary_zh: string;
  category: string;
  source_id: string;
  source_name: string;
  media_type: MediaType;
  published_at: string;
  collected_date: string;
  thumb_path: string;
  cover_url: string;
}

export interface SourceMeta {
  id: string;
  name: string;
  home_url: string;
  type: 'rss' | 'html_list' | 'page_og' | 'newsletter' | 'manual_link';
  media_type: MediaType;
  note?: string;
}

export interface SourceHealth {
  name: string;
  status: 'ok' | 'empty' | 'error' | 'manual';
  new_count: number;
  checked_at?: string;
  last_ok_at?: string | null;
  consecutive_errors: number;
  error?: string;
}

export interface ArchiveData {
  generated_at: string;
  total_items: number;
  dates: string[];
  day_counts: Record<string, number>;
  categories: string[];
  sources: SourceMeta[];
  health: Record<string, SourceHealth>;
  items: GalleryItem[];
}

export type ViewMode = 'day' | 'all' | 'saved';
export type MediaFilter = 'all' | 'article' | 'video';
