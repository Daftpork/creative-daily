import { useCallback, useEffect, useId, useRef, useState } from 'react';
import type { ThemeMode } from '../lib/theme';

interface PebblePose {
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  /** 顺时针展开后的连续倾角（一周严格递增 360°） */
  rot: number;
}

/**
 * 从用户原图 logo.png (205×150) 提取的 7 颗鹅卵石精确几何站点（顺时针排列）。
 * 静止时（progress = 0 或 1）与原图轮廓完全一致；转动时沿这 7 个 3D 透视站点构成的封闭斜环滑行。
 */
const STATIONS: PebblePose[] = [
  { cx: 32.02, cy: 35.5, rx: 20.46, ry: 14.13, rot: 52.62 },
  { cx: 75.53, cy: 13.73, rx: 18.62, ry: 12.3, rot: 149.89 },
  { cx: 132.66, cy: 23.98, rx: 26.41, ry: 9.77, rot: 182.49 },
  { cx: 174.9, cy: 64.72, rx: 33.13, ry: 11.63, rot: 208.9 },
  { cx: 162.73, cy: 115.86, rx: 31.84, ry: 18.55, rot: 246.3 },
  { cx: 90.35, cy: 126.96, rx: 32.17, ry: 20.03, rot: 336.05 },
  { cx: 29.47, cy: 82.66, rx: 31.05, ry: 14.43, rot: 376.96 },
];

const COUNT = STATIONS.length;
const DURATION_MS = 1650;

