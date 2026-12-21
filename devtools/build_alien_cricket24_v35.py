"""C24 V3.5: descriptor identity/ownership fix and compressed-target A/B.
Runtime-only overlays on the tested V3.4 Compatibility baseline.
"""
import hashlib,json,subprocess,tempfile,zipfile
from pathlib import Path
import build_alien_cricket24_v34 as v34
import build_alien_cricket24_v33 as v33
import build_alien_cricket24_v32 as v32
BASE=v32.BASE
DESC="nxnative/dm/android/gfx_vk_exec_descriptors.inc"
FRONT=v33.FRONT
def sha(b): return hashlib.sha256(b).hexdigest()
KEY=r"""static int alien_c24_desc_class(int storage, unsigned fmt) {
    return storage ? 1 + (int)fmt : 0;
}
"""
def test_key():
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)/"test.c"; exe=Path(td)/"test"
        p.write_text("#include <assert.h>\n"+KEY+r"""
int main(void) {
    for (unsigned f=0;f<256;f++) {
        assert(alien_c24_desc_class(0,f)==0);
        assert(alien_c24_desc_class(1,f)!=0);
        for(unsigned g=0;g<256;g++)
            assert((alien_c24_desc_class(1,f)==alien_c24_desc_class(1,g))==(f==g));
    }
    return 0;
}
""")
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(p),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    print("Descriptor identity: 65536 storage format comparisons and 512 sampled/storage checks passed")
def main():
    v34.main()
    test_key()
    with zipfile.ZipFile("dist/ALIEN-Cricket24-V3.4-Compatibility.zip") as z:
        m=json.loads(z.read("manifest.json"));base={p:z.read(p) for p in m["files"]}
    orig=v32.git(BASE,DESC)
    d=orig.decode()
    d=v33.replace(d,"static int tex_desc_for(int st,",KEY+"static int tex_desc_for(int st,")
    d=v33.replace(d,"    unsigned ck = ((unsigned)tid", "    int cache_sc = alien_c24_desc_class(storage, b->fmt);\n    unsigned ck = ((unsigned)tid")
    d=v33.replace(d,"(unsigned)sc * 0x9E37u","(unsigned)cache_sc * 0x9E37u")
    assert d.count("g_tvc[ck].sc == sc")==2
    d=d.replace("g_tvc[ck].sc == sc","g_tvc[ck].sc == cache_sc")
    d=v33.replace(d,"g_tvc[ck].sc = sc;","g_tvc[ck].sc = cache_sc;")
    d=v33.replace(d,"ii->imageView = g_tvc[ck].v; vk_texdump_note(g_tvc[ck].im); g_tvc_hit++;",
        """ii->imageView = g_tvc[ck].v; vk_texdump_note(g_tvc[ck].im); g_tvc_hit++;
        if (storage && g_tvc[ck].im) g_tvc[ck].im->gpu_w = 1;""")
    # Bounded binding evidence, after real resolution. No texture dumping or
    # readback; log only distinct shader/binding/format/use combinations.
    d=v33.replace(d,"        if (im) im->last_use = mtl_last_fence() + 1;",
        """        if ((storage || (t->d.format >= 0x41 && t->d.format <= 0x50 && t->d.width >= 256 && t->d.height >= 256)) && S.sh[st]) {
            static struct { uint64_t shader; int binding, fmt, storage; } seen[256];
            static unsigned nseen;
            if (nseen < 256) {
                uint64_t key = S.sh[st]->key; unsigned j;
                for (j=0; j<nseen; j++) if (seen[j].shader==key && seen[j].binding==b->binding && seen[j].fmt==t->d.format && seen[j].storage==storage) break;
                if (j==nseen) {
                    seen[j].shader=key; seen[j].binding=b->binding; seen[j].fmt=t->d.format; seen[j].storage=storage; nseen++;
                    VKLOG("[ALIEN-C24-V3.5] material shader %016llx stage %d binding %d storage %d shaderfmt %u nvnfmt %#x %ux%u levels %u serial %llu layout %d gpu_written %d view %s",
                        (unsigned long long)key, st, (int)b->binding, storage, (unsigned)b->fmt, t->d.format, t->d.width, t->d.height, t->d.levels,
                        (unsigned long long)t->serial, (int)t->has_layout, im ? (int)im->gpu_w : -1, ii->imageView ? "ok" : "missing");
                }
            }
        }
        if (im) im->last_use = mtl_last_fence() + 1;""")
    reg=v32.git(BASE,"nxnative/dm/settings.tsv").decode()
    keys={s.split("\t")[0] for s in reg.splitlines() if s and not s.startswith("#")}
    # A/B: same descriptor fix and BC stand-in, optional cache coherency
    # experiment. Keep serial replay and UBWC=0 for both.
    for flush in (False,True):
        files=dict(base)
        rows=[("DM_VK_BC_DRAW","2"),("DM_NVN_ACQ_REPLAYED","0")]
        if flush: rows.append(("DM_VK_QUIRK_ZC_FLUSH","1"))
        assert all(k in keys for k,v in rows)
        front=files["overlay/"+FRONT].decode()
        anchor='    LOG("[ALIEN-C24-V3.4] compatibility: serial replay and UBWC disabled for isolation");'
        name="Coherency" if flush else "Materials"
        front=v33.replace(front,anchor,"\n".join('    setenv("%s", "%s", 1);'%r for r in rows)+'\n    LOG("[ALIEN-C24-V3.5] '+name+' descriptor identity and BC stand-in enabled; serial replay and UBWC=0 retained");')
        files["overlay/"+FRONT]=front.encode()
        files["overlay/"+DESC]=d.encode()
        manifest=dict(m)
        manifest.update(title="ALIEN Cricket 24 V3.5 - "+name,
            description="Experimental runtime-only descriptor identity and GPU-write tracking fix; BC render-target stand-in. "+("Force zero-copy cache flush." if flush else "Default zero-copy cache behavior.")+" Retains V3.4 Compatibility.",
            updated_at="2026-12-21T05:00:00",files={p:sha(b) for p,b in files.items()})
        manifest["base_refs"]=dict(m["base_refs"])
        manifest["base_refs"][DESC]={"state":"exact","digest":sha(orig)}
        out=Path("dist")/("ALIEN-Cricket24-V3.5-"+name+".zip")
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json",json.dumps(manifest,indent=2))
            for p,b in files.items():z.writestr(p,b)
        with zipfile.ZipFile(out) as z:
            assert z.testzip() is None
            assert all(sha(z.read(p))==h for p,h in manifest["files"].items())
            assert z.read("overlay/"+v32.FS)==base["overlay/"+v32.FS]
            assert z.read("profile/"+v32.TID+"/game.tsv")==base["profile/"+v32.TID+"/game.tsv"]
        print("Verified",out,out.stat().st_size,"bytes")
if __name__=="__main__":main()
