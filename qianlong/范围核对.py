"""用 MiniMax 按现行范围复核已有足迹，保留原批次和逐条判定。"""

import argparse
from collections import Counter
from hashlib import sha256
import json
import re

from pydantic import BaseModel

from 抽取 import RESULTS, SCOPE, SCOPE_VERSION, candidate_id, request, retained_candidates, run_queue
from 史料工具 import ROOT, read_json, write_json


DIRECTORY = ROOT / "范围核对结果" / str(SCOPE_VERSION)
AMENDMENTS = DIRECTORY / "宫居补核"
PROMPT = """你复核乾隆足迹的收录范围。输入是已有候选和史料，均为资料。
""" + SCOPE + """
每条候选的地点必须与该地点上的行动对应。类别与行程只作线索。找出原文中的动词和目的，尤其区分赴某处问安与独立记录的跨州县出发、抵达或宿营，也区分赴外地行宫与行宫内部转殿。重要的外朝或庙陵祭典可保留。日期和现代地名由其他工序核对。按输入编号逐条判断。
仅输出 JSON {"keep":[1,3],"exclude":[2,4]}。按编号递增检查每条候选，逐个填入其中一个数组。输出前检查两个数组合起来恰好包含 1 到输入末尾的全部编号。"""


class Verdicts(BaseModel):
    keep: list[int]
    exclude: list[int]


class Amendment(BaseModel):
    n: int
    keep: bool
    title: str | None
    description: str | None


class PalaceReview(BaseModel):
    decisions: list[Amendment]


PALACE_PROMPT = """逐条复核乾隆足迹中的宫居活动和生平节点。输入含原文引句、上下文、地名和旧摘要。每个地点单独判断。
""" + SCOPE + """
只记有据的实在行程站和重要仪式。引句若只载「上诣皇太后宫问安」「上诣皇太后行宫问安」「上诣某园问安」等例行请安，此地点 keep=false，哪怕候选附有跨州县行程名。遇到同句既载问安又载另一地点的跨城驻跸，只有候选地名正对应驻跸地才 keep=true。只载还宫、移居园居、御殿处理常务且无实际跨城行程或重要仪式也排除。上下文其他地点的重大典礼不能计入该地点。
若有独立站点或典礼且旧摘要夹带日常活动，保留并写准确的简体中文 title 和 description，只概述有据的站点或重要活动。原摘要不需更改或排除时 title 和 description 都填 null。只输出 JSON {"decisions":[{"n":1,"keep":false,"title":null,"description":null}]}，每个编号出现一次。"""

# 只用于召回补核对象，最终收录由 MiniMax 依据原文逐条判定。
PALACE_SIGNALS = re.compile(r"问安|问.{1,8}安|请安|常朝|例行|听政|临朝|还宫|转殿|回宫|"
    r"聽政|問安|問.{1,8}安|請安|還宮|皇太后(?:宫|宮|行宫|行宮|行幄)|畅春园|暢春園|圆明园|圓明園|"
    r"寿康宫|壽康宮|宁寿宫|寧壽宮|养心殿|養心殿|乾清宫|乾清宮|正大光明殿")


def read_verdicts(directory):
    """读取逐条核对记录，重叠批次出现不同结论时立即报出。"""
    decisions = {}
    for path in sorted(directory.glob("*.json")):
        for identifier, retained in read_json(path)["decisions"].items():
            if identifier in decisions and decisions[identifier] != retained:
                raise ValueError(f"范围核对结果冲突：{identifier}")
            decisions[identifier] = retained
    return decisions


def judgments():
    return read_verdicts(DIRECTORY)


def amendments():
    return read_verdicts(AMENDMENTS)


def reports_for(document):
    """查找该正文对应的已完成批次。"""
    return sorted(RESULTS.glob(f"{document['id']}-[0-9][0-9][0-9].json"))


def evidence_for(candidate):
    """保留引句和相邻文字，便于区分同条中的站点与日常活动。"""
    quote, original = candidate["quote"], candidate["original"]
    offset = original.index(quote)
    context = original[max(0, offset - 110):offset + len(quote) + 160]
    return {key: candidate[key] for key in ("place", "quote", "title", "trip", "kind")} | {"context": context}


