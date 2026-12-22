import { describe, expect, it } from 'vitest';
import { filterItems, groupItemsByDate } from './filter';
import type { GalleryItem } from './types';

const MOCK_ITEMS: GalleryItem[] = [
  {
    id: 'a1',
    url: 'https://www.thisiscolossal.com/paper',
    title_zh: '手工纸雕热带鸟类系列',
    title_en: 'Handmade Paper Tropical Birds',
    summary_zh: '艺术家以彩纸剪裁出多件热带鸟类立体雕塑作品。',
    category: '视觉艺术',
    source_id: 'colossal',
    source_name: 'Colossal',
    media_type: 'article',
    published_at: '2026-12-22T01:00:00+00:00',
    collected_date: '2026-12-22',
    thumb_path: 'thumbs/a1.webp',
    cover_url: 'https://example.com/a1.jpg',
  },
  {
    id: 'b2',
    url: 'https://www.shortoftheweek.com/clay',
    title_zh: '黏土定格短片《微光》',
    title_en: 'Glimmer Stop-Motion Short',
    summary_zh: '一部讲述夜间修灯匠故事的定格动画短片。',
    category: '短片与动画',
    source_id: 'shortoftheweek',
    source_name: 'Short of the Week',
    media_type: 'video',
    published_at: '2026-12-21T09:00:00+00:00',
    collected_date: '2026-12-21',
    thumb_path: 'thumbs/b2.webp',
    cover_url: 'https://example.com/b2.jpg',
  },
  {
    id: 'c3',
    url: 'https://www.itsnicethat.com/poster',
    title_zh: '复古瑞士网格海报回顾展',
    title_en: 'Swiss Grid Poster Retrospective',
    summary_zh: '整理 1960 年代瑞士平面设计海报中的排版与色彩体系。',
    category: '设计与插画',
    source_id: 'itsnicethat',
    source_name: "It's Nice That",
    media_type: 'article',
    published_at: '2026-12-18T11:00:00+00:00',
    collected_date: '2026-12-18',
    thumb_path: 'thumbs/c3.webp',
    cover_url: 'https://example.com/c3.jpg',
  },
];

describe('TC-3: 全历史归档检索与多维筛选', () => {
  it('按日浏览模式下仅展示所选日期的内容', () => {
    const res = filterItems(MOCK_ITEMS, {
      viewMode: 'day',
      selectedDate: '2026-12-22',
      query: '',
      category: 'ALL',
      sourceId: 'ALL',
      mediaType: 'all',
      savedIds: new Set(),
    });
    expect(res.isGlobalSearch).toBe(false);
    expect(res.items.map((i) => i.id)).toEqual(['a1']);
  });

  it('在按日浏览模式下输入关键词时自动跨全部历史检索', () => {
    const res = filterItems(MOCK_ITEMS, {
      viewMode: 'day',
      selectedDate: '2026-12-22',
      query: '瑞士 海报',
      category: 'ALL',
      sourceId: 'ALL',
      mediaType: 'all',
      savedIds: new Set(),
    });
    expect(res.isGlobalSearch).toBe(true);
    expect(res.items.map((i) => i.id)).toEqual(['c3']);
    expect(res.matchedDayCount).toBe(1);
  });

  it('支持全部历史视图叠加分类、来源与短片筛选，并按日期倒序分组', () => {
    const allRes = filterItems(MOCK_ITEMS, {
      viewMode: 'all',
      selectedDate: '2026-12-22',
      query: '',
      category: 'ALL',
      sourceId: 'ALL',
      mediaType: 'all',
      savedIds: new Set(),
    });
    expect(allRes.items).toHaveLength(3);
    const groups = groupItemsByDate(allRes.items);
    expect(groups.map((g) => g.date)).toEqual(['2026-12-22', '2026-12-21', '2026-12-18']);

    const videoRes = filterItems(MOCK_ITEMS, {
      viewMode: 'all',
      selectedDate: '2026-12-22',
      query: '',
      category: '短片与动画',
      sourceId: 'shortoftheweek',
      mediaType: 'video',
      savedIds: new Set(),
    });
    expect(videoRes.items.map((i) => i.id)).toEqual(['b2']);
  });

  it('支持跨日期收藏视图筛选', () => {
    const savedRes = filterItems(MOCK_ITEMS, {
      viewMode: 'saved',
      selectedDate: '2026-12-22',
      query: '',
      category: 'ALL',
      sourceId: 'ALL',
      mediaType: 'all',
      savedIds: new Set(['b2', 'c3']),
    });
    expect(savedRes.items.map((i) => i.id)).toEqual(['b2', 'c3']);
  });

  it('手动删除/隐藏的条目会在所有视图和全局搜索中被排除', () => {
    const hidden = new Set(['a1', 'c3']);
    const allRes = filterItems(MOCK_ITEMS, {
      viewMode: 'all',
      selectedDate: '2026-12-22',
      query: '',
      category: 'ALL',
      sourceId: 'ALL',
      mediaType: 'all',
      savedIds: new Set(['a1', 'b2']),
      hiddenIds: hidden,
    });
    expect(allRes.items.map((i) => i.id)).toEqual(['b2']);

    const searchRes = filterItems(MOCK_ITEMS, {
      viewMode: 'day',
      selectedDate: '2026-12-22',
      query: '瑞士',
      category: 'ALL',
      sourceId: 'ALL',
      mediaType: 'all',
      savedIds: new Set(),
      hiddenIds: hidden,
    });
    expect(searchRes.items).toEqual([]);
  });
});
