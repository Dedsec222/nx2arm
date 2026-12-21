"""Runtime-only Cricket 24 fix. Backport the missing exact ReadFile+ReadOption HLE."""
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import zipfile

BASE = "7f7871ab5baa43256580cfa34f6b4931a307a6cb"
UP = "14dcdf7a3b50b286e326798d9efb1eeecba651f9"
TID = "010026501B4C6000"
FS = "nxnative/dm/host/hle_fs.c"
SYM = "_ZN2nn2fs8ReadFileENS0_10FileHandleElPvmRKNS0_10ReadOptionE"
OUT = Path("dist/ALIEN-Cricket24-V3.2-ReadFile-Fix.zip")

def git(ref, path):
    return subprocess.check_output(["git", "show", ref + ":" + path])

def sha(b):
    return hashlib.sha256(b).hexdigest()

def main():
    original = git(BASE, FS)
    old = original.decode()
    upstream = git(UP, "dm/host/hle_fs.c").decode()
    # Copy the exact upstream ABI and forwarding implementation.
    pattern = r'HLE_FORCE\("' + re.escape(SYM) + r'"[^\n]*\n[^\n]*\}'
    matches = re.findall(pattern, upstream)
    assert len(matches) == 1 and SYM not in old
    hook = matches[0]
    assert "return h_fs_ReadFileExact(h, off, buf, sz);" in hook
    # A once-per-process trace verifies that the new overload was reached.
    hook = hook.replace("(void)opt; return", '(void)opt; static _Atomic int once; if (!once++) LOG("[ALIEN-C24-V3.2] exact ReadFile+ReadOption HLE reached"); return')
    anchor = 'HLE_FORCE("_ZN2nn2fs22GetDirectoryEntryCountEPlNS0_15DirectoryHandleE"'
    assert old.count(anchor) == 1
    patched = old.replace(anchor, "// Upstream ReadFile overload backport: " + UP + "\n" + hook + "\n" + anchor)
    assert patched.count(SYM) == 1
    assert patched.replace("// Upstream ReadFile overload backport: " + UP + "\n" + hook + "\n", "") == old
    # Compile the actual wrapper and actual frozen exact-read implementation
    # with a controlled low-level read stub. Check full, short, and error reads.
    exact = re.search(r'HLE_FORCE\("_ZN2nn2fs8ReadFileENS0_10FileHandleElPvm"[^\n]*\n.*?\n\}', old, re.S).group(0)
    harness = r'''
#include <assert.h>
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdatomic.h>
typedef int Result;
#define RES_OK 0
#define RES_FAIL 123
#define LOG(...) ((void)0)
#define HLE_FORCE(sym, desc, ret, name, ...) ret name(__VA_ARGS__)
static int scenario, calls;
static Result h_fs_ReadFile(size_t *out, uint64_t h, int64_t off, void *buf, size_t sz) {
    assert(h == 6 && off == 0 && sz == 8);
    calls++;
    if (scenario == 2) return 456;
    *out = scenario == 1 ? 3 : sz;
    memset(buf, 0x5a, *out);
    return RES_OK;
}
''' + exact + "\n" + hook + r'''
int main(void) {
    unsigned char b[8] = {0}; int opt = 0;
    assert(h_fs_ReadFileExactOpt(6, 0, b, 8, &opt) == RES_OK && b[7] == 0x5a);
    scenario = 1;
    assert(h_fs_ReadFileExactOpt(6, 0, b, 8, &opt) == RES_FAIL);
    scenario = 2;
    assert(h_fs_ReadFileExactOpt(6, 0, b, 8, &opt) == 456);
    assert(calls == 3);
    puts("3/3 ReadFile wrapper tests passed");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        src = Path(td)/"test.c"; exe = Path(td)/"test"
        src.write_text(harness)
        subprocess.run(["cc", "-std=c11", "-Wall", "-Wextra", "-Werror", str(src), "-o", str(exe)], check=True)
        subprocess.run([str(exe)], check=True)
    profile = git(UP, "dm/games/"+TID+"/game.tsv").decode()
    assert "mem_used\t" not in profile
    profile = profile.replace("sys_resource\t0x0\n", "sys_resource\t0x0\nmem_used\t0x5000000\n")
    assert "mem_used\t0x5000000" in profile
    android = "# Experimental Android runtime; gameplay not yet validated.\nstatus\texperimental\npackage\torg.nx2a.t010026501b4c6000\norientation\tlandscape\n"
    files = {"overlay/"+FS: patched.encode(), "profile/"+TID+"/game.tsv":profile.encode(),
             "profile/"+TID+"/android.tsv":android.encode()}
    manifest = {"schema":"nx2a.config.v2","game":TID,"title":"ALIEN Cricket 24 V3.2 - ReadFile Fix",
        "description":"Runtime rebuild only. Backport upstream exact ReadFile with ReadOption; retain 80 MiB mem_used and existing shaders. Does not alter saves.",
        "name_en":"Cricket 24","name_zh":"","source":"Dedsec222/nx2arm; seedds/nxnative "+UP,
        "base_code_version":"0.5.0@"+BASE[:8],"created_at":"2026-12-21T03:00:00","updated_at":"2026-12-21T03:00:00",
        "files":{p:sha(v) for p,v in files.items()},"base_refs":{FS:{"state":"exact","digest":sha(original)}}}
    OUT.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(OUT,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(manifest,indent=2))
        for p,v in files.items(): z.writestr(p,v)
    with zipfile.ZipFile(OUT) as z:
        assert z.testzip() is None
        assert all(sha(z.read(p)) == h for p,h in manifest["files"].items())
    print("Verified runtime-only config:", OUT, OUT.stat().st_size, "bytes")

if __name__ == "__main__":
    main()
