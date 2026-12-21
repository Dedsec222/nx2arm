import json,hashlib,zipfile
from pathlib import Path
import build_alien_cricket24_v35 as v35
import build_alien_cricket24_v33 as v33
def main():
    v35.main()
    with zipfile.ZipFile("dist/ALIEN-Cricket24-V3.5-Materials.zip") as z:
        m=json.loads(z.read("manifest.json"));base={p:z.read(p) for p in m["files"]}
    for name,rows in [("BC-CPU",{"DM_VK_X_BC_CPU":"1","DM_VK_BC_DRAW":"2"}),("Mip0",{"DM_VK_MIP_MAX":"0"}),("Descriptor",{"DM_VK_X_NOSETC":"1","DM_VK_X_SETVERIFY":"1"}),("Shader",{"DM_VK_ASYNC_PIPE":"0"})]:
        files=dict(base);p="overlay/"+v33.FRONT
        s=files[p].decode()
        anchor='    LOG("[ALIEN-C24-V3.5] Materials descriptor identity and BC stand-in enabled; serial replay and UBWC=0 retained");'
        injection="".join('    setenv("%s", "%s", 1);\n'%(k,v) for k,v in rows.items())
        files[p]=v33.replace(s,anchor,injection+anchor+'\n    LOG("[ALIEN-C24-V3.6] '+name+' accuracy isolation active");').encode()
        manifest=dict(m)
        manifest.update(title="ALIEN Cricket 24 V3.6 "+name,description="Experimental accuracy isolation: "+name+". Retains V3.5 Materials.",files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
        out=Path("dist")/("ALIEN-Cricket24-V3.6-"+name+".zip")
        with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
            z.writestr("manifest.json",json.dumps(manifest,indent=2))
            for k,v in files.items():z.writestr(k,v)
        with zipfile.ZipFile(out) as z:
            assert z.testzip() is None
            assert all(hashlib.sha256(z.read(k)).hexdigest()==v for k,v in manifest["files"].items())
        print("Verified",out)
if __name__=="__main__":main()
