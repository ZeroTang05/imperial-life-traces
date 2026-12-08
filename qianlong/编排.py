"""将通过 MiniMax 复核的史料编为地图、行程和卷级覆盖数据。"""

from collections import Counter, defaultdict
from hashlib import sha256
import os
import re
from time import monotonic, sleep
from urllib.parse import urlsplit

from lunar_python import Lunar, LunarMonth
import requests

from 抽取 import CHECKPOINTS, FAILURES, SCOPE_VERSION, TEXT, batches, candidate_id, retained_candidates
from 日期复校 import reviewed_dates
from 下载 import ARCHIVE
from 范围核对 import amendments, judgments, needs_palace_review, reports_for
from 史料工具 import ROOT, place_key, read_json, write_json


GEO_CACHE = ARCHIVE / "现代坐标.json"
HANCHI = "https://hanchi.ihp.sinica.edu.tw/mql/login.html"
SUBJECT = "爱新觉罗·弘历"
# 沈阳故宫博物院《清帝东巡》列出的四次乾隆盛京东巡。
SHENGJING_YEARS = {1743, 1754, 1778, 1783}


class Geocoder:
    """只使用高德核准的现代坐标，按地标、州县、城市的顺序降级定位。"""

    def __init__(self):
        self.session = requests.Session()
        self.key = os.environ["AMAP_WEB_SERVICE_KEY"]
        self.cache = read_json(GEO_CACHE) if GEO_CACHE.exists() else {}
        self.last_request = 0

    def get(self, path, **params):
        sleep(max(0, 0.65 - (monotonic() - self.last_request)))
        self.last_request = monotonic()
        response = self.session.get(f"https://restapi.amap.com/{path}", params={"key": self.key, **params}, timeout=20)
        if not response.ok:
            raise RuntimeError(f"高德地理编码 HTTP {response.status_code}")
        data = response.json()
        if data.get("status") != "1":
            raise RuntimeError(f"高德地理编码返回 {data.get('info', '未知状态')}")
        return data

    @staticmethod
    def within(item, province, city, county):
        """直辖市在部分响应里没有 city 字段，以省级字段核对。"""
        return (item.get("province", item.get("pname")) == province
            and (item.get("city", item.get("cityname")) == city or city == province)
            and (not county or item.get("district", item.get("adname")) == county))

    def coordinates_for(self, request):
        province, city, county, site = (request[key] for key in ("province", "city", "county", "site"))
        if not province or not city:
            return None
        key = "｜".join(str(value or "") for value in (province, city, county, site))
        if key not in self.cache:
            self.cache[key] = self.resolve(province, city, county, site)
            write_json(GEO_CACHE, self.cache)
        return self.cache[key]

    def resolve(self, province, city, county, site):
        city_address = province if province == city else province + city
        if site:
            places = self.get("v3/place/text", keywords=site, city=city, citylimit="true", offset=10).get("pois", [])
            exact = [p for p in places if p.get("name") == site and self.within(p, province, city, county) and p.get("location")]
            positions = {p["location"] for p in exact}
            if len(positions) == 1:
                return self.location(exact[0], province, city, county, site, "site")
            if len(positions) > 1:
                address = city_address + (county or "") + site
                places = self.get("v3/geocode/geo", address=address, city=city).get("geocodes", [])
                for place in places:
                    if place.get("location") in positions and place.get("formatted_address") == address and (
                        self.within(place, province, city, county) and place.get("level") == "兴趣点"):
                        return self.location(place, province, city, county, site, "site")
        if county:
            places = self.get("v3/geocode/geo", address=city_address + county, city=city).get("geocodes", [])
            for place in places:
                if place.get("level") in ("区县", "区", "县") and self.within(place, province, city, county):
                    return self.location(place, province, city, county, None, "county")
        places = self.get("v3/geocode/geo", address=city_address, city=city).get("geocodes", [])
        for place in places:
            if self.within(place, province, city, None) and place.get("level") in ("省", "市", "地市", "城市"):
                return self.location(place, province, city, None, None, "city")
            # 模型可将县级市放在 city 字段。由高德精确返回的区县名称确认行政层级。
            if (not county and place.get("province") == province and place.get("district") == city
                and place.get("level") == "区县" and isinstance(place.get("city"), str) and place["city"]):
                return self.location(place, province, place["city"], city, None, "county")
        return None

    @staticmethod
    def location(item, province, city, county, site, precision):
        prefix = city if province == city else province + city
        return {"province": province, "city": city, "county": county, "site": site,
            "modernPlace": prefix + (county or "") + (site or ""), "precisionLevel": precision,
            "coordinates": [float(value) for value in item["location"].split(",")], "adcode": item.get("adcode")}


