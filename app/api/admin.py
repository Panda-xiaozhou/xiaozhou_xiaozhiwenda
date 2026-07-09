"""知识管理后台 API —— 文件上传、飞书同步、状态查询、索引管理。"""
import os

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.services.ingest_service import (
    get_doc_status,
    list_documents,
    save_uploaded_file,
    trigger_ingest,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])

UPLOAD_DIR = "uploads"


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    title: str = Form(""),
    session: AsyncSession = Depends(get_db),
):
    """上传本地文档触发入库。"""
    if not file.filename:
        raise HTTPException(status_code=400, detail="文件名不能为空")

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="文件内容为空")

    filepath = save_uploaded_file(UPLOAD_DIR, file.filename, content)
    doc_title = title or file.filename.rsplit(".", 1)[0]

    result = await trigger_ingest(
        file_path=filepath,
        title=doc_title,
        source_type="local",
        session=session,
    )
    return result


@router.get("/documents")
async def list_docs(session: AsyncSession = Depends(get_db)):
    """列出所有已入库文档。"""
    return await list_documents(session)


@router.get("/documents/{doc_id}")
async def get_doc(doc_id: str, session: AsyncSession = Depends(get_db)):
    """查询文档入库状态。"""
    status = await get_doc_status(doc_id, session)
    if status is None:
        raise HTTPException(status_code=404, detail="文档不存在")
    return status


@router.post("/feishu/sync")
async def sync_feishu_wiki(
    wiki_token: str = "",
    session: AsyncSession = Depends(get_db),
):
    """触发飞书知识库 wiki 同步（预留 —— 需配置飞书应用权限与 wiki_token）。"""
    if not wiki_token:
        raise HTTPException(status_code=400, detail="需要提供 wiki_token")

    # 飞书同步为异步任务，后续阶段实现 loader_feishu
    result = await trigger_ingest(
        file_path=f"feishu://{wiki_token}",
        title=f"飞书Wiki: {wiki_token}",
        source_type="feishu",
        session=session,
    )
    return result
