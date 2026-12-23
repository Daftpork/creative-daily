import { useEffect, useRef } from 'react';
import { Button, Chip, SearchField } from '@heroui/react';
import { Moon, Sun } from 'lucide-react';
import logoImg from '../assets/logo.png';
import type { GitHubSyncConfig } from '../lib/storage';
import type { ThemeMode } from '../lib/theme';
import type { GalleryItem } from '../lib/types';
import { ManagePopover } from './ManagePopover';

interface HeaderBarProps {
  totalDays: number;
  totalItems: number;
  query: string;
  theme: ThemeMode;
  ghConfig: GitHubSyncConfig;
  hiddenItems: GalleryItem[];
  onQueryChange: (value: string) => void;
  onToggleTheme: () => void;
  onSaveGhConfig: (cfg: GitHubSyncConfig) => void;
  onRestoreItem: (id: string) => void;
  onRestoreAll: () => void;
}

export function HeaderBar({
  totalDays,
  totalItems,
  query,
  theme,
  ghConfig,
  hiddenItems,
  onQueryChange,
  onToggleTheme,
  onSaveGhConfig,
  onRestoreItem,
  onRestoreAll,
}: HeaderBarProps) {
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (
        e.key === '/' &&
        document.activeElement?.tagName !== 'INPUT' &&
        document.activeElement?.tagName !== 'TEXTAREA'
      ) {
        e.preventDefault();
        inputRef.current?.focus();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, []);

  return (
    <header className="sticky top-0 z-30 border-b border-[var(--border)] bg-[var(--background)]/88 backdrop-blur-md">
      <div className="mx-auto flex max-w-7xl flex-col gap-3 px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:px-6">
        {/* 品牌标题与归档计数 */}
        <div className="flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <img
              src={logoImg}
              alt="Logo"
              className={`h-7 w-auto shrink-0 object-contain select-none ${
                theme === 'dark' ? 'invert opacity-92' : ''
              }`}
            />
            <div>
              <div className="flex items-center gap-2">
                <h1 className="text-base font-semibold tracking-tight leading-none">
                  每日创意画报
                </h1>
                <Chip size="sm" variant="secondary" className="hidden sm:inline-flex text-[11px]">
                  {totalDays} 期 · {totalItems} 条归档
                </Chip>
              </div>
              <p className="mt-1 text-[11px] tracking-wide text-[var(--muted)]">
                CREATIVE DAILY · 工作日 07:00 自动归档
              </p>
            </div>
          </div>

          {/* 移动端管理与主题切换 */}
          <div className="flex items-center gap-1.5 sm:hidden">
            <ManagePopover
              ghConfig={ghConfig}
              hiddenItems={hiddenItems}
              onSaveGhConfig={onSaveGhConfig}
              onRestoreItem={onRestoreItem}
              onRestoreAll={onRestoreAll}
            />
            <Button
              isIconOnly
              size="sm"
              variant="ghost"
              className="text-[var(--foreground)]"
              aria-label={theme === 'dark' ? '切换浅色模式' : '切换深色模式'}
              onPress={onToggleTheme}
            >
              {theme === 'dark' ? (
                <Sun className="size-4 text-amber-300" />
              ) : (
                <Moon className="size-4" />
              )}
            </Button>
          </div>
        </div>

        {/* 跨历史全局搜索 + 桌面端管理与主题切换 */}
        <div className="flex items-center gap-2 sm:w-[430px] md:w-[470px]">
          <SearchField
            fullWidth
            aria-label="搜索全部历史内容"
            value={query}
            onChange={onQueryChange}
          >
            <SearchField.Group>
              <SearchField.SearchIcon />
              <SearchField.Input
                ref={inputRef}
                placeholder="搜全部历史：标题、摘要、来源…"
              />
              <SearchField.ClearButton />
            </SearchField.Group>
          </SearchField>

          <div className="hidden shrink-0 items-center gap-1.5 sm:flex">
            <ManagePopover
              ghConfig={ghConfig}
              hiddenItems={hiddenItems}
              onSaveGhConfig={onSaveGhConfig}
              onRestoreItem={onRestoreItem}
              onRestoreAll={onRestoreAll}
            />
            <Button
              isIconOnly
              size="sm"
              variant="secondary"
              className="text-[var(--foreground)]"
              aria-label={theme === 'dark' ? '切换浅色模式' : '切换深色模式'}
              onPress={onToggleTheme}
            >
              {theme === 'dark' ? (
                <Sun className="size-4 text-amber-300" />
              ) : (
                <Moon className="size-4" />
              )}
            </Button>
          </div>
        </div>
      </div>
    </header>
  );
}
