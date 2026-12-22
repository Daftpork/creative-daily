import type { SourceHealth, SourceMeta } from '../lib/types';

interface FooterBarProps {
  sources: SourceMeta[];
  health: Record<string, SourceHealth>;
  generatedAt: string;
}

const STATUS_DOT: Record<string, string> = {
  ok: 'bg-emerald-500',
  empty: 'bg-neutral-400',
  error: 'bg-amber-500',
  manual: 'bg-sky-500',
};

export function FooterBar({ sources, health, generatedAt }: FooterBarProps) {
  const autoSources = sources.filter((s) => s.type !== 'manual_link');

  const updatedLabel = generatedAt
    ? generatedAt.replace('T', ' ').slice(0, 16)
    : '';

  return (
    <footer className="mt-14 border-t border-[var(--border)] bg-[var(--surface)]/50">
      <div className="mx-auto max-w-7xl space-y-2.5 px-4 py-6 sm:px-6">
        <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-[var(--muted)]">
          <span>自动采集源状态（{autoSources.length} 个）</span>
          {updatedLabel && <span className="tabular-nums">最近构建：{updatedLabel} (UTC+8)</span>}
        </div>
        <div className="flex flex-wrap gap-2">
          {autoSources.map((src) => {
            const st = health[src.id];
            const status = st?.status ?? 'empty';
            const dotClass = STATUS_DOT[status] ?? 'bg-neutral-400';
            const title =
              status === 'error'
                ? `异常（连续 ${st?.consecutive_errors ?? 1} 次）：${st?.error || '请求失败'}`
                : status === 'ok'
                  ? `最近采集新增 ${st?.new_count ?? 0} 条`
                  : '最近一次无新增更新';
            return (
              <a
                key={src.id}
                href={src.home_url}
                target="_blank"
                rel="noopener noreferrer"
                title={title}
                className="inline-flex items-center gap-1.5 rounded-full border border-[var(--border)] bg-[var(--background)] px-2.5 py-1 text-[11px] text-[var(--muted)] hover:text-[var(--foreground)] transition-colors no-underline"
              >
                <span className={`size-1.5 rounded-full ${dotClass}`} />
                <span>{src.name}</span>
                {status === 'ok' && (st?.new_count ?? 0) > 0 && (
                  <span className="text-[10px] opacity-70">+{st.new_count}</span>
                )}
              </a>
            );
          })}
        </div>
      </div>
    </footer>
  );
}
