"""飞书回调签名校验与消息解密。"""
import hashlib
import json
import base64

from Crypto.Cipher import AES
from Crypto.Util.Padding import unpad
from fastapi import HTTPException, Request
from loguru import logger

from app.core.config import settings


def _aes_decrypt(encrypted: bytes, key: bytes) -> bytes:
    """AES-256-CBC 解密，IV 为密文前 16 字节。"""
    iv = encrypted[:16]
    ciphertext = encrypted[16:]
    cipher = AES.new(key, AES.MODE_CBC, iv=iv)
    return unpad(cipher.decrypt(ciphertext), AES.block_size)


def decrypt_feishu_body(encrypt_str: str) -> dict:
    """
    解密飞书加密请求体。

    飞书配置 Encrypt Key 后，事件推送 body 为 {"encrypt": "base64密文"}。
    解密算法：AES-256-CBC；密钥 = SHA256(encrypt_key) 前 32 字节；
    IV = base64 解码后密文前 16 字节。
    """
    if not settings.feishu_encrypt_key:
        raise ValueError("feishu_encrypt_key 未配置")

    # 密钥：对 encrypt_key 做 SHA256
    key = hashlib.sha256(settings.feishu_encrypt_key.encode()).digest()

    # Base64 解码密文
    raw = base64.b64decode(encrypt_str)

    # 解密
    plaintext = _aes_decrypt(raw, key)

    return json.loads(plaintext)


def verify_feishu_signature(request: Request, body: bytes) -> bool:
    """校验飞书事件订阅签名。"""
    if not settings.feishu_verification_token:
        logger.warning("feishu_verification_token 未配置，跳过签名校验")
        return True

    timestamp = request.headers.get("X-Lark-Request-Timestamp", "")
    nonce = request.headers.get("X-Lark-Request-Nonce", "")
    signature = request.headers.get("X-Lark-Signature", "")

    if not all([timestamp, nonce, signature]):
        return False

    raw = f"{timestamp}{nonce}{settings.feishu_encrypt_key}{body.decode('utf-8', errors='replace')}"
    expected = hashlib.sha256(raw.encode()).hexdigest()

    return signature == expected


def verify_feishu_token(body: dict) -> bool:
    """事件订阅 URL 验证 —— 飞书会发 challenge。"""
    token = body.get("token", "")
    return token == settings.feishu_verification_token
