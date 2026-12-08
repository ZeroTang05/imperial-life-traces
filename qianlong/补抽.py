"""按原文条目补抽未完成批次，并按原始行号汇总覆盖。"""

import argparse
from hashlib import sha256
import json
import re
from time import sleep

from 抽取 import FAILURES, RESULTS, SCOPE_VERSION, batches, run_batch, run_queue
from 编排 import corpus_documents
from 史料工具 import read_json, write_json


SEGMENTS = RESULTS / "分段"


def segments(rows, limit=2000):
    """沿史料条目原有边界分段，原文和标题完整保留。"""
    start, size = 0, 0
    for index, (heading, text) in enumerate(rows):
        weight = len(heading) + len(text)
        if index > start and size + weight > limit:
            yield start, index
            start, size = index, 0
        size += weight
    if start < len(rows):
        yield start, len(rows)


def review_segment(document, rows, number, parts, start, end, *, sentence_pass=True):
    """已归档分段可续跑。失败的组合分开处理，每个原始条目单独留档。"""
    directory = parts / f"{start + 1:03}-{end:03}"
    name = f"{document['id']}-{number:03}.json"
    path = directory / name
    failure = directory / "待处理" / name
    previous = read_json(failure) if failure.exists() else None
    if not path.exists() and (previous is None or previous.get("status") != 422):
        # 分句失败会在很短时间内返回，留出服务请求间隔。
        sleep(2)
        run_batch(document, rows[start:end], number, "low", 4, directory=directory)
    if path.exists():
        yield start, end, read_json(path)
    elif end - start > 1:
        middle = (start + end) // 2
        yield from review_segment(document, rows, number, parts, start, middle, sentence_pass=sentence_pass)
        yield from review_segment(document, rows, number, parts, middle, end, sentence_pass=sentence_pass)
    elif sentence_pass:
        heading, text = rows[start]
        sentences = [(heading, portion) for portion in re.findall(r"[^。｡；]+[。｡；]*|[。｡；]+", text)]
        if len(sentences) < 2:
            yield start, end, None
            return
        assert "".join(text for _, text in sentences) == text
        for first, last in segments(sentences, len(heading) + 150):
            for left, right, result in review_segment(document, sentences, number, directory / "原条分句",
                                                       first, last, sentence_pass=False):
                if result:
                    for key in ("candidates", "rejected_quotes"):
                        for event in result[key]:
                            event["line"] = 1
                    result["sentences"] = [left + 1, right]
                yield start, end, result
    else:
        yield start, end, None


def repair_batch(document, rows, number):
    """把分段判定拼回原批次。逐条拒绝的行保持未复核状态。"""
    name = f"{document['id']}-{number:03}.json"
    parts = SEGMENTS / name.removesuffix(".json")
    path = RESULTS / name
    original_failure = FAILURES / name
    source = {key: document[key] for key in ("id", "name", "url", "volume", "revision") if key in document}
    report = {"source": source, "batch": number, "lines": len(rows),
        "input_sha256": sha256(json.dumps(rows, ensure_ascii=False).encode()).hexdigest(),
        "review_scope_version": SCOPE_VERSION, "candidates": [], "decisions": [], "rejected_quotes": [],
        "segments": [], "unreviewed": []}
    unreviewed = set()
    for start, end in segments(rows):
        for left, right, result in review_segment(document, rows, number, parts, start, end):
            if result is None:
                unreviewed.add(left + 1)
                continue
            for key in ("candidates", "rejected_quotes"):
                report[key].extend(dict(event, line=event["line"] + left) for event in result[key])
            for decision in result["decisions"]:
                report["decisions"].append(dict(decision, candidate=len(report["decisions"]) + 1))
            report["segments"].append({"first": left + 1, "last": right,
                "extraction": result["extraction"], "review": result["review"],
                **({"sentences": result["sentences"]} if "sentences" in result else {})})
    report["unreviewed"] = sorted(unreviewed)
    write_json(path, report)
    if not report["unreviewed"]:
        original_failure.unlink(missing_ok=True)
        (RESULTS / "进行中" / name).unlink(missing_ok=True)
    print(f"{name}：复核 {len(rows) - len(report['unreviewed'])}/{len(rows)} 条，"
        f"待处理原文行号 {report['unreviewed']}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("sources", nargs="*", help="依文献编号限定补抽范围")
    parser.add_argument("--workers", type=int, default=2)
    args = parser.parse_args()
    documents = [document for document in corpus_documents() if not args.sources or document["id"] in args.sources]
    work = [(document, rows, number) for document in documents for number, rows in enumerate(batches(document, 11500), 1)
        if (FAILURES / f"{document['id']}-{number:03}.json").exists()]
    print(f"待补抽 {len(work)} 个批次", flush=True)
    run_queue(work, args.workers, repair_batch)


if __name__ == "__main__":
    main()
