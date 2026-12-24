"""Generate a compact static-photo backup in an isolated, bounded process."""
import os
import resource
import sys

os.environ['VIPS_CONCURRENCY'] = '1'
import pyvips

pyvips.cache_set_max(0)


def encode(raw):
    # Restrict the decoder before passing any bytes to libvips.
    if raw.startswith(b'\xff\xd8\xff'):
        loader = pyvips.Image.jpegload_buffer
    elif raw.startswith(b'\x89PNG\r\n\x1a\n'):
        loader = pyvips.Image.pngload_buffer
        # A valid PNG animation declares acTL before IDAT.
        pos = 8
        while pos+12 <= len(raw):
            kind = raw[pos+4:pos+8]
            if kind == b'acTL':
                return b'ANIMATED'
            if kind == b'IDAT':
                break
            pos += 12 + int.from_bytes(raw[pos:pos+4],'big')
    elif raw.startswith((b'GIF87a',b'GIF89a')):
        loader = pyvips.Image.gifload_buffer
    elif raw.startswith(b'RIFF') and raw[8:12]==b'WEBP':
        loader = pyvips.Image.webpload_buffer
    else:
        raise ValueError('unsupported type')
    source = loader(raw,access='sequential',fail_on='error')
    if source.get_typeof('n-pages') and source.get('n-pages')>1:
        return b'ANIMATED'
    if source.width*source.height > 48_000_000 or max(source.width,source.height)>16000:
        raise ValueError('oversized image')
    photo = source.thumbnail_image(1600,height=1600,size='down').copy_memory()
    for edge,quality in [(1600,80),(1280,70),(960,60),(640,50)]:
        resized = photo.thumbnail_image(edge,height=edge,size='down')
        result = resized.webpsave_buffer(Q=quality,effort=3,keep='none')
        if len(result)<=650_000:
            return result
    raise ValueError('cannot fit photo')


if __name__ == '__main__':
    resource.setrlimit(resource.RLIMIT_AS,(256*1024**2,)*2)
    resource.setrlimit(resource.RLIMIT_CPU,(10,10))
    sys.stdout.buffer.write(encode(sys.stdin.buffer.read()))
