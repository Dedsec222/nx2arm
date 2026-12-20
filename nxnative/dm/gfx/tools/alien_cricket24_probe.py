"""Read-only Cricket 24 Zstandard wrapper diagnostics; no asset payloads are logged."""
MAGIC = b'\x28\xb5\x2f\xfd'
MAX_BLOCKS = 65536
_LIMIT = 12
_seen = 0

def frame_info(data, start=4):
    """Inspect one frame's structural boundary without allocating decoded data."""
    n = len(data)
    if start < 0 or start + 5 > n or data[start:start+4] != MAGIC:
        return {"status": "no-frame"}
    fhd = data[start+4]
    if fhd & 8:
        return {"status": "reserved-header-bit"}
    single = bool(fhd & 32)
    dw = (0, 1, 2, 4)[fhd & 3]
    fw = (int(single), 2, 4, 8)[fhd >> 6]
    p = start + 5
    if p + (not single) + dw + fw > n:
        return {"status": "truncated-header"}
    window = None
    if not single:
        wd = data[p]
        base = 1 << (10 + (wd >> 3))
        window = base + (base >> 3) * (wd & 7)
        p += 1
    dictionary = int.from_bytes(data[p:p+dw], "little")
    p += dw
    size = int.from_bytes(data[p:p+fw], "little") + (256 if fw == 2 else 0) if fw else None
    p += fw
    if single:
        window = size
    info = {"content_size": size, "dictionary": dictionary, "window": window}
    for count in range(1, MAX_BLOCKS + 1):
        if p + 3 > n:
            return dict(info, status="truncated-block-header")
        h = int.from_bytes(data[p:p+3], "little")
        p += 3
        kind, length = (h >> 1) & 3, h >> 3
        if kind == 3 or length > 131072 or (window is not None and length > window):
            return dict(info, status="invalid-block")
        p += 1 if kind == 1 else length
        if p > n:
            return dict(info, status="truncated-block")
        if h & 1:
            p += 4 if fhd & 4 else 0
            if p > n:
                return dict(info, status="truncated-checksum")
            return dict(info, status="structural-ok", end=p, blocks=count)
    return dict(info, status="block-limit")

def describe(data):
    prefix = int.from_bytes(data[:4], "little")
    info = frame_info(data)
    end = info.get("end")
    result = dict(info, file_size=len(data), prefix_le=prefix)
    if end is not None:
        result.update(frame_bytes=end-4, trailing_bytes=len(data)-end,
                      prefix_is_frame_bytes=prefix == end-4,
                      prefix_is_file_bytes=prefix == len(data),
                      prefix_is_content_size=prefix == info.get("content_size"),
                      next_frame=data[end:end+4] == MAGIC,
                      next_prefixed_frame=data[end+4:end+8] == MAGIC)
    return result

def log_sample(data, label):
    """Limit output per worker; log only metadata, never game bytes."""
    global _seen
    if _seen >= _LIMIT or data[4:8] != MAGIC:
        return
    _seen += 1
    try:
        print("[ALIEN-C24] " + label + " " + repr(describe(data)), flush=True)
    except Exception as exc:
        print("[ALIEN-C24] probe error: " + type(exc).__name__, flush=True)
