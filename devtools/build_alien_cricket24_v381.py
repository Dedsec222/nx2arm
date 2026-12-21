"""Targeted raw GPU block readback; no rendering fix claimed."""
import json, hashlib, zipfile
from pathlib import Path
import build_alien_cricket24_v37 as v37
import build_alien_cricket24_v35 as v35
import build_alien_cricket24_v33 as v33
import build_alien_cricket24_v32 as v32

SELECTOR = r'''
static int c24_target(int st, uint64_t key, int binding, int storage) {
    return st == 1 && !storage &&
        ((key == 0x6af2b7263c5e4b61ULL && binding == 2) ||
         (key == 0xa3451c8af576cc74ULL && binding == 1) ||
         (key == 0xb1d6bb10f773d73cULL && binding == 5));
}
'''
HELPER = r'''
// Cricket 24 diagnostic: copy compressed GPU blocks, not a blit or CPU shadow.
static vkimg_t *c24_pending;
static uint64_t c24_serial[6], c24_key;
static unsigned c24_count, c24_binding, c24_bc3, c24_bc5;
static int c24_active;
static size_t c24_bytes;
static char c24_path[1024];
''' + SELECTOR + r'''
static void c24_arm(int st, uint64_t key, int binding, int storage, const tex_t *t, vkimg_t *im) {
    if (!c24_target(st,key,binding,storage) || !t || !im || c24_pending || g_pd_state || c24_count >= 6) return;
    if (t->d.format != 0x44 && t->d.format != 0x4b) return;
    if ((t->d.format == 0x44 && c24_bc3 >= 3) || (t->d.format == 0x4b && c24_bc5 >= 3)) return;
    for (unsigned i=0;i<c24_count;i++) if (c24_serial[i] == t->serial) return;
    if (!im->w || !im->h || im->w > 2048 || im->h > 2048 || im->d != 1 || im->samples != 1 || !im->levels || !im->layers ||
        !(im->usage & VK_IMAGE_USAGE_TRANSFER_SRC_BIT) ||
        (im->fmt != VK_FORMAT_BC3_UNORM_BLOCK && im->fmt != VK_FORMAT_BC3_SRGB_BLOCK &&
         im->fmt != VK_FORMAT_BC5_UNORM_BLOCK && im->fmt != VK_FORMAT_BC5_SNORM_BLOCK)) {
        static unsigned skipped;
        if (skipped++ < 12) VKLOG("[ALIEN-C24-V3.8.1] unsupported readback format %d size %ux%u depth %u samples %u usage %#x", im->fmt,im->w,im->h,im->d,im->samples,im->usage);
        return;
    }
    c24_serial[c24_count++] = t->serial;
    if (t->d.format == 0x44) c24_bc3++; else c24_bc5++;
    c24_pending = im; c24_key = key; c24_binding = binding;
    const char *root = getenv("DM_ROOT");
    snprintf(c24_path,sizeof c24_path,"%s/c24v381_%d_%016llx_b%u_s%llu_%ux%u_vk%d",root?root:".",(int)getpid(),(unsigned long long)c24_key,c24_binding,(unsigned long long)t->serial,im->w,im->h,im->fmt);
    VKLOG("[ALIEN-C24-V3.8.1] armed %s layout %d gpu_written %d guest bytes %llu",c24_path,t->has_layout,im->gpu_w,(unsigned long long)t->L.size);
    if (t->mem && t->L.size && t->L.size <= 8*1024*1024) {
        char p[1100]; snprintf(p,sizeof p,"%s.guest.bin",c24_path);
        FILE *f=fopen(p,"wb");
        if (f) { size_t n=fwrite(t->mem,1,t->L.size,f); int err=fclose(f); VKLOG("[ALIEN-C24-V3.8.1] guest %llu bytes close %d",(unsigned long long)n,err); }
        else VKLOG("[ALIEN-C24-V3.8.1] guest open failed");
    }
}
static void c24_flush(void) {
    vkimg_t *im=c24_pending;
    if (!im || g_pd_state) return;
    c24_pending=NULL;
    if (im->layout != VK_IMAGE_LAYOUT_GENERAL) { VKLOG("[ALIEN-C24-V3.8.1] skipped image layout %d",im->layout); return; }
    c24_bytes=(size_t)((im->w+3)/4)*((im->h+3)/4)*16;
    pdump_t *d=&g_pd[0]; memset(d,0,sizeof *d);
    d->w=im->w; d->h=im->h; d->f=im->fmt; d->present=g_tex_frame;
    VkBufferCreateInfo bi={VK_STRUCTURE_TYPE_BUFFER_CREATE_INFO,NULL,0,c24_bytes,VK_BUFFER_USAGE_TRANSFER_DST_BIT,VK_SHARING_MODE_EXCLUSIVE};
    VKCHK(vkCreateBuffer(V.dev,&bi,NULL,&d->b));
    VkMemoryRequirements rq; vkGetBufferMemoryRequirements(V.dev,d->b,&rq);
    VkMemoryAllocateInfo ai={VK_STRUCTURE_TYPE_MEMORY_ALLOCATE_INFO,NULL,rq.size,vk_mem_type(rq.memoryTypeBits,VK_MEMORY_PROPERTY_HOST_VISIBLE_BIT|VK_MEMORY_PROPERTY_HOST_CACHED_BIT,0)};
    VKCHK(vkAllocateMemory(V.dev,&ai,NULL,&d->m)); VKCHK(vkBindBufferMemory(V.dev,d->b,d->m,0)); VKCHK(vkMapMemory(V.dev,d->m,0,VK_WHOLE_SIZE,0,&d->p));
    VkCommandBuffer cb=vk_cmd(); vk_img_barrier_all(cb);
    VkBufferImageCopy r={0,0,0,{VK_IMAGE_ASPECT_COLOR_BIT,0,0,1},{0,0,0},{im->w,im->h,1}};
    vkCmdCopyImageToBuffer(cb,im->img,VK_IMAGE_LAYOUT_GENERAL,d->b,1,&r); vk_img_barrier_all(cb);
    c24_active=1; g_npd=1; g_pd_frames=1; g_pd_state=1;
    VKLOG("[ALIEN-C24-V3.8.1] recorded GPU mip0 copy %llu bytes",(unsigned long long)c24_bytes);
}
'''
WRITE = r'''
    if (c24_active) {
        pdump_t *d=&g_pd[0];
        VkMappedMemoryRange mr={VK_STRUCTURE_TYPE_MAPPED_MEMORY_RANGE,NULL,d->m,0,VK_WHOLE_SIZE};
        VKCHK(vkInvalidateMappedMemoryRanges(V.dev,1,&mr));
        char p[1100]; snprintf(p,sizeof p,"%s.gpu.bin",c24_path);
        FILE *f=fopen(p,"wb");
        if (f) { size_t n=fwrite(d->p,1,c24_bytes,f); int err=fclose(f);
            VKLOG("[ALIEN-C24-V3.8.1] GPU readback %s: %llu/%llu bytes close %d",p,(unsigned long long)n,(unsigned long long)c24_bytes,err); }
        else VKLOG("[ALIEN-C24-V3.8.1] GPU readback open failed %s",p);
        vkUnmapMemory(V.dev,d->m); vkDestroyBuffer(V.dev,d->b,NULL); vkFreeMemory(V.dev,d->m,NULL);
        c24_active=0; g_npd=0; g_pd_state=0; return;
    }
'''
def main():
    v37.main()
    with zipfile.ZipFile("dist/ALIEN-Cricket24-V3.7-Forensic.zip") as z:
        m=json.loads(z.read("manifest.json")); files={p:z.read(p) for p in m["files"]}
    path="nxnative/dm/android/gfx_vk_exec_passes.inc"
    orig=v32.git(v32.BASE,path)
    s=orig.decode()
    s=v33.replace(s,"static void pass_dump(void) {",HELPER+"\nstatic void pass_dump(void) {\n    c24_flush(); if (c24_active) return;")
    anchor="    if (g_pd_state != 2 || !g_npd || done_fence < g_pd[g_npd - 1].fence) return;"
    s=v33.replace(s,anchor,anchor+"\n"+WRITE)
    files["overlay/"+path]=s.encode()
    m["base_refs"][path]={"state":"exact","digest":hashlib.sha256(orig).hexdigest()}
    p="overlay/"+v35.DESC
    s=files[p].decode()
    anchor="        if (im) im->last_use = mtl_last_fence() + 1;"
    s=v33.replace(s,anchor,"        if (ii->imageView && S.sh[1]) c24_arm(st,S.sh[1]->key,b->binding,storage,t,im);\n"+anchor)
    # Target bindings bypass the per-submission view cache until capture budget is exhausted.
    anchor="    if (tid && g_var_now != 3 && !g_tracing && !logfs &&"
    s=v33.replace(s,anchor,"    if (!(c24_count < 6 && S.sh[1] && c24_target(st,S.sh[1]->key,b->binding,storage)) && tid && g_var_now != 3 && !g_tracing && !logfs &&")
    files[p]=s.encode()
    p="overlay/"+v33.FRONT
    anchor='    LOG("[ALIEN-C24-V3.7] bounded raw material capture enabled");'
    files[p]=v33.replace(files[p].decode(),anchor,anchor+'\n    LOG("[ALIEN-C24-V3.8.1] targeted GPU block readback enabled");').encode()
    # Compile the actual selector with positive and negative cases.
    import tempfile, subprocess
    with tempfile.TemporaryDirectory() as td:
        src=Path(td)/"test.c"; exe=Path(td)/"test"
        src.write_text("#include <stdint.h>\n#include <assert.h>\n"+SELECTOR+r'''
int main(void) {
    assert(c24_target(1,0x6af2b7263c5e4b61ULL,2,0));
    assert(c24_target(1,0xa3451c8af576cc74ULL,1,0));
    assert(c24_target(1,0xb1d6bb10f773d73cULL,5,0));
    assert(!c24_target(5,0x6af2b7263c5e4b61ULL,2,0));
    assert(!c24_target(1,0x6af2b7263c5e4b61ULL,2,1));
    assert(!c24_target(1,0x6af2b7263c5e4b61ULL,3,0));
    return 0;
}
''')
        subprocess.run(["cc","-std=c11","-Wall","-Wextra","-Werror",str(src),"-o",str(exe)],check=True)
        subprocess.run([str(exe)],check=True)
    m.update(title="ALIEN Cricket 24 V3.8.1 GPU Blocks",description="Targeted paired guest and Vulkan mip0 BC3/BC5 captures, up to six. Diagnostic only.",files={k:hashlib.sha256(v).hexdigest() for k,v in files.items()})
    out=Path("dist/ALIEN-Cricket24-V3.8.1-GPU-Blocks.zip")
    with zipfile.ZipFile(out,"w",zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json",json.dumps(m,indent=2))
        for k,v in files.items():z.writestr(k,v)
    with zipfile.ZipFile(out) as z:
        assert z.testzip() is None
        assert all(hashlib.sha256(z.read(k)).hexdigest()==v for k,v in m["files"].items())
    print("6/6 selector checks; verified",out)
if __name__=="__main__":main()