def date_key(event):
    """还原可验证的农历干支日期，并保留月级、年级的证据精度。"""
    year, month, day, ganzhi = (event[key] for key in ("year", "month", "day", "ganzhi"))
    if year is None:
        return None
    if month is None:
        return (year, 0, 0, 0)
    month = -month if event["leap"] else month
    lunar_month = LunarMonth.fromYm(year, month)
    if lunar_month is None:
        return None
    # 生平条目把年干支放在月日前，年干支不参与日序计算。
    if ganzhi and re.search(r"年[（(]" + re.escape(ganzhi) + r"[）)，,]", event["date"]):
        ganzhi = None
    if ganzhi:
        matching = [number for number in range(1, lunar_month.getDayCount() + 1)
            if Lunar.fromYmd(year, month, number).getDayInGanZhi() == ganzhi]
        if not matching:
            return None
        day = matching[0]
    if day and day > lunar_month.getDayCount():
        return None
    return (year, abs(month), int(month < 0), day or 0)


def use_recorded_date(item):
    """转录本使用原文干支日期，公历换算用于排序。"""
    if not item["source_id"].startswith("daizhi-") or item["month"] is None:
        return
    heading = item["heading"]
    date = re.search(r"(?:康熙|雍正|乾隆|嘉庆)[元一二三四五六七八九十]+年(?:闰)?[正一二三四五六七八九十冬腊]+月", heading)
    such_day = re.search(r"日干支 ([甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥])", heading)
    if date and such_day and (not item["ganzhi"] or item["ganzhi"] == such_day[1]):
        item["ganzhi"] = such_day[1]
        item["date"] = date[0] + such_day[1]
        item["day"] = None


def corpus_documents():
    """使用转录整卷、中研院补卷与故宫补证，核对小样独立留档。"""
    documents = [read_json(path) for path in sorted(TEXT.glob("*.json")) if path.name.startswith(("daizhi-", "hanchi-", "故宫"))
        and "-核对" not in path.name]
    primary = {item["volume"] for item in documents if item.get("complete")}
    return [item for item in documents if not (item["id"].startswith("daizhi-gaozong-") and item["volume"] in primary)]


def collect(documents, *, include_palace_pending=False):
    """只将通过现行收录范围的候选送入定位、去重和日期编排。"""
    raw, unknown_dates, review_status = [], [], {}
    scope = judgments()
    corrections = amendments()
    dates = reviewed_dates()
    for document in documents:
        source_id = document["id"]
        expected = sum(1 for _ in batches(document, 11500))
        reports = reports_for(document)
        status = {"expected": expected, "done": 0, "unreviewedLines": [], "scopePending": 0, "scopeExcluded": 0, "palacePending": 0,
            "pendingModelReview": sum(1 for _ in CHECKPOINTS.glob(f"{source_id}-*.json")),
            "failedBatches": sum(1 for _ in FAILURES.glob(f"{source_id}-*.json"))}
        review_status[source_id] = status
        for path in reports:
            report = read_json(path)
            if open_lines := report.get("unreviewed"):
                status["unreviewedLines"].append({"batch": report["batch"], "lines": open_lines})
            else:
                status["done"] += 1
            current_scope = report.get("review_scope_version") == SCOPE_VERSION
            for candidate, decision in retained_candidates(report):
                identifier = candidate_id(source_id, report["batch"], candidate)
                if not current_scope:
                    if identifier not in scope:
                        status["scopePending"] += 1
                        continue
                    if not scope[identifier]:
                        status["scopeExcluded"] += 1
                        continue
                date_review = dates.get(identifier)
                if date_review and date_review["action"] == "omit":
                    status["scopeExcluded"] += 1
                    continue
                correction = corrections.get(identifier)
                if correction and not correction["keep"]:
                    status["scopeExcluded"] += 1
                    continue
                if correction:
                    candidate = dict(candidate, **{key: correction[key] for key in ("title", "description") if correction[key]})
                elif needs_palace_review(candidate):
                    status["palacePending"] += 1
                    if not include_palace_pending:
                        continue
                source = {"label": document["name"], "url": document["url"], "section": candidate["heading"]}
                if source_id.startswith("hanchi-"):
                    source["label"] += " · " + candidate["heading"].split("／")[-1]
                item = dict(candidate, id=identifier, source=source, geography=decision, source_id=source_id,
                    volume=document.get("volume"), ordinal=(report["batch"], candidate["line"], decision["candidate"]))
                if date_review and date_review["action"] == "correct":
                    item.update(date_review["reading"])
                    item.update({key: value for key, value in date_review.get("changes", {}).items() if value or key == "trip"})
                    item["date_source"] = date_review.get("source")
                else:
                    use_recorded_date(item)
                key = date_key(item)
                catalogue_pending = date_review and date_review.get("catalogueReview") and date_review["action"] == "pending"
                if catalogue_pending or key is None or not decision["phase"] or (item["trip"] and item["month"] is None):
                    unknown_dates.append(item)
                else:
                    raw.append(dict(item, date_key=key))
    return raw, unknown_dates, review_status


