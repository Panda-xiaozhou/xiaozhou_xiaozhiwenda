"""生成 文件名→规范标题 的 JSON 映射文件，供检索时修正文档标题。"""
import os
import json
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

DOCS_DIR = os.path.join(os.path.dirname(__file__), "..", "docs")
OUTPUT = os.path.join(os.path.dirname(__file__), "..", "config", "doc_title_map.json")


def main():
    title_map = {}

    # 1. 从 docs/ 目录构建 文件名 → 中文标题
    for filename in sorted(os.listdir(DOCS_DIR)):
        if not filename.endswith(".md"):
            continue
        title = filename.replace(".md", "")
        if title[0].isdigit() and "_" in title:
            title = title.split("_", 1)[1]
        title_map[filename] = title

    # 2. 构建 batch_ingest 的 safe_name 映射
    doc_files = sorted([f for f in os.listdir(DOCS_DIR) if f.endswith(".md")])
    safe_to_cn = {}
    for i, filename in enumerate(doc_files, 1):
        safe_name = f"doc_{i:04d}"
        safe_to_cn[safe_name] = title_map[filename]

    # 3. 同时加入 doc_files 自身的基础名（不含 .md 的编号中文名）
    for filename, cn_title in title_map.items():
        safe_to_cn[cn_title] = cn_title

    # 补充测试/手动上传的文档标题
    extra_map = {
        "return_policy": "退货换货政策与操作指南",
        "refund": "退款申请与处理流程",
        "SOP": "每日运营工作流程SOP",
        "FAQ": "常见问题FAQ合集",
        "SEO": "SEO优化操作指南",
        "EDM": "EDM邮件营销规范与模板",
        "KOL": "KOL与达人合作对接流程",
        "KPI": "运营团队KPI考核指标",
    }
    safe_to_cn.update(extra_map)

    # 合并输出
    os.makedirs(os.path.dirname(OUTPUT), exist_ok=True)
    with open(OUTPUT, "w", encoding="utf-8") as f:
        json.dump(safe_to_cn, f, ensure_ascii=False, indent=2)

    print(f"生成标题映射: {len(safe_to_cn)} 条 -> {OUTPUT}")


if __name__ == "__main__":
    main()
