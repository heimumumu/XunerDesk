"""Windows Media Foundation frame decoding."""
import ctypes as c
import uuid
from contextlib import contextmanager

PTR = c.c_void_p
DWORD = c.c_uint32
HRESULT = c.c_long


def guid(value):
    return (c.c_ubyte * 16).from_buffer_copy(uuid.UUID(value).bytes_le)


def check(result):
    if result < 0:
        raise OSError(f'Windows media error 0x{result & 0xFFFFFFFF:08X}')


def method(obj, slot, *types):
    vtable = c.cast(obj, c.POINTER(c.POINTER(PTR))).contents
    return c.WINFUNCTYPE(HRESULT, PTR, *types)(vtable[slot])


def call(obj, slot, types=(), *args):
    check(method(obj, slot, *types)(obj, *args))


@contextmanager
def interface():
    obj = PTR()
    try:
        yield obj, c.byref(obj)
    finally:
        if obj:
            method(obj, 2)(obj)


@contextmanager
def com():
    check(c.windll.ole32.CoInitializeEx(None, 0))
    try:
        yield
    finally:
        c.windll.ole32.CoUninitialize()


@contextmanager
def source_reader(path):
    mf = c.windll.mfplat
    with com():
        check(mf.MFStartup(0x20070, 0))
        try:
            with interface() as (attrs, attrs_out), interface() as (reader, reader_out), interface() as (media, media_out):
                check(mf.MFCreateAttributes(attrs_out, 1))
                call(attrs, 21, (PTR, DWORD), guid('fb394f3d-ccf1-42ee-bbb3-f9b845d5681d'), 1)
                check(c.windll.mfreadwrite.MFCreateSourceReaderFromURL(c.c_wchar_p(str(path)), attrs, reader_out))
                check(mf.MFCreateMediaType(media_out))
                call(media, 24, (PTR, PTR), guid('48eba18e-f8c9-4687-bf11-0a74c9f96a8f'), guid('73646976-0000-0010-8000-00aa00389b71'))
                call(media, 24, (PTR, PTR), guid('f7e34c9a-42e8-4714-b74b-cb29d72c35e5'), guid('00000016-0000-0010-8000-00aa00389b71'))
                stream = 0xFFFFFFFC
                call(reader, 7, (DWORD, PTR, PTR), stream, None, media)
                with interface() as (current, current_out):
                    call(reader, 6, (DWORD, PTR), stream, current_out)
                    size = c.c_uint64()
                    call(current, 8, (PTR, PTR), guid('1652c33d-d6b2-4012-b834-72030849a37d'), c.byref(size))
                    stride = DWORD()
                    method(current, 7, PTR, PTR)(current, guid('644b4e48-1e02-4516-b0eb-c01ca9d49ac6'), c.byref(stride))
                    width, height = size.value >> 32, size.value & 0xFFFFFFFF
                    if not width or not height or width * height > 8192 * 4320:
                        raise ValueError(f'Unsupported video size {width}x{height}')
                    yield reader, stream, (width, height), c.c_int32(stride.value).value or width * 4
        finally:
            check(mf.MFShutdown())


def frames(path, fps=8, limit=48):
    from PIL import Image

    with source_reader(path) as (reader, stream, size, stride):
        next_time = 0
        for _ in range(limit * 12):
            with interface() as (sample, sample_out):
                flags, timestamp = DWORD(), c.c_int64()
                call(reader, 9, (DWORD, DWORD, PTR, PTR, PTR, PTR), stream, 0, None,
                     c.byref(flags), c.byref(timestamp), sample_out)
                if flags.value & 2:
                    break
                if not sample or timestamp.value < next_time:
                    continue
                with interface() as (buffer, buffer_out):
                    call(sample, 41, (PTR,), buffer_out)
                    data, length = PTR(), DWORD()
                    call(buffer, 3, (PTR, PTR, PTR), c.byref(data), None, c.byref(length))
                    try:
                        pixels = c.string_at(data, length.value)
                        yield Image.frombytes('RGB', size, pixels, 'raw', 'BGRX', abs(stride), -1 if stride < 0 else 1)
                    finally:
                        call(buffer, 4)
                next_time += 10_000_000 // fps
                limit -= 1
                if not limit:
                    break
