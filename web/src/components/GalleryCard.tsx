import { useState } from 'react';
import { Button, Card, Chip } from '@heroui/react';
import { ArrowUpRight, Bookmark, Play, Trash2 } from 'lucide-react';
import type { GalleryItem } from '../lib/types';

interface GalleryCardProps {
  item: GalleryItem;
  isSaved: boolean;
  showDate?: boolean;
  onToggleSave: (id: string) => void;
  onDelete: (item: GalleryItem) => void;
}

export function GalleryCard({
  item,
  isSaved,
  showDate = false,
  onToggleSave,
  onDelete,
}: GalleryCardProps) {
  const initialSrc = item.thumb_path ? `./${item.thumb_path}` : item.cover_url;
  const [imgSrc, setImgSrc] = useState(initialSrc);
  const [imgFailed, setImgFailed] = useState(!initialSrc);
  const [confirmingDelete, setConfirmingDelete] = useState(false);

  const handleImgError = () => {
    if (item.thumb_path && imgSrc === `./${item.thumb_path}` && item.cover_url) {
      setImgSrc(item.cover_url);
      return;
    }
    setImgFailed(true);
  };

  const hasDistinctBilingual =
    item.title_zh.trim() !== '' &&
    item.title_en.trim() !== '' &&
    item.title_zh.trim().toLowerCase() !== item.title_en.trim().toLowerCase();

  return (
    <Card className="gallery-card group relative flex h-full flex-col overflow-hidden p-0 border border-[var(--border)] bg-[var(--surface)] transition-[border-color] duration-200 hover:border-[var(--foreground)]/25">
      {/* 封面大图区域 */}
      <div className="relative aspect-[16/10] w-full overflow-hidden bg-[var(--surface-secondary)]">
        <a
          href={item.url}
          target="_blank"
          rel="noopener noreferrer"
          className="block h-full w-full"
          aria-label={item.title_zh || item.title_en}
        >
          {!imgFailed && imgSrc ? (
            <img
              src={imgSrc}
              alt={item.title_zh || item.title_en}
              loading="lazy"
              decoding="async"
              referrerPolicy="no-referrer"
              onError={handleImgError}
              className="gallery-cover-img h-full w-full object-cover"
            />
          ) : (
            <div className="flex h-full w-full flex-col items-center justify-center bg-gradient-to-br from-[var(--surface-secondary)] to-[var(--border)]/40 px-6 text-center">
              <span className="text-xs font-medium tracking-widest uppercase text-[var(--muted)]">
                {item.source_name}
              </span>
            </div>
          )}
        </a>

        {/* 左上角分类标签 */}
        <div className="pointer-events-none absolute left-3 top-3">
          <Chip
            size="sm"
            variant="soft"
            className="bg-black/62 text-white backdrop-blur-md border border-white/15 text-[11px] font-medium"
          >
            {item.category}
          </Chip>
        </div>

        {/* 右上角星标收藏按钮 */}
        <div className="absolute right-2.5 top-2.5">
          <Button
            isIconOnly
            size="sm"
            variant="ghost"
            aria-label={isSaved ? '取消收藏' : '加入收藏'}
            onPress={() => onToggleSave(item.id)}
            className={`size-8 min-w-8 rounded-full backdrop-blur-md border transition-colors ${
              isSaved
                ? 'bg-amber-400/95 text-neutral-950 border-amber-300'
                : 'bg-black/52 text-white/90 border-white/15 hover:bg-black/75'
            }`}
          >
            <Bookmark className="size-3.5" fill={isSaved ? 'currentColor' : 'none'} />
          </Button>
        </div>

        {/* 右下角短片标记 */}
        {item.media_type === 'video' && (
          <div className="pointer-events-none absolute bottom-2.5 right-2.5">
            <span className="inline-flex items-center gap-1 rounded-full bg-black/68 px-2.5 py-0.5 text-[11px] font-medium text-white backdrop-blur-md border border-white/15">
              <Play className="size-2.5 fill-current" />
              短片
            </span>
          </div>
        )}
      </div>

      {/* 文字内容区域：双语标题 + 客观中文摘要 */}
      <a
        href={item.url}
        target="_blank"
        rel="noopener noreferrer"
        className="flex flex-1 flex-col gap-1.5 px-4 pt-3.5 pb-3 text-inherit no-underline"
      >
        <h3 className="clamp-2 text-[15px] font-semibold leading-snug tracking-tight text-[var(--foreground)] group-hover:text-[var(--accent)] transition-colors">
          {item.title_zh || item.title_en}
        </h3>

        {hasDistinctBilingual && (
          <p className="clamp-2 text-xs leading-snug text-[var(--muted)]">
            {item.title_en}
          </p>
        )}

        {item.summary_zh && (
          <p className="clamp-3 mt-1 text-[13px] leading-relaxed text-[var(--foreground)]/78">
            {item.summary_zh}
          </p>
        )}
      </a>

      {/* 卡片底栏：来源、日期、删除与外链指示 */}
      <div className="mt-auto flex items-center justify-between gap-2 border-t border-[var(--border)]/60 px-4 py-2.5 text-xs text-[var(--muted)]">
        <div className="flex items-center gap-1.5 truncate">
          <span className="truncate font-medium text-[var(--foreground)]/75">
            {item.source_name}
          </span>
          {showDate && item.collected_date && (
            <>
              <span aria-hidden="true">·</span>
              <span className="shrink-0 tabular-nums">{item.collected_date}</span>
            </>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-2">
          {confirmingDelete ? (
            <div className="flex items-center gap-1">
              <Button
                size="sm"
                variant="danger"
                className="h-6 rounded-full px-2 text-[11px]"
                onPress={() => {
                  setConfirmingDelete(false);
                  onDelete(item);
                }}
              >
                确认删除
              </Button>
              <Button
                size="sm"
                variant="ghost"
                className="h-6 rounded-full px-1.5 text-[11px]"
                onPress={() => setConfirmingDelete(false)}
              >
                取消
              </Button>
            </div>
          ) : (
            <>
              <Button
                isIconOnly
                size="sm"
                variant="ghost"
                aria-label={`删除「${item.title_zh || item.title_en}」`}
                onPress={() => setConfirmingDelete(true)}
                className="size-6 min-w-6 rounded-full text-[var(--muted)] opacity-60 hover:opacity-100 hover:text-red-500 transition-opacity"
              >
                <Trash2 className="size-3.5" />
              </Button>
              <a
                href={item.url}
                target="_blank"
                rel="noopener noreferrer"
                className="inline-flex shrink-0 items-center gap-0.5 text-[var(--muted)] hover:text-[var(--foreground)] transition-colors"
                aria-label={`访问 ${item.source_name} 原文`}
              >
                <span>原文</span>
                <ArrowUpRight className="size-3.5" />
              </a>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}