def merge(candidates):
    """同一日同一站合并出处，保留不同日期重访和行程中的不同站。"""
    ordered = sorted(candidates, key=lambda event: (event["source_id"].startswith("dpm"), event["date_key"], event["ordinal"]))
    official, merged = defaultdict(list), {}
    for item in ordered:
        canonical = item["geography"]["canonical"] or item["place"] or item["title"]
        key = (item["date_key"], canonical, item["geography"]["city"])
        summary = (item["date_key"][:3], canonical, item["kind"])
        if item["source_id"].startswith("dpm") and not item["date_key"][3] and official[summary]:
            # 月级摘要只在能唯一对应原日条时补到该节点。
            if len(official[summary]) == 1:
                official[summary][0]["sources"].append(item["source"])
            continue
        if key in merged:
            prior = merged[key]
            if item["source"] not in prior["sources"]:
                prior["sources"].append(item["source"])
            if item["trip"] and not prior["trip"]:
                prior["trip"] = item["trip"]
            # 同日同地点的活动集中到同一站，保留巡察、祭祀等具体行为。
            if item["kind"] != prior["kind"] and item["title"] != prior["title"] and item["description"]:
                prior["description"] = " ".join(filter(None, (prior["description"], item["description"])))
            continue
        item["sources"] = [item["source"]]
        if (date_source := item.get("date_source")) and date_source["url"] != item["source"]["url"]:
            item["sources"].append(date_source)
        merged[key] = item
        if not item["source_id"].startswith("dpm"):
            official[summary].append(item)
    return sorted(merged.values(), key=lambda event: (event["date_key"], event["volume"] or 0, event["ordinal"]))


def map_item(item, location):
    """将地图交互所需字段与逐条复核记录分开输出。"""
    event = {"id": item["id"], "year": f"{item['year']} · {item['date']}", "date": item["date"],
        "place": item["place"] or "地点待考", "title": item["title"], "description": item["description"] or item["title"],
        "phase": item["geography"]["phase"], "kind": item["kind"], "purpose": item["purpose"], "sources": item["sources"]}
    if not item["source_id"].startswith("dpm"):
        event["quote"] = item["quote"]
    if location:
        event.update(coordinates=location["coordinates"], modernPlace=location["modernPlace"],
            precisionLevel=location["precisionLevel"], confidence="confirmed" if location["precisionLevel"] == "site" else "inferred")
        event["sources"] = event["sources"] + [{**source, "label": source["label"] + "（地名核对）"}
            for source in item.get("geography_sources", []) if source["url"] not in {sub["url"] for sub in event["sources"]}]
    else:
        event["locationStatus"] = item["locationStatus"]
    return event


def coverage(documents, review_status):
    corpus = {document["volume"]: document for document in documents if document.get("reign") == "乾隆"}
    volumes = []
    for number in range(1, 1501):
        if number in corpus:
            source = corpus[number]
            status = review_status[source["id"]]
            fragment = any("转录残片" in line for section in source["sections"] for line in section["lines"])
            volumes.append({"volume": number, "source": source["url"], "sha256": source["sha256"], "fragment": fragment,
                "batches": status["expected"], "checkedBatches": status["done"],
                "pendingModelReview": status["pendingModelReview"], "failedBatches": status["failedBatches"],
                "scopePending": status["scopePending"], "scopeExcluded": status["scopeExcluded"],
                "unreviewedLines": status["unreviewedLines"],
                "palacePending": status["palacePending"]})
        else:
            volumes.append({"volume": number, "source": None, "batches": None, "checkedBatches": 0})
    checked = sum(1 for row in volumes if row["batches"] and row["batches"] == row["checkedBatches"]
        and not row["fragment"] and not row["scopePending"])
    return {"catalogue": HANCHI, "totalVolumes": 1500, "localTranscriptions": len(corpus), "reviewedVolumes": checked,
        "scopePending": sum(status["scopePending"] for status in review_status.values()),
        "scopeExcluded": sum(status["scopeExcluded"] for status in review_status.values()),
        "palacePending": sum(status["palacePending"] for status in review_status.values()),
        "contextSources": [{"title": item["name"], "source": item["url"], **review_status[item["id"]]}
            for item in documents if item.get("reign") != "乾隆"], "volumes": volumes}


