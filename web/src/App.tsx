import { useEffect, useMemo, useRef, useState } from 'react';
import { Button, Chip, EmptyState, Spinner } from '@heroui/react';
import { RotateCcw, SearchX, X } from 'lucide-react';
import { FilterBar } from './components/FilterBar';
import { FooterBar } from './components/FooterBar';
import { GalleryCard } from './components/GalleryCard';
import { HeaderBar } from './components/HeaderBar';
import {
  filterItems,
  formatDateWithWeekday,
  groupItemsByDate,
} from './lib/filter';
import {
  exportFavoritesAsMarkdown,
  loadDeletedIds,
  loadFavoriteIds,
  loadGitHubSyncConfig,
  saveDeletedIds,
  saveFavoriteIds,
  saveGitHubSyncConfig,
  triggerCloudDelete,
  type GitHubSyncConfig,
} from './lib/storage';
import { applyTheme, getInitialTheme, type ThemeMode } from './lib/theme';
import type { ArchiveData, GalleryItem, MediaFilter, ViewMode } from './lib/types';

const PAGE_SIZE = 36;

export function App() {
  const [archive, setArchive] = useState<ArchiveData | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');

  const [theme, setTheme] = useState<ThemeMode>(() => getInitialTheme());
  const [viewMode, setViewMode] = useState<ViewMode>('day');
  const [selectedDate, setSelectedDate] = useState('');
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState('ALL');
  const [sourceId, setSourceId] = useState('ALL');
  const [mediaType, setMediaType] = useState<MediaFilter>('all');
  const [savedIds, setSavedIds] = useState<Set<string>>(() => loadFavoriteIds());
  const [deletedIds, setDeletedIds] = useState<Set<string>>(() => loadDeletedIds());
  const [ghConfig, setGhConfig] = useState<GitHubSyncConfig>(() => loadGitHubSyncConfig());
  const [toast, setToast] = useState<{
    message: string;
    undoId?: string;
    tone?: 'default' | 'error';
  } | null>(null);
  const toastTimerRef = useRef<number | null>(null);
  const [visibleLimit, setVisibleLimit] = useState(PAGE_SIZE);

  const showToast = (next: { message: string; undoId?: string; tone?: 'default' | 'error' }) => {
    setToast(next);
    if (toastTimerRef.current) window.clearTimeout(toastTimerRef.current);
    toastTimerRef.current = window.setTimeout(() => setToast(null), 6000);
  };

  useEffect(() => {
    applyTheme(theme, true);
  }, [theme]);

  useEffect(() => {
    let active = true;
    fetch('./data/archive.json', { cache: 'no-cache' })
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json() as Promise<ArchiveData>;
      })
      .then((data) => {
        if (!active) return;
        setArchive(data);
        const params = new URLSearchParams(window.location.search);
        const urlDate = params.get('date');
        if (urlDate && data.dates.includes(urlDate)) {
          setSelectedDate(urlDate);
        } else if (data.dates.length > 0) {
          setSelectedDate(data.dates[0]);
        }
      })
      .catch((err) => {
        if (!active) return;
        setError(`读取归档数据失败：${String(err)}`);
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
    };
  }, []);

  // 键盘左右方向键在「按日浏览」下快速翻期
  useEffect(() => {
    if (!archive || viewMode !== 'day' || query.trim()) return;
    const onKeyDown = (e: KeyboardEvent) => {
      const tag = document.activeElement?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      const idx = archive.dates.indexOf(selectedDate);
      if (idx < 0) return;
      if (e.key === 'ArrowLeft' && idx < archive.dates.length - 1) {
        handleDateChange(archive.dates[idx + 1]);
      } else if (e.key === 'ArrowRight' && idx > 0) {
        handleDateChange(archive.dates[idx - 1]);
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [archive, viewMode, selectedDate, query]);

  const handleDateChange = (date: string) => {
    setSelectedDate(date);
    setVisibleLimit(PAGE_SIZE);
    const url = new URL(window.location.href);
    url.searchParams.set('date', date);
    window.history.replaceState(null, '', url.toString());
  };

  const handleToggleSave = (id: string) => {
    setSavedIds((prev) => {
      const next = new Set(prev);
      if (next.has(id)) {
        next.delete(id);
      } else {
        next.add(id);
      }
      saveFavoriteIds(next);
      return next;
    });
  };

  const handleDeleteItem = (item: GalleryItem) => {
    setDeletedIds((prev) => {
      const next = new Set(prev);
      next.add(item.id);
      saveDeletedIds(next);
      return next;
    });
    // 同时从收藏里移除，保持计数一致
    setSavedIds((prev) => {
      if (!prev.has(item.id)) return prev;
      const next = new Set(prev);
      next.delete(item.id);
      saveFavoriteIds(next);
      return next;
    });

    const label = (item.title_zh || item.title_en).slice(0, 22);
    if (ghConfig.token.trim()) {
      showToast({ message: `正在云端删除「${label}」…` });
      void triggerCloudDelete(ghConfig, item).then((res) => {
        showToast({
          message: res.message,
          undoId: res.ok ? undefined : item.id,
          tone: res.ok ? 'default' : 'error',
        });
      });
    } else {
      showToast({
        message: `已隐藏「${label}」（右上角可配置云端永久删）`,
        undoId: item.id,
      });
    }
  };

  const handleRestoreItem = (id: string) => {
    setDeletedIds((prev) => {
      if (!prev.has(id)) return prev;
      const next = new Set(prev);
      next.delete(id);
      saveDeletedIds(next);
      return next;
    });
    setToast(null);
  };

  const handleRestoreAll = () => {
    const empty = new Set<string>();
    setDeletedIds(empty);
    saveDeletedIds(empty);
    setToast(null);
  };

  const handleSaveGhConfig = (cfg: GitHubSyncConfig) => {
    saveGitHubSyncConfig(cfg);
    setGhConfig(cfg);
  };

  const handleResetFilters = () => {
    setQuery('');
    setCategory('ALL');
    setSourceId('ALL');
    setMediaType('all');
    setVisibleLimit(PAGE_SIZE);
  };

  // 计算当前视图/搜索范围内各分类条数（忽略分类本身，方便切换分类时看到各分类真实数量）
  const scopeWithoutCategory = useMemo(() => {
    if (!archive) return { items: [], isGlobalSearch: false, matchedDayCount: 0 };
    return filterItems(archive.items, {
      viewMode,
      selectedDate,
      query,
      category: 'ALL',
      sourceId,
      mediaType,
      savedIds,
      hiddenIds: deletedIds,
    });
  }, [archive, viewMode, selectedDate, query, sourceId, mediaType, savedIds, deletedIds]);

  const categoryCounts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const it of scopeWithoutCategory.items) {
      map[it.category] = (map[it.category] ?? 0) + 1;
    }
    return map;
  }, [scopeWithoutCategory.items]);

  const filtered = useMemo(() => {
    if (!archive) return { items: [], isGlobalSearch: false, matchedDayCount: 0 };
    return filterItems(archive.items, {
      viewMode,
      selectedDate,
      query,
      category,
      sourceId,
      mediaType,
      savedIds,
      hiddenIds: deletedIds,
    });
  }, [archive, viewMode, selectedDate, query, category, sourceId, mediaType, savedIds, deletedIds]);

  const visibleItems = useMemo(
    () => filtered.items.slice(0, visibleLimit),
    [filtered.items, visibleLimit],
  );

  const groupedByDate = useMemo(
    () => groupItemsByDate(visibleItems),
    [visibleItems],
  );

  const showGroupedSections = viewMode === 'all' || filtered.isGlobalSearch || viewMode === 'saved';

  const activeArchiveItems = useMemo(() => {
    if (!archive) return [];
    return archive.items.filter((it) => !deletedIds.has(it.id));
  }, [archive, deletedIds]);

  const hiddenItemsList = useMemo(() => {
    if (!archive) return [];
    return archive.items.filter((it) => deletedIds.has(it.id));
  }, [archive, deletedIds]);

  const effectiveDayCounts = useMemo(() => {
    const map: Record<string, number> = {};
    for (const it of activeArchiveItems) {
      map[it.collected_date] = (map[it.collected_date] ?? 0) + 1;
    }
    return map;
  }, [activeArchiveItems]);

  const savedItemsList = useMemo(() => {
    return activeArchiveItems.filter((it) => savedIds.has(it.id));
  }, [activeArchiveItems, savedIds]);

  if (loading) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3">
        <Spinner size="lg" />
        <p className="text-sm text-[var(--muted)]">正在加载创意画报归档…</p>
      </div>
    );
  }

  if (error || !archive) {
    return (
      <div className="flex min-h-screen items-center justify-center px-6">
        <EmptyState className="max-w-md text-center">
          <p className="text-base font-semibold">无法加载归档数据</p>
          <p className="mt-1 text-sm text-[var(--muted)]">
            {error || '请先运行 python -m src.main 生成归档索引。'}
          </p>
        </EmptyState>
      </div>
    );
  }

  const hasActiveFilters =
    query.trim() !== '' || category !== 'ALL' || sourceId !== 'ALL' || mediaType !== 'all';

  return (
    <div className="flex min-h-screen flex-col bg-[var(--background)] text-[var(--foreground)]">
      <HeaderBar
        totalDays={archive.dates.length}
        totalItems={activeArchiveItems.length}
        query={query}
        theme={theme}
        ghConfig={ghConfig}
        hiddenItems={hiddenItemsList}
        onQueryChange={(val) => {
          setQuery(val);
          setVisibleLimit(PAGE_SIZE);
        }}
        onToggleTheme={() => setTheme((t) => (t === 'dark' ? 'light' : 'dark'))}
        onSaveGhConfig={handleSaveGhConfig}
        onRestoreItem={handleRestoreItem}
        onRestoreAll={handleRestoreAll}
      />

      <main className="mx-auto w-full max-w-7xl flex-1 space-y-6 px-4 pt-6 sm:px-6">
        <FilterBar
          viewMode={viewMode}
          dates={archive.dates}
          dayCounts={effectiveDayCounts}
          selectedDate={selectedDate}
          categories={archive.categories}
          categoryCounts={categoryCounts}
          totalInScope={scopeWithoutCategory.items.length}
          selectedCategory={category}
          sources={archive.sources}
          selectedSource={sourceId}
          mediaType={mediaType}
          savedCount={savedItemsList.length}
          isGlobalSearch={filtered.isGlobalSearch}
          onViewModeChange={(mode) => {
            setViewMode(mode);
            setVisibleLimit(PAGE_SIZE);
          }}
          onDateChange={handleDateChange}
          onCategoryChange={(cat) => {
            setCategory(cat);
            setVisibleLimit(PAGE_SIZE);
          }}
          onSourceChange={(src) => {
            setSourceId(src);
            setVisibleLimit(PAGE_SIZE);
          }}
          onMediaTypeChange={(mt) => {
            setMediaType(mt);
            setVisibleLimit(PAGE_SIZE);
          }}
          onExportSaved={() => exportFavoritesAsMarkdown(savedItemsList)}
        />

        {/* 当前筛选状态提示栏 */}
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted)]">
          <div className="flex flex-wrap items-center gap-2">
            {filtered.isGlobalSearch ? (
              <span>
                全局历史检索「<strong className="text-[var(--foreground)]">{query.trim()}</strong>」：命中{' '}
                <strong className="text-[var(--foreground)] tabular-nums">{filtered.items.length}</strong> 条（跨{' '}
                {filtered.matchedDayCount} 天）
              </span>
            ) : viewMode === 'day' && selectedDate ? (
              <span>
                <strong className="text-[var(--foreground)]">
                  {formatDateWithWeekday(selectedDate)}
                </strong>{' '}
                · 显示 <strong className="text-[var(--foreground)] tabular-nums">{filtered.items.length}</strong> 条
              </span>
            ) : viewMode === 'saved' ? (
              <span>
                已收藏 <strong className="text-[var(--foreground)] tabular-nums">{filtered.items.length}</strong> 条（仅保存在当前浏览器）
              </span>
            ) : (
              <span>
                全部历史归档 · 共 <strong className="text-[var(--foreground)] tabular-nums">{filtered.items.length}</strong> 条（跨{' '}
                {filtered.matchedDayCount} 期）
              </span>
            )}
          </div>

          {hasActiveFilters && (
            <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" onPress={handleResetFilters}>
              <RotateCcw className="size-3" />
              清除筛选
            </Button>
          )}
        </div>

        {/* 画廊主内容区 */}
        {filtered.items.length === 0 ? (
          <div className="py-16">
            <EmptyState className="mx-auto max-w-md items-center text-center">
              <SearchX className="mb-3 size-10 text-[var(--muted)] opacity-60" />
              <p className="text-base font-medium">
                {viewMode === 'saved' && !hasActiveFilters
                  ? '还没有收藏任何内容'
                  : '没有找到匹配的作品'}
              </p>
              <p className="mt-1 text-xs text-[var(--muted)]">
                {viewMode === 'saved' && !hasActiveFilters
                  ? '逛画廊时点击卡片右上角书签图标，即可收进你的个人灵感收藏夹。'
                  : '试试换个关键词，或清除部分分类/来源筛选条件。'}
              </p>
              {hasActiveFilters && (
                <Button size="sm" variant="secondary" className="mt-4" onPress={handleResetFilters}>
                  重置筛选
                </Button>
              )}
            </EmptyState>
          </div>
        ) : showGroupedSections ? (
          <div className="space-y-10">
            {groupedByDate.map((group) => (
              <section key={group.date} className="space-y-4">
                <div className="flex items-center gap-2.5">
                  <h2 className="text-sm font-semibold tracking-tight text-[var(--foreground)]">
                    {formatDateWithWeekday(group.date)}
                  </h2>
                  <Chip size="sm" variant="secondary" className="text-[11px] tabular-nums">
                    {group.items.length} 条
                  </Chip>
                </div>
                <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
                  {group.items.map((item) => (
                    <GalleryCard
                      key={`${group.date}-${item.id}`}
                      item={item}
                      isSaved={savedIds.has(item.id)}
                      showDate={false}
                      onToggleSave={handleToggleSave}
                      onDelete={handleDeleteItem}
                    />
                  ))}
                </div>
              </section>
            ))}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {visibleItems.map((item) => (
              <GalleryCard
                key={item.id}
                item={item}
                isSaved={savedIds.has(item.id)}
                showDate={false}
                onToggleSave={handleToggleSave}
                onDelete={handleDeleteItem}
              />
            ))}
          </div>
        )}

        {/* 历史瀑布分页加载按钮 */}
        {filtered.items.length > visibleLimit && (
          <div className="flex justify-center pt-4">
            <Button
              variant="secondary"
              onPress={() => setVisibleLimit((n) => n + PAGE_SIZE)}
            >
              加载更多历史内容（还有 {filtered.items.length - visibleLimit} 条）
            </Button>
          </div>
        )}
      </main>

      <FooterBar
        sources={archive.sources}
        health={archive.health}
        generatedAt={archive.generated_at}
      />

      {/* 删除反馈与撤销浮条 */}
      {toast && (
        <div
          role="status"
          className="fixed bottom-5 left-1/2 z-50 flex -translate-x-1/2 items-center gap-2.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-4 py-2 text-xs shadow-lg"
        >
          <span className={toast.tone === 'error' ? 'text-amber-500' : 'text-[var(--foreground)]'}>
            {toast.message}
          </span>
          {toast.undoId && (
            <Button
              size="sm"
              variant="secondary"
              className="h-6 rounded-full px-2.5 text-[11px]"
              onPress={() => handleRestoreItem(toast.undoId!)}
            >
              撤销
            </Button>
          )}
          <Button
            isIconOnly
            size="sm"
            variant="ghost"
            aria-label="关闭提示"
            className="size-5 min-w-5 rounded-full"
            onPress={() => setToast(null)}
          >
            <X className="size-3" />
          </Button>
        </div>
      )}
    </div>
  );
}

export default App;
