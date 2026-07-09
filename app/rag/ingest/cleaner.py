"""文本清洗 —— 去噪、规范空白、表格文本结构化。"""
import re


def clean_text(text: str) -> str:
    # 合并多余空白行
    text = re.sub(r"\n{3,}", "\n\n", text)
    # 去除行首行尾多余空白（保留段落结构）
    text = re.sub(r"[ \t]+", " ", text)
    # 去除连续空格
    text = re.sub(r" {2,}", " ", text)
    return text.strip()
