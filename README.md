# 每日创意画报 · Creative Daily

周一到周五每天早上 8:00 自动收集你 Chrome「创意审美设计」书签夹的新更新，生成带完整历史和全局搜索的 HeroUI 静态视觉画廊，并通过 Bark 推送到手机，点一下直接开逛。

## 核心特点

- **封面大图 WebP 本地缓存**：抓取时自动压缩为 720px 宽 WebP 随静态站发布，手机不开代理也能秒开，往期不裂图。
- **双语标题 + 单分类 + 客观摘要**：基于文章正文与标签上下文产出自然中文标题、5 选 1 分类和纯客观内容摘要（无主观导读话术）。
- **完整历史与全局搜索**：HeroUI v3 静态画廊保留每日归档，支持按日翻期、全部历史时间流、跨全部历史实时搜索、分类/来源/短片筛选和本地星标收藏导出。
- **云端自动运行 + Bark 推送**：GitHub Actions 在部署完 GitHub Pages 后再发 Bark，点击通知直达当天画廊。

## 上线只需 3 步

1. **推送到 GitHub 仓库**，在仓库 `Settings → Pages` 中将 Source 设为 **GitHub Actions**。
2. **在 `Settings → Secrets and variables → Actions → Secrets` 填入**：
   - `BARK_URL`（你的 Bark 推送地址，如 `https://api.day.app/你的Key`；也可以拆填 `BARK_KEY`）
   - `LLM_API_KEY`、`LLM_BASE_URL`、`LLM_MODEL`（任意 OpenAI 兼容接口；可选填 `LLM_FALLBACK_*` 备用）
3. 在 `Actions → Creative Daily` 点一次 **Run workflow** 验证即可，之后每周一至周五早上 8:00 自动运行。

## 邮件订阅源（mymind / Creative Review / Le Cinéma Club / BOOOOOOOM）

这几个站拦截云机房 IP 或开了人机验证，所以改为读取它们的官方邮件订阅：

- 用专用 Gmail 订阅这 4 份邮件，GitHub Actions 每天通过 IMAP **只读**访问该邮箱，把邮件拆成画廊条目。
- 退订、偏好设置等链接一律不访问；邮件不会被标记已读、删除或移动。
- 需要的 Secrets：`NEWSLETTER_IMAP_USER`（邮箱地址）、`NEWSLETTER_IMAP_PASSWORD`（Gmail 应用专用密码）。
- 识别规则在 `sources.json` 里（`from_contains` 匹配发件人，`target_hosts` + `link_pattern` 过滤文章链接）。

## 本地使用与同步 Chrome 书签

```bash
# 安装 Python 环境并试跑一次（不发 Bark）
uv venv --python 3.12 && uv pip install -e ".[dev]"
.venv/bin/python -m src.main --dry-run

# 构建并本地预览 HeroUI 画廊
cd web && npm install && npm run build && npm run preview

# 以后在 Chrome「创意审美设计」夹里加了新书签，本地一键同步：
.venv/bin/python scripts/sync_bookmarks.py --apply
```
