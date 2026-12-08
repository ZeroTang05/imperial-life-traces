# 乾隆足迹抽取

乾隆数据从《清高宗实录》及相邻朝次史料抽取，与万历数据共用地图界面。[项目与本地预览](../README.md)

## 史料与定位

- 《清高宗实录》的卷目以中研院汉籍电子文献为准。殆知阁的逐卷转录用于批量阅读，中研院正文用于补缺和逐条核对。康熙末年、雍正朝和嘉庆初年实录用于补充弘历即位前和退位后的记录。故宫博物院资料补充生卒等史事。
- MiniMax 按卷提取弘历本人已经发生的活动，再读取候选及原句独立复核。保留有据的跨城、跨州县出发、经过、驻跸、巡察和回程。宫内保留重要典礼、亲祭和生平节点。日常问安、例行上朝、宫内转殿及京畿园居间的例行往返排除。每批结果保存输入指纹、原句、模型和复核结论。
- 历史地名再结合行程资料和现代地名资料核对。高德将确认的今地转为坐标。能确认州县或城市的旧址会以相应的范围标注。地点待考的记录可在乾隆地图的时间线下查看。
- 本地生成的 `史料覆盖.json` 逐卷记录来源与模型复核批次。1500 卷中，1490 卷完成模型整卷复核，其余 10 卷的 14 个拒收片段已直接读原文复核。首页显示的足迹数为已定位的记录数。

## 更新数据与本地构建

从项目根目录执行。抽取需要 Python 3.12，以及环境中的 `MINIMAX_API_KEY`、`MINIMAX_BASE_URL` 和 `MINIMAX_MODEL`。导出坐标还需要 `AMAP_WEB_SERVICE_KEY`，静态地图构建使用 `AMAP_WEB_JS_KEY`。脚本生成的整卷转录、模型批次和坐标缓存均存放在本地。

```bash
python -m pip install -r qianlong/requirements.txt
python qianlong/殆知阁.py
python qianlong/中研院.py
python qianlong/中研院.py --catalogue
python qianlong/抽取.py --priority
python qianlong/抽取.py --remaining
python qianlong/补抽.py
python qianlong/范围核对.py
python qianlong/范围核对.py --palace
python qianlong/日期复校.py
python qianlong/日期复校.py --catalogue
python qianlong/地理核对.py
python qianlong/地理核对.py --unlocated
python qianlong/编排.py
```

先用 `python qianlong/殆知阁.py --sample 381 1200 1500` 下载样本。`抽取.py` 也接受本地文本的文件名，例如 `daizhi-gaozong-0381`。长时任务使用 `运行.sh` 包裹后在 `tmux` 内启动，脚本退出时记录状态并发送完成信号。

编排生成 `qianlong.json`、`跨城行程.json` 和 `史料覆盖.json`。如本地已有万历对应数据，可用 `npm --prefix site run build:local` 构建双人物地图。构建目录是 `site/dist`。