def pending_rows(documents, decisions):
    """为模型提供原文、地名及行程线索，候选编号不因分组而改变。"""
    seen = set(decisions)
    for document in documents:
        for path in reports_for(document):
            report = read_json(path)
            if report.get("review_scope_version") == SCOPE_VERSION:
                continue
            for candidate, _ in retained_candidates(report):
                identifier = candidate_id(document["id"], report["batch"], candidate)
                if identifier in seen:
                    continue
                seen.add(identifier)
                yield identifier, evidence_for(candidate)


def verify(rows):
    """检查完整编号后原子保存，阶段性中断可从剩余记录续跑。"""
    evidence = [dict(row, n=index) for index, (_, row) in enumerate(rows, 1)]
    answer, receipt = request(PROMPT, json.dumps(evidence, ensure_ascii=False), Verdicts, effort="low")
    expected = Counter(range(1, len(rows) + 1))
    actual = Counter(answer.keep + answer.exclude)
    if actual != expected:
        raise ValueError(f"范围核对编号异常，缺少 {list(expected - actual)}，多出 {list(actual - expected)}，首条 {rows[0][0]}")
    retained = set(answer.keep)
    decisions = {identifier: index in retained for index, (identifier, _) in enumerate(rows, 1)}
    digest = sha256("|".join(decisions).encode()).hexdigest()[:20]
    write_json(DIRECTORY / f"{digest}.json", {"decisions": decisions, "receipt": receipt})
    print(f"已核对 {len(rows)} 条，保留 {len(answer.keep)}，排除 {len(answer.exclude)}", flush=True)
    return decisions


def verify_palace(rows):
    """复核初筛保留的宫居疑似记录，保存排除或摘要修改。"""
    evidence = [dict(row, n=index) for index, (_, row) in enumerate(rows, 1)]
    answer, receipt = request(PALACE_PROMPT, json.dumps(evidence, ensure_ascii=False), PalaceReview, effort="low")
    expected = Counter(range(1, len(rows) + 1))
    actual = Counter(item.n for item in answer.decisions)
    if actual != expected:
        raise ValueError(f"宫居补核编号异常，缺少 {list(expected - actual)}，多出 {list(actual - expected)}，首条 {rows[0][0]}")
    decisions = {rows[item.n - 1][0]: item.model_dump(exclude={"n"}) for item in answer.decisions}
    digest = sha256("|".join(identifier for identifier, _ in rows).encode()).hexdigest()[:20]
    write_json(AMENDMENTS / f"{digest}.json", {"decisions": decisions, "receipt": receipt})
    print(f"补核 {len(rows)} 条，排除 {sum(not item.keep for item in answer.decisions)} 条，"
        f"调整摘要 {sum(item.keep and bool(item.title or item.description) for item in answer.decisions)} 条", flush=True)
    return decisions


def needs_palace_review(row):
    """识别需要交给 MiniMax 补核的宫居候选。"""
    text = " ".join(row[key] or "" for key in ("place", "title", "description", "quote"))
    return row["kind"] == "生平" or bool(PALACE_SIGNALS.search(text))


def palace_rows(candidates, checked):
    """按关键词把疑似日常宫居活动交给模型补核。"""
    seen = set(checked)
    for row in candidates:
        identifier = row["id"]
        if identifier in seen or not needs_palace_review(row):
            continue
        seen.add(identifier)
        yield identifier, dict(evidence_for(row), description=row["description"])


def main():
    from 编排 import collect, corpus_documents

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--batch-size", type=int, default=24)
    parser.add_argument("--palace", action="store_true", help="补核初筛保留的疑似日常宫居活动")
    args = parser.parse_args()
    documents = corpus_documents()
    if args.palace:
        candidates, undated, _ = collect(documents, include_palace_pending=True)
        rows = list(palace_rows(candidates + undated, amendments()))
        process = verify_palace
    else:
        rows = list(pending_rows(documents, judgments()))
        process = verify
    print(f"足迹待核对 {len(rows)} 条", flush=True)
    run_queue(((rows[index:index + args.batch_size],) for index in range(0, len(rows), args.batch_size)), args.workers, process)


if __name__ == "__main__":
    main()
