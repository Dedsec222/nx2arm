"""Backport upstream Cricket 24 BLOB reader to nx2arm 0.5.0 frozen main.
Build pack contains compatibility code only, not game assets or keys.
Upstream: seedds/nxnative 14dcdf7a3b50b286e326798d9efb1eeecba651f9.
"""
import ast
import collections
import hashlib
import json
import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import types
import unittest
import zipfile

BASE = "7f7871ab5baa43256580cfa34f6b4931a307a6cb"
UP = "14dcdf7a3b50b286e326798d9efb1eeecba651f9"
TID = "010026501B4C6000"
PARSER = "nxnative/dm/gfx/tools/shader_split.py"
PIPE = "nxnative/scripts/build_ipa_from_nsp.py"
PROFILE = "dm/games/" + TID + "/"
OUT = Path("dist/ALIEN-Cricket24-V3-upstream.zip")

def git(ref, path):
    return subprocess.check_output(["git", "show", ref + ":" + path])

def sha(data):
    return hashlib.sha256(data).hexdigest()

def replace_once(s, old, new):
    if s.count(old) != 1:
        raise ValueError("Unexpected frozen source: " + old[:100])
    return s.replace(old, new, 1)

def functions(source, names):
    nodes = {n.name: n for n in ast.parse(source).body if isinstance(n, ast.FunctionDef)}
    return "\n\n".join(ast.get_source_segment(source, nodes[n]) for n in names)

