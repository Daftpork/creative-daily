import { Button, Chip, Label, ListBox, Popover, Select, Tabs, type Key } from '@heroui/react';
import {
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  Download,
  Film,
  Image as ImageIcon,
  Layers,
  ListFilter,
  RotateCcw,
  X,
} from 'lucide-react';
import { formatDateWithWeekday } from '../lib/filter';
import type { MediaFilter, SourceMeta, ViewMode } from '../lib/types';

interface FilterBarProps {
  viewMode: ViewMode;
  dates: string[];
  dayCounts: Record<string, number>;
  selectedDate: string;
  categories: string[];
  categoryCounts: Record<string, number>;
  totalInScope: number;
  selectedCategory: string;
  sources: SourceMeta[];
  selectedSource: string;
  mediaType: MediaFilter;
  savedCount: number;
  isGlobalSearch: boolean;
  onViewModeChange: (mode: ViewMode) => void;
  onDateChange: (date: string) => void;
  onCategoryChange: (cat: string) => void;
  onSourceChange: (src: string) => void;
  onMediaTypeChange: (mt: MediaFilter) => void;
  onExportSaved: () => void;
}

const MEDIA_LABEL: Record<MediaFilter, string> = {
  all: '全部',
  article: '仅图文',
  video: '仅短片',
};

