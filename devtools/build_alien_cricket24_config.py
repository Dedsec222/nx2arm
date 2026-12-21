"""Build a small Cricket 24 configuration ZIP against the frozen upstream tool tree."""
import hashlib
import importlib.util
import json
import pathlib
import subprocess
import sys
import zipfile
from compression import zstd

BASE = "7f7871ab5baa43256580cfa34f6b4931a307a6cb"
TID = "010026501B4C6000"
DIR = "nxnative/dm/gfx/tools/"
PARSER = DIR + "shader_split.py"
HELPER = DIR + "alien_cricket24_probe.py"

def sha(b):
    return hashlib.sha256(b).hexdigest()

def main():
    original = subprocess.check_output(["git", "show", BASE + ":" + PARSER])
    assert subprocess.check_output(["git", "hash-object", "--stdin"], input=original).decode().strip() == "be4987040a62fef1e7fe631618f3fa1d0e1cd0b1"
    source = original.decode()
    anchor = "    if head[:4] != ZSTD_MAGIC and head[4:8] in (ZSTD_MAGIC, LZ4_FRAME_MAGIC) and not isinstance(d, mmap.mmap): d = unsized(d, '/' + rel)"
    assert source.count(anchor) == 1
    # Keep the original reader for other games and for unrecognized wrappers.
    line = next(x for x in source.splitlines() if x.startswith(anchor))
    replacement = """    if GAME.id.upper() == '010026501B4C6000' and head[4:8] == ZSTD_MAGIC and not isinstance(d, mmap.mmap):
        import alien_cricket24_probe as c24
        c24.log_sample(d, '/' + rel)
        decoded = c24.decode_wrapper(d, zstd_mod())
        if decoded is not None:
            c24.log_recovery(decoded, '/' + rel)
            d = decoded
        else:
            d = unsized(d, '/' + rel)
    else:
""" + "    " + line
    patched = source.replace(line, replacement)
    compile(patched, PARSER, "exec")
    helper = pathlib.Path(HELPER).read_text(encoding="utf-8")
    compile(helper, HELPER, "exec")
    spec = importlib.util.spec_from_file_location("c24", HELPER)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    # Real compressed synthetic fixtures; no game data required.
    a, b = b"BNSH\\0\\0\\0\\0" + b"A"*3000, b"BAHS" + b"B"*2000
    # Python source literal above uses explicit escapes for the NULs.
    a = b"BNSH" + bytes(4) + b"A"*3000
    fa, fb = zstd.compress(a), zstd.compress(b)
    wrap = lambda n, x: n.to_bytes(4, "little") + x
    assert m.decode_wrapper(wrap(len(a), fa), zstd) == a
    assert m.decode_wrapper(wrap(len(fa), fa), zstd) == a
    assert m.decode_wrapper(wrap(len(a)+len(b), fa+fb), zstd) == a+b
    assert m.decode_wrapper(wrap(len(fa), fa)+wrap(len(fb), fb), zstd) == a+b
    assert m.decode_wrapper(wrap(len(a), fa)+bytes(16), zstd) == a
    assert m.decode_wrapper(wrap(len(a), fa[:-1]), zstd) is None
    assert m.decode_wrapper(wrap(123456789, fa), zstd) is None
    assert m.decode_wrapper(wrap(len(a), fa)+b"unknown-tail", zstd) is None
    files = {"overlay/"+PARSER: patched.encode(), "overlay/"+HELPER: helper.encode()}
    manifest = {
        "schema": "nx2a.config.v2", "game": TID, "title": "ALIEN Cricket 24 V2.1",
        "description": "Experimental bounded Zstandard frame reader and diagnostics; no shader validation bypass.",
        "name_en": "Cricket 24", "name_zh": "", "source": "Dedsec222/nx2arm",
        "base_code_version": "0.5.0@"+BASE[:8], "created_at": "2026-12-21T00:00:00",
        "updated_at": "2026-12-21T00:00:00",
        "files": {p: sha(v) for p,v in files.items()},
        "base_refs": {PARSER: {"state":"exact","digest":sha(original)}, HELPER: {"state":"absent","digest":""}}
    }
    out = pathlib.Path("dist/ALIEN-Cricket24-V2.1-config.zip")
    out.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(manifest,indent=2))
        for p,v in files.items(): z.writestr(p,v)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        for p,v in manifest["files"].items(): assert sha(z.read(p)) == v
    print("8 synthetic decoder tests passed; config verified:",out,out.stat().st_size,"bytes")

if __name__ == "__main__":
    main()
