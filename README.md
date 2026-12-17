# DailyWorkHorse

三个信息源各有各的定时任务，各自产出成稿并经 **PushPlus** 推一条微信通知：

| 名义定时（北京时间） | 实际触发窗口（北京时间，实测） | 信息源 | 内容 | 去哪儿 |
|----------------------|------------------------------|--------|------|--------|
| **08:00** | 顺延数小时不等 | GitHub Trending | 近 24 小时新增 stars Top10 + 大模型中文摘要与前三深度解读 | 微信公众号长图文、小红书图卡 |
| **15:10** | 常在次日凌晨 01:00–03:30 | A 股主力资金流 | 25 秒竖屏视频：行业与个股的资金赛跑 | 小红书视频笔记 |
| **20:30** | 顺延数小时不等 | 人设主题（`persona.md`） | 每天一个主题的观点图卡：封面钩子 + 3–5 页观点 + 互动收尾 | 小红书图文笔记 |

> ⚠️ GitHub Actions 的 `schedule` 是尽力而为，本账号实测常晚点 7–10 小时：
> `market.yml` 的 cron `10 7 * * *`（名义 15:10）近 30 次实际都落在
> 16:58–19:26 UTC，即**北京时间次日凌晨 00:58–03:26**。上表已按此标注。
>
> 行情为什么排在下午：视频画的是**当日**分钟级资金流曲线，必须等 A 股 15:00
> 收盘，卡在 15:00 整点会丢掉尾盘集合竞价。晚点数小时不影响——**交易日闸门
> 以接口返回的交易日为准**：凌晨拿到的昨日完整曲线照样发布，并按那个交易日
> 落款；陈旧超过 4 个日历日的曲线（长假或上游缓存卡死）才会被拒绝。
>
> 行情源只认完整交易日——曲线末点必须到 15:00（全天 240 个点，午休留空）。
> 半天的曲线画出来和全天的一模一样、看不出是残的，所以宁可不出片。周末与
> 收盘前手动触发都会干净跳过（运行仍算成功）；但**交易日**的曲线不完整会让
> 这次运行失败，因为那天本该出片，静默跳过等于漏发一期还没人知道。另有
> 静默断流守卫：行情视频连续 3 个工作日没有产出时，运行同样判失败并推
> timeSensitive 级通知，避免 2026-11 那种断流 10 个交易日却每天读成
> 「正常周末」的事故再次无声发生。

各趟运行共用同一个站点，只更新本次产出成稿的平台。总览页按平台展示本期和往期，
并逐条标出日期。

> 说明：GitHub 没有官方“全站日增 stars Top10”接口。本榜单是 Trending 综合榜与主流语言榜候选池内的日增排名，并非全 GitHub 的数学全量榜。

> 通知走 PushPlus 官方公众号；你自己的个人未认证公众号继续做内容经营，互不冲突。

## 半自动分发

个人未认证订阅号拿不到公众号发布 API，小红书也不对个人开放笔记接口，
所以自动化边界划在**成稿**上：机器做到 100% 成品，你只负责最后一次粘贴上传。
设计取舍与后续升级路径见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

每天产出的 `dist/` 结构：

```
dist/
  index.html          # 分发总览，手机上打开这一页
  wechat_mp/
    index.html        # 分字段复制、下载封面
    article.html      # 独立 HTML 成稿
    article.md        # 备用 Markdown 成稿
    cover.png         # 900×383 头条封面
    meta.json         # 供总览页扫描的说明
  xhs/
    index.html        # 分字段复制、批量下载图卡
    card_01..06.png   # 1080×1440 竖版图卡
    note.txt          # 完整笔记存档（标题 + 正文 + 话题）
    meta.json
  xhs_video/
    index.html        # 页内可直接播放，分字段复制
    market.mp4        # 1080×1920 竖屏，H.264 + 配音与背景音乐
    note.txt          # 完整笔记存档
    meta.json
  xhs_topic/
    index.html        # 分字段复制、批量下载图卡
    card_01..NN.png   # 1080×1440 竖版图卡（封面 + 观点页 + 互动收尾）
    note.txt          # 完整笔记存档
    meta.json
  xhs_script/
    index.html        # 分字段复制、批量下载图卡
    card_01..NN.png   # 1080×1440 竖版图卡（深色示波器风：封面 + 攻略页 + 互动收尾）
    script.json       # 当期脚本 JSON（两步跑法的交接物，可改后 --script-file 重渲染）
    note.txt          # 完整笔记存档
    meta.json
```

