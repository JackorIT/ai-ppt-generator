from pathlib import PurePosixPath

from fastapi import APIRouter, HTTPException, Response, status

from app.services.media import MEDIA_PREFIX, load_image

router = APIRouter(prefix="/media", tags=["media"])

CONTENT_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
}


@router.get("/{key:path}")
async def get_media(key: str) -> Response:
    # 不鉴权：<img> 标签无法携带 Authorization 头；键包含随机 UUID 不可枚举，
    # 且端点只暴露 media/ 前缀，用户上传的原始文档存在 uploads/ 前缀下不受影响。
    """按存储 key 返回图片二进制，并设置 immutable 长期缓存。

    key 必须以 media/ 开头且文件存在，否则 404；uploads/ 下的原始文档不会暴露。
    不鉴权：页面 <img> 标签无法携带 Authorization 头，且 key 含 UUID 不可枚举"""
    if not key.startswith(MEDIA_PREFIX):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="资源不存在")

    try:
        data = load_image(key)
    except FileNotFoundError as error:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="资源不存在") from error

    extension = PurePosixPath(key).suffix.lower()
    media_type = CONTENT_TYPES.get(extension, "application/octet-stream")
    return Response(
        content=data,
        media_type=media_type,
        headers={"Cache-Control": "public, max-age=31536000, immutable"},
    )
