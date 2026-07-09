"""合规过滤 —— 输入/输出双向敏感词校验。"""
import re
from pathlib import Path

from loguru import logger

from app.core.config import settings

# 默认敏感词（后续从 config/sensitive_words.txt 加载扩展）
_DEFAULT_WORDS: set[str] = set()
_LOADED = False


def _load_words() -> set[str]:
    """加载敏感词库（默认内置 + 文件扩展）。"""
    global _LOADED

    words: set[str] = set()

    path = Path(settings.sensitive_words_path)
    if path.exists():
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                stripped = line.strip()
                if stripped and not stripped.startswith("#"):
                    words.add(stripped.lower())

    _LOADED = True
    logger.info(f"加载敏感词 {len(words)} 条")
    return words


def _ensure_loaded() -> None:
    global _DEFAULT_WORDS, _LOADED
    if not _LOADED:
        _DEFAULT_WORDS = _load_words()


def check_sensitive(text: str) -> tuple[bool, list[str]]:
    """检查文本是否包含敏感词。返回 (是否命中, 命中的词列表)。"""
    _ensure_loaded()
    hits: list[str] = []
    lower_text = text.lower()
    for word in _DEFAULT_WORDS:
        if word in lower_text:
            hits.append(word)
    return len(hits) > 0, hits


def filter_sensitive(text: str) -> tuple[str, bool]:
    """过滤文本中的敏感词（替换为 ***）。返回 (过滤后文本, 是否被修改)。"""
    _ensure_loaded()
    result = text
    modified = False
    for word in _DEFAULT_WORDS:
        pattern = re.compile(re.escape(word), re.IGNORECASE)
        if pattern.search(result):
            result = pattern.sub("***", result)
            modified = True
    return result, modified
