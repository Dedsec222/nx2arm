import json,hashlib,zipfile
from pathlib import Path
import build_alien_cricket24_v35 as v35
import build_alien_cricket24_v33 as v33
def main():
    v35.main()
    with zipfile.ZipFile("dist/ALIEN-Cricket24-V3.5-Materials.zip") as z:
        m=json.loads(z.read("manifest.json"));files={p:z.read(p) for p in m["files"]}
    p="overlay/"+v35.DESC
    s=files[p].decode()
    anchor='if (bd && S.sh[1] && t->mem && t->L.size) {'
    s=v33.replace(s,anchor,'if (bd && S.sh[1] && t->mem && t->L.size && t->L.size <= 8*1024*1024 && !storage && t->d.format >= 0x41 && t->d.format <= 0x50 && t->d.width >= 256 && t->d.height >= 256) {')
    s=v33.replace(s,'if (!strncmp(bd, want, wl) && (bd[wl] == 0 || bd[wl] == \' :\'[1] || bd[wl] == \',\')) {'.replace("' :'[1]","':'"),'if (!strcmp(bd,"all") || (!strncmp(bd, want, wl) && (bd[wl] == 0 || bd[wl] == \':\' || bd[wl] == \',\'))) {')
    files[p]=s.encode()
    p="overlay/"+v33.FRONT
    anchor='    LOG("[ALIEN-C24-V3.5] Materials descriptor identity and BC stand-in enabled; serial replay and UBWC=0 retained");'
    files[p]=v33.replace(files[p].decode(),anchor,'    setenv("DM_VK_BIND_DUMP", "all", 1);\n    setenv("DM_VK_TEXBIND", "all", 1);\n'+anchor+'\n    LOG("[ALIEN-C24-V3.7] bounded raw material capture enabled");').encode()
    m.update(title="ALIEN Cricket 24 V3.7 Forensic",description="Bounded raw guest texture capture, up to eight 8 MiB files. Binding trace. No GPU readback or confirmed fix.",files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
    out=Path("dist/ALIEN-Cricket24-V3.7-Forensic.zip")
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(m,indent=2))
        for k,v in files.items():z.writestr(k,v)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert all(hashlib.sha256(z.read(k)).hexdigest()==v for k,v in m["files"].items())
    print("Verified",out)
if __name__=="__main__":main()
