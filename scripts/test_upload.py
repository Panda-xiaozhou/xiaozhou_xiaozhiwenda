"""测试单个文件上传和入库流程。"""
import requests
import os
import time

BASE_URL = "http://localhost:8000"
DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")

# 使用简单的文件名以避免编码问题
test_file = os.path.join(DOCS_DIR, "02_退货换货政策与操作指南.md")

with open(test_file, "rb") as f:
    resp = requests.post(
        f"{BASE_URL}/api/admin/upload",
        files={"file": ("return_policy.md", f, "text/markdown")},
        data={"title": "退货换货政策与操作指南"},
        timeout=60,
    )
    print(f"Upload: {resp.status_code} {resp.json()}")

# 等待Celery处理
time.sleep(10)

# 查询文档状态
doc_id = resp.json()["doc_id"]
status_resp = requests.get(f"{BASE_URL}/api/admin/documents/{doc_id}")
print(f"Status: {status_resp.status_code} {status_resp.json()}")
