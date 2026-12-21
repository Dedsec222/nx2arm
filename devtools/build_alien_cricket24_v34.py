"""V3.4 texture initialization and loading A/B. No game data or shader changes."""
import hashlib,json,os,subprocess,tempfile,zipfile
from pathlib import Path
import build_alien_cricket24_v33 as v33
import build_alien_cricket24_v32 as v32

BASE=v32.BASE
TID=v32.TID
TEX="nxnative/dm/android/gfx_vk_tex.c"
FRONT=v33.FRONT
def sha(b): return hashlib.sha256(b).hexdigest()

def test_deswizzle():
    # Actual frozen layout + swizzle implementation, compressed and uncompressed,
    # with packaged block heights, mip tails and odd widths. Compare the fast
    # path to the original address-by-address path, including storage padding.
    with tempfile.TemporaryDirectory() as td:
        p=Path(td)
        for f in ("nvn/nvn_tex.c","nvn/nvn_tex.h","tex/nvn_deswizzle.c","tex/nvn_deswizzle.h"):
            dest=p/f;dest.parent.mkdir(exist_ok=True)
            dest.write_bytes(v32.git(BASE,"nxnative/dm/gfx/"+f))
        (p/"test.c").write_text(r'''
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "tex/nvn_deswizzle.h"
static unsigned long long h=1469598103934665603ULL;
static void hash(const unsigned char *p,size_t n) {
    for(size_t i=0;i<n;i++){h^=p[i];h*=1099511628211ULL;}
}
int main(void){
    const int formats[]={0x25,0x44,0x4b,0x4d,0x4e,0x79,0x80};
    const unsigned widths[]={17,63,129,257,512,1024};
    unsigned cases=0;
    for(unsigned f=0;f<sizeof formats/sizeof *formats;f++)
    for(unsigned w=0;w<sizeof widths/sizeof *widths;w++)
    for(unsigned bh=0;bh<=5;bh++){
        nvn_texdesc d={.target=1,.format=formats[f],.width=widths[w],
          .height=widths[w]/2+3,.depth=1,.levels=5,.pkg_block_h=bh};
        nvn_texlayout L;nvn_tex_layout(&d,&L);
        unsigned char *storage=malloc(L.size+64);assert(storage);
        memset(storage,0xa5,L.size+64);
        for(unsigned lv=0;lv<d.levels;lv++){
            uint32_t rb,rows,slices,bpb;uint64_t base;unsigned th,td;
            assert(!nvn_deswizzle_geom(&d,lv,0,&rb,&rows,&slices,&base,&th,&td,&bpb));
            size_t pitch=rb+16,n=pitch*rows*slices;
            unsigned char *a=malloc(n),*b=malloc(n);assert(a&&b);
            for(size_t i=0;i<n;i++)a[i]=(unsigned char)(i*37+lv*19+f);
            memset(b,0xcd,n);
            assert(!nvn_swizzle(&d,lv,0,a,pitch,storage));
            assert(!nvn_deswizzle(&d,lv,0,storage,b,pitch));
            for(unsigned y=0;y<rows*slices;y++){
                assert(!memcmp(a+y*pitch,b+y*pitch,rb));
                for(size_t x=rb;x<pitch;x++)assert(b[y*pitch+x]==0xcd);
            }
            hash(b,n);free(a);free(b);cases++;
        }
        for(size_t i=L.size;i<L.size+64;i++)assert(storage[i]==0xa5);
        hash(storage,L.size);free(storage);
    }
    printf("%u mip cases %016llx\n",cases,h);
    return 0;
}
''')
        exe=p/"test"
        subprocess.run(["cc","-std=c11","-O2","-Wall","-Wextra","-fsanitize=undefined","-fno-sanitize-recover=all",str(p/"test.c"),str(p/"nvn/nvn_tex.c"),str(p/"tex/nvn_deswizzle.c"),"-o",str(exe)],check=True)
        results=[subprocess.check_output([str(exe)],env=dict(os.environ,DM_MOVIE_FAST=v),text=True) for v in ("0","1")]
        assert results[0]==results[1],results
        print("Fast and reference swizzle match:",results[0].strip())

