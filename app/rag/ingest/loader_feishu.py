"""飞书云文档/知识库 wiki 拉取与解析。（预留 —— 需飞书应用授权）"""
from loguru import logger


async def load_feishu_wiki(wiki_token: str, space_id: str = "") -> list[dict]:
    """拉取飞书知识库 wiki 节点列表及文档内容。

    Args:
        wiki_token: 飞书知识库 token
        space_id: 知识空间 ID

    Returns:
        文档列表，每个元素为 {"title", "text", "meta"}
    """
    logger.info(f"飞书知识库同步: wiki_token={wiki_token}, space_id={space_id}")

    # TODO: 接入 lark-oapi 实现
    # 1. 调用 /open-apis/wiki/v2/spaces/{space_id}/nodes 列出节点
    # 2. 对每个文档节点调用 /open-apis/docx/v1/documents/{document_id}/raw_content 导出
    # 3. 解析 blocks 为纯文本

    documents: list[dict] = []
    # ... 实际实现留待飞书应用配置完成后对接

    logger.warning("飞书文档拉取尚未实现 —— 需飞书应用权限与 SDK 对接")
    return documents
