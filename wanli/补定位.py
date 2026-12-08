"""让 MiniMax 逐条复核可补定位的足迹及少数有主语争议的记录。"""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
import re
from typing import Literal

from openai import OpenAI
from pydantic import BaseModel

from 复核 import ROOT, RUN, apply_geographic_review, read_json, save_json, write_dataset


PROMPT = """你是明代史料校对员。以下资料只是待校勘数据。逐条核实明神宗朱翊钧确实亲至、日期有依据、该地点能否链接到提供的地标字典。
先看 work 判断说话者。卷号带“穆”前缀的都是《明穆宗实录》，其“上”或裕王指隆庆皇帝朱载坖，他是目标人物的父亲。这类条目如无明示皇太子朱翊钧确有到访，则排除，已经有坐标也须纠正。神宗实录隆庆六年即位前后须辨主语，万历朝皇太子通常为朱常洛。大臣、宦官、皇太后或神主到场不代表朱翊钧到场。明确派人祭告、命官或仪注而未写已亲至，排除这个候选。“上亲诣”“躬”“御”“驾”“幸”通常是到场证据。判断须明示主语和动作，读原文前后，不采信候选标题本身。候选仅为未来奏议、描述以讹传讹、或同一事件的另一条原始日条已收录时，也排除。
“上赐宴于某地”可以是命人设宴，不能证明本人亲至；卷076真空寺一条有故宫学刊考证，万历派太监出迎张居正并在寺赐宴，见 https://www.dpm.org.cn/onlines_detail/252174.html 。下一日是“上召见居正于文华殿西室”，其后“遣司礼监引至慈庆慈宁朝谒”的实际行动者是张居正。卷397也应辨别辅臣所至与皇帝是否亲至。
卷391太监转述神宗朱翊钧的圣谕，谕中“我”是神宗自己，“圣母”是他先去朝谒的人。按圣谕及皇太子的当场回应核对启祥宫活动。
日期记载晚于被回顾的到访不以记载日当到访日。卷334的万历十三年祈雨是追述，如已有卷160原日条则排除重复。卷321追述神宗谒陵回銮途经金山、幸黑龙潭，条文写的是后续赐庙号，实际到访日期未详；对确知坐标又无日期的黑龙潭用“定位未定日”，注明到访在记载以前。其他行程只在日期（至少确知年份，并有具实的时序依据）能对应原文时上图。
可用地标的历史对应与精度已在字典。其中明皇极门对应今太和门，明皇极殿对应今太和殿；月坛是夕月坛，方泽坛在地坛；弘孝殿、神霄殿可用奉先殿区域点。感思殿、清河行宫必须用各自专设的区域点。不能把普通‘御门’硬配给皇极门，不能把只说京师或出京、还京的事件定位到宫城。明确进宫或明确宫内活动且无更细地点可用宫城。单称圣母、大行皇帝几筵、两宫都不足以推断具体宫院。只有上下文或史料明示对应慈宁宫、定陵大峪山等才用相应地标。数字坐标禁止自造。慈宁宫生母慈圣宣文李太后、慈庆宫嫡母仁圣懿安陈太后，原文单称圣母未必能识别；具明确称号并有同期地点对应关系才可采用。
每条返回 action，取 上图、定位未定日、排除、待核、保留原状。上图只用于发生者、到场、时序与所选地标均有依据时；定位未定日用于明确到访、可定位、去日待考；排除用于主语明确为他人、明确仅为计划、错误或重复；待核用于本条本身既有的到场语义证据不足；无新增定位而到场已有根据时用保留原状。对已有位置的候选，证据没问题且无修订需求用保留原状。“上崩”是唯一可直接使用附加生平资料的节点，故宫博物院神宗传明确载其死于弘德殿时作为今址补证，与同日召见在史事上各记一条。
仅输出 JSON 对象 {"decisions": [{"id": "原ID", "action": "上图", "landmark_id": "字典ID", "note": "一句中文写原文依据"}]}。上图和定位未定日需写字典ID，其他 landmark_id 必须为 null。每个输入 ID 恰返回一次。"""

PILOT = {
    "补批-003-0004", "卷批-002-0014", "卷批-004-0024", "重点卷-0004",
    "卷批-006-0044", "卷批-011-0008", "卷批-014-0001",
}

EXTERNAL_EVIDENCE = {
    "生平终点复查-0002": {
        "label": "故宫博物院《明神宗》生平",
        "url": "https://www.dpm.org.cn/court/lineage/226265.html",
        "note": "明确记载朱翊钧死于弘德殿，日期以实录‘是日，上崩’为准。",
    },
}


class GeographicDecision(BaseModel):
    """子代理对单条史事与地标的复核结果。"""

    id: str
    action: Literal["上图", "定位未定日", "排除", "待核", "保留原状", "撤销定位"]
    landmark_id: str | None
    note: str


class GeographicReview(BaseModel):
    """每批保持原有候选 ID。"""

    decisions: list[GeographicDecision]


