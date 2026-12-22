import { useEffect, useRef } from 'react';
import { Button, Chip, SearchField } from '@heroui/react';
import { Moon, Sparkles, Sun } from 'lucide-react';
import type { ThemeMode } from '../lib/theme';

interface HeaderBarProps {
  totalDays: number;
  totalItems: number;
  query: string;
  theme: ThemeMode;
  onQueryChange: (value: string) => void;
  onToggleTheme: () => void;
}

export function HeaderBar({
  totalDays,
  totalItems,
  query,
  theme,
  onQueryChange,
  onToggleTheme,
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
          <div className="flex items-center gap-2.5">
            <div className="flex size-8 items-center justify-center rounded-xl bg-[var(--foreground)] text-[var(--background)]">
              <Sparkles className="size-4" />
            </div>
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
                CREATIVE DAILY · 工作日 08:00 自动归档
              </p>
            </div>
          </div>

          {/* 移动端主题切换 */}
          <Button
            isIconOnly
            size="sm"
            variant="ghost"
            className="sm:hidden text-[var(--foreground)]"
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

        {/* 跨历史全局搜索 + 桌面端主题切换 */}
        <div className="flex items-center gap-2 sm:w-[400px] md:w-[440px]">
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

          <Button
            isIconOnly
            size="sm"
            variant="secondary"
            className="hidden shrink-0 sm:inline-flex text-[var(--foreground)]"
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
    </header>
  );
}
