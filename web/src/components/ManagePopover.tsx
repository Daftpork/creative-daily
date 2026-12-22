import { useState } from 'react';
import { Button, Chip, Input, Label, Popover, Separator, TextField } from '@heroui/react';
import { Check, Cloud, CloudOff, RotateCcw, SlidersHorizontal, Trash2 } from 'lucide-react';
import type { GitHubSyncConfig } from '../lib/storage';
import type { GalleryItem } from '../lib/types';

interface ManagePopoverProps {
  ghConfig: GitHubSyncConfig;
  hiddenItems: GalleryItem[];
  onSaveGhConfig: (cfg: GitHubSyncConfig) => void;
  onRestoreItem: (id: string) => void;
  onRestoreAll: () => void;
}

export function ManagePopover({
  ghConfig,
  hiddenItems,
  onSaveGhConfig,
  onRestoreItem,
  onRestoreAll,
}: ManagePopoverProps) {
  const [repo, setRepo] = useState(ghConfig.repo);
  const [token, setToken] = useState(ghConfig.token);
  const [savedFlag, setSavedFlag] = useState(false);

  const isCloudConnected = Boolean(ghConfig.token.trim());

  const handleSave = () => {
    onSaveGhConfig({ repo, token });
    setSavedFlag(true);
    setTimeout(() => setSavedFlag(false), 1800);
  };

  const handleClearToken = () => {
    setToken('');
    onSaveGhConfig({ repo, token: '' });
  };

  return (
    <Popover>
      <Popover.Trigger>
        <Button
          isIconOnly
          size="sm"
          variant="secondary"
          className="relative shrink-0 text-[var(--foreground)]"
          aria-label="内容管理与删除同步设置"
        >
          <SlidersHorizontal className="size-4" />
          {(isCloudConnected || hiddenItems.length > 0) && (
            <span
              className={`absolute right-1 top-1 size-1.5 rounded-full ${
                isCloudConnected ? 'bg-emerald-500' : 'bg-amber-400'
              }`}
            />
          )}
        </Button>
      </Popover.Trigger>

      <Popover.Content placement="bottom end" className="w-[330px] max-w-[92vw] p-0">
        <Popover.Dialog className="space-y-4 p-4">
          {/* 云端真删设置 */}
          <div className="space-y-2.5">
            <div className="flex items-center justify-between gap-2">
              <Popover.Heading className="text-sm font-semibold">
                删除同步设置
              </Popover.Heading>
              <Chip
                size="sm"
                variant="soft"
                color={isCloudConnected ? 'success' : 'default'}
                className="text-[11px]"
              >
                {isCloudConnected ? (
                  <span className="inline-flex items-center gap-1">
                    <Cloud className="size-3" />
                    云端永久删
                  </span>
                ) : (
                  <span className="inline-flex items-center gap-1">
                    <CloudOff className="size-3" />
                    仅本地隐藏
                  </span>
                )}
              </Chip>
            </div>

            <p className="text-xs leading-relaxed text-[var(--muted)]">
              不填 Token 也能在当前设备秒删；填入仅限本仓库{' '}
              <code className="rounded bg-[var(--surface-secondary)] px-1 py-0.5 text-[11px]">
                Actions: Read &amp; write
              </code>{' '}
              权限的 GitHub Token 后，点删除会自动从仓库永久移除并全设备同步（Token 仅存你本机浏览器）。
            </p>

            <div className="space-y-2">
              <TextField fullWidth value={repo} onChange={setRepo}>
                <Label className="text-xs">GitHub 仓库</Label>
                <Input placeholder="Daftpork/creative-daily" />
              </TextField>

              <TextField fullWidth value={token} onChange={setToken}>
                <Label className="text-xs">GitHub Fine-grained Token</Label>
                <Input type="password" placeholder="github_pat_..." />
              </TextField>

              <div className="flex items-center gap-2 pt-0.5">
                <Button size="sm" variant="primary" onPress={handleSave}>
                  {savedFlag ? <Check className="size-3.5" /> : null}
                  {savedFlag ? '已保存' : '保存设置'}
                </Button>
                {isCloudConnected && (
                  <Button size="sm" variant="ghost" onPress={handleClearToken}>
                    清除 Token
                  </Button>
                )}
              </div>
            </div>
          </div>

          <Separator />

          {/* 本地回收站 */}
          <div className="space-y-2">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-1.5 text-xs font-semibold">
                <Trash2 className="size-3.5 text-[var(--muted)]" />
                <span>本机已隐藏（{hiddenItems.length}）</span>
              </div>
              {hiddenItems.length > 0 && (
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-6 px-2 text-[11px]"
                  onPress={onRestoreAll}
                >
                  全部恢复
                </Button>
              )}
            </div>

            {hiddenItems.length === 0 ? (
              <p className="text-xs text-[var(--muted)]">
                暂无隐藏内容。卡片右下角点击垃圾桶图标即可删除。
              </p>
            ) : (
              <div className="max-h-44 space-y-1.5 overflow-y-auto pr-1">
                {hiddenItems.map((it) => (
                  <div
                    key={it.id}
                    className="flex items-center justify-between gap-2 rounded-lg border border-[var(--border)] bg-[var(--surface-secondary)]/50 px-2.5 py-1.5"
                  >
                    <div className="min-w-0 flex-1">
                      <p className="truncate text-xs font-medium text-[var(--foreground)]">
                        {it.title_zh || it.title_en}
                      </p>
                      <p className="text-[10px] text-[var(--muted)]">
                        {it.source_name} · {it.collected_date}
                      </p>
                    </div>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-6 shrink-0 px-2 text-[11px]"
                      onPress={() => onRestoreItem(it.id)}
                    >
                      <RotateCcw className="size-3" />
                      恢复
                    </Button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Popover.Dialog>
      </Popover.Content>
    </Popover>
  );
}
