"""保存可追溯的实录版本与故宫年表，生成卷级覆盖清单。"""

import argparse
import re
from urllib.parse import quote, urljoin

from bs4 import BeautifulSoup
import mwparserfromhell
import requests

from 史料工具 import ROOT, read_json, write_json


WIKI = "https://zh.wikisource.org"
CATALOGUE = f"{WIKI}/wiki/清實錄/高宗純皇帝實錄"
DPM = "https://www.dpm.org.cn/court/lineage/226263.html"
PREFIX = "清實錄/大清高宗純皇帝實錄/卷之"
ARCHIVE = ROOT / "史料"
SESSION = requests.Session()
SESSION.headers["User-Agent"] = "EmperorLifeTrace/1.0 (historical source verification; Taiwan/China historical records)"


def download(url, path):
    """保存原始页面，每次抽取使用同一份输入。"""
    if not path.exists():
        response = SESSION.get(url, timeout=45)
        response.raise_for_status()
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(response.content)
    return path.read_bytes()


def download_dpm():
    """保留年表纪年和人物生平正文，不截取网页导航或图录文字。"""
    raw = download(DPM, ARCHIVE / "原文/故宫乾隆.html")
    soup = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
    chronology = soup.select_one(".dnsb_desc .desc")
    if chronology is None:
        raise ValueError("故宫年表的正文节点缺失")
    lines = [line.strip() for line in chronology.get_text("\n").splitlines() if line.strip()]
    if len(lines) < 250:
        raise ValueError(f"故宫年表意外缩短至 {len(lines)} 行")
    records = []
    name = "故宫博物院 · 乾隆大事年表"
    for line in lines:
        if line.startswith(("乾隆", "嘉庆")) and re.search(r"\d{4}年", line) and "（" in line:
            records.append({"heading": line, "lines": []})
        elif records:
            records[-1]["lines"].append(line)
    write_json(ARCHIVE / "文本/故宫年表.json", {"id": "dpm", "name": name, "url": DPM, "sections": records})
    intro = soup.select_one("#content_with_keyword")
    profile = [paragraph.get_text(" ", strip=True) for paragraph in soup.select(".cgalert .text p")]
    if intro:
        for line_break in intro.find_all("br"):
            line_break.replace_with("\n")
        profile[:0] = [line.strip() for line in intro.get_text().splitlines() if line.strip()]
    write_json(ARCHIVE / "文本/故宫生平.json", {"id": "dpm-life", "name": "故宫博物院 · 乾隆皇帝", "url": DPM,
        "sections": [{"heading": "乾隆皇帝生平与相关文物介绍，逐句辨别事件人物和时间", "lines": profile}]})
    endpoints = [line for line in profile if re.search(r"康熙五十年.{0,35}生于|嘉庆四年.{0,35}卒于", line)]
    if len(endpoints) < 2:
        raise ValueError("故宫人物页缺少生卒年正文")
    write_json(ARCHIVE / "文本/故宫生卒.json", {"id": "dpm-endpoints", "name": "故宫博物院 · 乾隆皇帝生卒", "url": DPM,
        "sections": [{"heading": "仅抽取弘历出生、驾崩的生卒时地，两条", "lines": endpoints[:2]}]})


def wiki_catalogue():
    """从目录读取全 1,500 个卷号和页面状态。"""
    raw = download(CATALOGUE, ARCHIVE / "原文/高宗实录目录.html")
    soup = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
    catalog = {}
    for link in soup.find_all("a", title=True):
        title = link["title"].split("（", 1)[0]
        if not title.startswith(PREFIX):
            continue
        number = len(catalog) + 1
        catalog[number] = {"volume": number, "title": title,
            "url": f"{WIKI}/wiki/{quote(title)}", "online": "new" not in link.get("class", [])}
    if sorted(catalog) != list(range(1, 1501)):
        raise ValueError(f"高宗实录目录卷次不连续，读取了 {len(catalog)} 卷")
    return catalog


def parse_volume(content):
    """连接同一实录条目中的换行，保留篇章和原有日次标记。"""
    parsed = mwparserfromhell.parse(content)
    for template in parsed.filter_templates(recursive=False):
        if template.name.matches("header"):
            parsed.remove(template)
    content = parsed.strip_code(normalize=False, collapse=False).strip()
    sections = []
    # 电子版使用斜线和页码标记版面上的日次，正文以圈号分条。
    for block in re.split(r"\n\s*(?=(?:史／編年／清實錄|[^\n]{2,70}／\d+日\(P\.))", content):
        heading, *lines = block.splitlines()
        text = "\n".join(lines).strip()
        if not text:
            continue
        paragraphs = [re.sub(r"\s+", "", line) for line in re.split(r"[○◯]", text)]
        sections.append({"heading": heading.strip(), "lines": [paragraph for paragraph in paragraphs if paragraph]})
    return sections


def download_wiki(catalog, volumes):
    """通过维基文库公开 API 批量保存正文和原始修订编号。"""
    items = [catalog[number] for number in sorted(volumes) if catalog[number]["online"]]
    for index in range(0, len(items), 30):
        batch = items[index:index + 30]
        batch_path = ARCHIVE / "原文" / f"维基-{batch[0]['volume']:04}-{batch[-1]['volume']:04}.json"
        if not batch_path.exists():
            response = SESSION.get(f"{WIKI}/w/api.php", params={"action": "query", "format": "json",
                "formatversion": 2, "prop": "revisions", "rvprop": "ids|content", "rvslots": "main",
                "maxlag": 5, "titles": "|".join(item["title"] for item in batch)}, timeout=75)
            response.raise_for_status()
            payload = response.json()
            if "error" in payload:
                raise ValueError(payload["error"])
            write_json(batch_path, payload)
        pages = {page["title"]: page for page in read_json(batch_path)["query"]["pages"]}
        for item in batch:
            volume = item["volume"]
            revision = pages[item["title"]]["revisions"][0]
            content = revision["slots"]["main"]["content"]
            sections = parse_volume(content)
            if not sections:
                raise ValueError(f"卷 {volume} 的修订 {revision['revid']} 缺少可读条目")
            write_json(ARCHIVE / "文本" / f"高宗-{volume:04}.json", {"id": f"gaozong-{volume:04}",
                "name": f"《清高宗实录》卷{volume}", "volume": volume, "sections": sections,
                "url": item["url"], "revision": revision["revid"], "chars": len(content)})
        print(f"维基文库卷 {batch[0]['volume']}–{batch[-1]['volume']}，{len(batch)} 篇已归档", flush=True)


def write_inventory(catalog):
    """区分卷目存在和正文下载，完整性由校勘证据另行标注。"""
    for volume, item in catalog.items():
        path = ARCHIVE / "文本" / f"高宗-{volume:04}.json"
        item["status"] = "目录无正文" if not item["online"] else "正文待下载"
        if path.exists():
            document = read_json(path)
            item.update(status="正文已下载，完整性待核", revision=document["revision"], chars=document["chars"])
    write_json(ARCHIVE / "卷目覆盖.json", list(catalog.values()))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volumes", nargs="*", type=int, help="指定试抽卷次，省略时归档全部公开正文")
    args = parser.parse_args()
    download_dpm()
    catalog = wiki_catalogue()
    download_wiki(catalog, args.volumes or catalog)
    write_inventory(catalog)


if __name__ == "__main__":
    main()
