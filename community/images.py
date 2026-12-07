"""게시글 사진의 작은 버전(저화질 미리보기, 화면용)을 만들어 캐시한다.

휴대폰 사진은 한 장이 몇 MB라서 원본을 그대로 불러오면 본문이 한참 비어 보였다. 원본 파일은 건드리지 않고,
- LOW(320px, 낮은 화질): 거의 즉시 뜨는 미리보기
- HIGH(1600px): 화면에 보여 줄 선명한 버전
두 가지를 MEDIA_ROOT/variants/<너비>/ 아래에 만들어 둔다. 오래된 글의 사진은 처음 볼 때 만들어지므로 따로 변환할 필요가 없다.
화면 쪽 동작은 static/js/progressive-images.js (저화질을 먼저 보이고 선명한 버전이 오면 천천히 선명해진다).
"""
import hashlib
import os
from pathlib import Path

from django.conf import settings
from PIL import Image, ImageOps

LOW, HIGH = 320, 1600
WIDTHS = (LOW, HIGH)
SOURCE_DIRS = ("editor_images/", "post_attachments/")           # 이 폴더의 사진만 다룬다
EXTENSIONS = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}
MAX_PIXELS = 80_000_000                                         # 이보다 큰 그림은 줄이지 않고 원본을 쓴다 (메모리 보호)
PNG_KEEP_BYTES = 1_500_000                                      # 이보다 작은 PNG(스크린샷·도표)는 PNG로 유지해 글씨가 번지지 않게 한다
QUALITY = {LOW: 60, HIGH: 82}


def media_root():
    return Path(settings.MEDIA_ROOT).resolve()


def source_path(name):
    """요청된 사진의 원본 경로. 허용된 폴더·확장자가 아니거나 MEDIA_ROOT 밖이거나 없으면 None."""
    name = str(name or "").replace("\\", "/")
    if "\x00" in name or not name.startswith(SOURCE_DIRS) or Path(name).suffix.lower() not in EXTENSIONS:
        return None
    path = (media_root() / name).resolve()
    if media_root() not in path.parents or not path.is_file():
        return None
    return path


def variant_path(source, width, ext):
    stat = source.stat()
    key = hashlib.sha1(f"{source.relative_to(media_root())}:{stat.st_mtime_ns}:{stat.st_size}".encode()).hexdigest()
    return media_root() / "variants" / str(width) / f"{key}{ext}"


def make_variant(name, width):
    """(파일 경로, MIME). 만들 필요가 없거나(원본이 더 작음) 만들 수 없으면 원본을 돌려준다. 없는 사진이면 None."""
    source = source_path(name)
    if source is None or width not in WIDTHS:
        return None
    original = (source, EXTENSIONS[source.suffix.lower()])
    try:
        with Image.open(source) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
                return original
            image = ImageOps.exif_transpose(image)                    # 휴대폰 사진의 회전 정보를 반영한다
            if image.width <= width:
                return original                                       # 이미 작은 사진은 그대로 (키우지 않는다)
            has_alpha = image.mode in ("RGBA", "LA") or (image.mode == "P" and "transparency" in image.info)
            keep_png = has_alpha or (source.suffix.lower() == ".png" and width != LOW and source.stat().st_size <= PNG_KEEP_BYTES)
            ext, mime = (".png", "image/png") if keep_png else (".jpg", "image/jpeg")
            target = variant_path(source, width, ext)
            if target.exists():
                return target, mime
            height = max(1, round(image.height * width / image.width))
            resized = image.resize((width, height), Image.LANCZOS)
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_name(f".{target.name}.{os.getpid()}.tmp")
            if keep_png:
                resized.save(tmp, "PNG", optimize=True)
            else:
                resized.convert("RGB").save(tmp, "JPEG", quality=QUALITY[width], optimize=True, progressive=True)
            os.replace(tmp, target)                                   # 동시에 만들어도 반쯤 쓰인 파일이 읽히지 않게
            return target, mime
    except Exception:
        return original                                               # 못 읽으면 원본을 그대로 보여 준다 (사진이 안 뜨는 것보다 낫다)


def warm(name):
    """업로드 직후 두 버전을 미리 만들어 첫 방문도 빠르게 한다. 실패해도 업로드는 성공이다."""
    for width in WIDTHS:
        try:
            make_variant(name, width)
        except Exception:
            pass
