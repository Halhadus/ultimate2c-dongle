#include "lab.h"
#include "flash/flash_mid1160c8.h"

unsigned lab_update_active;
static unsigned update_offset, update_crc;
static unsigned update_protect, last_address, last_compare;
static uint8_t saved_header[32];
#define compare lab_scratch

static int program(unsigned address,const uint8_t *data,unsigned n) {
    while (n) {
        unsigned count=256-(address&255); if (count>n) count=n;
        flash_write_page(address,count,(uint8_t *)data); flash_read_page(address,count,compare);
        for (unsigned i=0;i<count;i++) if (compare[i]!=data[i]) { last_address=address+i; last_compare=compare[i]|((unsigned)data[i]<<8); return LAB_VERIFY; }
        address+=count; data+=count; n-=count; wd_clear();
    }
    return 0;
}
static int erase(unsigned address) {
    flash_erase_sector(address);
    for (unsigned offset=0;offset<4096;offset+=256) {
        flash_read_page(address+offset,256,compare);
        for (unsigned i=0;i<256;i++) if (compare[i]!=255) { last_address=address+offset+i; last_compare=compare[i]|0xff00u; return LAB_VERIFY; }
        wd_clear();
    }
    return 0;
}
int lab_storage(unsigned op,const uint8_t *in,unsigned n,uint8_t *out,unsigned *length) {
    unsigned a=n>=4?lab_get32(in):0,b=n>=8?lab_get32(in+4):0; *length=0;
    if (op==OP_UPDATE_STATUS) {
        unsigned state[]={lab_update_active,update_offset,update_crc,update_protect,last_address,last_compare,flash_read_status_mid1160c8()};
        for (unsigned i=0;i<7;i++) lab_put32(out+4*i,state[i]); *length=28; return 0;
    }
    if (op==OP_FLASH_INFO) {
        lab_put32(out,flash_read_mid()); lab_put32(out+4,flash_read_status(FLASH_READ_STATUS_CMD_LOWBYTE));
        flash_read_uid(FLASH_READ_UID_CMD_GD_PUYA_ZB_TH,out+8); *length=24; return 0;
    }
    if (op==OP_FLASH_READ) {
        if (n!=8 || b>256 || a>0x20000 || b>0x20000-a) return LAB_RANGE;
        flash_read_page(a,b,out); *length=b; return 0;
    }
    if (op==OP_SCRATCH_ERASE) {
        if (n!=4 || a!=LAB_SCRATCH) return LAB_RANGE;
        lab_radio_stop(); return erase(a);
    }
    if (op==OP_SCRATCH_WRITE) {
        if (n<5 || a<LAB_SCRATCH || a>LAB_SCRATCH+4096 || n-4>LAB_SCRATCH+4096-a) return LAB_RANGE;
        return program(a,in+4,n-4);
    }
    if (op==OP_UPDATE_BEGIN) {
        if (n!=8 || a!=0xa000) return LAB_LENGTH;
        if (flash_read_mid()!=0x1160c8) return LAB_STATE;
        if (!lab_update_active) update_protect=flash_read_status_mid1160c8()&FLASH_WRITE_STATUS_BP_MID1160C8;
        if (flash_unlock_mid1160c8()!=1) return LAB_VERIFY;
        lab_radio_stop(); update_offset=0; update_crc=b; lab_update_active=1;
        for (unsigned i=0;i<32;i++) saved_header[i]=255;
        return erase(0x6000);
    }
    if (op==OP_UPDATE_WRITE) {
        if (!lab_update_active || n<5 || a!=update_offset || a>0xa000 || n-4>0xa000-a) return LAB_STATE;
        unsigned count=n-4;
        for (unsigned i=0;i<count;i++) {
            unsigned offset=a+i;
            if (offset<32) saved_header[offset]=in[4+i];
            else {
                if (!(offset&4095)) { int status=erase(0x6000+offset); if (status) return status; }
                unsigned block=count-i,page=256-(offset&255),sector=4096-(offset&4095);
                if (block>page) block=page; if (block>sector) block=sector;
                int status=program(0x6000+offset,in+4+i,block); if (status) return status;
                i+=block-1;
            }
        }
        update_offset+=count; lab_put32(out,update_offset); *length=4; return 0;
    }
    if (op==OP_UPDATE_FINISH) {
        if (!lab_update_active || update_offset!=0xa000 || n) return LAB_STATE;
        if (saved_header[2]!=103 || lab_get32(saved_header+8)!=0x544c4e4b || lab_get32(saved_header+24)!=0x9f44) return LAB_VERIFY;
        uint32_t crc=0xffffffffu;
        for (unsigned offset=0;offset<0xa000;offset+=256) {
            flash_read_page(0x6000+offset,256,compare); if (!offset) for (unsigned j=0;j<32;j++) compare[j]=saved_header[j];
            for (unsigned j=0;j<256;j++) { crc^=compare[j]; for (unsigned k=0;k<8;k++) crc=(crc>>1)^(0xedb88320u & (0u-(crc&1))); }
            wd_clear();
        }
        if (~crc!=update_crc) return LAB_VERIFY;
        /* Commit the boot header only after the complete body passes its CRC. */
        int status=program(0x6000,saved_header,32); if (status) return status;
        lab_update_active=0; lab_put32(out,~crc); *length=4;
        return flash_lock_mid1160c8(update_protect)==1?0:LAB_VERIFY;
    }
    return LAB_BAD_OP;
}
