#!/usr/bin/env python3
"""Apply the ARM32 output-address width guard to Debian 7.3.4+deb13-armmp."""
import argparse
import hashlib
import lzma
import struct
from pathlib import Path


ORIGINAL = "c8d9ca894f8e78127ad0bc25baaef12474495d2bbd04d20f8f4230c79f2e2ce0"
PAYLOAD = 61040
BRANCH = 0xa70eec


def patch(kernel):
    if hashlib.sha256(kernel).hexdigest() != ORIGINAL:
        raise ValueError("Expected the unmodified Debian 7.3.4-1~bpo13+1 armmp zImage")
    decoder = lzma.LZMADecompressor()
    image = bytearray(decoder.decompress(kernel[PAYLOAD:]))
    if not decoder.eof or struct.unpack_from("<I", decoder.unused_data)[0] != len(image):
        raise ValueError("Invalid ARM compressed image trailer")

    # arm_lpae_map_pages, io-pgtable-arm.c:599. r6 is a 32-bit phys_addr_t.
    # Keep the iaext check and the shift for oas < 32. For oas >= 32 the
    # address fits by construction. Branch directly to the permissions check.
    # Equivalent C: iaext || (cfg->oas < sizeof(paddr) * 8 && paddr >> cfg->oas)
    if struct.unpack_from("<4I", image, BRANCH - 4) != (
        0xe352001f, 0x8a00009f, 0xe1b02236, 0x1a00007d,
    ):
        raise ValueError("Unexpected address-check instructions")
    struct.pack_into("<I", image, BRANCH, 0x8a000001)
    compressed = lzma.compress(image, check=lzma.CHECK_CRC32, filters=[
        {"id": lzma.FILTER_ARM},
        {"id": lzma.FILTER_LZMA2, "dict_size": 128 << 20, "lp": 2, "lc": 2},
    ])
    # Leave the decompressor, the size word, and the linker offsets in place.
    capacity = len(kernel) - PAYLOAD - len(decoder.unused_data)
    if len(compressed) > capacity or lzma.decompress(compressed) != image:
        raise ValueError("Recompressed ARM image does not fit or failed verification")
    return kernel[:PAYLOAD] + compressed.ljust(capacity, b"\0") + decoder.unused_data


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("original", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    result = patch(args.original.read_bytes())
    with args.output.open("xb") as f:
        f.write(result)
    print(hashlib.sha256(result).hexdigest(), args.output)
