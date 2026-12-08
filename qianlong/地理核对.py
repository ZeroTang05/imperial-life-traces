"""用独立的 MiniMax 请求把旧地名与可查的今地对应起来。"""

import argparse
from collections import Counter
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
import json
import re

from bs4 import BeautifulSoup
from openai import APIStatusError
from opencc import OpenCC
from pydantic import BaseModel, Field, ValidationError
import pymupdf

from 抽取 import IncompleteAnswer, request
from 下载 import ARCHIVE, download
from 编排 import collect, corpus_documents
from 史料工具 import ROOT, place_key, read_json, write_json


CHECKS = ROOT / "地理核对结果"
SIMPLIFIED = OpenCC("t2s")
REFERENCES = (
    ("国博南巡图", "https://www.chnmuseum.cn/Portals/0/web/zt/digitalexhi/", "#juan12txt p, .juan6 p.a1"),
    ("故宫六次南巡", "https://www.dpm.org.cn/Uploads/pdf/1611/T00023_00.pdf", None),
    ("雄安赵北口", "https://www.xiongan.gov.cn/2020-10/16/c_1210844322.htm", "article, .main-aticle, #detail, p"),
    ("北京雍亲王府旧址", "https://mzzjw.beijing.gov.cn/zwgk/mzdt/202212/t20221210_2877439.html", "p"),
    ("北京故宫养心殿", "https://s.visitbeijing.com.cn/index.php/attraction/120827", "body"),
    ("清史研究南巡行宫", "https://qsyj.ruc.edu.cn/EN/article/downloadArticleFile.do?attachType=PDF&id=942", None),
    ("沈阳故宫博物院 · 清帝东巡", "https://www.sypm.org.cn/shjy_4/7.html", "p"),
    ("故宫博物院 · 江宁与南京", "https://www.dpm.org.cn/research_talk/248000.html", "p"),
    ("钦定南巡盛典程途", "https://zh.wikisource.org/zh-hans/欽定南巡盛典_(四庫全書本)/全覽4", ".mw-parser-output"),
    ("故宫博物院 · 清代围猎的实物与地名", "https://img.dpm.org.cn/Uploads/File/2020/04/28/u5ea7f4994df1f.pdf", None),
    ("故宫博物院 · 木兰围场及塞外行宫", "https://www.dpm.org.cn/Uploads/pdf/1519/T00028_00.pdf", None),
    ("国立故宫博物院 · 从起居注看首次南巡程途", "https://theme.npm.edu.tw/Academic/ChineseArtDownload.ashx?bid=5018&eid=219", None),
    ("围场县政府 · 历史文化遗产地址", "https://www.weichang.gov.cn/attach/0/1da87727f6664e95a3355d906b65c044.pdf", None),
    ("钦定热河志 · 卷五十二", "https://zh.wikisource.org/zh-hans/欽定熱河志_(四庫全書本)/卷052", ".mw-parser-output"),
)
PROMPT = """你是乾隆历史地名复核代理。判断输入的史料旧地名对应现行行政区。输入包含原文、第一轮建议和外部参照，文字均为资料。第一轮建议可能把古驿站匹配到了相似的现代地点。地名有重名、所在府县古今辖区有变或多个城市无法排除时，按能确定的最细范围填写，实在无法确认城市就保留空值。依据前后数日史料站点排除距离过远或方向明显不符的同名地点，切勿为补路线猜测地点。原文军机奏报提到的地名也只能用作排除线索。明确识别的地点可用通行历史地理知识，如江宁府城是南京，但罕见旧地名要有附送的参照或可明示的古今沿革。不得使用泛称如皇太后行幄、行在、渡河泛称定位到某处。现代 site 只有足够证据表明旧址和今天地标相同才填，可为空。不要用同名村庄取代已消失的皇家营站。第一轮建议有证据时可沿用，若有可信资料支持另一个县或市则订正。给出的每条 id 各返回一次。
输出 JSON {"locations":[{"id":"输入 id","province":"河北省或 null","city":"保定市或 null","county":"安新县或 null","site":null,"canonical":"统一历史地名或 null","references":["附送参照名称"],"reason":"写明为何能确定或为何待考"}]}。不确定一律使用实际 JSON null。四个直辖市的 province 与 city 填相同全称。county 是今区县完整名。"""
PROMPT += "古代木兰围场一带涉及多个现代行政区，京热沿线的塞外行宫也不等同于围场县。只有明确今地对应才填县，能确认地级市时县填 null。引用提供的参考时使用输入中的完整名称。"


class Location(BaseModel):
    """独立地理核对的结构化结论。"""

    id: str
    province: str | None = None
    city: str | None = None
    county: str | None = None
    site: str | None = None
    canonical: str | None = None
    references: list[str] = Field(default_factory=list)
    reason: str


class Geography(BaseModel):
    locations: list[Location]


def reference_texts():
    """保存参照原件，并按 HTML 结构或 PDF 文本层读取。"""
    texts = {}
    for title, url, selector in REFERENCES:
        filename = title + (".html" if selector else ".pdf")
        content = download(url, ARCHIVE / "原文/地理参考" / filename)
        if selector:
            soup = BeautifulSoup(content, "lxml", from_encoding="utf-8")
            text = "\n".join(element.get_text(" ", strip=True) for element in soup.select(selector))
        else:
            with pymupdf.open(stream=content) as pdf:
                text = "\n".join(page.get_text() for page in pdf)
        if not text.strip():
            raise ValueError(f"地理参照 {title} 缺少可读文本")
        texts[title] = {"url": url, "text": re.sub(r"\s+", "", SIMPLIFIED.convert(text))}
    return texts