function catmullRom(p0: number, p1: number, p2: number, p3: number, t: number): number {
  const t2 = t * t;
  const t3 = t2 * t;
  return (
    0.5 *
    (2 * p1 +
      (-p0 + p2) * t +
      (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2 +
      (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
  );
}

function stationAt(index: number): PebblePose {
  const wrapped = ((index % COUNT) + COUNT) % COUNT;
  const laps = Math.floor(index / COUNT);
  const base = STATIONS[wrapped];
  return {
    cx: base.cx,
    cy: base.cy,
    rx: base.rx,
    ry: base.ry,
    rot: base.rot + laps * 360,
  };
}

/** 根据连续轨道位置 s 计算 3D 斜环上的位置、透视尺寸、体态倾角与景深 z ∈ [0, 1] */
function sampleOrbit(s: number): PebblePose & { depth: number } {
  const i = Math.floor(s);
  const t = s - i;
  const p0 = stationAt(i - 1);
  const p1 = stationAt(i);
  const p2 = stationAt(i + 1);
  const p3 = stationAt(i + 2);

  const cx = catmullRom(p0.cx, p1.cx, p2.cx, p3.cx, t);
  const cy = catmullRom(p0.cy, p1.cy, p2.cy, p3.cy, t);
  const rx = Math.max(8, catmullRom(p0.rx, p1.rx, p2.rx, p3.rx, t));
  const ry = Math.max(6, catmullRom(p0.ry, p1.ry, p2.ry, p3.ry, t));
  const rot = catmullRom(p0.rot, p1.rot, p2.rot, p3.rot, t);

  // cy 越靠下（接近 127）越靠近观众，depth -> 1；越靠上（接近 14）越远离观众，depth -> 0
  const depth = Math.min(1, Math.max(0, (cy - 12) / 118));
  return { cx, cy, rx, ry, rot, depth };
}

/** 丝滑惯性缓动：起步干脆、末段带物理阻尼优雅落位 */
function easeOutQuintic(t: number): number {
  return 1 - Math.pow(1 - t, 3.6);
}

interface PebbleLogoProps {
  theme: ThemeMode;
  className?: string;
}

export function PebbleLogo({ theme, className = '' }: PebbleLogoProps) {
  const uid = useId().replace(/:/g, '');
  const [orbitShift, setOrbitShift] = useState(0);
  const [isSpinning, setIsSpinning] = useState(false);
  const rafRef = useRef<number | null>(null);

  const triggerOrbit = useCallback(() => {
    if (typeof window === 'undefined') return;
    if (window.matchMedia?.('(prefers-reduced-motion: reduce)').matches) {
      setOrbitShift(0);
      setIsSpinning(false);
      return;
    }
    if (rafRef.current !== null) {
      window.cancelAnimationFrame(rafRef.current);
    }

    setIsSpinning(true);
    const start = performance.now();

    const step = (now: number) => {
      const raw = Math.min(1, (now - start) / DURATION_MS);
      const eased = easeOutQuintic(raw);
      // 沿 7 站封闭 3D 斜环完整公转 1 圈，精确落回初始造型
      setOrbitShift(eased * COUNT);
      if (raw < 1) {
        rafRef.current = window.requestAnimationFrame(step);
      } else {
        rafRef.current = null;
        setOrbitShift(0);
        setIsSpinning(false);
      }
    };

    rafRef.current = window.requestAnimationFrame(step);
  }, []);

  // 每次刷新页面挂载后自动触发一次带体积感的 3D 环形转动
  useEffect(() => {
    const timer = window.setTimeout(() => {
      triggerOrbit();
    }, 60);
    return () => {
      window.clearTimeout(timer);
      if (rafRef.current !== null) {
        window.cancelAnimationFrame(rafRef.current);
      }
    };
  }, [triggerOrbit]);

  // 计算 7 颗石子当前帧的 3D 状态，并按景深从远到近排序渲染（近景遮挡远景）
  const stones = STATIONS.map((_, idx) => {
    const pose = sampleOrbit(idx + orbitShift);
    return { idx, ...pose };
  }).sort((a, b) => a.depth - b.depth);

  const isDark = theme === 'dark';

  // 转动中轻微拉开远近明暗与体积高光；落定后保持克制的微立体石质光泽
  const motionWeight = isSpinning
    ? Math.sin((orbitShift / COUNT) * Math.PI)
    : 0;

  return (
    <button
      type="button"
      onClick={triggerOrbit}
      title="Pebble（点击再次转动）"
      aria-label="Pebble Logo"
      className={`group relative inline-flex shrink-0 cursor-pointer items-center justify-center border-0 bg-transparent p-0 focus:outline-none ${className}`}
    >
      {/*
        viewBox 预留 10px 边距容纳体积光影与轨迹弧度；
        原图主体高度 28px 放大 10% ≈ 31px，含上下边距后外框取 35px，视觉主体严格放大 10%
      */}
      <svg
        viewBox="-10 -10 225 170"
        className="h-[35px] w-auto overflow-visible select-none"
        aria-hidden="true"
      >
        <defs>
          {stones.map((st) => {
            // 随石子公转与自身翻转，模拟顶部偏左主光源在立体鹅卵石表面的高光移动
            const rad = (st.rot * Math.PI) / 180;
            const fx = 38 + Math.cos(rad) * 8;
            const fy = 30 - Math.sin(rad) * 6;
            return (
              <radialGradient
                key={st.idx}
                id={`pebble-vol-${uid}-${st.idx}`}
                cx="42%"
                cy="34%"
                r="70%"
                fx={`${fx.toFixed(1)}%`}
                fy={`${fy.toFixed(1)}%`}
              >
                {isDark ? (
                  <>
                    <stop offset="0%" stopColor="#ffffff" />
                    <stop offset="52%" stopColor="#e8e8ec" />
                    <stop offset="100%" stopColor="#a6a6b0" />
                  </>
                ) : (
                  <>
                    <stop offset="0%" stopColor="#4a4a52" />
                    <stop offset="38%" stopColor="#1c1c20" />
                    <stop offset="100%" stopColor="#050506" />
                  </>
                )}
              </radialGradient>
            );
          })}
        </defs>

        {stones.map((st) => {
          // 转动时远景石子略微退隐，近景石子完全饱满且带柔和空间投影，强化 3D 体积感
          const opacity = 1 - motionWeight * (1 - st.depth) * 0.28;
          const shadowOffsetY = 2.5 + st.depth * 4.5;
          const shadowOpacity = (isDark ? 0.24 : 0.16) * (0.35 + st.depth * 0.65);

          return (
            <g key={st.idx} style={{ opacity }}>
              {/* 柔和空间投影：近处石子投影更明显，增强悬浮体积感 */}
              <ellipse
                cx={st.cx}
                cy={st.cy + shadowOffsetY}
                rx={st.rx * 0.92}
                ry={st.ry * 0.85}
                transform={`rotate(${st.rot.toFixed(2)} ${st.cx.toFixed(2)} ${(st.cy + shadowOffsetY).toFixed(2)})`}
                fill={isDark ? '#000000' : '#000000'}
                fillOpacity={shadowOpacity}
              />
              {/* 立体鹅卵石主体 */}
              <ellipse
                cx={st.cx}
                cy={st.cy}
                rx={st.rx}
                ry={st.ry}
                transform={`rotate(${st.rot.toFixed(2)} ${st.cx.toFixed(2)} ${st.cy.toFixed(2)})`}
                fill={`url(#pebble-vol-${uid}-${st.idx})`}
              />
            </g>
          );
        })}
      </svg>
    </button>
  );
}