def main():
    original = git(BASE, PARSER)
    pipe_original = git(BASE, PIPE)
    up = git(UP, "dm/gfx/tools/shader_split.py").decode()
    # Copy the four upstream readers verbatim; adapt only dispatch to older main().
    reader = "BIGANT_BLOB = b'BLOB'\nBIGANT_SHADERS_HASH = 0xe45e4095ee55f1e2\n\n" + functions(up, [
        "bigant_unchunk", "bigant_blob_shaders", "bigant_blobset_jobs"])
    parser = replace_once(original.decode(), "def scan_file(args):",
        "# Big Ant BLOB reader from seedds/nxnative commit " + UP + "\n" + reader + "\n\n\ndef scan_file(args):")
    anchor = "    path, rel = args[:2]\n    stem, ext = os.path.splitext(path)"
    parser = replace_once(parser, anchor, """    path, rel = args[:2]
    if len(args) > 2 and args[2][0] == BIGANT_BLOB:
        found = bigant_blob_shaders(path, '/' + rel, *args[2][1:])
        return rel, uniq_keys(found), var_pairs(found), {}
    stem, ext = os.path.splitext(path)""")
    anchor = "    big += cp_jobs + pak_jobs + tr_jobs + ue_jobs + bd_jobs + arc_jobs + pz_jobs + ar_jobs + ls_jobs + ea_jobs"
    parser = replace_once(parser, anchor, """    if GAME.id.upper() == '010026501B4C6000':
        # The frozen main has no shared heads map; only BLOB indices need probing.
        heads = {}
        for p, r in files:
            if r.endswith('.blobset.nx'):
                with open(p, 'rb') as f: heads[p] = f.read(8)
            else: heads[p] = b''
        ba_jobs, ba_paths = bigant_blobset_jobs(files, heads)
        if not ba_jobs: red('Cricket 24: BLOB index did not resolve shaders.blob')
        print(f'[ALIEN-C24-V3] BLOB shader jobs={len(ba_jobs)}, claimed assets={len(ba_paths)}', flush=True)
        big += ba_jobs
        files = [(p, r) for p, r in files if p not in ba_paths]
""" + anchor)
    # Upstream does not distribute generated shader tables for this profile.
    # Generate them locally for the exact registered version; do not disable
    # validation for other games, or accept zero/partial extraction.
    pipe = replace_once(pipe_original.decode(),
        "    if provisional:   # a provisional profile takes the tables as they come\n",
        """    if g.id.upper() == '010026501B4C6000' and g.get('package') == 'v131072' and not provisional and not all(os.path.isfile(g.table(n)) for n in names):
        if not m or int(m.group(1)) != 8484:
            raise BuildError('Cricket 24: expected 8484 unique shaders from v1.2.0; see shader_split.log')
        pair_rows = [s for s in (tmp / 'tables' / 'shader_pairs.tsv').read_text().splitlines() if s.strip() and not s.startswith('#')]
        if len(pair_rows) != 8401:
            raise BuildError(f'Cricket 24: expected 8401 shader pairs, got {len(pair_rows)}')
        provisional = True  # locally generate tables only after exact count checks
    if provisional:   # a provisional profile takes the tables as they come
""")
    profile = git(UP, PROFILE + "game.tsv")
    # Retain upstream's initial native 30 fps profile for Android bring-up.
    android = ("# Experimental Android bring-up; not yet device-tested\n"
               "status\texperimental\npackage\torg.nx2a.t010026501b4c6000\norientation\tlandscape\n").encode()
    compile(parser, PARSER, "exec")
    compile(pipe, PIPE, "exec")
    # Run the upstream synthetic tests against the actual backported reader and
    # frozen shader validation functions. No copyrighted assets are required.
    with tempfile.TemporaryDirectory() as td:
        stage = Path(td) / "shader_stage.py"
        stage.write_bytes(git(BASE, "nxnative/dm/gfx/tools/shader_stage.py"))
        sys.path.insert(0, td)
        from shader_stage import CS_MAGIC, GFX_MAGIC, sph_stage
        from compression import zstd
        ns = dict(os=os, struct=struct, collections=collections, hashlib=hashlib,
                  CS_MAGIC=CS_MAGIC, GFX_MAGIC=GFX_MAGIC, sph_stage=sph_stage,
                  CTL_MAGIC=bytes.fromhex("34127698"), ZSTD_MAGIC=bytes.fromhex("28b52ffd"),
                  SPILL_DIR="", Payload=type("Payload", (), {}), zstd_mod=lambda: zstd,
                  red=lambda msg: sys.exit("[RED] " + msg))
        exec(functions(parser, ["field", "span", "ctl_len", "skey", "same_shader", "check", "uniq_keys", "var_pairs"]), ns)
        exec(reader, ns)
        # Execute the exact early dispatch branch, rather than unrelated scanner imports.
        scan = ast.parse(parser)
        fn = next(n for n in scan.body if isinstance(n, ast.FunctionDef) and n.name == "scan_file")
        fn.body = fn.body[:3]
        exec(compile(ast.fix_missing_locations(ast.Module(body=[fn], type_ignores=[])), PARSER, "exec"), ns)
        ss = types.SimpleNamespace(**ns)
        fuzz = git(UP, "dm/tools/fuzz/fuzz_shader_split.py").decode()
        fixture = dict(struct=struct, CTL=ns["CTL_MAGIC"], GFX=GFX_MAGIC)
        exec(functions(fuzz, ["stage"]), fixture)
        fixture["VS"], fixture["PS"] = fixture["stage"](0x0461), fixture["stage"](0x1462)
        test = git(UP, "dm/tools/tests/test_split_bigant.py").decode()
        test = replace_once(test, "import fuzz_shader_split as fixture", "# synthetic fixture provided by backport harness")
        test_ns = {"__name__": "alien_bigant_tests", "__file__": str(Path(td) / "test.py"),
                   "fixture": types.SimpleNamespace(ss=ss, VS=fixture["VS"], PS=fixture["PS"])}
        exec(compile(test, "test_split_bigant.py", "exec"), test_ns)
        suite = unittest.defaultTestLoader.loadTestsFromTestCase(test_ns["BigAntBlobTest"])
        if not unittest.TextTestRunner(verbosity=2).run(suite).wasSuccessful():
            raise SystemExit("Upstream synthetic tests failed")
    files = {"overlay/"+PARSER: parser.encode(), "overlay/"+PIPE: pipe.encode(),
             "profile/"+TID+"/game.tsv": profile, "profile/"+TID+"/android.tsv": android}
    manifest = {"schema":"nx2a.config.v2","game":TID,"title":"ALIEN Cricket 24 V3 upstream",
        "description":"Upstream Big Ant BLOB reader backport, v1.2.0 profile, local shader table generation; experimental Android 30 fps baseline.",
        "name_en":"Cricket 24","name_zh":"","source":"Dedsec222/nx2arm",
        "base_code_version":"0.5.0@"+BASE[:8],"created_at":"2026-12-21T00:00:00","updated_at":"2026-12-21T00:00:00",
        "files":{p:sha(v) for p,v in files.items()},
        "base_refs":{PARSER:{"state":"exact","digest":sha(original)},PIPE:{"state":"exact","digest":sha(pipe_original)}}}
    OUT.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(OUT,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(manifest,indent=2))
        for p,v in files.items(): z.writestr(p,v)
    with zipfile.ZipFile(OUT) as z:
        assert z.testzip() is None
        for p,v in manifest["files"].items(): assert sha(z.read(p)) == v
    print("Upstream synthetic tests passed; config verified:", OUT, OUT.stat().st_size, "bytes")

if __name__ == "__main__":
    main()
