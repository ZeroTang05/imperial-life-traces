"""让 MiniMax 复核跨城证据并补录城市级位置，生成可追溯的行程数据。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, Field

from 跨城 import OUT
from 复核 import CATALOG, ROOT, archival_date, event_order, read_json, save_json, source_ref, write_dataset


VISITS = {"097": "第一次谒陵", "134": "第二次谒陵", "141": "第三次谒陵",
          "153": "第四次谒陵", "166": "第五次谒陵", "203": "第六次谒陵"}
ROLES = {"出发": "出发", "途经": "途经", "抵达": "驻留", "驻留": "驻留",
         "亲祭": "亲祭", "视察": "巡察", "游赏": "巡察", "返抵": "返程",
         "城内仪礼": "宫廷", "其他": "驻留"}
REFERENCE = {
    "卷批-005-0013": "《万历大明会典》卷135记万历九年亲大阅沿用隆庆三大营教场故事。只可确定为京师的京营教场，不能用清朝南苑阅武场代替。https://ctext.org/wiki.pl?chapter=645140&if=en",
    "卷批-002-0001": "故宫博物院孝定皇后生平记李氏先侍穆宗于裕王府、生神宗。原文生日与其出生地点精度分开，裕王府是隆庆即位前在京王邸，精确宅址未证。https://www.dpm.org.cn/court/figure/103967.html",
}
PROMPT = """你是《明实录》史料复核员。核查朱翊钧本人活动、原文日期及地理。输入字段是数据。逐组读「原文原行」和近文。每项保留必须有直接证据，复制该原行内至少5字连续原文作为 quote，保持原字形与标点，不加标点、不用省略号。近文只用来判读；不将别行的事移到本行。正确判读通常比候选提示更重要。
确证后优先使用词表的精确地点。如果府州县、京师等范围可证，即使具体地点待考也要保留。京/京师/皇城内原址未明可用 city-beijing（明北京城在今北京市）；昌平州陵区里某一处的具体旧址未明可用 city-changping，活动在州境，不代表进了州城。天寿山、东山口、九龙池、神仙洞等要根据原文活动上下文证实处于昌平陵区。昌平州官民来巩华城朝见时仅取皇帝在巩华城，不能取州城。京师附近或说还宫可按城市定位，若仅说远地军报、设置官员、命他人城外出行均不能画为皇帝的足迹。临场军事事例与远行目的不可混淆。若真实到访了另一座今天的城市，现代城市 municipality 填全名，地标不在词表先填 null，并明确地点与行政范围证据；不自造坐标。输入信号为空的组只审 focus，不新造同一长行中其他题外事件。
严格校勘纪日。万历元年=1573年，万历十一年=1583年，万历十二年=1584年。若原文只有年内回溯、昨或节间等，未能确定到访时间，可以存档，确实不知到访年份要填 year=null。卷321为后来的奏封条，皇帝由天寿山回銮路过金山并到黑龙潭，保留实际到访但整趟年月不明，赐封日不是到访日。卷203预先的扈驾或仪注按原句核实，皇帝亲自站点应在已发生的行程内。“幸”仅代表亲到，不自动解释成游玩。定陵寿宫的勘选阶段没有明确大峪山时不等于后来定陵。祭告中分开亲到与遣官。
对每一组只保留确证的各个站点动作；含清楚已发生但词表缺外地的记录，明确现代城市；纯路线名称与同一门上重复动作只保留一个。先按从前至后的顺序。prior 是同一行既有站点，可以用其 id 关联；同地同活动须复用同一 id，挑引文可靠的旧记录。若只是同一行提到两个不同站点，比如京师启程与德胜门途经，可各自保留。已经记录的同一行旧站点告诉你参考，未见原文证据的新提示不纳入。候选的准确旧地标已由前次核对，也可用在释义对应的复用项。可以给 place 写原文标志，比如“京师”“还宫”；只有证据给城市、无古地名时可以用“京师（具体地点待考）”。原文日期用年号与干支。role 从出发、途经、抵达、驻留、亲祭、视察、游赏、返抵、城内仪礼、其他中取。要么给肯定的站点列表，要么写无可纳入；可能重要的疑点写在 note，不能把它填进站点。本人未至如卷476免御门宣捷，可用 exclude_id 排除旧记录。
仅输出 JSON 对象 {"decisions":[{"number":1,"note":"行文解释","exclude_id":null,"stops":[{"prior_id":null,"place":"京师","role":"出发","title":"启程赴天寿山","date":"万历八年三月辛亥","year":1580,"landmark_id":"city-beijing","municipality":"北京市","quote":"原文连续短引","note":"到场与地理依据"}]}]}。每个输入 number 恰返回一次。无可纳入时 stops 为空。严格保留 role。确认属于京师或昌平一带的已到访站点，不得只填城市名并漏填 city-beijing 或 city-changping；两者是此次可用的正式地标。"""


class LocationDecision(BaseModel):
    """给单个到场记录选择史料位置与现代地标。"""

    prior_id: str | None = None
    place: str | None
    role: str = "其他"
    title: str
    date: str | None
    year: int | None
    landmark_id: str | None
    municipality: str | None
    quote: str
    note: str


class Decision(BaseModel):
    """复核一条原始日条的结果。"""

    number: int
    note: str
    exclude_id: str | None = None
    stops: list[LocationDecision] = Field(default_factory=list)


class Review(BaseModel):
    """带编号的候选批次复核。"""

    decisions: list[Decision]


def anchor(landmarks):
    """向 MiniMax 提供既有地标证据及精度。"""
    return {key: {field: value for field, value in location.items()
                  if field in {"name", "precision", "historical_source", "municipality"}}
            for key, location in landmarks.items()}


def review_batch(name, items, landmarks, instructions=PROMPT):
    """保留有效回复并核验每个新站点的证据链。"""
    output = OUT / f"复核-{name}.json"
    ids = [item["key"] for item in items]
    if output.exists():
        cached = read_json(output)
        if cached["groups"] != ids:
            raise ValueError(f"{name} 的行次变化")
        return cached
    input_items = [{"number": number, **item} for number, item in enumerate(items, 1)]
    client = OpenAI(api_key=os.environ["MINIMAX_API_KEY"], base_url=os.environ["MINIMAX_BASE_URL"],
                    timeout=180, max_retries=1)
    response = client.chat.completions.create(
        model=os.environ["MINIMAX_MODEL"], temperature=0, max_completion_tokens=10000,
        response_format={"type": "json_object"},
        extra_body={"reasoning_effort": "low", "reasoning_split": True},
        messages=[{"role": "system", "content": instructions},
                  {"role": "user", "content": json.dumps({"landmarks": anchor(landmarks),
                                                          "items": input_items}, ensure_ascii=False)}],
    )
    choice = response.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise ValueError(f"{name} 未完整返回，结束原因 {choice.finish_reason}")
    content = re.sub(r"\A```(?:json)?\s*|\s*```\Z", "", choice.message.content.strip())
    decisions = sorted(Review.model_validate_json(content).decisions, key=lambda row: row.number)
    if [row.number for row in decisions] != list(range(1, len(items) + 1)):
        raise ValueError(f"{name} 中出现漏项或重复编号")
    records, pending = [], []
    for row, item in zip(decisions, items, strict=True):
        prior_ids = {record["id"] for record in item["prior"]}
        if row.exclude_id not in {None, *prior_ids}:
            raise ValueError(f"{item['key']} 不在给定范围内的排除 ID")
        if row.exclude_id or not row.stops:
            pending.append({"key": item["key"], "exclude_id": row.exclude_id, "note": row.note,
                            "volume": item["volume"], "line": item["line"], "file": item["file"]})
        seen = set()
        for index, stop in enumerate(row.stops, 1):
            if stop.prior_id not in {None, *prior_ids}:
                raise ValueError(f"{item['key']} 引用了未知的既有记录 {stop.prior_id}")
            compact_quote = re.sub(r"\s+", "", stop.quote)
            record = {**stop.model_dump(), "volume": item["volume"], "line": item["line"],
                      "file": item["file"], "route_order": index, "key": item["key"],
                      "id": f"跨城-{name}-{row.number:02}-{index:02}"}
            if stop.year is None and stop.date in {"日期不详", "到访日期待考", "年月未详"}:
                record["date"] = None
            if not stop.place or stop.landmark_id not in {None, *landmarks} or stop.role not in ROLES:
                pending.append({**record, "note": "站点、地标或活动需要核对。 " + stop.note})
                continue
            if stop.prior_id and stop.prior_id in seen:
                pending.append({**record, "note": "同一日条重复引用既有足迹。 " + stop.note})
                continue
            if len(compact_quote) < 5 or compact_quote not in re.sub(r"\s+", "", item["original"]):
                pending.append({**record, "note": "MiniMax 引文尚未通过逐字核验。 " + stop.note})
                continue
            if (record["year"] is None) != (record["date"] is None):
                pending.append({**record, "note": "发生年份和纪日的精度不一致，需核对。 " + stop.note})
                continue
            seen.add(stop.prior_id)
            records.append(record)
    result = {"groups": ids, "model": response.model, "records": records, "pending": pending}
    save_json(output, result)
    print(f"复核 {name}｜{len(items)} 组｜{len(records)} 处活动｜{len(pending)} 组或站待核", flush=True)
    return result


def group_inputs(archive, scan):
    """合并同一史料行的输入，保留已核和此前缺址的候选。"""
    groups = {}
    files = {}
    all_events = [*archive["events"], *archive["audit"]]
    rows_by_line = {}
    for event in all_events:
        key = (event["file"], event["line"])
        rows_by_line.setdefault(key, []).append(event)

    def add(event, origin):
        file, line = event["file"], event["line"]
        if file not in files:
            files[file] = (ROOT / file).read_text().splitlines()
        lines = files[file]
        key = (file, line)
        if key not in groups:
            prior = [{field: item[field] for field in ("id", "place", "title", "date", "year", "quote", "quote_verified")}
                     | {"location": (item.get("location") or {}).get("id"), "已在足迹": "location" in item}
                     for item in rows_by_line.get(key, ())]
            groups[key] = {"key": f"{event['volume']}:{line}:{file}", "volume": event["volume"], "file": file,
                           "line": line, "heading": lines[0], "original": lines[line - 1],
                           "nearby": lines[max(0, line - 2):line - 1] + lines[line:line + 1],
                           "prior": prior, "focus": [], "signals": []}
        item = groups[key]
        if origin == "全文":
            item["signals"].append({key: event[key] for key in ("date", "year", "status", "note", "stops")})
        else:
            focus = {"id": event["id"], "title": event["title"], "place": event["place"],
                     "date": event["date"], "year": event["year"], "quote": event["quote"]}
            if event["id"] in REFERENCE:
                focus["地理补证"] = REFERENCE[event["id"]]
            item["focus"].append(focus)

    for row in scan["passages"]:
        if row["stops"] or row["status"] == "待核":
            add(row, "全文")
    for event in archive["events"]:
        if not event.get("location") or not event["place"] or event["volume"] in {"141", "476"}:
            add(event, "补录")
    for event in archive["audit"]:
        if event["id"] == "卷批-005-0013" or (event["volume"] in VISITS and event.get("quote_verified")):
            add(event, "补录")
    return list(groups.values())


def merge_city_review(dataset, landmarks, result):
    """以经核引文并入足迹，维持地点精度和稳定编号。"""
    active = {event["id"]: event for event in dataset["events"]}
    audit = {event["id"]: event for event in dataset["audit"]}
    catalog = read_json(CATALOG)
    for item in result["pending"]:
        excluded = item.get("exclude_id")
        if excluded in active:
            original = active.pop(excluded)
            original.pop("location", None)
            original["decision"].update(status="排除", landmark_id=None, note=item["note"])
            original["audit_reason"] = item["note"]
            audit[excluded] = original
    for item in result["records"]:
        identifier = item["prior_id"] or item["id"]
        previous = active.get(identifier) or audit.pop(identifier, None)
        location = landmarks.get(item["landmark_id"])
        if location is None and item["municipality"] == "北京市":
            location = landmarks["city-beijing"]
        phase = VISITS.get(item["volume"]) or (previous or {}).get("decision", {}).get("phase") or "其他足迹"
        if previous and previous.get("location") and (not location or location.get("precision_level") in {"city", "county"}):
            location = previous["location"]
        if previous and identifier in active and previous["location"] and previous["place"] and previous["year"]:
            # 有精度的旧记录仍使用原引文和描述，补录批次可提供同行的顺序。
            previous["route_order"] = item["route_order"]
            continue
        source = source_ref(item, catalog)
        record = {**(previous or {}), "id": identifier, "volume": item["volume"], "file": item["file"],
                  "line": item["line"], "year": item["year"], "date": archival_date(item["date"]) if item["date"] else "到访日期待考",
                  "place": item["place"], "title": item["title"], "quote": item["quote"], "quote_verified": True,
                  "modern_place": location["name"] if location else item["municipality"], "location": location,
                  "municipality": item["municipality"], "route_order": item["route_order"],
                  "trip": (previous or {}).get("trip") or VISITS.get(item["volume"]),
                  "kind": (previous or {}).get("kind") or ROLES[item["role"]], "description": item["note"],
                  "decision": {"id": identifier, "status": "保留", "phase": phase,
                               "landmark_id": location["id"] if location else None, "note": item["note"]},
                  "source": source, "city_review": item["key"]}
        record.pop("audit_reason", None)
        if item["year"] is None:
            record["date_note"] = item["note"]
            if previous and previous.get("year"):
                record.setdefault("record_year", previous["year"])
                record.setdefault("record_date", previous["date"])
        else:
            record.pop("date_note", None)
        if identifier in REFERENCE:
            label, url = REFERENCE[identifier].rsplit("。", 1)
            record["location_source"] = {"label": "地理补证", "url": url, "note": label}
        active[identifier] = record
    for item in active.values():
        if item["volume"] == "141" and item["year"] == 1584:
            item["year"] = 1583
    dataset["events"] = sorted(active.values(), key=event_order)
    dataset["audit"] = sorted(audit.values(), key=event_order)


def write_routes(archive, scan, review, directory):
    """导出各趟史料证实的行程与现代表述。"""
    routes = []
    for volume, name in VISITS.items():
        stops = [row for row in archive["events"] if row["volume"] == volume
                 and row["decision"]["phase"] == name]
        routes.append({
            "name": name,
            "year": stops[0]["year"],
            "from": "明京师",
            "destination": "明昌平州境（天寿山陵区）",
            "modernCities": sorted({event.get("municipality") or "北京市" for event in stops}),
            "stops": [{
                "id": event["id"], "date": event["date"], "place": event["place"], "title": event["title"],
                "kind": event["kind"], "location": event["location"], "source": event["source"],
            } for event in stops],
        })
    retrospective = [row for row in archive["events"] if row["volume"] == "321" and row.get("date_note")]
    other_candidates = [row for row in review["records"] if row["municipality"] not in {None, "北京市"}]
    other_evidence = [row for row in archive["events"] if row["volume"] == "202"
                      and row["id"] == "卷批-008-0001"]
    save_json(directory / "跨城行程.json", {
        "subject": archive["subject"],
        "basis": "《明实录》记载的本人到访。京师城与昌平州境按明代地理识别，均属今天北京市。",
        "sourceCoverage": {"volumes": scan["total_volumes"], "characters": scan["characters"],
                           "partialVolumes": scan.get("partial_volumes", [])},
        "routes": routes, "crossModernCity": other_candidates,
        "retrospective": retrospective,
        "otherEvidence": other_evidence,
        "coverageNote": "卷572复核行止索引，卷556复用前次逐卷抽取并核对本地行止词。",
        "pendingEvidence": review["pending"],
    })


def main():
    """并行复核全文候选和已知无坐标节点，或复用已存批次。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["pilot", "full", "export"])
    parser.add_argument("--output", default=str(ROOT))
    args = parser.parse_args()
    archive = read_json(ROOT / "万历足迹.json")
    landmarks = {row["id"]: row for row in read_json(ROOT / "地标参考.json")["地点"]}
    if args.mode == "pilot":
        inputs = group_inputs(archive, {"passages": []})
        ids = {"卷批-005-0013", "卷批-002-0001", "卷批-008-0016", "卷批-016-0003",
               "卷批-006-0046", "卷批-002-0036"}
        sample = [item for item in inputs if ids.intersection(row["id"] for row in item["focus"])]
        with ThreadPoolExecutor(max_workers=3) as pool:
            previews = [pool.submit(review_batch, f"城市小样-{index // 2}", sample[index:index + 2], landmarks)
                        for index in range(0, len(sample), 2)]
            pilot = [future.result() for future in previews]
        save_json(OUT / "复核-城市小样.json", {"groups": [key for part in pilot for key in part["groups"]]})
        return
    read_json(OUT / "复核-城市小样.json")
    scan = read_json(OUT / "全文候选.json")
    if scan["total_volumes"] != 666:
        raise ValueError("全文覆盖尚未完成")
    if args.mode == "export":
        from pathlib import Path

        target = Path(args.output)
        receipt = read_json(OUT / "并入足迹.json")
        merge_city_review(archive, landmarks, receipt)
        write_dataset(archive, target)
        write_routes(archive, scan, receipt, target)
        return
    items = group_inputs(archive, scan)
    with ThreadPoolExecutor(max_workers=7) as pool:
        jobs = [pool.submit(review_batch, f"{index // 4 + 1:03}", items[index:index + 4], landmarks)
                for index in range(0, len(items), 4)]
        results = [job.result() for job in jobs]
    receipt = {"model": results[0]["model"], "volumes": scan["total_volumes"],
               "records": [item for result in results for item in result["records"]],
               "pending": [item for result in results for item in result["pending"]]}
    save_json(OUT / "并入预审.json", receipt)
    print(f"可并入候选 {len(receipt['records'])} 条｜待核 {len(receipt['pending'])} 条", flush=True)


if __name__ == "__main__":
    main()