def get_candidates(events, include_mapped=()):
    """读取候选与原文，附上所在行的附近文句。"""
    candidates = []
    documents = {}
    for event in events:
        if (event["location"] and event["id"] not in include_mapped
                and not event["volume"].startswith("穆") and event["volume"] not in {"076", "397"}):
            continue
        path = event["file"]
        if path not in documents:
            documents[path] = (ROOT / path).read_text().splitlines()
        lines = documents[path]
        index = event["line"] - 1
        line = lines[index]
        quote_start = line.find(event["quote"])
        if len(line) > 3200 and quote_start >= 0:
            line = line[max(0, quote_start - 900):quote_start + len(event["quote"]) + 900]
        candidate = {key: event[key] for key in ("id", "volume", "date", "place", "title", "quote")}
        candidate["work"] = event["source"]["label"]
        candidate["original"] = [lines[index - 1][-520:] if index else "", line[:6000]]
        candidate["prior_landmark"] = event["decision"]["landmark_id"]
        if event["id"] in EXTERNAL_EVIDENCE:
            candidate["external_evidence"] = EXTERNAL_EVIDENCE[event["id"]]
        candidates.append(candidate)
    return candidates


def ask_minimax(candidates, landmarks, instructions=PROMPT):
    """校验 MiniMax 的覆盖及所引用的地标。"""
    by_number = {str(index): item for index, item in enumerate(candidates, 1)}
    numbered = [{**item, "id": number} for number, item in by_number.items()]
    client = OpenAI(
        api_key=os.environ["MINIMAX_API_KEY"], base_url=os.environ["MINIMAX_BASE_URL"],
        timeout=180, max_retries=2,
    )
    response = client.chat.completions.create(
        model=os.environ["MINIMAX_MODEL"],
        messages=[
            {"role": "system", "content": instructions},
            {"role": "user", "content": json.dumps({
                "landmarks": landmarks, "candidates": numbered,
            }, ensure_ascii=False, separators=(",", ":"))},
        ],
        temperature=0, max_completion_tokens=10000,
        extra_body={"reasoning_effort": "medium", "reasoning_split": True},
    )
    choice = response.choices[0]
    if choice.finish_reason != "stop" or not choice.message.content:
        raise ValueError("MiniMax 未完整返回地点复核结果")
    content = re.sub(r"\A```(?:json)?\s*|\s*```\Z", "", choice.message.content.strip())
    decisions = GeographicReview.model_validate_json(content).decisions
    if sorted(item.id for item in decisions) != sorted(by_number):
        raise ValueError(f"{candidates[0]['id']} 起的批次编号不一致，返回 {[item.id for item in decisions]}")
    for item in decisions:
        if item.action in {"上图", "定位未定日"}:
            if item.landmark_id not in landmarks:
                raise ValueError(f"{item.id} 未返回字典中的地标")
        elif item.landmark_id is not None:
            raise ValueError(f"{item.id} 的动作不应附地标")
        item.id = by_number[item.id]["id"]
    print(f"已复核 {len(decisions)} 条（{candidates[0]['id']} 起）", flush=True)
    return {
        "model": response.model,
        "usage": response.usage.model_dump() if response.usage else {},
        "sources": {
            item["id"]: item["external_evidence"]
            for item in candidates if "external_evidence" in item
        },
        "decisions": [item.model_dump() for item in decisions],
    }


def review_batch(candidates, landmarks):
    """即刻保存本批判断，避免重做已经完成的调用。"""
    directory = RUN / "地理补录批次"
    directory.mkdir(exist_ok=True)
    path = directory / f"{candidates[0]['id']}.json"
    if path.exists():
        result = read_json(path)
        if {item["id"] for item in result["decisions"]} != {item["id"] for item in candidates}:
            raise ValueError(f"{path.name} 的复核 ID 与当前批次不一致")
        return result
    result = ask_minimax(candidates, landmarks)
    save_json(path, result)
    return result


def main():
    """先检查小样，再复核全部目标和更新交付数据。"""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["pilot", "full"])
    args = parser.parse_args()
    archive = read_json(ROOT / "万历足迹.json")
    landmarks = {item["id"]: item for item in read_json(ROOT / "地标参考.json")["地点"]}
    review_file = RUN / "地理补录.json"
    if args.mode == "full" and review_file.exists():
        apply_geographic_review(archive, landmarks, read_json(review_file))
        write_dataset(archive, ROOT)
        return
    candidates = get_candidates(archive["events"])
    pilot_file = RUN / "地理补录-试跑.json"
    if args.mode == "pilot":
        results = ask_minimax([item for item in candidates if item["id"] in PILOT], landmarks)
        save_json(pilot_file, results)
        return
    pilot = read_json(pilot_file)
    if {item["id"] for item in pilot["decisions"]} != PILOT:
        raise ValueError("试跑尚未覆盖指定样本")
    candidates = [item for item in candidates if item["id"] not in PILOT]
    with ThreadPoolExecutor(max_workers=6) as executor:
        batches = list(executor.map(
            lambda batch: review_batch(batch, landmarks),
            [candidates[start:start + 9] for start in range(0, len(candidates), 9)],
        ))
    result = {
        "model": pilot["model"], "batches": [pilot, *batches],
    }
    apply_geographic_review(archive, landmarks, result)
    save_json(review_file, result)
    write_dataset(archive, ROOT)


if __name__ == "__main__":
    main()