发布流程（每项约 30 秒）：

1. 从 PushPlus 通知打开**分发总览**
2. 公众号：复制标题与正文 → 粘贴到编辑器 → 上传封面 → 群发
3. 小红书图文：按角标顺序上传 6 张图卡 → 分别复制标题、正文、话题 → 发布
4. 小红书视频：下载 mp4 → 选「视频笔记」上传 → 复制标题、正文、话题 → 发布
5. 小红书主题：按序号上传图卡 → 分别复制标题、正文、话题 → 发布
6. 小红书脚本：按序号上传图卡 → 分别复制标题、正文、话题 → 发布

成稿页把标题、正文、话题拆成了独立的复制按钮，对应发布后台的各个输入框，
省得在手机上从一大段文本里选中切分。

图卡自动排版：封面含 Top5 预告，前三名各一张详情卡，第 4–10 名两张列表卡。
中文字体没有 emoji 字形，渲染时会自动剥离表情符号，避免出现豆腐块。

Actions 的 `drafts-*` Artifact 保存每期完整素材 **7 天**，到期 GitHub 自动删。
GitHub Pages 由 `gh-pages` 分支提供。本期入口是 `<platform>/index.html`。
当新成稿与线上本期不同时，发布先将原成稿的文案、素材和元数据归档到
`<platform>/archive/<YYYY-MM-DD>-<slug>/`。日期取原成稿的 `meta.json`，
标题转小写，非英文字母或数字替换成连字符，最多 40 个字符。没有英文字母或数字时
使用标题的短哈希，目录重名时追加 `-2`、`-3` 等编号。
首次发布或成稿内容完全相同时跳过归档。

在分发总览对应平台下方，或本期成稿页底部的「往期」区，按日期从新到旧
点击标题即可打开归档成稿，照常复制字段和下载素材。站点以单提交发布，归档内容随站点保存。

## 内容长什么样

公众号长图文：

- 标题：`开源升温榜｜今日增长最快的 10 个 GitHub 项目`
- HTML 卡片排版，适配微信移动端阅读
- **前三观察**：中文摘要 + 是什么 / 上涨原因 / 适合关注
- **第 4–10 名**：仓库链接、日增★、语言、总星、中文一句话总结

小红书笔记：

- 标题由大模型另出一版钩子式短句（限 20 字），备选标题附在成稿页
- 图卡承载信息主体，正文保留完整项目名以命中站内搜索
- 话题标签自动生成，覆盖开源、语言、应用方向

A 股资金流视频（1080×1920，约 25 秒）：

- 封面：三大指数 + 当日资金之最
- 第一段：申万一级行业的资金赛跑，看钱从哪个行业流到哪个行业
- 第二段：个股赛跑，落到具体标的
- 条长是**当日累计**主力净流入，名次随分钟推进真实翻转——开盘领先的行业
  常在尾盘被反超，这是静态榜单给不了的东西
- 标题与正文直接由数据拼出，不走 LLM：这里全是事实，没有可改写的余地

> 视频每帧都挂免责声明。观众可能从任意一帧划入，声明只放片尾等于没放。

人设主题图卡（`persona.md` + 每天一个主题）：

- 前两条管线是「数据在说话」，这条是「你在说话」：全部内容由大模型按
  `persona.md` 里的人设（身份、口吻、选题池、禁区）写成
- 卡片结构：封面大字钩子 → 3–5 页观点（每页一个小标题 + 展开）→ 深色
  互动收尾卡（提问引导评论 + 免责声明）
- 主题两个来源：**手动指定**（GitHub App 里触发 Topic workflow 填一句话，
  或本地 `--topic "..."`）＞ **自动选题**（从 persona.md 的选题池 + 当日
  GitHub Trending 素材里定切入点，并自动避开上一期发过的主题）
- 视觉走暖色纸感，与前两条的深青、白底刻意拉开——三条管线不像同一个号发的
- 配色、栏目名、免责声明都来自 persona.md；LLM 连续两次输出不合格就当次
  失败并发运行报告，**没有**人设口吻的兜底稿可降级

### 爆点脚本图文（xhs_script）

- 定位：前一条主题是「你在说话」，这条是「你在拆热点」——每天从 AI 热点里
  找切入点（GitHub Trending + Hacker News，按 AI 关键词过滤），结合
  `experiences.md` 亲身经历素材库，产出 1 份**攻略**脚本再渲染成图卡。
  第一期复盘的结论（文案注水没干货、图全是文字）写进了生成约束：
  **每页必须带一个具体物**（工具名 / 命令 / 数字 / 步骤 / 截图 / 对比表），
  禁止纯观点页。
