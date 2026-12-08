# 万历足迹抽取与复核

万历数据从《明神宗实录》及《明穆宗实录》（补充即位前的皇子、皇太子时期记录）抽取，与乾隆数据共用根目录 [`site/`](../site/) 静态地图渲染器。[返回主项目说明](../README.md)

## 史料准则与定位字典

- **史源核对**：以《明神宗实录》分卷文本与《明穆宗实录》为基准，辅以中研院汉籍电子文献核对疑难卷次，故宫博物院建筑与人物档案补充弘德殿崩逝等空间节点。
- **纳入与排除边界**：仅保留朱翊钧本人实际发生、可定位的活动——出生、居住迁移、登基大典、郊坛亲祭、耕耤、视学、谒陵、驻跸及晚年明确宫室的召见。奏请拟议、礼部仪注、遣官代祭、皇太后或皇太子单独出行及身后送葬路线全部排除。
- **原句逐字校验**：模型输出的 `quote` 必须与指定行号（`line`）原文逐字连续匹配，禁止改动简繁字形、禁止拼接跨句字词。
- **受控地标参照**：历史宫殿、坛庙、城门、京郊行宫与十三陵陵址统一映射到 [`地标参考.json`](地标参考.json) 中的 44 处考证地标（区分现存建筑、院落代表点、遗址片区与州县/城市级精度，并在 `WGS84` 与高德 `GCJ-02` 坐标系间显式转换）。

## 运行脚本

从仓库根目录或 `wanli/` 目录运行。需要 Python 3.12 及环境变量 `MINIMAX_API_KEY`、`MINIMAX_BASE_URL`、`MINIMAX_MODEL`（见根目录 [`.env.example`](../.env.example)）。本地准备好的分卷史料存放于 `wanli/史料/`。

```bash
python -m pip install -r wanli/requirements.txt

# 1. 按卷抽取候选足迹并校验原句存在于对应行号
python wanli/抽取.py

# 2. 独立上下文复核主语、已发生时态与地标字典映射
python wanli/复核.py

# 3. 补查未定位条目与京郊行宫、城门遗址
python wanli/补定位.py

# 4. 全文重检跨城及京郊（昌平、天寿山、沙河巩华城等）行止
python wanli/跨城.py

# 5. 城市级与州县级精度复核，导出最终 wanli.json 与跨城行程.json
python wanli/城市复核.py
```

生成的 `wanli/wanli.json` 与 `wanli/跨城行程.json` 可通过 `npm --prefix site run build:local` 直接编译为前端地图数据；最终公开快照已归档至 [`data/wanli-footprints.csv`](../data/wanli-footprints.csv) 与 [`data/maps/wanli/`](../data/maps/wanli/)。