export function FilterBar({
  viewMode,
  dates,
  dayCounts,
  selectedDate,
  categories,
  categoryCounts,
  totalInScope,
  selectedCategory,
  sources,
  selectedSource,
  mediaType,
  savedCount,
  isGlobalSearch,
  onViewModeChange,
  onDateChange,
  onCategoryChange,
  onSourceChange,
  onMediaTypeChange,
  onExportSaved,
}: FilterBarProps) {
  const currentIndex = dates.indexOf(selectedDate);
  const canGoNewer = currentIndex > 0;
  const canGoOlder = currentIndex >= 0 && currentIndex < dates.length - 1;

  const activeSources = sources.filter((s) => s.type !== 'manual_link');
  const manualSources = sources.filter((s) => s.type === 'manual_link');

  const foldedCount = (selectedSource !== 'ALL' ? 1 : 0) + (mediaType !== 'all' ? 1 : 0);
  const selectedSourceName =
    activeSources.find((s) => s.id === selectedSource)?.name || selectedSource;

  return (
    <section className="space-y-3" aria-label="视图与内容筛选">
      {/* 一级导航行：左（视图 + 日期范围） ｜ 右（书签直达） */}
      <div className="flex flex-col gap-2.5 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-2.5">
          <Tabs
            selectedKey={viewMode}
            onSelectionChange={(key) => onViewModeChange(String(key) as ViewMode)}
          >
            <Tabs.ListContainer>
              <Tabs.List aria-label="浏览视图" className="w-fit">
                <Tabs.Tab id="day" className="whitespace-nowrap px-3.5">
                  按日浏览
                  <Tabs.Indicator />
                </Tabs.Tab>
                <Tabs.Tab id="all" className="whitespace-nowrap px-3.5">
                  全部历史
                  <Tabs.Indicator />
                </Tabs.Tab>
                <Tabs.Tab id="saved" className="whitespace-nowrap px-3.5">
                  <span>收藏{savedCount > 0 ? ` · ${savedCount}` : ''}</span>
                  <Tabs.Indicator />
                </Tabs.Tab>
              </Tabs.List>
            </Tabs.ListContainer>
          </Tabs>

          {viewMode === 'day' && !isGlobalSearch && dates.length > 0 && (
            <div className="flex items-center gap-1">
              <Button
                isIconOnly
                size="sm"
                variant="ghost"
                isDisabled={!canGoOlder}
                className="text-[var(--foreground)]"
                aria-label="上一期（更早日期）"
                onPress={() => canGoOlder && onDateChange(dates[currentIndex + 1])}
              >
                <ChevronLeft className="size-4" />
              </Button>

              <Select
                aria-label="选择历史日期"
                className="w-[205px]"
                selectedKey={selectedDate}
                onSelectionChange={(key: Key | null) => {
                  if (key) onDateChange(String(key));
                }}
              >
                <Select.Trigger>
                  <Select.Value />
                  <Select.Indicator />
                </Select.Trigger>
                <Select.Popover>
                  <ListBox>
                    {dates.map((d) => {
                      const label = `${formatDateWithWeekday(d)} (${dayCounts[d] ?? 0})`;
                      return (
                        <ListBox.Item key={d} id={d} textValue={label}>
                          <Label>{label}</Label>
                          <ListBox.ItemIndicator />
                        </ListBox.Item>
                      );
                    })}
                  </ListBox>
                </Select.Popover>
              </Select>

              <Button
                isIconOnly
                size="sm"
                variant="ghost"
                isDisabled={!canGoNewer}
                className="text-[var(--foreground)]"
                aria-label="下一期（更新日期）"
                onPress={() => canGoNewer && onDateChange(dates[currentIndex - 1])}
              >
                <ChevronRight className="size-4" />
              </Button>
            </div>
          )}

          {viewMode === 'saved' && savedCount > 0 && (
            <Button size="sm" variant="secondary" className="text-[var(--foreground)]" onPress={onExportSaved}>
              <Download className="size-3.5" />
              导出 Markdown
            </Button>
          )}
        </div>

        {/* 顶部轻量「书签直达」入口（去掉冗余说明） */}
        {manualSources.length > 0 && (
          <div className="flex flex-wrap items-center gap-1.5" aria-label="书签直达">
            <span className="mr-0.5 text-[11px] font-medium text-[var(--muted)]">直达</span>
            {manualSources.map((src) => (
              <a
                key={src.id}
                href={src.home_url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex items-center gap-0.5 rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 py-1 text-xs text-[var(--foreground)]/80 hover:border-[var(--foreground)]/30 hover:text-[var(--foreground)] transition-colors no-underline"
              >
                <span>{src.name}</span>
                <ArrowUpRight className="size-3 opacity-55" />
              </a>
            ))}
          </div>
        )}
      </div>

      {/* 二级筛选行：左（5 分类胶囊） ｜ 右（折叠「筛选」弹出面板：来源 + 图文/短片） */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-[var(--border)]/60 pt-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => onCategoryChange('ALL')}
            className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-colors cursor-pointer ${
              selectedCategory === 'ALL'
                ? 'bg-[var(--foreground)] text-[var(--background)]'
                : 'bg-[var(--surface-secondary)] text-[var(--foreground)]/75 hover:text-[var(--foreground)]'
            }`}
          >
            <span>全部</span>
            <span className="opacity-65 tabular-nums">{totalInScope}</span>
          </button>

          {categories.map((cat) => {
            const count = categoryCounts[cat] ?? 0;
            const active = selectedCategory === cat;
            return (
              <button
                key={cat}
                type="button"
                onClick={() => onCategoryChange(cat)}
                className={`inline-flex h-8 items-center gap-1.5 rounded-full px-3 text-xs font-medium transition-colors cursor-pointer ${
                  active
                    ? 'bg-[var(--foreground)] text-[var(--background)]'
                    : 'bg-[var(--surface-secondary)] text-[var(--foreground)]/75 hover:text-[var(--foreground)]'
                }`}
              >
                <span>{cat}</span>
                <span className="opacity-65 tabular-nums">{count}</span>
              </button>
            );
          })}
        </div>

        {/* 右侧：已激活的折叠筛选项摘要 + 折叠「筛选」按钮 */}
        <div className="flex flex-wrap items-center gap-1.5">
          {isGlobalSearch && (
            <Chip size="sm" variant="soft" color="accent" className="text-xs">
              跨全部历史检索
            </Chip>
          )}

          {selectedSource !== 'ALL' && (
            <button
              type="button"
              onClick={() => onSourceChange('ALL')}
              className="inline-flex h-7 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 text-xs text-[var(--foreground)]/85 hover:border-[var(--foreground)]/35 cursor-pointer"
              aria-label={`取消来源筛选 ${selectedSourceName}`}
            >
              <span>{selectedSourceName}</span>
              <X className="size-3 opacity-60" />
            </button>
          )}

          {mediaType !== 'all' && (
            <button
              type="button"
              onClick={() => onMediaTypeChange('all')}
              className="inline-flex h-7 items-center gap-1 rounded-full border border-[var(--border)] bg-[var(--surface)] px-2.5 text-xs text-[var(--foreground)]/85 hover:border-[var(--foreground)]/35 cursor-pointer"
              aria-label={`取消形式筛选 ${MEDIA_LABEL[mediaType]}`}
            >
              <span>{MEDIA_LABEL[mediaType]}</span>
              <X className="size-3 opacity-60" />
            </button>
          )}

          <Popover>
            <Popover.Trigger>
              <Button
                size="sm"
                variant={foldedCount > 0 ? 'primary' : 'secondary'}
                className={`h-8 rounded-full px-3 text-xs font-medium ${
                  foldedCount === 0 ? 'text-[var(--foreground)]' : ''
                }`}
                aria-label="展开更多筛选条件"
              >
                <ListFilter className="size-3.5" />
                <span>筛选</span>
                {foldedCount > 0 && (
                  <span className="ml-0.5 tabular-nums">· {foldedCount}</span>
                )}
              </Button>
            </Popover.Trigger>

            <Popover.Content placement="bottom end" className="w-[290px] max-w-[90vw] p-0">
              <Popover.Dialog className="space-y-4 p-4">
                <div className="flex items-center justify-between">
                  <Popover.Heading className="text-sm font-semibold">精确筛选</Popover.Heading>
                  {foldedCount > 0 && (
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-6 px-2 text-xs"
                      onPress={() => {
                        onSourceChange('ALL');
                        onMediaTypeChange('all');
                      }}
                    >
                      <RotateCcw className="size-3" />
                      重置
                    </Button>
                  )}
                </div>

                {/* 折叠项 1：内容形式 */}
                <div className="space-y-1.5">
                  <p className="text-xs font-medium text-[var(--muted)]">内容形式</p>
                  <div className="grid grid-cols-3 gap-1 rounded-xl border border-[var(--border)] bg-[var(--surface-secondary)] p-1">
                    <Button
                      size="sm"
                      variant={mediaType === 'all' ? 'primary' : 'ghost'}
                      className="h-7 rounded-lg px-2 text-xs"
                      onPress={() => onMediaTypeChange('all')}
                    >
                      <Layers className="size-3" />
                      全部
                    </Button>
                    <Button
                      size="sm"
                      variant={mediaType === 'article' ? 'primary' : 'ghost'}
                      className="h-7 rounded-lg px-2 text-xs"
                      onPress={() => onMediaTypeChange('article')}
                    >
                      <ImageIcon className="size-3" />
                      图文
                    </Button>
                    <Button
                      size="sm"
                      variant={mediaType === 'video' ? 'primary' : 'ghost'}
                      className="h-7 rounded-lg px-2 text-xs"
                      onPress={() => onMediaTypeChange('video')}
                    >
                      <Film className="size-3" />
                      短片
                    </Button>
                  </div>
                </div>

                {/* 折叠项 2：来源站点 */}
                <div className="space-y-1.5">
                  <Select
                    aria-label="按来源站点筛选"
                    className="w-full"
                    selectedKey={selectedSource}
                    onSelectionChange={(key: Key | null) => {
                      if (key) onSourceChange(String(key));
                    }}
                  >
                    <Label className="text-xs font-medium text-[var(--muted)]">来源站点</Label>
                    <Select.Trigger>
                      <Select.Value />
                      <Select.Indicator />
                    </Select.Trigger>
                    <Select.Popover>
                      <ListBox>
                        <ListBox.Item id="ALL" textValue="全部来源站点">
                          <Label>全部来源站点</Label>
                          <ListBox.ItemIndicator />
                        </ListBox.Item>
                        {activeSources.map((s) => (
                          <ListBox.Item key={s.id} id={s.id} textValue={s.name}>
                            <Label>{s.name}</Label>
                            <ListBox.ItemIndicator />
                          </ListBox.Item>
                        ))}
                      </ListBox>
                    </Select.Popover>
                  </Select>
                </div>
              </Popover.Dialog>
            </Popover.Content>
          </Popover>
        </div>
      </div>
    </section>
  );
}
