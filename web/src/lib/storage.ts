import type { GalleryItem } from './types';

const FAVORITES_KEY = 'creative_daily_favorites_v1';

export function loadFavoriteIds(): Set<string> {
  if (typeof window === 'undefined') return new Set();
  try {
    const raw = window.localStorage.getItem(FAVORITES_KEY);
    if (!raw) return new Set();
    const parsed = JSON.parse(raw);
    if (Array.isArray(parsed)) {
      return new Set(parsed.map(String));
    }
  } catch {
    // ignore storage error
  }
  return new Set();
}

export function saveFavoriteIds(ids: Set<string>): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(FAVORITES_KEY, JSON.stringify(Array.from(ids)));
  } catch {
    // ignore storage error
  }
}

export function exportFavoritesAsMarkdown(items: GalleryItem[]): void {
  if (!items.length) return;
  const lines = [
    '# 我的创意审美收藏',
    '',
    ...items.map((it) => {
      const title = it.title_zh !== it.title_en ? `${it.title_zh}（${it.title_en}）` : it.title_en;
      const summary = it.summary_zh ? `\n  > ${it.summary_zh}` : '';
      return `- [${title}](${it.url}) · ${it.category} · ${it.source_name} · ${it.collected_date}${summary}`;
    }),
    '',
  ];
  const blob = new Blob([lines.join('\n')], { type: 'text/markdown;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = `creative-daily-favorites-${new Date().toISOString().slice(0, 10)}.md`;
  a.click();
  URL.revokeObjectURL(url);
}
