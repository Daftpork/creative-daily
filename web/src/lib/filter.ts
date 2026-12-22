import type { GalleryItem, MediaFilter, ViewMode } from './types';

export interface FilterCriteria {
  viewMode: ViewMode;
  selectedDate: string;
  query: string;
  category: string;
  sourceId: string;
  mediaType: MediaFilter;
  savedIds: Set<string>;
  hiddenIds?: Set<string>;
}

export interface FilterResult {
  items: GalleryItem[];
  isGlobalSearch: boolean;
  matchedDayCount: number;
}

export function matchesQuery(item: GalleryItem, normalizedQuery: string): boolean {
  if (!normalizedQuery) return true;
  const tokens = normalizedQuery.split(/\s+/).filter(Boolean);
  const haystack = `${item.title_zh} ${item.title_en} ${item.summary_zh} ${item.source_name} ${item.category}`.toLowerCase();
  return tokens.every((token) => haystack.includes(token));
}

export function filterItems(allItems: GalleryItem[], criteria: FilterCriteria): FilterResult {
  const q = criteria.query.trim().toLowerCase();
  // 输入搜索词时自动跨全部历史检索（即使当前在「按日」视图，也直接跨历史搜出来）
  const isGlobalSearch = q.length > 0 && criteria.viewMode !== 'saved';

  const filtered = allItems.filter((item) => {
    if (criteria.hiddenIds && criteria.hiddenIds.has(item.id)) {
      return false;
    }
    if (criteria.viewMode === 'saved' && !criteria.savedIds.has(item.id)) {
      return false;
    }
    if (
      criteria.viewMode === 'day' &&
      !isGlobalSearch &&
      criteria.selectedDate &&
      item.collected_date !== criteria.selectedDate
    ) {
      return false;
    }
    if (criteria.category !== 'ALL' && item.category !== criteria.category) {
      return false;
    }
    if (criteria.sourceId !== 'ALL' && item.source_id !== criteria.sourceId) {
      return false;
    }
    if (criteria.mediaType !== 'all' && item.media_type !== criteria.mediaType) {
      return false;
    }
    if (!matchesQuery(item, q)) {
      return false;
    }
    return true;
  });

  const daySet = new Set(filtered.map((it) => it.collected_date));
  return {
    items: filtered,
    isGlobalSearch,
    matchedDayCount: daySet.size,
  };
}

export function groupItemsByDate(items: GalleryItem[]): Array<{ date: string; items: GalleryItem[] }> {
  const map = new Map<string, GalleryItem[]>();
  for (const item of items) {
    const key = item.collected_date || '未标日期';
    const list = map.get(key);
    if (list) {
      list.push(item);
    } else {
      map.set(key, [item]);
    }
  }
  return Array.from(map.entries())
    .sort((a, b) => b[0].localeCompare(a[0]))
    .map(([date, list]) => ({ date, items: list }));
}

export function formatDateWithWeekday(dateStr: string): string {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(dateStr)) return dateStr;
  const [y, m, d] = dateStr.split('-').map(Number);
  const dt = new Date(Date.UTC(y, m - 1, d));
  const weekdays = ['周日', '周一', '周二', '周三', '周四', '周五', '周六'];
  return `${dateStr} · ${weekdays[dt.getUTCDay()]}`;
}
