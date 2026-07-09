"""批量将 docs/ 目录下的 MD 文件通过 API 入库到向量数据库。"""
import os
import sys
import time
import requests

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")
BASE_URL = "http://localhost:8000"


_upload_counter = 0


def upload_file(filepath: str, title: str) -> dict:
    """上传单个文件到 /api/admin/upload。"""
    global _upload_counter
    _upload_counter += 1
    with open(filepath, "rb") as f:
        # 用编号确保合法文件名（避免中文编码问题）
        safe_name = f"doc_{_upload_counter:04d}.md"
        files = {"file": (safe_name, f, "text/markdown")}
        resp = requests.post(
            f"{BASE_URL}/api/admin/upload",
            files=files,
            data={"title": title},
            timeout=60,
        )
    if resp.status_code == 200:
        return resp.json()

    raise RuntimeError(f"upload failed [{resp.status_code}]: {resp.text[:300]}")


def check_status(doc_id: str) -> dict:
    """查询文档入库状态。"""
    resp = requests.get(f"{BASE_URL}/api/admin/documents/{doc_id}", timeout=10)
    return resp.json() if resp.status_code == 200 else {}


def main():
    doc_files = sorted(
        [f for f in os.listdir(DOCS_DIR) if f.endswith(".md")],
    )
    total = len(doc_files)
    print(f"Found {total} MD files, starting batch ingest...\n")

    doc_ids = []

    for i, filename in enumerate(doc_files, 1):
        filepath = os.path.join(DOCS_DIR, filename)
        title = filename.replace(".md", "")
        if title[0].isdigit() and "_" in title:
            title = title.split("_", 1)[1]

        try:
            result = upload_file(filepath, title)
            status = result.get("status", "?")
            doc_id = result.get("doc_id", "?")
            doc_ids.append(doc_id)
            print(f"[{i:02d}/{total}] OK {title}  -> submitted, doc_id={doc_id[:8]}...")
        except Exception as e:
            print(f"[{i:02d}/{total}] FAIL {title}  -> {e}")

        time.sleep(0.3)

    # 等待所有 Celery 任务完成
    print(f"\nWaiting 30s for Celery workers to finish...")
    time.sleep(30)

    # 检查入库结果
    done = 0
    error = 0
    pending = 0
    total_chunks = 0
    for i, doc_id in enumerate(doc_ids, 1):
        try:
            s = check_status(doc_id)
            if s.get("status") == "done":
                done += 1
                chunks = s.get("chunk_count", 0)
                total_chunks += chunks
                print(f"[{i:02d}/{total}] {s['title']} -> done, chunks={chunks}")
            elif s.get("status") == "error":
                error += 1
                print(f"[{i:02d}/{total}] {s['title']} -> ERROR: {s.get('error_msg', '?')[:100]}")
            else:
                pending += 1
                print(f"[{i:02d}/{total}] {s['title']} -> pending (still processing)")
        except Exception as e:
            print(f"[{i:02d}/{total}] -> check failed: {e}")

    print(f"\n{'='*60}")
    print(f"Result: done={done}, error={error}, pending={pending}, total_chunks={total_chunks}")
    print(f"{'='*60}")


if __name__ == "__main__":
    main()