def main():
    v33.main()
    test_deswizzle()
    with zipfile.ZipFile("dist/ALIEN-Cricket24-V3.3-Performance.zip") as z:
        m=json.loads(z.read("manifest.json"));base={p:z.read(p) for p in m["files"]}
    reg=v32.git(BASE,"nxnative/dm/settings.tsv").decode()
    keys={s.split("\t")[0] for s in reg.splitlines() if s and not s.startswith("#")}
    tex=v32.git(BASE,TEX)
    # More useful upload traces: focus on material-sized BC textures rather
    # than spending the 60-entry budget on the startup menu.
    t=v33.replace(tex.decode(),
        'if (e && atoi(e) && n < 60) { n++;',
        'if (e && atoi(e) && n < 120 && t->d.format >= 0x41 && t->d.format <= 0x50 && t->d.width >= 512 && t->d.height >= 512) { n++;')
    for compat in (False,True):
        files=dict(base)
        profile="profile/"+TID+"/game.tsv"
        p=files[profile].decode()
        for key in ("tex_cpu_uncached","tex_flush_upload"):
            assert not any(l.startswith(key+"\t") for l in p.splitlines())
            p+="\n"+key+"\ton\n"
        files[profile]=p.encode()
        # Keep the existing 2048-entry memo, V3.2 exact ReadFile and heap.
        rows=[("DM_MOVIE_FAST","1"),("DM_NVN_CPU_NO_ACCESS_IMAGE_FIRST_USE","1"),
              ("DM_VK_LOG_UPLOADS","1"),("DM_FPS_PIN","30")]
        if not compat:
            rows += [("DM_VK_CB_DRAWS","256")]
        assert all(k in keys for k,v in rows)
        front=files["overlay/"+FRONT].decode()
        anchor='        {"DM_VK_UBO_COMPONENT", "1"},'
        front=v33.replace(front,anchor,anchor+"\n"+"\n".join('        {"%s", "%s"},'%r for r in rows))
        # In the isolation variant the pack's env.txt already explicitly
        # enables MT_REPLAY, so override it for this one experiment only.
        if compat:
            forced=[("DM_NVN_ASYNC","0"),("DM_VK_MT_REPLAY","0"),("DM_VK_UBWC","0")]
            assert all(k in keys for k,v in forced)
            anchor='    LOG("[ALIEN-C24-V3.3] performance runtime defaults applied (explicit settings win)");'
            front=v33.replace(front,anchor,"\n".join('    setenv("%s", "%s", 1);'%r for r in forced)+'\n    LOG("[ALIEN-C24-V3.4] compatibility: serial replay and UBWC disabled for isolation");')
        else:
            front=v33.replace(front,'[ALIEN-C24-V3.3] performance runtime defaults applied','[ALIEN-C24-V3.4] balanced runtime defaults applied')
        files["overlay/"+FRONT]=front.encode()
        files["overlay/"+TEX]=t.encode()
        name="Compatibility" if compat else "Balanced"
        manifest=dict(m)
        manifest.update(title="ALIEN Cricket 24 V3.4 - "+name,
          description="Experimental material texture initialization and fast block-linear upload. "+("Serial replay and UBWC isolation." if compat else "Async replay, larger draw batches and 30 FPS governor default.")+" Retains V3.2 and V3.3 fixes; no shader rebuild.",
          updated_at="2026-12-21T04:30:00",files={k:sha(v) for k,v in files.items()})
        manifest["base_refs"]=dict(m["base_refs"])
        manifest["base_refs"][TEX]={"state":"exact","digest":sha(tex)}
        out=Path("dist")/("ALIEN-Cricket24-V3.4-"+name+".zip")
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json",json.dumps(manifest,indent=2))
            for k,v in files.items():z.writestr(k,v)
        with zipfile.ZipFile(out) as z:
            assert z.testzip() is None
            assert all(sha(z.read(k))==v for k,v in manifest["files"].items())
            assert z.read("overlay/"+v32.FS)==base["overlay/"+v32.FS]
            assert b"mem_used\t0x5000000" in z.read(profile)
        print("Verified",out,out.stat().st_size,"bytes")
if __name__=="__main__":main()
