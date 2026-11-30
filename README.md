# 人生经纬 · 帝王足迹

用地图和时间线浏览万历皇帝朱翊钧、乾隆皇帝弘历的足迹。可按阶段或行程筛选，播放到访顺序，并查看每条记录的史料出处。

[人生经纬](https://life-coordinates.vercel.app/) · [万历地图](https://life-coordinates.vercel.app/wanli/) · [乾隆出巡](https://life-coordinates.vercel.app/qianlong/) · [乾隆全部足迹](https://life-coordinates.vercel.app/qianlong/footprints/)

## 乾隆出巡

乾隆首页 `/qianlong/` 默认展示第一次南巡。可以按南巡、盛京东巡、北巡与木兰、五台山西巡、地方巡幸与河工浏览。地图连线表示所选史事的先后顺序。部分行程附有史料辨读，包括第四次南巡的微服传说和马戛尔尼的觐见礼。

[出巡数据](data/qianlong-journeys.json)收录事件叙述、地点、农历日期、停留证据和史料出处。事件的 `date` 保留校勘时使用的日期，`year` 是页面展示用的农历日期，`footprintId` 指向与该史事关联的原始足迹条目。对停留时长，按能核实的连续到离日期计算，并在卡片上保留起止记录。乾隆全部足迹可在 `/qianlong/footprints/` 浏览。

## 足迹数据

| 人物 | 已定位 | 地点待定 | 日期待考 | 最终数据 |
| --- | ---: | ---: | ---: | --- |
| 万历 | 291 | 0 | 3 | [足迹 CSV](data/wanli-footprints.csv) · [地图 JSON](https://life-coordinates.vercel.app/wanli/footprints.json) · [行程 JSON](https://life-coordinates.vercel.app/wanli/routes.json) |
| 乾隆 | 6,153 | 759 | 108 | [足迹 CSV](data/qianlong-footprints.csv) · [地图 JSON](https://life-coordinates.vercel.app/qianlong/footprints.json) · [行程 JSON](https://life-coordinates.vercel.app/qianlong/routes.json) |

## 本地运行

需要 Node.js 22 或更新版本、Python 3 和高德网页 JS Key。构建读取仓库中的乾隆出巡数据及 [`data/maps/`](data/maps/) 中的公开足迹快照，渲染代码在 [`wanli/site/`](wanli/site/)。

```bash
export AMAP_WEB_JS_KEY='填写你的高德网页 JS Key'
npm --prefix wanli/site run build
python3 -m http.server 8787 --bind 127.0.0.1 --directory wanli/site/dist
```

打开 [http://127.0.0.1:8787/](http://127.0.0.1:8787/)。如果网页 Key 配置了安全密钥，构建前将 `AMAP_WEB_JS_SERVICE_HOST` 设为以 `/_AMapService` 结尾的代理地址。[高德 JS API 配置说明](https://lbs.amap.com/api/javascript-api-v2/guide/abc/jscode)

## 发布

Vercel 的 `zero-tang/life-coordinates` 项目连接此 GitHub 仓库。推送到 `main` 会自动构建并更新生产站点。

项目从仓库根目录构建，静态产物目录为 `wanli/site/dist`。构建需要在 Vercel 中配置 `AMAP_WEB_JS_KEY`。[Vercel 构建配置](vercel.json)

## 来源项目

地图渲染器参考并改编自 [LucianaiB2004/life-trace-amap](https://github.com/LucianaiB2004/life-trace-amap)，代码沿用 [MIT 许可证](LICENSE)。
