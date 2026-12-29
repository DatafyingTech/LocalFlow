"""Moves the big weights of an ONNX model into a file of their own.

A phone can then map them: Android may drop them from memory and read them again, instead of the app keeping
a private copy. Streams the file, so it needs hardly any memory itself. The model's answers stay the same.

    python tools/split_weights.py encoder.onnx out/encoder.int8.onnx out/encoder.int8.weights
"""
from __future__ import annotations

import mmap
import os
import sys
from typing import Iterator

BIG = 1024  # smaller tensors stay where they are
PAGE = 16384
CHUNK = 1 << 22
# field numbers in onnx.proto
GRAPH, INITIALIZER, RAW_DATA, EXTERNAL_DATA, DATA_LOCATION = 7, 5, 9, 13, 14


def read_varint(b: mmap.mmap, i: int) -> tuple[int, int]:
    n = shift = 0
    while True:
        c = b[i]
        i += 1
        n |= (c & 127) << shift
        shift += 7
        if c < 128:
            return n, i


def varint(n: int) -> bytes:
    out = bytearray()
    while n > 127:
        out.append(n & 127 | 128)
        n >>= 7
    out.append(n)
    return bytes(out)


def field(number: int, data: bytes) -> bytes:
    return varint(number << 3 | 2) + varint(len(data)) + data


def fields(b: mmap.mmap, i: int, end: int) -> Iterator[tuple[int, int, int, int]]:
    """(number, start of the field, start of its value, end)"""
    while i < end:
        start = i
        key, i = read_varint(b, i)
        value, kind = i, key & 7
        if kind == 0:
            _, i = read_varint(b, i)
        elif kind == 1:
            i += 8
        elif kind == 5:
            i += 4
        elif kind == 2:
            n, value = read_varint(b, i)
            i = value + n
        else:
            raise ValueError(f"not an ONNX file (wire type {kind})")
        yield key >> 3, start, value, i


def split(source: str, target: str, weights: str) -> int:
    """Returns how many tensors were moved."""
    moved = at = 0
    model: list[bytes] = []
    with open(source, "rb") as f, open(weights, "wb") as out:
        b = mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ)
        for number, start, value, end in fields(b, 0, len(b)):
            if number != GRAPH:
                model.append(b[start:end])
                continue
            graph: list[bytes] = []
            for g, g_start, g_value, g_end in fields(b, value, end):
                if g != INITIALIZER:
                    graph.append(b[g_start:g_end])
                    continue
                keep, raw = [], None
                for t, t_start, t_value, t_end in fields(b, g_value, g_end):
                    if t == RAW_DATA and t_end - t_value >= BIG:
                        raw = t_value, t_end
                    else:
                        keep.append(b[t_start:t_end])
                if raw:
                    size = raw[1] - raw[0]
                    padding = -at % (PAGE if size >= 1 << 20 else 64)
                    out.write(b"\0" * padding)
                    at += padding
                    for p in range(raw[0], raw[1], CHUNK):
                        out.write(b[p: min(raw[1], p + CHUNK)])
                    for key, text in (("location", os.path.basename(weights)), ("offset", str(at)), ("length", str(size))):
                        keep.append(field(EXTERNAL_DATA, field(1, key.encode()) + field(2, text.encode())))
                    keep.append(varint(DATA_LOCATION << 3) + b"\1")  # EXTERNAL
                    at += size
                    moved += 1
                graph.append(field(INITIALIZER, b"".join(keep)))
            model.append(field(GRAPH, b"".join(graph)))
    with open(target, "wb") as f:
        f.write(b"".join(model))
    return moved


if __name__ == "__main__":
    if len(sys.argv) != 4:
        raise SystemExit(__doc__)
    print(split(*sys.argv[1:]), "tensors moved")
