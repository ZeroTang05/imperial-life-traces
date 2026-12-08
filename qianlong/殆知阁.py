"""归档殆知阁的逐卷转录，保留原始 HTML 与条目所在纪日。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import re
from urllib.parse import quote, unquote, urljoin, urlsplit

from bs4 import BeautifulSoup, SoupStrainer
from cn2an import cn2an

from 下载 import ARCHIVE, download, download_dpm
from 史料工具 import read_json, write_json


BASE = "https://daizhige.org/" + quote("史藏/别史/清实录/")
REIGNS = {"乾隆": ("gaozong", 1736, 1500), "康熙": ("shengzu", 1662, 300),
          "雍正": ("shizong", 1723, 159), "嘉庆": ("renzong", 1796, 374)}
TOUR_YEARS = ("十六", "二十二", "二十七", "三十", "四十五", "四十九")
GANZHI = r"[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]"
DATE = re.compile(rf"^[○　 ]*(?:({GANZHI})[朔晦]?[。｡、，\s]|(?:康熙|雍正|乾隆|嘉庆)[元一二三四五六七八九十]+年[。｡、，\s].{{0,36}}?月[。｡、，\s]+({GANZHI})[朔晦]?[。｡、，\s])")
DOC_ID = re.compile(r"/卷([0-9]{3,4})\.html$")


def index_for(reign):
    """从源站目录收集校验过的卷号、朝年和公开原文链接。"""
    prefix, _, total = REIGNS[reign]
    url = urljoin(BASE, quote(f"{reign}朝实录.html"))
    raw = download(url, ARCHIVE / "原文" / f"殆知阁-{reign}目录.html")
    soup = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
    entries = []
    for a in soup.select(".markdown-content li a[href]"):
        target = urljoin(url, a["href"])
        match = DOC_ID.search(unquote(urlsplit(target).path))
        if not match:
            continue
        volume = int(match[1])
        heading = a.parent.get_text(" ", strip=True)
        year = re.search(r"(康熙|雍正|乾隆|嘉庆)([元一二三四五六七八九十]+)年", heading)
        gregorian = None
        if year:
            start = REIGNS[year[1]][1]
            gregorian = start - 1 + cn2an(year[2].replace("元", "一"))
        entries.append({"id": f"daizhi-{prefix}-{volume:04}", "reign": reign,
            "volume": volume, "heading": heading, "catalogue_year": gregorian, "url": target})
    numbers = [row["volume"] for row in entries]
    if numbers != sorted(set(numbers)) or (reign == "乾隆" and any(number not in range(1, total + 1) for number in numbers)):
        raise ValueError(f"殆知阁{reign}目录卷次异常，共 {len(entries)} 卷")
    if not entries:
        raise ValueError(f"殆知阁{reign}目录无卷目")
    return entries


def archive_volume(entry):
    """保留全文，不基于出行动词筛掉任何条目。"""
    key = entry["id"]
    output = ARCHIVE / "文本" / f"{key}.json"
    if output.exists():
        prior = read_json(output)
        if any("转录残片" in line for section in prior["sections"] for line in section["lines"]):
            write_json(ARCHIVE / "待补卷" / f"{key}.json", {**entry, "reason": "来源标注为转录残片"})
        return
    raw = download(entry["url"], ARCHIVE / "原文/殆知阁" / f"{key}.html")
    content = BeautifulSoup(raw, "html.parser", from_encoding="utf-8",
        parse_only=SoupStrainer(class_="markdown-content")).select_one(".markdown-content")
    if content is None:
        raise ValueError(f"缺失卷正文：{entry['url']}")
    paragraphs = [item.get_text(strip=True) for item in content.find_all(["p", "pre"], recursive=False)]
    paragraphs = [line for line in paragraphs if line]
    if len(paragraphs) < 3:
        write_json(ARCHIVE / "待补卷" / f"{key}.json", {**entry, "reason": "转录页只有标题或卷首"})
        print(f"原文待补：{key}，转录页只有标题或卷首", flush=True)
        return
    if "实录" not in paragraphs[0][:150]:
        raise ValueError(f"卷头异常：{entry['url']}")
    if any("转录残片" in line for line in paragraphs):
        write_json(ARCHIVE / "待补卷" / f"{key}.json", {**entry, "reason": "来源标注为转录残片"})
    sections = [{"heading": entry["heading"], "lines": []}]
    for paragraph in paragraphs:
        if match := DATE.match(paragraph):
            duty = match[1] or match[2]
            sections.append({"heading": f"{entry['heading']} · 日干支 {duty}", "lines": []})
        sections[-1]["lines"].append(paragraph)
    write_json(output, {**entry, "name": f"《清实录》{entry['reign']}朝实录 {entry['heading']}",
        "sections": sections, "sha256": sha256(raw).hexdigest(), "chars": sum(map(len, paragraphs)),
        "paragraphs": len(paragraphs)})


def priority(entry):
    """先取六次南巡附近各卷和生平边界，再处理其他实录。"""
    if entry["reign"] == "乾隆":
        return bool(entry["volume"] < 4 or entry["volume"] >= 1494 or re.search(
            rf"乾隆(?:{'|'.join(TOUR_YEARS)})年[闰]?(?:正|一|二|三|四|五)月", entry["heading"])
            or re.search(r"乾隆(?:八|十九|四十三|四十八)年[闰]?(?:七|八|九|十)月", entry["heading"]))
    return entry["catalogue_year"] in (1711, 1722, 1723, 1733, 1735, 1796, 1799)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=5)
    parser.add_argument("--priority", action="store_true")
    parser.add_argument("--sample", nargs="+", type=int)
    args = parser.parse_args()
    download_dpm()
    entries = []
    for reign in REIGNS:
        for entry in index_for(reign):
            year = entry["catalogue_year"]
            if reign == "乾隆" or (year is not None and
                (reign == "康熙" and year >= 1711 or reign == "雍正" or reign == "嘉庆" and year <= 1799)):
                entries.append(entry)
    write_json(ARCHIVE / "殆知阁卷目.json", entries)
    covered = {entry["volume"] for entry in entries if entry["reign"] == "乾隆"}
    for volume in sorted(set(range(1, 1501)) - covered):
        write_json(ARCHIVE / "待补卷" / f"daizhi-gaozong-{volume:04}.json", {
            "volume": volume, "reign": "乾隆", "reason": "转录目录无该卷"})
    selected = [entry for entry in entries if entry["reign"] == "乾隆" and entry["volume"] in args.sample
        ] if args.sample else [entry for entry in entries if not args.priority or priority(entry)]
    selected.sort(key=lambda entry: (not priority(entry), entry["reign"] != "乾隆", entry["volume"]))
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        for index, _ in enumerate(executor.map(archive_volume, selected), 1):
            if index % 25 == 0 or index == len(selected):
                print(f"已归档 {index}/{len(selected)} 卷", flush=True)


if __name__ == "__main__":
    main()