def apply_geography(items, directory):
    """同名史地的冲突优先采用有今地政府资料支持的复核记录。"""
    anchors = {name: entry for entry in read_json(ROOT / "地名参照.json") for name in entry["names"]}
    results, registries = {}, defaultdict(list)
    for item in items:
        identifier = place_key(item)
        if not identifier:
            continue
        check = directory / f"{identifier}.json"
        if not check.exists():
            continue
        geo = results.setdefault(identifier, read_json(check)["location"])
        if geo["city"] and any((urlsplit(source["url"]).hostname or "").endswith(".gov.cn") for source in geo["sources"]):
            registries[item["place"]].append(geo)
    for item in items:
        geo = results.get(place_key(item))
        official = registries[item["place"]]
        if geo and official and len({(entry["province"], entry["city"], entry["county"]) for entry in official}) == 1:
            geo = official[0]
        geo = anchors.get(item["place"], geo)
        if geo:
            item["geography"].update(geo)
            item["geography_sources"] = geo.get("sources", [])
            item["locationStatus"] = "现代坐标待核" if geo["city"] else "旧址待考"
        else:
            item["geography"].update(province=None, city=None, county=None, site=None)
            item["locationStatus"] = "地名待复核" if item["place"] else "史料未载地点"


def main():
    documents = corpus_documents()
    candidates, unknown_dates, review_status = collect(documents)
    if not candidates:
        raise ValueError("还没有通过复核且日期有效的足迹")
    geocoder = Geocoder()
    mapped, unmapped, trips = [], [], defaultdict(list)
    checks = ROOT / "地理核对结果"
    apply_geography(candidates + unknown_dates, checks)
    rows = merge(candidates)
    for item in rows:
        location = geocoder.coordinates_for(item["geography"])
        event = map_item(item, location)
        if location:
            mapped.append(event)
        else:
            unmapped.append(event)
        if item["trip"]:
            key = (item["year"], item["trip"])
            trips[key].append({"id": event["id"], "date": item["date"], "place": event["place"], "title": event["title"],
                "kind": event["kind"], "location": location, "source": item["source"]})
    if not mapped:
        raise ValueError("复核结果里尚无可用的高德坐标")
    routes = []
    for (year, name), stops in sorted(trips.items()):
        if name == "盛京东巡" and year not in SHENGJING_YEARS:
            continue
        cities = list(dict.fromkeys(stop["location"]["city"] for stop in stops if stop["location"]))
        counties = {stop["location"]["county"] for stop in stops if stop["location"] and stop["location"]["county"]}
        if len(cities) > 1 or len(counties) > 1 or re.fullmatch(r"第[一二三四五六]次南巡", name):
            routes.append({"id": "ql-trip-" + sha256(f"{year}-{name}".encode()).hexdigest()[:10], "name": name, "year": year,
                "from": stops[0]["place"] if stops[0]["kind"] == "出发" else None, "destination": None,
                "modernCities": cities, "stops": stops})
    summary = coverage(documents, review_status)
    checked = summary["reviewedVolumes"]
    complete = (checked == 1500 and not summary["palacePending"]
        and all(source["done"] == source["expected"] and not source["scopePending"] for source in summary["contextSources"])
        and all(not place_key(item) or (checks / f"{place_key(item)}.json").exists() for item in candidates + unknown_dates))
    summary.update(mappedEvents=len(mapped), unlocatedEvents=len(unmapped), undatedEvents=len(unknown_dates),
        locationStatuses=dict(Counter(item["locationStatus"] for item in unmapped)),
        purposes=dict(Counter(item["purpose"] for item in mapped)))
    description = (f"据《清高宗实录》和故宫资料编排。本版已完成 {checked} 卷实录抽取复核。"
        "连线表示有据的到访顺序。只能确定州县或城市的足迹按该范围标注。")
    write_json(ROOT / "qianlong.json", {"person": {"name": SUBJECT, "years": "1711—1799", "title": "乾隆皇帝足迹",
        "status": None if complete else "校勘预览", "summary": description}, "coordinateSystem": "GCJ-02",
        "coordinateProvider": "高德地图", "events": mapped, "unmappedEvents": unmapped})
    undated = [{"date": item["date"], "place": item["place"], "title": item["title"], "source": item["source"],
        "location": geocoder.coordinates_for(item["geography"])} for item in unknown_dates]
    write_json(ROOT / "跨城行程.json", {"subject": SUBJECT, "routes": routes, "retrospective": undated})
    write_json(ROOT / "史料覆盖.json", summary)
    print(f"上图 {len(mapped)} 条，未定位 {len(unmapped)} 条，日期待考 {len(undated)} 条，{len(routes)} 个行程，完成整卷复核 {checked}/1500")


if __name__ == "__main__":
    main()