- 结构：封面（热点 chip + 大字钩子 + 身份小字 + 可选封面配图）→
  默认 3–5 页攻略 → 互动收尾卡。
  生成时可用 `--pages 10` 指定正文页数（3–12 页，不含封面和收尾）。
  重渲染脚本最多保留 12 页正文，超过时打印警告。封面 `hot_ref` 最多 20 字。
  攻略页按 `type` 分五种卡型：
  - `point`：观点页（老形态，正文 60–130 字）；
  - `screenshot`：截图页，截图占主要内容区约三分之二（新版主题）（页级 `image` 路径优先，
    页级 `experience_id` 对应素材有截图时自动用它），图下 2–3 行说明；
  - `table`：对比表页（`columns` 2–4 列、`rows` 3–6 行、单元格 ≤20 字）；
  - `steps`：步骤页（3–5 步，每步 ≤40 字，青绿圆序号竖排连线）；
  - `checklist`：清单页（3–5 条，每条 ≤30 字，青绿方框打勾样式）。
  生成约束里要求至少 1 页 `screenshot`/`table`、至少 1 页
  `steps`/`checklist`；`type=table` 等载荷缺失会在解析时报错重试。
- 截图路径约定：页级 `image` 与顶层 `cover_image` 都写**相对仓库根**的
  路径，图片放 `assets/screenshots/`（素材库条目的 `截图` 字段同款约定）。
  路径不存在时置空并记日志、按无图排版，不算失败——图可以后补再重渲染。
- 文风纪律写进了 prompt：禁用空话词表（「很多人」「越来越」「不难发现」
  「值得思考」「在我看来」「或许」「一定程度上」），每页形容词 ≤2 个；
  数字只能来自素材库或「主人给定的补充数字」（`SCRIPT_EXTRA_NUMBERS`
  环境变量，没有就不写数字）；顶层 `angle` ≤50 字（封面两行容量）。
- 默认图卡风格为 `dark2`（深蓝底、亮青绿与琥珀强调色）。
  可设 `SCRIPT_THEME=dark` 切回旧版深色示波器，或 `SCRIPT_THEME=light`
  选米白底、薄荷绿与荧光黄风格。
  非法值会记日志并回退到 `dark`。
- `dark2` 和 `light` 保留右下页码并加顶部进度条。脚本里可在
  `titles[0].text` 和页 `heading` 用 `**关键词**` 加色块，复制文案时只保留
  纯文本。截图默认采用 `cover-top`，以顶部 4:3 区域为裁切基准铺满
  960 像素宽。可在页级 `image` 同层或封面 `cover_image` 同层设
  `"image_fit": "contain"` 以保留整张原图。
- 选题两个来源：**手动指定**（Script workflow 输入框，或本地 `--topic`）＞
  **热点扫描**（自动避开上一期发过的主题）；素材库为空时只用热点，不编造
  亲身经历
- 产物目录 `dist/xhs_script/`；`xhs_script` 不在默认平台里，只在
  `ENABLED_PLATFORMS` 显式写出或 Script workflow 下运行
- LLM 连续两次输出不合格就当次失败并发运行报告，没有兜底稿（同主题管线）

**两步跑法**（「写脚本」和「制卡」可以交给两个 agent 分头做）：

1. 先出脚本：`ENABLED_PLATFORMS=xhs_script python main.py --dry-run`
   （想指定热点就加 `--topic "..."`）。产物里多一份
   `dist/xhs_script/script.json`——当期脚本的完整 JSON：`ScriptCopy` 全部
   字段，另加 `date`、`topic_override`、`source_note` 和
   `experiences_used`（被页面引用的素材条目，含截图路径）。
2. 改稿或补完素材截图后只重渲染：
   `python main.py --platforms xhs_script --script-file dist/xhs_script/script.json --dry-run`。
   不扫热点、不调 LLM，校验失败会报可读错误；素材按页面 `experience_id`
   回 `experiences.md` 重查（补了截图路径不用重跑脚本），库里已删的条目
   用 JSON 里的 `experiences_used` 快照兜底。`--platforms` 等价于临时设置
   `ENABLED_PLATFORMS`，与 `--script-file` 同时给出时以 `--platforms` 为准。

**对照预览**：以下命令用收录的同一期 8 张图卡素材，在
`dist-preview/xhs_script_<theme>/` 下分别生成预览，首页为
`dist-preview/index.html`。