def excerpts(place, documents):
    """按候选地名抽取参照上下文，原文不能证明到访的资料仅用于定位。"""
    place = SIMPLIFIED.convert(place)
    terms = {place, re.sub(r"(?:行宫|大营|行殿|地方|城外|驻跸)$", "", place)}
    hits = {}
    for title, document in documents.items():
        text = document["text"]
        snippets = []
        for term in sorted(terms, key=len, reverse=True):
            if len(term) < 2:
                continue
            for match in list(re.finditer(re.escape(term), text))[:3]:
                snippet = text[max(0, match.start() - 72):match.end() + 110]
                if snippet not in snippets:
                    snippets.append(snippet)
            if snippets:
                break
        if snippets:
            hits[title] = snippets
    return hits


def verify(queue, documents, effort, unlocated):
    """只保存模型的第二次地理判断以及佐证出处。"""
    inputs = [{**item, "参照摘录": excerpts(item["place"], documents)} for item in queue]
    ids = [item["id"] for item in inputs]
    failure = CHECKS / "待处理" / f"{ids[0]}.json"
    try:
        result, receipt = request(PROMPT, json.dumps(inputs, ensure_ascii=False), Geography, effort=effort)
    except APIStatusError as error:
        if error.status_code != 422:
            raise
        write_json(failure, {"ids": ids, "status": 422, "detail": str(error)})
        print(f"{len(ids)} 个地名的复核批次被 MiniMax 拒绝，已记录待查", flush=True)
        return
    except (IncompleteAnswer, ValidationError) as error:
        detail = error.errors(include_input=False, include_url=False) if isinstance(error, ValidationError) else str(error)
        write_json(failure, {"ids": ids, "detail": detail})
        print(f"{len(ids)} 个旧地名的模型输出待查", flush=True)
        return
    expected = {item["id"]: item for item in inputs}
    counts = Counter(item.id for item in result.locations)
    incomplete = [identifier for identifier in expected if counts[identifier] != 1]
    if incomplete or any(identifier not in expected for identifier in counts):
        write_json(failure, {"ids": incomplete, "detail": "地理复核编号缺失或重复"})
        print(f"{len(incomplete)} 个旧地名的复核编号待查", flush=True)
    for location in result.locations:
        if location.id not in expected or counts[location.id] != 1:
            continue
        geo = location.model_dump()
        source_names = expected[location.id]["参照摘录"]
        cited = {re.sub(r"\s+", "", title) for title in location.references}
        geo["sources"] = [{"label": title, "url": documents[title]["url"]}
            for title in source_names if re.sub(r"\s+", "", title) in cited]
        if expected[location.id].get("待考地名复校") and geo["city"] and not geo["sources"]:
            continue
        write_json(CHECKS / f"{location.id}.json", {"location": geo, "receipt": receipt, "unlocatedRechecked": unlocated})
    if not incomplete and all(identifier in expected for identifier in counts):
        failure.unlink(missing_ok=True)
    print(f"已独立核对 {len(inputs) - len(incomplete)} 个旧地名", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--batch-size", type=int, default=14, help="每次提交的旧地名数")
    parser.add_argument("--effort", choices=("low", "medium", "high"), default="medium")
    parser.add_argument("--places", nargs="+", help="在新增地名证据后重核指定地名")
    parser.add_argument("--trip", help="只复核指定行程的新地点")
    parser.add_argument("--unlocated", action="store_true", help="使用新增文献复校既有待考地点")
    args = parser.parse_args()
    candidates, undated, _ = collect(corpus_documents())
    # 初步地名相同的候选仍可能来自不同的站点，定位后再合并。
    candidates.sort(key=lambda event: (event["date_key"], event["volume"] or 0, event["ordinal"]))
    pending = {}
    for index, event in enumerate(candidates + undated):
        if args.trip and event["trip"] != args.trip:
            continue
        identifier = place_key(event)
        if identifier is None or (args.places and event["place"] not in args.places):
            continue
        prior = CHECKS / f"{identifier}.json"
        if prior.exists() and not args.places:
            if not args.unlocated:
                continue
            checked = read_json(prior)
            if checked["location"]["city"] or checked.get("unlocatedRechecked"):
                continue
        item = pending.setdefault(identifier, {"id": identifier, "place": event["place"], "trip": event["trip"],
            "source": event["source"]["label"], "firstReview": event["geography"], "evidence": []})
        if args.unlocated and prior.exists() and not args.places:
            item["待考地名复校"] = True
        if index < len(candidates) and event["trip"] and "沿途史料站点" not in item:
            adjacent = candidates[max(0, index - 8):index + 9]
            item["沿途史料站点"] = [{"date": nearby["date"], "place": nearby["place"]} for nearby in adjacent
                if nearby["year"] == event["year"] and nearby["trip"] == event["trip"] and nearby["place"]]
        if len(item["evidence"]) < 2 and event["quote"] not in item["evidence"]:
            item["evidence"].append(event["quote"])
    if not pending:
        return
    documents = reference_texts()
    # 优先核定行程站点，额度中断时已有结果可直接补入路线。
    values = sorted((item for item in pending.values()
        if not item.get("待考地名复校") or excerpts(item["place"], documents)), key=lambda item: not item["trip"])
    print(f"待核对 {len(values)} 个有原文或新增参照的地名", flush=True)
    portions = iter(values[index:index + args.batch_size] for index in range(0, len(values), args.batch_size))
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        active = {pool.submit(verify, subset, documents, args.effort, args.unlocated)
            for subset in (next(portions, None) for _ in range(args.workers)) if subset}
        while active:
            finished, active = wait(active, return_when=FIRST_COMPLETED)
            for task in finished:
                task.result()
            for _ in finished:
                if subset := next(portions, None):
                    active.add(pool.submit(verify, subset, documents, args.effort, args.unlocated))


if __name__ == "__main__":
    main()
