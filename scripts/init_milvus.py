"""初始化 Milvus Collection —— dense + sparse 双字段 + 索引。"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from pymilvus import (
    Collection,
    CollectionSchema,
    DataType,
    FieldSchema,
    connections,
    utility,
)

from app.core.config import settings

DENSE_DIM = 1024  # BGE-M3 dense 维度


def create_collection() -> None:
    connections.connect(host=settings.milvus_host, port=settings.milvus_port)

    col_name = settings.milvus_collection_name

    if utility.has_collection(col_name):
        print(f"Collection '{col_name}' 已存在，删除重建...")
        utility.drop_collection(col_name)

    fields = [
        FieldSchema(name="id", dtype=DataType.VARCHAR, max_length=256, is_primary=True),
        FieldSchema(name="dense_vector", dtype=DataType.FLOAT_VECTOR, dim=DENSE_DIM),
        FieldSchema(name="sparse_vector", dtype=DataType.SPARSE_FLOAT_VECTOR),
        FieldSchema(name="text", dtype=DataType.VARCHAR, max_length=65535),
        FieldSchema(name="doc_id", dtype=DataType.VARCHAR, max_length=256),
        FieldSchema(name="doc_title", dtype=DataType.VARCHAR, max_length=512),
        FieldSchema(name="source_type", dtype=DataType.VARCHAR, max_length=64),
        FieldSchema(name="chunk_index", dtype=DataType.INT64),
    ]

    schema = CollectionSchema(fields, description="知识库文档分块向量")

    col = Collection(name=col_name, schema=schema)

    # 稠密向量 HNSW 索引
    dense_index_params = {
        "index_type": "HNSW",
        "metric_type": "COSINE",
        "params": {"M": 16, "efConstruction": 200},
    }
    col.create_index(field_name="dense_vector", index_params=dense_index_params)
    print(f"   dense_vector 索引创建成功 (HNSW / COSINE)")

    # 稀疏向量 BM25 索引
    sparse_index_params = {
        "index_type": "SPARSE_INVERTED_INDEX",
        "metric_type": "IP",
    }
    col.create_index(field_name="sparse_vector", index_params=sparse_index_params)
    print(f"   sparse_vector 索引创建成功 (SPARSE_INVERTED_INDEX / BM25)")

    col.load()
    print(f"Collection '{col_name}' 创建完成，已加载到内存")

    print(f"\nSchema: {col.schema}")
    print(f"索引: {col.indexes}")


if __name__ == "__main__":
    create_collection()
