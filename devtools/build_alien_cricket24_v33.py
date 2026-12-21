"""C24 V3.3: runtime-only graphics A/B and performance bring-up.
Uses V3.2's tested FS wrapper and profile; never includes game assets.
"""
import hashlib, json, subprocess, tempfile, zipfile
from pathlib import Path
import build_alien_cricket24_v32 as v32

BASE=v32.BASE
TID=v32.TID
FRONT="nxnative/dm/android/front_android.c"
XFB="nxnative/dm/android/gfx_vk_exec_xfb.inc"
PIPES="nxnative/dm/android/gfx_vk_exec_pipelines.inc"

def sha(b): return hashlib.sha256(b).hexdigest()
def replace(s,a,b):
    assert s.count(a)==1, a
    return s.replace(a,b,1)

def defaults(perf):
    rows=[("DM_VK_UBO_COMPONENT","1"),("DM_NVN_CPU_TEX2D_FIRST_USE","1"),
          ("DM_VK_PROF_SLOW","1")]
    if perf:
        rows += [("DM_NVN_ASYNC","1"),("DM_NVN_ACQ_REPLAYED","1"),
                 ("DM_PIN_REPLAY","need"),("DM_GPU_TURBO","need")]
    else:
        rows += [("DM_VK_ASYNC_PIPE","0")]
    return rows

def make_helper(perf):
    rows=defaults(perf)
    # Applied after env.txt but before settings_load / guest start. Explicit
    # user settings win; no persistent changes to env.txt or saves.
    return """static void alien_c24_v33_defaults(void) {
    const char *id = getenv("DM_GAME_ID");
    if (!id || strcmp(id, "010026501B4C6000")) return;
    static const struct { const char *key, *value; } rows[] = {
""" + "".join('        {"%s", "%s"},\n'%r for r in rows) + """    };
    for (size_t i = 0; i < sizeof rows / sizeof rows[0]; ++i)
        if (!getenv(rows[i].key)) setenv(rows[i].key, rows[i].value, 0);
    LOG("[ALIEN-C24-V3.3] """ + ("performance" if perf else "graphics") + """ runtime defaults applied (explicit settings win)");
}
"""

def test_helper(helper,perf):
    # Compile and run the actual injected function; test game scoping,
    # preservation of explicit overrides and all default values.
    checks="\n".join('    assert(getenv("%s") && !strcmp(getenv("%s"), "%s"));'%(k,k,v) for k,v in defaults(perf) if k!="DM_VK_UBO_COMPONENT")
    harness=r'''
#define _POSIX_C_SOURCE 200809L
#include <stdlib.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
#define LOG(...) ((void)0)
''' + helper + r'''
int main(void) {
    setenv("DM_GAME_ID","other",1);
    unsetenv("DM_VK_UBO_COMPONENT");
    alien_c24_v33_defaults();
    assert(!getenv("DM_VK_UBO_COMPONENT"));
    setenv("DM_GAME_ID","010026501B4C6000",1);
    setenv("DM_VK_UBO_COMPONENT","0",1);
    alien_c24_v33_defaults();
    assert(!strcmp(getenv("DM_VK_UBO_COMPONENT"),"0"));
''' + checks + r'''
    unsetenv("DM_VK_UBO_COMPONENT");
    alien_c24_v33_defaults();
    assert(!strcmp(getenv("DM_VK_UBO_COMPONENT"),"1"));
    puts("3/3 game scope, user override and defaults checks passed");
    return 0;
}
'''
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/"test.c"; e=Path(td)/"test"
        p.write_text(harness)
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(p),"-o",str(e)],check=True)
        subprocess.run([str(e)],check=True)

