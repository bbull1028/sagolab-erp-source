"""Validate and normalize student portraits before storing them in the database."""
import base64
import binascii
import io
import re
import warnings

from PIL import Image, ImageOps, UnidentifiedImageError


def normalize_photo(value):
    if not isinstance(value, str) or len(value) > 1_400_000:
        raise ValueError('사진 크기를 줄여 다시 선택하세요.')
    match = re.fullmatch(r'data:image/(?:jpeg|png|webp);base64,([A-Za-z0-9+/=]+)', value)
    if not match:
        raise ValueError('JPG, PNG, WebP 사진을 선택하세요.')
    try:
        raw = base64.b64decode(match[1], validate=True)
        if len(raw) > 1024 * 1024:
            raise ValueError('사진 크기를 줄여 다시 선택하세요.')
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in ('JPEG', 'PNG', 'WEBP') or getattr(source, 'is_animated', False):
                    raise ValueError('움직이지 않는 JPG, PNG, WebP 사진을 선택하세요.')
                if source.width * source.height > 24_000_000:
                    raise ValueError('사진 해상도를 줄여 다시 선택하세요.')
                source.load()
                portrait = ImageOps.exif_transpose(source).convert('RGBA')
                portrait.thumbnail((720, 960), Image.Resampling.LANCZOS)
                clean = Image.new('RGB', portrait.size, 'white')
                clean.paste(portrait, mask=portrait.getchannel('A'))
                output = io.BytesIO()
                clean.save(output, 'JPEG', quality=88)
                return output.getvalue()
    except (binascii.Error, UnidentifiedImageError, OSError, Image.DecompressionBombError,
            Image.DecompressionBombWarning) as exc:
        raise ValueError('사진을 읽을 수 없습니다. 다른 JPG, PNG, WebP 파일을 선택하세요.') from exc
