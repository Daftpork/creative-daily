import { Button, Chip, Label, ListBox, Select, Tabs, type Key } from '@heroui/react';
import { ChevronLeft, ChevronRight, Download, Film, Image as ImageIcon, Layers } from 'lucide-react';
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

  return (
    <section className="space-y-3.5" aria-label="视图与内容筛选">
      {/* 第一行：视图切换 + 日期切换 + 来源/媒介筛选 */}
      <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
        <div className="flex flex-wrap items-center gap-3">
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

          {/* 按日浏览时的历史日期选择器 */}
          {viewMode === 'day' && !isGlobalSearch && dates.length > 0 && (
            <div className="flex items-center gap-1.5">
              <Button
                isIconOnly
                size="sm"
                variant="secondary"
                isDisabled={!canGoOlder}
                aria-label="上一期（更早日期）"
                onPress={() => canGoOlder && onDateChange(dates[currentIndex + 1])}
              >
                <ChevronLeft className="size-4" />
              </Button>

              <Select
                aria-label="选择历史日期"
                className="w-[210px]"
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
                variant="secondary"
                isDisabled={!canGoNewer}
                aria-label="下一期（更新日期）"
                onPress={() => canGoNewer && onDateChange(dates[currentIndex - 1])}
              >
                <ChevronRight className="size-4" />
              </Button>
            </div>
          )}
        </div>

        {/* 右侧：来源筛选 + 图文/短片切换 + 收藏导出 */}
        <div className="flex flex-wrap items-center gap-2">
          <Select
            aria-label="按来源站点筛选"
            className="w-[175px]"
            selectedKey={selectedSource}
            onSelectionChange={(key: Key | null) => {
              if (key) onSourceChange(String(key));
            }}
          >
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

          <div className="inline-flex items-center gap-1 rounded-full bg-[var(--surface-secondary)] p-1 border border-[var(--border)]">
            <Button
              size="sm"
              variant={mediaType === 'all' ? 'primary' : 'ghost'}
              className="h-7 rounded-full px-2.5 text-xs"
              onPress={() => onMediaTypeChange('all')}
            >
              <Layers className="size-3" />
              全部
            </Button>
            <Button
              size="sm"
              variant={mediaType === 'article' ? 'primary' : 'ghost'}
              className="h-7 rounded-full px-2.5 text-xs"
              onPress={() => onMediaTypeChange('article')}
            >
              <ImageIcon className="size-3" />
              图文
            </Button>
            <Button
              size="sm"
              variant={mediaType === 'video' ? 'primary' : 'ghost'}
              className="h-7 rounded-full px-2.5 text-xs"
              onPress={() => onMediaTypeChange('video')}
            >
              <Film className="size-3" />
              短片
            </Button>
          </div>

          {viewMode === 'saved' && savedCount > 0 && (
            <Button size="sm" variant="secondary" onPress={onExportSaved}>
              <Download className="size-3.5" />
              导出 Markdown
            </Button>
          )}
        </div>
      </div>

      {/* 第二行：5 个固定分类筛选胶囊 */}
      <div className="flex flex-wrap items-center gap-1.5">
        <Button
          size="sm"
          variant={selectedCategory === 'ALL' ? 'primary' : 'secondary'}
          className="h-8 rounded-full px-3 text-xs font-medium"
          onPress={() => onCategoryChange('ALL')}
        >
          全部分类
          <span className="ml-1 opacity-70 tabular-nums">{totalInScope}</span>
        </Button>

        {categories.map((cat) => {
          const count = categoryCounts[cat] ?? 0;
          const active = selectedCategory === cat;
          return (
            <Button
              key={cat}
              size="sm"
              variant={active ? 'primary' : 'secondary'}
              className="h-8 rounded-full px-3 text-xs font-medium"
              onPress={() => onCategoryChange(cat)}
            >
              {cat}
              <span className="ml-1 opacity-70 tabular-nums">{count}</span>
            </Button>
          );
        })}

        {isGlobalSearch && (
          <Chip size="sm" variant="soft" color="accent" className="ml-auto text-xs">
            正在跨全部历史检索
          </Chip>
        )}
      </div>
    </section>
  );
}
