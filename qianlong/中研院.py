"""按中研院公开书目及下一章链接补下载和核对《清高宗实录》。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from random import random
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from 下载 import ARCHIVE
from 史料工具 import write_json


HANCHI = "https://hanchi.ihp.sinica.edu.tw/mql/login.html"
BOOK = "402110110008"


class Archive:
    """用站点自身生成的公开链接导航，按卷内条目逐一归档。"""

    def __init__(self):
        self.session = requests.Session()
        self.session.mount("https://", HTTPAdapter(max_retries=Retry(total=2, backoff_factor=1,
            status_forcelist=[429, 502, 503, 504], allowed_methods=["GET"])))
        self.url = HANCHI

    def get(self, href):
        self.url = urljoin(self.url, href)
        response = self.session.get(self.url, timeout=60)
        response.raise_for_status()
        return BeautifulSoup(response.content, "lxml", from_encoding="utf-8")

    def catalog(self):
        """进入公开书目页，展开清实录和高宗实录两层目录。"""
        login = self.get(HANCHI)
        splash = self.get(login.select_one('a[href*="@hanjishilu"]')["href"])
        transition = re.search(r"URL=([^']+)'\+Math\.random", str(splash))[1]
        spawn = self.get(transition + str(random()))
        location = re.split(r"URL\s*=\s*", spawn.select_one('meta[http-equiv="Refresh"]')["content"], maxsplit=1, flags=re.I)[1]
        root = self.get(location.strip("'\""))
        qing = self.get(root.select_one('a[href*="^801^^^30211011^"]')["href"])
        volumes = self.get(qing.select_one(f'a[href*="^801^^^{BOOK}^"]')["href"])
        links = [a for a in volumes.select('a[href*="^802^^^502110110008"]') if a.get_text(strip=True).startswith("卷")]
        if len(links) != 1500:
            raise ValueError(f"中研院书目意外返回 {len(links)} 个卷目")
        return {index: (a.get_text(strip=True), a["href"]) for index, a in enumerate(links, 1)}

    def volume(self, number, title, href, chapter_limit=None):
        """两级子条目完整走完才记为整卷读取，单日核对单列。"""
        prefix = href.split("^802^^^", 1)[1].split("@@", 1)[0][1:]
        sections, seen, taken = [], set(), set()
        while href:
            if href in seen:
                raise ValueError(f"卷 {number} 出现重复章节链接")
            seen.add(href)
            page = self.get(href)
            crumb = page.select_one(".content .gobookmark")
            content = page.select_one("#fontstyle")
            if crumb is None or content is None or title not in crumb.get_text(strip=True):
                raise ValueError(f"卷 {number} 第 {len(seen)} 条正文缺失")
            heading = crumb.get_text(strip=True)
            if re.search(r"／[^／]+\d{1,2}日", heading):
                paragraphs = [node.get_text("", strip=True) for node in content.find_all("div", recursive=False)]
                if not paragraphs:
                    paragraphs = [p.get_text("", strip=True) for p in content.find_all("div")]
                line = "".join(paragraphs)
                date = re.search(r"／([^／]+\d{1,2}日)", heading)[1]
                if line and (date, line) not in taken:
                    sections.append({"heading": heading, "lines": [line]})
                    taken.add((date, line))
            if chapter_limit and len(sections) >= chapter_limit:
                break
            next_icon = page.select_one('img[title="下一章"]')
            next_href = next_icon.parent["href"] if next_icon else ""
            next_id = next_href.split("^803^^^", 1)[-1].split("^", 1)[0]
            href = next_href if next_id[1:].startswith(prefix) else ""
        if not sections:
            raise ValueError(f"卷 {number} 未读得逐日正文")
        suffix = "-核对" if chapter_limit else ""
        identifier = f"hanchi-gaozong-{number:04}{suffix}"
        digest = sha256("\n".join(s["lines"][0] for s in sections).encode()).hexdigest()
        write_json(ARCHIVE / "文本" / f"{identifier}.json", {"id": identifier, "reign": "乾隆",
            "volume": number, "url": HANCHI, "name": f"中研院《清高宗实录》{title}",
            "sha256": digest, "sections": sections, "complete": not bool(chapter_limit)})
        print(f"中研院卷 {number}：{len(sections)} 条逐日原文已归档", flush=True)


def run(number, chapter_limit):
    if not chapter_limit and (ARCHIVE / "文本" / f"hanchi-gaozong-{number:04}.json").exists():
        return
    archive = Archive()
    title, href = archive.catalog()[number]
    archive.volume(number, title, href, chapter_limit)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("volumes", nargs="*", type=int, help="省略时从待补卷清单读取")
    parser.add_argument("--chapters", type=int)
    parser.add_argument("--workers", type=int, default=2)
    parser.add_argument("--catalogue", action="store_true", help="归档全部卷题供日期复校")
    args = parser.parse_args()
    if args.catalogue:
        catalogue = Archive().catalog()
        write_json(ARCHIVE / "中研院卷目.json",
            {"source": HANCHI, "volumes": {str(number): title for number, (title, _) in catalogue.items()}})
        print(f"已归档 {len(catalogue)} 个中研院卷题", flush=True)
        return
    volumes = args.volumes or [int(path.stem.rsplit("-", 1)[1]) for path in (ARCHIVE / "待补卷").glob("daizhi-gaozong-*.json")]
    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        for task in [pool.submit(run, number, args.chapters) for number in sorted(volumes)]:
            task.result()


if __name__ == "__main__":
    main()
