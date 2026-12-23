import type { GalleryItem } from './types';

const FAVORITES_KEY = 'pebble_favorites_v1';
const LEGACY_FAVORITES_KEY = 'creative_daily_favorites_v1';
const DELETED_KEY = 'pebble_deleted_v1';
const LEGACY_DELETED_KEY = 'creative_daily_deleted_v1';
const GH_SYNC_KEY = 'pebble_gh_sync_v1';
const LEGACY_GH_SYNC_KEY = 'creative_daily_gh_sync_v1';

export const DEFAULT_GH_REPO = 'Daftpork/pebble';

export interface GitHubSyncConfig {
  repo: string;
  token: string;
}

export function loadFavoriteIds(): Set<string> {
  if (typeof window === 'undefined') return new Set();
  try {
    const raw =
      window.localStorage.getItem(FAVORITES_KEY) ??
      window.localStorage.getItem(LEGACY_FAVORITES_KEY);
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

export function loadDeletedIds(): Set<string> {
  if (typeof window === 'undefined') return new Set();
  try {
    const raw =
      window.localStorage.getItem(DELETED_KEY) ??
      window.localStorage.getItem(LEGACY_DELETED_KEY);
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

export function saveDeletedIds(ids: Set<string>): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(DELETED_KEY, JSON.stringify(Array.from(ids)));
  } catch {
    // ignore storage error
  }
}

export function loadGitHubSyncConfig(): GitHubSyncConfig {
  if (typeof window === 'undefined') {
    return { repo: DEFAULT_GH_REPO, token: '' };
  }
  try {
    const raw =
      window.localStorage.getItem(GH_SYNC_KEY) ??
      window.localStorage.getItem(LEGACY_GH_SYNC_KEY);
    if (raw) {
      const parsed = JSON.parse(raw) as Partial<GitHubSyncConfig>;
      let repo = (parsed.repo || DEFAULT_GH_REPO).trim() || DEFAULT_GH_REPO;
      if (repo === 'Daftpork/creative-daily') {
        repo = DEFAULT_GH_REPO;
      }
      return {
        repo,
        token: (parsed.token || '').trim(),
      };
    }
  } catch {
    // ignore storage error
  }
  return { repo: DEFAULT_GH_REPO, token: '' };
}

export function saveGitHubSyncConfig(cfg: GitHubSyncConfig): void {
  if (typeof window === 'undefined') return;
  try {
    window.localStorage.setItem(
      GH_SYNC_KEY,
      JSON.stringify({
        repo: cfg.repo.trim() || DEFAULT_GH_REPO,
        token: cfg.token.trim(),
      }),
    );
  } catch {
    // ignore storage error
  }
}

export async function triggerCloudDelete(
  cfg: GitHubSyncConfig,
  item: Pick<GalleryItem, 'id' | 'collected_date'>,
): Promise<{ ok: boolean; message: string }> {
  const token = cfg.token.trim();
  const repo = (cfg.repo || DEFAULT_GH_REPO).trim();
  if (!token) {
    return { ok: false, message: '未配置云端 Token' };
  }
  try {
    const resp = await fetch(
      `https://api.github.com/repos/${repo}/actions/workflows/delete-item.yml/dispatches`,
      {
        method: 'POST',
        headers: {
          Accept: 'application/vnd.github+json',
          Authorization: `Bearer ${token}`,
          'Content-Type': 'application/json',
          'X-GitHub-Api-Version': '2022-11-28',
        },
        body: JSON.stringify({
          ref: 'main',
          inputs: {
            item_id: item.id,
            date: item.collected_date || '',
          },
        }),
      },
    );
    if (resp.status === 204 || resp.ok) {
      return { ok: true, message: '已提交云端永久删除（约 30 秒全设备生效）' };
    }
    if (resp.status === 401 || resp.status === 403) {
      return {
        ok: false,
        message: 'Token 权限不足（需要 Actions: Read and write），已在当前设备隐藏',
      };
    }
    return { ok: false, message: `云端删除请求失败（HTTP ${resp.status}），已在当前设备隐藏` };
  } catch {
    return { ok: false, message: '无法连接 GitHub API，已在当前设备隐藏' };
  }
}

export function exportFavoritesAsMarkdown(items: GalleryItem[]): void {
  if (!items.length) return;
  const lines = [
    '# Pebble 收藏',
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
  a.download = `pebble-favorites-${new Date().toISOString().slice(0, 10)}.md`;
  a.click();
  URL.revokeObjectURL(url);
}
