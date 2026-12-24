"""Run with python3.13 verify.py; no third-party test tools required."""
import hashlib
import os
from pathlib import Path
import resource
import struct
import subprocess
import sys
import tempfile
import time
import zlib

ROOT = Path(__file__).resolve().parent


def validate(data):
    assert data[:8] == b'\x89PNG\r\n\x1a\n'
    offset, chunks, compressed = 8, [], bytearray()
    while offset < len(data):
        length = struct.unpack_from('>I', data, offset)[0]
        kind = data[offset + 4:offset + 8]
        payload = data[offset + 8:offset + 8 + length]
        crc = struct.unpack_from('>I', data, offset + 8 + length)[0]
        assert crc == zlib.crc32(kind + payload) & 0xffffffff
        chunks.append(kind)
        if kind == b'IHDR':
            assert struct.unpack('>IIBBBBB', payload) == (1024, 1024, 8, 2, 0, 0, 0)
        elif kind == b'IDAT':
            compressed.extend(payload)
        offset += length + 12
    assert offset == len(data) and chunks == [b'IHDR', b'IDAT', b'IEND']
    raw = zlib.decompress(compressed)
    assert len(raw) == (1024 * 3 + 1) * 1024
    assert all(raw[y * 3073] == 0 for y in range(1024))
    assert len(data) < 1024 * 1024


def main():
    reference = (ROOT / 'out/entry.png').read_bytes()
    validate(reference)
    damaged = bytearray(reference)
    damaged[50] ^= 1
    try:
        validate(damaged)
    except AssertionError:
        pass
    else:
        raise AssertionError('Corruption not rejected')
    assert (ROOT / '.makefun/owner.json').read_bytes() == (
        b'{"wallet": "87bZzCYxv3u2WZuWACP8RCbwvBX1hq1Ja7aRiHqW6Hpt"}\n')
    assert (ROOT / '.gitignore').read_bytes() == b'out/\n'
    with tempfile.TemporaryDirectory(dir=ROOT / 'out') as temporary:
        for run in range(2):
            folder = Path(temporary) / str(run)
            start = time.monotonic()
            subprocess.run([sys.executable, '-P', '-s', str(ROOT / 'main.py')],
                           cwd='/', env={**os.environ, 'MAKEFUN_OUTPUT_DIR': str(folder)},
                           check=True, timeout=20)
            image = folder / 'entry.png'
            data = image.read_bytes()
            validate(data)
            assert data == reference, 'Nondeterministic pixels or encoding'
            assert image.stat().st_mode & 0o777 == 0o644
            print(f'run {run + 1}: {time.monotonic() - start:.3f}s, byte-identical')
    print(f'Python {sys.version.split()[0]}, {len(reference)} bytes, RGB 1024x1024')
    print('sha256:', hashlib.sha256(reference).hexdigest())
    print('peak child RSS (KiB):', resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss)
    print('PNG CRCs, scanlines, corruption rejection, metadata and permissions: PASS')


if __name__ == '__main__':
    main()
