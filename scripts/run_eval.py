"""离线评测脚本 —— 召回率（Hit Rate / MRR）+ 回答质量评估。"""
import asyncio
import json
import sys
import os
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from loguru import logger

from app.llm.factory import get_embed_client, get_llm_client, get_rerank_client
from app.rag.pipeline import run_rag_pipeline


def load_eval_data(dataset_path: str) -> list[dict]:
    """加载评测数据集。"""
    data = []
    with open(dataset_path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                data.append(json.loads(line))
    return data


def calc_hit_rate(hits: list[dict], relevant_docs: list[str]) -> bool:
    """判断召回的文档是否命中期望知识源。"""
    if not relevant_docs:
        return True
    for hit in hits:
        doc_title = hit.get("doc_title", "")
        for expected in relevant_docs:
            if expected.lower() in doc_title.lower():
                return True
    return False


def calc_mrr(results: list[dict], relevant_docs: list[str]) -> float:
    """计算 MRR（Mean Reciprocal Rank）。"""
    if not relevant_docs:
        return 1.0
    for rank, hit in enumerate(results, 1):
        doc_title = hit.get("doc_title", "")
        for expected in relevant_docs:
            if expected.lower() in doc_title.lower():
                return 1.0 / rank
    return 0.0


async def run_evaluation(dataset_path: str) -> dict:
    """运行离线评测。"""
    data = load_eval_data(dataset_path)
    if not data:
        logger.warning("评测数据集为空")
        return {}

    llm_client = get_llm_client()
    embed_client = get_embed_client()
    rerank_client = get_rerank_client()

    total = len(data)
    hit_count = 0
    mrr_sum = 0.0
    total_time = 0.0
    results_detail = []

    for i, item in enumerate(data):
        question = item["question"]
        expected = item.get("relevant_docs", [])

        logger.info(f"[{i+1}/{total}] 评估: {question[:60]}")

        start = time.time()
        try:
            # 只跑检索部分（不生成完整回答），评估召回
            from app.rag.retrieval.hybrid_retriever import hybrid_retrieve
            from app.rag.retrieval.reranker import rerank_candidates

            candidates = await hybrid_retrieve(question, embed_client)
            ranked = await rerank_candidates(question, candidates, rerank_client)

            elapsed = time.time() - start
            total_time += elapsed

            hit = calc_hit_rate(ranked, expected)
            mrr = calc_mrr(ranked, expected)

            if hit:
                hit_count += 1
            mrr_sum += mrr

            results_detail.append({
                "question": question,
                "expected_docs": expected,
                "hit": hit,
                "mrr": mrr,
                "retrieved_count": len(ranked),
                "time_seconds": elapsed,
            })

        except Exception as e:
            logger.error(f"评估出错: {question[:60]} - {e}")
            results_detail.append({
                "question": question,
                "error": str(e),
            })

    hit_rate = hit_count / total if total > 0 else 0
    mrr_avg = mrr_sum / total if total > 0 else 0
    avg_time = total_time / total if total > 0 else 0

    result = {
        "total": total,
        "hit_rate": round(hit_rate, 4),
        "mrr": round(mrr_avg, 4),
        "avg_time_seconds": round(avg_time, 2),
        "details": results_detail,
    }

    # 打印报告
    print("\n" + "=" * 50)
    print(" RAG 离线评测报告")
    print("=" * 50)
    print(f" 评测数量:    {total}")
    print(f" Hit Rate:    {hit_rate:.2%}")
    print(f" MRR:         {mrr_avg:.4f}")
    print(f" 平均耗时:    {avg_time:.2f}s")
    print("=" * 50)

    # 保存报告
    report_path = Path(dataset_path).parent / "eval_report.json"
    with open(report_path, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(f"\n详细报告已保存至: {report_path}")

    return result


if __name__ == "__main__":
    dataset = os.path.join(os.path.dirname(__file__), "eval_dataset.jsonl")
    asyncio.run(run_evaluation(dataset))