```sh
SCRIPT_THEME=dark2 python -m tools.preview --script-only
SCRIPT_THEME=light python -m tools.preview --script-only
SCRIPT_THEME=dark python -m tools.preview --script-only
```

## 一次性配置

### 1. PushPlus

1. 微信关注公众号 **「pushplus 推送加」**
2. 打开 [pushplus.plus](https://www.pushplus.plus) 登录，复制 **token**
3. **完成实名认证**（未实名会报错 code 905）：[https://verify.pushplus.plus](https://verify.pushplus.plus)

### 2. 大模型

脚本自动识别接口风格：

- `LLM_API_BASE` 含 `anthropic` → 走 Anthropic Messages（如 MiniMax）
- 否则 → 走 OpenAI `chat/completions`

| 平台 | `LLM_API_BASE` | `LLM_MODEL` |
|------|----------------|-------------|
| MiniMax | `https://api.minimaxi.com/anthropic` | `MiniMax-M3` |
| DeepSeek | `https://api.deepseek.com` | `deepseek-chat` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o-mini` |

### 3. 人设文件 persona.md

「小红书·主题」管线唯一的内容依据，仓库根目录已放好带注释的模板：

1. 把 `persona.md` 里的示例换成你自己的信息：我是谁、对谁说话、口吻、
   常聊领域与选题池、禁区
2. 「固定栏目名」「免责声明」两节会被程序直接读取（各留一行实值，说明
   文字删掉）；其余各节是给大模型看的人设上下文
3. 不填这个文件，`xhs_topic` 那趟会以配置错误失败——这是故意的，没有
   人设就没有这条管线存在的意义

选题两个入口：GitHub App 里手动触发 **Topic** workflow 填一句话主题；
或者什么都不填，到点自动从选题池 + 当日 GitHub Trending 里定题（并避开
上一期刚发过的）。

### 4. GitHub Secrets

仓库 → **Settings → Secrets and variables → Actions → New repository secret**，添加：

| Name | 说明 |
|------|------|
| `PUSHPLUS_TOKEN` | PushPlus token |
| `LLM_API_KEY` | 大模型 API Key |
| `LLM_API_BASE` | API Base URL（不要末尾多余路径以外的 `/chat/completions`） |
| `LLM_MODEL` | 模型名 |

想让每趟 Actions 跑完往 iPhone 推一条 **Bark** 通知（成功/失败/空跑都会发，
点开直达分发总览或运行日志），再加：

| Name | 说明 |
|------|------|
| `BARK_URL` | Bark 推送地址，形如 `https://api.day.app/<设备key>`。iPhone 安装 Bark App 后，把首页复制的完整地址原样填入 |

推送文案按运行结果适配：成稿就绪 → 常规级别，点开直达分发总览；今天没得发
（周末行情）→ passive 不亮屏；运行失败 → timeSensitive，可穿透专注模式，
点开直达运行日志。不配 `BARK_URL` 就不推送，成稿照常发布，推送步骤失败也
不会把整趟标红。

可选的仓库 **Variables**（Settings → Secrets and variables → Actions → Variables）：

| Name | 说明 |
|------|------|
| `ENABLED_PLATFORMS` | 启用哪些平台，逗号分隔，留空为全部默认。可选 `wechat_mp`、`xhs`、`xhs_video`、`xhs_topic`、`xhs_script`。只做公众号就填 `wechat_mp` |

`xhs_topic`（人设主题图文）**不在默认全开之列**：它依赖仓库根目录的
`persona.md` 且每天多花一次 LLM 调用，只有显式启用（`ENABLED_PLATFORMS`
里写上，或由 Topic workflow 跑）才会运行。`xhs_script`（爆点脚本图文）
同理，还额外依赖 `experiences.md` 素材库与两个热点源。关掉某个平台连带
就跳过它背后的信息源：只填 `wechat_mp,xhs` 时不会去打行情接口，也不会碰
persona.md。`xhs_video` 的行情数字全部直接取自接口、不经大模型改写；只有
视频配音的口播稿会用一次大模型把当日事实说顺口，没配 `LLM_API_KEY` 时
自动退回纯数据拼的兜底稿，不影响出片。

`experiences.md`（爆点脚本的素材库）怎么填：仓库根目录已有模板，每个
条目一个 `## ` 小节，写清 `id`、`日期`、`场景`、`做了什么`、`结果`、
`教训或结论`、`截图`（放 `assets/screenshots/`，可空）、`标签`、
`status`。`status: 示例` 的占位条目加载时会被跳过，改成 `ok` 才会被采用；
文件不存在也不算配置错误，管线会只用热点、不编造亲身经历。顺手把
`persona.md` 的「免责声明」一行也填上（脚本管线的口径，如「以上是我
个人的实践和观点，有问题欢迎评论区指正。」）；不填时 scriptcards 会
用这句默认文案，不会落到行情管线的「不构成投资建议」上。

### 5. 打开 Actions 与 Pages

1. 到 **Actions** 页启用工作流
2. 手动试跑一次 **GitHub Trending**，让它建出 `gh-pages` 分支
3. 到 **Settings → Pages → Build and deployment → Source** 选
   **Deploy from a branch**，分支选 **`gh-pages` / (root)**

> ⚠️ 若你之前把 Source 设成了 **GitHub Actions**，这一步必须改过来。
> 站点现在由工作流直接推到 `gh-pages` 分支——只有让内容**留在分支上**，
> 两趟运行才能各自更新自己那部分而不互相覆盖。

两个工作流：

| 工作流 | 定时（UTC） | 名义北京时间 | 平台 |
|--------|-------------|--------------|------|
| `GitHub Trending` | `0 0 * * *` | 08:00 | `wechat_mp,xhs` |
| `Market Flow` | `10 7 * * *`（备 `35 7 * * *`） | 15:10（备 15:35） | `xhs_video` |
| `Topic` | `30 12 * * *` | 20:30 | `xhs_topic` |
| `Script` | 手动触发 | — | `xhs_script` |

四个工作流都调用同一个可复用工作流 `publish.yml`，装环境、跑测试、取回站点、生成、
推分支的步骤只维护一份（`Script` 暂只有手动触发，定时节奏等主人确认后再开）。
GitHub 调度可能延迟数分钟甚至数小时、偶尔整点跳过
（本账号实测 `Market Flow` 常晚点 7–10 小时，实际跑在北京时间次日凌晨）；
`Market Flow` 另排了 15:35 的备用触发兜底，同日多跑以同内容单提交强推，
无副作用。行情那路的交易日闸门以接口返回的交易日为准，运行晚到凌晨
也不影响出片。

`Topic` 支持手动触发并带一个 `topic` 输入框：在 GitHub App 里点开
**Actions → Topic → Run workflow**，把今天想聊的主题填进去即可（一句话，
留空则自动选题）。定时触发没填主题时同样走自动选题。

> 东方财富的行情接口在 GitHub 托管 runner（境外 IP）上**已验证可达**：
> CI 日志里能看到真实的 `trading_date` 返回。早先担心的限流问题实测为
> 突发限流（打快了关几分钟 IP），按当前节奏一次采集几十个请求没有问题。

## 本地试跑（macOS / Linux）

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# 编辑 .env 填入真实值后：
# 临时注入环境变量再运行，或直接依赖 .env
export PUSHPLUS_TOKEN="..."
export LLM_API_KEY="..."
export LLM_API_BASE="https://api.deepseek.com"
export LLM_MODEL="deepseek-chat"
python main.py
```

只生成素材、不推送：

```bash
python main.py --dry-run
open dist/index.html
```

只跑行情视频那一路（不联网调大模型，几十秒出片）：

```bash
export ENABLED_PLATFORMS="xhs_video"
python main.py --dry-run
open dist/xhs_video/index.html
```

只跑人设主题那一路（需要 LLM key 与已填写的 persona.md）：

```bash
export ENABLED_PLATFORMS="xhs_topic"
python main.py --dry-run --topic "今天想聊的主题"
open dist/xhs_topic/index.html
```

只跑爆点脚本那一路（需要 LLM key、persona.md；素材库
`experiences.md` 可为空，空时只用热点）：

```bash
export ENABLED_PLATFORMS="xhs_script"
python main.py --dry-run --topic "今天想蹭的热点或角度"   # 可省略，省略则扫当日 AI 热点
open dist/xhs_script/index.html
```

本地通过 `--publish` 发布到 gh-pages，与 Actions 共用发布函数。发布会取回线上站点，
按上述规则将被替换的成稿保存到 `<platform>/archive/<YYYY-MM-DD>-<slug>/`，
再更新本期和总览。终端会显示归档日期、标题和路径，或说明为何跳过。

```bash
export ENABLED_PLATFORMS="xhs_script"
export GIT_PROXY="http://127.0.0.1:7897"   # 本机直连 GitHub 超时才需要
python main.py --publish
```

`--publish` 与 `--dry-run` 互斥（同时给会报参数错误）；origin 取
`git remote get-url origin`。`GIT_PROXY` 只以 `-c http.proxy=… -c https.proxy=…`
传给发布那几条 git 命令，不写进 git config，CI 行为不变。本地没配
`PUSHPLUS_TOKEN` 时会跳过微信推送并提示一句，运行照常收工（退出码 0）；
token 配了但发送失败仍按原样报错。发布任一步失败（取回站点、本地产物
校验、推送）都给出可读错误，线上分支不动。

只调排版，不联网也不消耗 LLM 额度（用内置的压力测试夹具：超长仓库名、超长与超短
摘要、缺失字段）：

```bash
python -m tools.preview
open dist-preview/index.html
```

## 文件说明

按 `采集 → 加工 → 内容对象 → 渲染 → 投递` 分层，设计与后续多平台扩展见
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

```
main.py                      # CLI 入口（--dry-run / --publish / --topic）
pipeline.py                  # 编排：逐信息源采集加工 → 逐平台渲染 → 逐平台投递
core/                        # 内容模型、LLM 客户端、配置、控制台
persona.md                   # 人设：xhs_topic / xhs_script 管线的内容依据（需要你填写）
experiences.md               # 亲身经历素材库：xhs_script 管线的可信度支点（真实条目 + 格式示例）
sources/github_trending.py   # 采集：抓取、去重、按日增 stars 重排
sources/market.py            # 采集：东财板块与个股的分钟级主力资金流
sources/hot.py               # 采集：GitHub Trending + Hacker News 的 AI 热点扫描
sources/topic.py             # 选题：读人设、定主题（手动/自动）、组装
sources/script.py            # 选题：热点 + 素材库组合、组装 ScriptBundle
sources/persona.py           # 公共：persona.md 加载解析、上一期标题回读
sources/experiences.py       # 素材库加载（status: ok 才采用，示例跳过）
enrich/editorial.py          # LLM 中文摘要与 Top3 深度解读
enrich/social.py             # LLM 小红书钩子标题、导语、话题标签
enrich/topic.py              # LLM 按人设写整期主题内容
enrich/script.py             # LLM 按热点 + 素材库写爆点脚本
renderers/article.py         # 公众号长图文 HTML + 900×383 封面
renderers/carddeck.py        # 小红书 1080×1440 图卡组 + 笔记正文
renderers/marketvideo.py     # 行情竖屏视频的帧序列与笔记文案
renderers/topiccards.py      # 人设主题图卡组 + 笔记正文
renderers/scriptcards.py     # 爆点脚本图卡组（示波器风）+ 笔记正文
renderers/encode.py          # 帧序列 → MP4，缺 ffmpeg 时降级 GIF
renderers/fonts.py           # 字体加载、中英混排折行、emoji 剥离
renderers/theme.py           # 共用色板与字体栈
channels/bundle.py           # 成稿包与平台通用发布页
channels/overview.py         # 分发总览页
channels/pushplus.py         # 微信消息通知
channels/ghpages.py          # 本地与 Actions 共用的 gh-pages 发布和归档
tools/preview.py             # 压力测试夹具本地预览，调排版用
requirements.txt
.env.example
.github/workflows/
  publish.yml                # 可复用：装环境 → 测试 → 取回站点 → 生成 → 推分支
  github-trending.yml        # 08:00 触发，平台 wechat_mp,xhs
  market.yml                 # 15:10 触发，平台 xhs_video
  topic.yml                  # 20:30 触发，平台 xhs_topic，支持填今日主题
  script.yml                 # 手动触发，平台 xhs_script，支持填今日热点
tests/
```

## 以后升级投递方式

各平台的投递档位由 `<PLATFORM>_TIER` 环境变量控制，目前只实现 `bundle`（成稿包）。
若日后拿到**已认证服务号**，可实现 `api` 档位走公众号官方发布接口，
内容与渲染层无需改动。详见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)。

若开通 PushPlus 会员并绑定自己的公众号，也可在 PushPlus 后台把默认渠道改掉，
或在请求里指定对应 `channel`/`webhook`，通知链路可复用。

小红书没有官方发笔记接口（开放平台只覆盖电商、广告与数据读取），因此不存在
「等资质到位就能走 API」的路径，全自动发布只能靠浏览器自动化，且有账号风险。
权衡见 [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) 的待决策项。
