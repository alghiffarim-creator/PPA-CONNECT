"""Generate the only static-photo backup in a separate, resource-limited process."""
import io
import resource
import sys

from PIL import Image, ImageOps


def encode(raw):
    Image.MAX_IMAGE_PIXELS = 24_000_000
    with Image.open(io.BytesIO(raw), formats=('JPEG','PNG','WEBP','GIF')) as image:
        if getattr(image,'is_animated',False):
            return b'ANIMATED'
        image.draft('RGB',(1600,1600))
        if image.width*image.height > Image.MAX_IMAGE_PIXELS:
            raise ValueError('oversized image')
        image.thumbnail((1600,1600))
        photo = ImageOps.exif_transpose(image).convert('RGBA' if image.has_transparency_data else 'RGB')
        photo.info.clear()
        for edge, quality in [(1600,80),(1280,70),(960,60),(640,50)]:
            photo.thumbnail((edge,edge))
            result = io.BytesIO()
            photo.save(result,format='WEBP',quality=quality,method=3)
            if result.tell() <= 650_000:
                return result.getvalue()
    raise ValueError('cannot fit photo')


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_AS,(210*1024**2,)*2)
    resource.setrlimit(resource.RLIMIT_CPU,(10,10))
    sys.stdout.buffer.write(encode(sys.stdin.buffer.read()))
