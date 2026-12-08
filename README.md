# 人生经纬 · 帝王足迹（Imperial Life Traces）

[![Live Site](https://img.shields.io/badge/在线访问-life--coordinates.vercel.app-9b3025)](https://life-coordinates.vercel.app/)
[![Interactive Slides](https://img.shields.io/badge/研究汇报-在线幻灯片-8c6223)](https://life-coordinates.vercel.app/slides/)
[![License: MIT](https://img.shields.io/badge/License-MIT-2a241e.svg)](LICENSE)

**人生经纬**是一个结合大语言模型史料抽取与历史地理考证的数字人文项目。项目从《清高宗实录》《明神宗实录》及相邻朝次编年史料中提取清乾隆帝（爱新觉罗·弘历）、明万历帝（朱翊钧）一生亲临的时空记录，经逐字引文校验、多轮独立复核与历史地名三级精度定位后，呈现在交互式地图与时间线上。每条足迹均附原始卷次、农历干支纪日与史料原句出处。

**在线入口**：[乾隆出巡（默认首页）](https://life-coordinates.vercel.app/) · [乾隆全量足迹总图](https://life-coordinates.vercel.app/qianlong/footprints/) · [万历足迹地图](https://life-coordinates.vercel.app/wanli/) · [双帝总览选择页](https://life-coordinates.vercel.app/home/) · [研究汇报在线幻灯片](https://life-coordinates.vercel.app/slides/)

---

## 核心成果与公开数据集

仓库 [`data/`](data/) 目录直接提供核验完毕的公开数据集与前端地图快照，无需重跑大模型即可直接用于史学检索、空间分析或静态站构建。

| 人物 | 史料跨度 | 已定位足迹 | 地点待定 | 日期待考 | 精选专题 | 公开数据文件 |
| --- | --- | ---: | ---: | ---: | --- | --- |
| **清高宗 · 乾隆**（1711—1799） | 《清圣祖实录》《清世宗实录》《清高宗实录》（1,500 卷全量）《清仁宗实录》 | **6,153** | 759 | 108 | 20 次出巡、119 条深度考据史事 | [出巡专题 JSON](data/qianlong-journeys.json) · [足迹 CSV](data/qianlong-footprints.csv) · [地图 JSON](https://life-coordinates.vercel.app/qianlong/footprints.json) · [行程 JSON](https://life-coordinates.vercel.app/qianlong/routes.json) |
| **明神宗 · 万历**（1563—1620） | 《明穆宗实录》《明神宗实录》 | **291** | 0 | 3 | 17 次跨城谒陵与巡幸 | [足迹 CSV](data/wanli-footprints.csv) · [地图 JSON](https://life-coordinates.vercel.app/wanli/footprints.json) · [行程 JSON](https://life-coordinates.vercel.app/wanli/routes.json) |

### 乾隆出巡专题（`/qianlong/`）

乾隆首页默认展示**二十次核心出巡专题**（[`data/qianlong-journeys.json`](data/qianlong-journeys.json)），按五大空间体系组织：
1. **六次南巡与运河河工**：串联清口黄淮交汇、高家堰、徐州荆山桥、韩庄闸及海宁海塘阅工现场，还原乾隆二十二年（1757）由河工视察牵出的豫东四县赈灾政局。
2. **四次盛京东巡**：谒永陵、福陵、昭陵与盛京故宫驻跸。
3. **北巡与木兰秋狝**：避暑山庄（热河行宫）驻跸、六世班禅觐见与马戛尔尼使团万树园赐宴礼仪辨读。
4. **五台山西巡**：沿途行宫连续驻留干支核算。
5. **地方巡幸与河工**：嵩山、曲阜、津淀与畿辅治水专程。

每张史事卡片记录事件叙述、古今地名、农历干支纪日（`year`）、校勘排序日期（`date`）、关联原始足迹编号（`footprintId`）、按连续到离干支核实的驻留天数，以及实录、清宫《上谕档》、西文使团档案或传世文物题记的对读辨析。乾隆一生全部 6,153 条已定位记录与 759 条待考记录可在 `/qianlong/footprints/` 检索。

---

## AI 史料数据工程方法

为防止大语言模型在古籍抽取中编造引文、混淆施动主语或臆测已湮灭古地名，项目采用四阶证据校验管线：

```mermaid
flowchart LR
    A["多源实录校勘<br/>1,500 卷目录指纹绑定"] --> B["大模型按卷抽取<br/>原句逐字连续匹配校验"]
    B --> C["独立上下文双轮复核<br/>辨析施动主语与已发生时态"]
    C --> D["历史地理三级定位<br/>具体遗址 → 州县 → 城市 / 待考"]
```

1. **多源文本与版本指纹**：以中研院汉籍电子文献卷目为基准，结合殆知阁分卷转录切批，缺字与拒收卷回查中研院原卷及故宫博物院年表，每批结果记录输入文本 SHA-256 指纹。
2. **原句逐字硬校验**：模型返回的 `quote` 必须是输入原文中的连续子串，不改简繁、不跳字拼接；程序逐字比对失败即拒绝入库。
3. **古文语法与主语独立复核**：第二轮模型在不继承首轮推理链的独立上下文中复核行动者与时态——严格排除“遣官代祭”“拟议未行”“礼部仪注”及臣工奏报（例如《清高宗实录》卷 537“随遣步军统领衙门员外观音保，微服前往，密行访查”，由“遣”字判定微服暗访者为员外郎观音保，避免误记为乾隆微服出巡）。
4. **三级地理精度降级机制**：对照清代舆图、专书与现代行政区划，经高德地理编码输出 `GCJ-02`（国测局坐标系）坐标。仅在确证遗址或现存建筑时标为**具体地点（`site`）**；行宫营站旧址已湮灭但所属州县明确时降级标为**州县级（`county`）**或**城市级（`city`）**并在界面显式标注精度；无法确证今地的古地名统一归入**地点待考**列表，绝不凭现代同名村落强行落点。

---

## 研究汇报与演示文稿

仓库 [`output/`](output/) 目录收录了项目的完整课程研究汇报幻灯片与配图资产，构建静态网站时会自动将 HTML 互动幻灯片发布至 `/slides/`：

- **交互式网页幻灯片（16:9 宣纸舆图古籍风）**：[`output/乾隆行踪｜AI与人文研究汇报.html`](output/乾隆行踪｜AI与人文研究汇报.html)（支持键盘方向键翻页、页内卡片交互切换与全屏放映；在线访问：[life-coordinates.vercel.app/slides/](https://life-coordinates.vercel.app/slides/)）
- **研究汇报 PPTX（9 页完整详版）**：[`output/乾隆行踪｜AI与人文研究汇报.pptx`](output/乾隆行踪｜AI与人文研究汇报.pptx)（涵盖四阶防幻觉管线、三级地理降级、6,153 条足迹量化分布、“遣”字训诂细读、徐州阅河与豫东赈灾上谕连读、马戛尔尼与六世班禅多源档案互证）
- **课程汇报 PPTX（10 页精炼版）**：[`output/人生经纬｜AI与人文课程汇报.pptx`](output/人生经纬｜AI与人文课程汇报.pptx)（聚焦从单一地理坐标追问历史因果与史料边界的课堂演示版）
- **配图与书影资产**：[`output/qianlong-assets/`](output/qianlong-assets/)（含系统地图实景、实录书影、《乾隆南巡图》、《万树园赐宴图》等汇报配图）

---

## 仓库目录结构

```text
.
├── data/
│   ├── qianlong-journeys.json      # 乾隆 20 次出巡、119 条考据史事专题数据
│   ├── qianlong-footprints.csv     # 乾隆 7,020 条足迹总表（含已定位、地点待定、日期待考）
│   ├── wanli-footprints.csv        # 万历 294 条足迹总表
│   └── maps/                       # 前端构建直接读取的公开 JSON 压缩快照（.json.gz）
├── site/                           # 共用静态地图渲染器与站点构建脚本（Node.js 零外部依赖）
│   ├── build.mjs                   # 从 data/maps/ 快照构建完整生产站点（含 /slides/）
│   ├── build-local.mjs             # 从本地重跑产物或 examples/ 样本构建站点
│   ├── home.mjs                    # 宣纸朱砂风格首页模板
│   ├── life-trace.mjs              # 高德 JS API 2.0 交互地图、时间线与回放渲染器
│   └── examples/                   # 供无完整数据时调试渲染器的最小样本
├── wanli/
│   ├── 地标参考.json                # 明代宫殿、坛庙、城门与十三陵 44 处受控坐标字典
│   ├── *.py                        # 万历实录抽取、复核、补定位与跨城检索管线
│   └── README.md                   # 万历数据抽取与复核说明
├── qianlong/
│   ├── 地名参照.json                # 清代行宫与王府旧址人工考订参照表
│   ├── *.py / 运行.sh              # 乾隆 1,500 卷实录下载、抽取、范围/日期/地理核对与编排管线
│   └── README.md                   # 乾隆数据工程完整运行说明
├── output/                         # 研究汇报 HTML 交互幻灯片、两份 PPTX 演示文稿与图档
├── .env.example                    # 环境变量配置模板
└── vercel.json                     # Vercel 零安装静态构建配置
```

---

## 本地运行与构建

### 1. 构建并预览交互地图网站（推荐，无需重跑大模型）

环境要求：**Node.js 22+**、**Python 3**（仅用于启动本地静态文件服务）以及一个[高德开放平台 Web 端（JS API 2.0）Key](https://lbs.amap.com/api/javascript-api-v2/guide/abc/prepare)。站点构建仅使用 Node.js 标准库，无需 `npm install`。

```bash
cp .env.example .env
export AMAP_WEB_JS_KEY='填写你的高德网页 JS Key'

# 从 data/maps/ 公开数据快照构建整站到 site/dist
npm --prefix site run build

# 启动本地预览服务
python3 -m http.server 8787 --bind 127.0.0.1 --directory site/dist
```

浏览器打开：
- 默认首页（乾隆出巡）：[http://127.0.0.1:8787/](http://127.0.0.1:8787/)（与 `/qianlong/` 同步）
- 乾隆全量足迹：[http://127.0.0.1:8787/qianlong/footprints/](http://127.0.0.1:8787/qianlong/footprints/)
- 万历足迹地图：[http://127.0.0.1:8787/wanli/](http://127.0.0.1:8787/wanli/)
- 双帝总览选择页：[http://127.0.0.1:8787/home/](http://127.0.0.1:8787/home/)
- 研究汇报幻灯片：[http://127.0.0.1:8787/slides/](http://127.0.0.1:8787/slides/)

> 可选配置：高德 2021 年 12 月后新申请的 Web JS Key 如开启了安全密钥校验，自行部署时可在构建前设置 `AMAP_WEB_JS_SERVICE_HOST='https://代理域名/_AMapService'` 走反向代理转发（参考[高德官方代理配置](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)）。

### 2. 复现史料抽取与核验管线

如需从原始实录文本重新执行大模型抽取、独立复核与地理编码，请配置 [`.env.example`](.env.example) 中的 `MINIMAX_API_KEY`、`MINIMAX_BASE_URL`、`MINIMAX_MODEL` 与 `AMAP_WEB_SERVICE_KEY`，并分别参阅子目录文档：
- **清乾隆（1,500 卷全流程）**：[`qianlong/README.md`](qianlong/README.md)
- **明万历（实录抽取与受控地标复核）**：[`wanli/README.md`](wanli/README.md)

---

## 部署说明（Vercel）

仓库已包含 [`vercel.json`](vercel.json) 配置，导入 GitHub 仓库至 Vercel 后即可自动部署：
- **Build Command**：`npm --prefix site run build`
- **Output Directory**：`site/dist`
- **Environment Variables**：在 Vercel 项目设置中配置 `AMAP_WEB_JS_KEY`（及可选的 `AMAP_WEB_JS_SERVICE_HOST`）

---

## 致谢与许可证

- 地图交互渲染器参考并改编自 [LucianaiB2004/life-trace-amap](https://github.com/LucianaiB2004/life-trace-amap)。
- 史料原文引自中研院历史语言研究所「汉籍电子文献资料库」《明实录》《清实录》、殆知阁古籍转录及故宫博物院公开资料；汇报配图引自故宫博物院、中国国家博物馆及大都会艺术博物馆（The Met Open Access）公开藏品。
- 本仓库代码与整理的数据结构采用 [MIT License](LICENSE) 开源。
