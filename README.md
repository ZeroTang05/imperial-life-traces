# 人生经纬 · 帝王足迹

用地图和时间线浏览万历皇帝朱翊钧、乾隆皇帝弘历的足迹。可按阶段或行程筛选，播放到访顺序，并查看每条记录的史料出处。

[双人物预览](https://qianlong-preview.wanli-life-trace.pages.dev/) · [万历地图](https://qianlong-preview.wanli-life-trace.pages.dev/wanli/) · [乾隆地图](https://qianlong-preview.wanli-life-trace.pages.dev/qianlong/)

## 足迹数据

| 人物 | 已定位 | 地点待定 | 日期待考 | 最终数据 |
| --- | ---: | ---: | ---: | --- |
| 万历 | 291 | 0 | 3 | [足迹 CSV](data/wanli-footprints.csv) · [地图 JSON](https://qianlong-preview.wanli-life-trace.pages.dev/wanli/footprints.json) · [行程 JSON](https://qianlong-preview.wanli-life-trace.pages.dev/wanli/routes.json) |
| 乾隆 | 6,153 | 759 | 108 | [足迹 CSV](data/qianlong-footprints.csv) · [地图 JSON](https://qianlong-preview.wanli-life-trace.pages.dev/qianlong/footprints.json) · [行程 JSON](https://qianlong-preview.wanli-life-trace.pages.dev/qianlong/routes.json) |

## 本地运行

需要 Node.js 22 或更新版本、Python 3 和高德网页 JS Key。构建从线上预览读取最终地图数据，渲染代码在 [`wanli/site/`](wanli/site/)。

```bash
export AMAP_WEB_JS_KEY='填写你的高德网页 JS Key'
npm --prefix wanli/site run build
python3 -m http.server 8787 --bind 127.0.0.1 --directory wanli/site/dist
```

打开 [http://127.0.0.1:8787/](http://127.0.0.1:8787/)。如果网页 Key 配置了安全密钥，构建前将 `AMAP_WEB_JS_SERVICE_HOST` 设为以 `/_AMapService` 结尾的代理地址。[高德 JS API 配置说明](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)

## 来源项目

地图渲染器参考并改编自 [LucianaiB2004/life-trace-amap](https://github.com/LucianaiB2004/life-trace-amap)，代码沿用 [MIT 许可证](LICENSE)。
