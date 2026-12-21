import json,hashlib,zipfile
from pathlib import Path
import build_alien_cricket24_v37 as v37
import build_alien_cricket24_v35 as v35
import build_alien_cricket24_v33 as v33
import build_alien_cricket24_v32 as v32
def main():
    v37.main()
    with zipfile.ZipFile("dist/ALIEN-Cricket24-V3.7-Forensic.zip") as z:
        m=json.loads(z.read("manifest.json"));base={p:z.read(p) for p in m["files"]}
    path="nxnative/dm/android/gfx_vk_exec_passes.inc"
    orig=v32.git(v32.BASE,path)
    s=orig.decode()
    # Arm existing upstream readback only when the exact shader binding resolves.
    for name,key,binding,fmt in [("BC3","6af2b7263c5e4b61",2,0x44),("BC5","b1d6bb10f773d73c",5,0x4b)]:
        files=dict(base)
        p="overlay/"+v35.DESC
        anchor='        if (im) im->last_use = mtl_last_fence() + 1;'
        hook=r'''
        if (im && !storage && S.sh[1] && S.sh[1]->key == 0xKEYULL &&
            b->binding == BIND && t->d.format == FMT && t->d.width == 512 && t->d.height == 512) {
            static int armed;
            if (!armed && im->levels && im->layers) {
                armed = 1;
                g_td_im = im; g_td_done = 0;
                VKLOG("[ALIEN-C24-V3.8] exact material readback armed");
            }
        }
'''.replace("KEY",key).replace("BIND",str(binding)).replace("FMT",hex(fmt))
        files[p]=v33.replace(files[p].decode(),anchor,hook+anchor).encode()
        # Only arm dump state on the exact binding, avoiding unrelated startup passes.
        q=s
        q=v33.replace(q,'if (!im || g_pd_state != 1) return; g_td_im = NULL; g_td_done = 1;', 'if (!im) return; if (g_pd_state == 0) { g_pd_state = 1; g_npd = 0; g_pd_frames = 1; } if (g_pd_state != 1) return; g_td_im = NULL; g_td_done = 1;')
        # Disable ordinary pass dumps in this targeted capture.
        files["overlay/"+path]=q.encode()
        p="overlay/"+v33.FRONT
        anchor='    LOG("[ALIEN-C24-V3.7] bounded raw material capture enabled");'
        files[p]=v33.replace(files[p].decode(),anchor,'    setenv("DM_VK_PASSDUMP_SIZE", "1x1", 1);\n    setenv("DM_VK_PASSDUMP_RAW", "1", 1);\n'+anchor).encode()
        manifest=dict(m);manifest["base_refs"]=dict(m["base_refs"]);manifest["base_refs"][path]={"state":"exact","digest":hashlib.sha256(orig).hexdigest()}
        manifest.update(title="ALIEN Cricket 24 V3.8 "+name,description="Experimental targeted upstream Vulkan image readback; not a permanent fix.",files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
        out=Path("dist")/("ALIEN-Cricket24-V3.8-"+name+".zip")
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json",json.dumps(manifest,indent=2))
            for k,v in files.items():z.writestr(k,v)
        with zipfile.ZipFile(out) as z:
            assert z.testzip() is None
            assert all(hashlib.sha256(z.read(k)).hexdigest()==v for k,v in manifest["files"].items())
        print("Verified",out)
if __name__=="__main__":main()