def main():
    v32.main()
    with zipfile.ZipFile(v32.OUT) as z:
        base_manifest=json.loads(z.read("manifest.json"))
        base_files={p:z.read(p) for p in base_manifest["files"]}
    # Reuse the exact original source; every replacement has a unique anchor.
    original={p:v32.git(BASE,p) for p in (FRONT,XFB,PIPES)}
    registry=v32.git(BASE,"nxnative/dm/settings.tsv").decode()
    keys={s.split("\t")[0] for s in registry.splitlines() if s and not s.startswith("#")}
    xfb=original[XFB].decode()
    # The donor leaves the last successful warm-up key in the crash marker.
    # Restore the earlier suspect (or zero) after a build returns normally.
    xfb=replace(xfb,"VkPipeline p = compute_build(cs, 0, 0); made++;",
        """VkPipeline p = compute_build(cs, 0, 0); made++;
        compute_skip_set(skip);   // a returned build did not crash; preserve the previous suspect only""")
    # The suspect is not automatically bypassed by dispatch. Trace its actual
    # build outcome, without retrying it at startup or removing crash guards.
    xfb=replace(xfb,"if (p == (void *)1) return;\n    vk_img_barrier_all(cb);",
        """if (cs->key == 0x21127fa986e7bab0ull) {
        static int reported;
        if (!reported++) VKLOG("[ALIEN-C24-V3.3] suspect compute shader actual dispatch pipeline %s", p == (void *)1 ? "failed" : "available");
    }
    if (p == (void *)1) return;
    vk_img_barrier_all(cb);""")
    pipes=original[PIPES].decode()
    # Match prewarm's stage validation: never compile a background graphics
    # pipeline with a requested fragment or geometry stage silently absent.
    pipes=replace(pipes,
        """vkshader_t *stg[3] = {0}; VkPipeline p = (VkPipeline)1;
        for (int s = 0; s < 3; s++) if (k.key[s] && !(s == 1 && k.raster_discard)) stg[s] = vk_shader(k.key[s], s);
        if (stg[0])""",
        """vkshader_t *stg[3] = {0}; VkPipeline p = (VkPipeline)1; int complete = 1;
        for (int s = 0; s < 3; s++) if (k.key[s] && !(s == 1 && k.raster_discard)) {
            stg[s] = vk_shader(k.key[s], s); if (!stg[s]) complete = 0;
        }
        if (complete && stg[0])""")
    # Add bounded diagnostic logs for pending and failed pipeline draws.
    pipes=replace(pipes,"if (p == PIPE_PENDING) return VK_NULL_HANDLE;",
        """if (p == PIPE_PENDING) { static int n; if (n++ < 8) VKLOG("[ALIEN-C24-V3.3] graphics pipeline pending: %016llx %016llx", (unsigned long long)k->key[0], (unsigned long long)k->key[1]); return VK_NULL_HANDLE; }""")
    # The heavy 600-frame window spends 6.69 ms/frame in pipeline keys,
    # with 314 distinct pipelines already exceeding the 256-slot front cache.
    # Increase the direct-mapped memo to 2048 entries (~2 MiB), preserving
    # the full-key comparison and the locked authoritative map on misses.
    fast_pipes=replace(pipes,"calloc(256, sizeof *fc)","calloc(2048, sizeof *fc)")
    fast_pipes=replace(fast_pipes,"* 0x9E3779B97F4A7C15ull) >> 56);","* 0x9E3779B97F4A7C15ull) >> 53);")
    assert "memcmp(k, &fc[fi].k, sizeof *k)" in fast_pipes
    for perf in (False,True):
        assert all(k in keys for k,v in defaults(perf))
        helper=make_helper(perf)
        test_helper(helper,perf)
        front=original[FRONT].decode()
        front=replace(front,"int dm_front_boot(const char *root, const char *internal, int32_t dpi, int32_t sdk,",
            helper+"\nint dm_front_boot(const char *root, const char *internal, int32_t dpi, int32_t sdk,")
        front=replace(front,'snprintf(p, sizeof p, "%s/env.txt", g_root); env_file(p);',
            'snprintf(p, sizeof p, "%s/env.txt", g_root); env_file(p);\n    alien_c24_v33_defaults();')
        files=dict(base_files)
        files.update({"overlay/"+FRONT:front.encode(),"overlay/"+XFB:xfb.encode(),"overlay/"+PIPES:(fast_pipes if perf else pipes).encode()})
        name="Performance" if perf else "Graphics"
        manifest=dict(base_manifest)
        manifest.update(title="ALIEN Cricket 24 V3.3 - "+name,
            description="Experimental runtime-only "+name+" test. Preserves V3.2 filesystem and heap fixes, shader bundle and saves. Explicit env overrides win.",
            updated_at="2026-12-21T04:00:00",files={p:sha(b) for p,b in files.items()})
        manifest["base_refs"]=dict(base_manifest["base_refs"])
        manifest["base_refs"].update({p:{"state":"exact","digest":sha(b)} for p,b in original.items()})
        out=Path("dist")/("ALIEN-Cricket24-V3.3-"+name+".zip")
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json",json.dumps(manifest,indent=2))
            for p,b in files.items(): z.writestr(p,b)
        with zipfile.ZipFile(out) as z:
            assert z.testzip() is None
            assert all(sha(z.read(p))==h for p,h in manifest["files"].items())
            assert z.read("overlay/"+v32.FS)==base_files["overlay/"+v32.FS]
            assert b"mem_used\t0x5000000" in z.read("profile/"+TID+"/game.tsv")
        print("Verified",out,out.stat().st_size,"bytes")

if __name__=="__main__": main()
