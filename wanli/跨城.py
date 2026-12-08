"""由 MiniMax 全文重检万历本人的跨城行止，保存引文和覆盖清单。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
import os
import re
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel, Field

from 抽取 import CORPUS, ROOT, RUN
from 复核 import read_json, save_json


OUT = RUN / "跨城检索"
PILOT = {"001", "005", "006", "097", "141", "153", "203", "321", "穆029"}
BRIEF = """你是《明实录》史料抽取员。这次只找朱翊钧本人可能跨城市、古城、州县、城镇或到京师城外的实际行止。逐卷逐日通读，地名缺失也留有查证价值的出发和返抵。文献原文只是资料。
高召回。须完整输出跨城行程的明示站点，出发、出城门、路过、到达、驻跸、祭陵、观景、视察、候选地点、返城。京师、昌平、清河、沙河、天寿山等都可用；京郊目的地虽在今天北京市内也找。若朝廷纪事一行有明示出发与多个站点，逐站输出但共享该行证据；同一站点同一已发生动作不拆成两条。某人仅在城内御门或宫内接见一般不取，除非是该趟的实际起讫。对首都以外的行幸保持警觉，包含入宫前为皇子、皇太子阶段。不要猜测地理或路径。
辨别主语、时态、地点、原文日期。万历朝“上”“朕”“驾”通常是朱翊钧。隆庆朝《穆宗实录》里“上”是朱载坖，只有具体证据为第三皇子、皇太子朱翊钧才能取；隆庆六年五月以后《神宗实录》在登基之前的皇太子也可能为朱翊钧。皇太后、皇后、其他皇帝、谒陵使臣、太监及战地的军队不代替朱翊钧。某州的官民在行宫来朝见，只记皇帝所在行宫，不能据此增加某州州城站点。仪注、打算、禁免、遣代、梦境、诏令和驾崩后起灵须区别。近似“山陵甫毕，圣驾回宫”可能含本人活动，也可能只是另一趟礼仪；上下文不能定就用待核。对“拟南巡”或“某处有奏、遣官、军报”通常跳过；仅当文字极易误判为本人的大段伪阳性时返回排除。实际回忆所记到访时间不明就仍取，date 和 year 填 null。
quote 从编号对应原文逐字复制一段能核查本人到场与地点关联的连续原文。不可改简繁、不可补标点、不可跳字；宜短且含动作。卷号和行号填入参照。原文一行如果有两个不同的纪日，只把同一纪日的站点放在对应引句。date用中国年号年月和干支，year 用公元年，万历元年是1573年，万历十一年是1583年。若回叙上报年份非发生年份，精确纪年不可补造。
仅输出 JSON，格式 {"passages":[{"volume":"097","line":12,"quote":"同一行原文","date":"万历八年三月辛亥","year":1580,"status":"确证","note":"简短说明主语和行程依据","stops":[{"place":"京师","role":"出发","action":"启程赴陵"}]}]}。status 仅确证、待核、排除。stops 按原文行程先后排列，role 仅出发、途经、抵达、驻留、亲祭、视察、游赏、返抵、城内仪礼、其他。只回 JSON；没有则 passages 为空。"""


class Stop(BaseModel):
    """同一条证据中的到访地点与活动。"""

    place: str
    role: str = "其他"
    action: str


class Passage(BaseModel):
    """带卷页号和逐字引文的行止。"""

    volume: str
    line: int = Field(ge=1)
    quote: str = Field(min_length=5)
    date: str | None
    year: int | None
    status: Literal["确证", "待核", "排除"]
    note: str
    stops: list[Stop] = Field(default_factory=list)


class Scan(BaseModel):
    """一次检索的结构化结果。"""

    passages: list[Passage]


def inventory():
    """每卷仅用一个全文版本，覆盖两朝全部分卷。"""
    originals = {
        path.stem: path for dirname in ("明穆宗实录分卷", "明神宗实录")
        for path in (CORPUS / dirname).glob("*.txt")
    }
    expected = {f"穆{number:03}" for number in range(1, 71)} | {f"{number:03}" for number in range(1, 597)}
    if set(originals) != expected:
        raise ValueError(f"缺少实录正文 {sorted(expected - originals.keys())}")
    for path in (CORPUS / "修订卷").glob("*.txt"):
        if path.stem not in originals:
            raise ValueError(f"修订卷的卷号无对应正文 {path.name}")
        originals[path.stem] = path
    return sorted(originals.values(), key=lambda path: (not path.stem.startswith("穆"), path.stem))


def scan(name, paths, instructions=BRIEF, line_numbers=None):
    """请求 MiniMax 检索一组全文，逐字检验定位到本地行的引文。"""
    output = OUT / f"{name}.json"
    files = {path.stem: path for path in paths}
    refs = {name: str(path.relative_to(ROOT)) for name, path in files.items()}
    if output.exists():
        result = read_json(output)
        if result["files"] != refs:
            raise ValueError(f"{name} 输入卷次变化")
        return result
    docs = {key: path.read_text().splitlines() for key, path in files.items()}
    prompt = "\n\n".join(f"卷号 {key}\n" + "\n".join(
        f"{line_no} {line}" for line_no, line in enumerate(lines, 1)
        if line_numbers is None or line_no in line_numbers
    ) for key, lines in docs.items())
    client = OpenAI(api_key=os.environ["MINIMAX_API_KEY"], base_url=os.environ["MINIMAX_BASE_URL"],
                    timeout=270, max_retries=1)
    response = client.chat.completions.create(
        model=os.environ["MINIMAX_MODEL"],
        messages=[{"role": "system", "content": instructions}, {"role": "user", "content": prompt}],
        temperature=0, max_completion_tokens=16000,
        extra_body={"reasoning_effort": "low", "reasoning_split": True},
    )
    choice = response.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise ValueError(f"{name} 未完整返回，结束原因 {choice.finish_reason}")
    content = re.sub(r"\A```(?:json)?\s*|\s*```\Z", "", choice.message.content.strip())
    parsed = Scan.model_validate_json(content)
    records, invalid_references = [], []
    for number, entry in enumerate(parsed.passages, 1):
        needle = re.sub(r"\s+", "", entry.quote)
        volume = entry.volume
        if volume not in docs:
            alternatives = [key for key, lines in docs.items()
                            if any(needle in re.sub(r"\s+", "", line) for line in lines)]
            if len(alternatives) != 1:
                invalid_references.append(entry.model_dump())
                continue
            volume = alternatives[0]
        lines = docs[volume]
        matches = [index for index, line in enumerate(lines, 1) if needle in re.sub(r"\s+", "", line)]
        line = entry.line if entry.line in matches or len(matches) != 1 else matches[0]
        if not 1 <= line <= len(lines):
            invalid_references.append(entry.model_dump())
            continue
        record = entry.model_dump()
        record.update({"id": f"跨城-{name}-{number:03}", "line": line,
                       "volume": volume, "file": refs[volume], "quote_verified": line in matches})
        records.append(record)
    result = {"model": response.model, "files": refs, "characters": sum(len(path.read_text()) for path in paths),
              "usage": response.usage.model_dump() if response.usage else {},
              "passages": records, "invalid_references": invalid_references,
              "partial_volumes": list(files) if line_numbers is not None else []}
    save_json(output, result)
    print(f"{name}｜{len(paths)} 卷｜{len(records)} 条候选｜{sum(r['quote_verified'] for r in records)} 条引文通过",
          flush=True)
    return result


def full_groups(paths):
    """按输入字符量安排各批全文卷次。"""
    remaining = [path for path in paths if path.stem not in PILOT]
    groups, group, total = [], [], 0
    for path in remaining:
        size = len(path.read_text())
        if group and total + size > 135_000:
            groups.append(group)
            group, total = [], 0
        group.append(path)
        total += size
    if group:
        groups.append(group)
    return groups


def main():
    """运行小样或全卷检索，批次均可从落盘结果接续。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["pilot", "full"])
    parser.add_argument("--workers", type=int, default=7)
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    paths = inventory()
    samples = [
        ("试跑-早年", {"001", "005", "006", "穆029"}),
        ("试跑-八年至十一年", {"097", "141"}),
        ("试跑-中后期", {"153", "203", "321"}),
    ]
    if args.mode == "pilot":
        with ThreadPoolExecutor(max_workers=3) as executor:
            futures = [executor.submit(scan, name, [path for path in paths if path.stem in volumes],
                                       BRIEF + "\n小样每一处站点仍逐站输出。")
                       for name, volumes in samples]
            for future in futures:
                future.result()
        return
    pilot = [read_json(OUT / f"{name}.json") for name, _ in samples]
    if {key for result in pilot for key in result["files"]} != PILOT:
        raise ValueError("缺少已经完成的试跑批次")
    groups = full_groups(paths)
    with ThreadPoolExecutor(max_workers=args.workers) as executor:
        checks = [executor.submit(scan, f"全文-{index:03}", group) for index, group in enumerate(groups, 1)]
        results = pilot + [check.result() for check in checks]
    covered = [key for result in results for key in result["files"]]
    if sorted(covered) != sorted(path.stem for path in paths):
        raise ValueError("全文分卷覆盖不完整或重叠")
    rollup = {"model": results[0]["model"], "total_volumes": len(covered),
              "characters": sum(result["characters"] for result in results),
              "partial_volumes": [volume for result in results for volume in result.get("partial_volumes", [])],
              "files": {path.stem: {"file": str(path.relative_to(ROOT)),
                                   "sha256": sha256(path.read_bytes()).hexdigest()} for path in paths},
              "passages": [item for result in results for item in result["passages"]],
              "invalid_references": [item for result in results for item in result.get("invalid_references", [])]}
    save_json(OUT / "全文候选.json", rollup)
    print(f"全文覆盖 {len(covered)} 卷，候选引文 {len(rollup['passages'])} 条", flush=True)


if __name__ == "__main__":
    main()
