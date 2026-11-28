#!/usr/bin/env python3
import argparse, hashlib, json, os, shutil, struct, subprocess, tempfile, zlib
from pathlib import Path

ROOT=Path(__file__).resolve().parent
REPO=ROOT.parent
SDK=Path(os.environ.get('U2C_SDK',REPO/'deps/tc_platform_sdk')).expanduser().resolve()
_gcc=shutil.which('tc32-elf-gcc')
TC=Path(os.environ.get('U2C_TC',Path(_gcc).parent if _gcc else REPO/'deps/tc32/bin')).expanduser().resolve()
SDK_COMMIT='19fbf0cd289e558a4c299734380746e91ebdcd3f'

def elf_image(path,plugin=False):
    raw=path.read_bytes()
    if raw[:6]!=b'\x7fELF\x01\x01': raise ValueError('Expected ELF32 little endian')
    e=struct.unpack_from('<16sHHIIIIIHHHHHH',raw)
    expected=0x6000 if plugin else 0
    if e[4]&0xfffffffe!=expected: raise ValueError('Unexpected entry point')
    table=[struct.unpack_from('<10I',raw,e[6]+i*e[11]) for i in range(e[12])]
    names=table[e[13]]; strings=raw[names[4]:names[4]+names[5]]
    image=bytearray(4096 if plugin else 0x6000); used=set(); extent=0; report=[]
    for s in table:
        if not s[2]&2 or not s[5]: continue
        name=strings[s[0]:].split(b'\0',1)[0].decode()
        if name=='.arena' and not plugin:
            if (s[3],s[5],s[1])!=(0x846000,4096,8): raise ValueError('Invalid arena')
            continue
        if name not in ('.vectors','.text','.rodata','.data','.bss'): raise ValueError('Unknown allocated section: '+name)
        offset=s[3]-(0x840000 if s[3]>=0x840000 else 0)-expected
        if offset<0 or offset+s[5]>len(image): raise ValueError('Section exceeds memory region: '+name)
        addresses=set(range(offset,offset+s[5]))
        if used & addresses: raise ValueError('Overlapping sections: '+name)
        used|=addresses; report.append({'name':name,'address':s[3],'size':s[5],'offset':offset})
        if s[1]!=8:
            data=raw[s[4]:s[4]+s[5]]
            if len(data)!=s[5]: raise ValueError('Truncated section')
            image[offset:offset+s[5]]=data; extent=max(extent,offset+s[5])
        elif plugin: extent=max(extent,offset+s[5])
    if 0 not in used or not extent: raise ValueError('Missing entry code')
    return bytes(image[:(extent+15)&~15]),report

def sdk_source(source,base,work):
    if source!=base/'mdec.c':return source
    text=source.read_text();old='write_reg32(reg_irq_src, read_reg32(reg_irq_src) | FLD_IRQ_PM_EN);'
    if text.count(old)!=1:raise ValueError('Unexpected SDK MDEC source; use the pinned SDK commit')
    source=work/'mdec.c';source.write_text(text.replace(old,'reg_irq_src = FLD_IRQ_PM_EN;'));return source

def sdk_pm_recovery(base,work):
    # Keep the SDK recovery routine without linking the entire 2484-byte PM section.
    raw=subprocess.check_output([str(TC/'tc32-elf-ar'),'p',str(base/'lib/libdriver.a'),'pm_32k_rc.o'])
    header=struct.unpack_from('<16sHHIIIIIHHHHHH',raw);sections=[struct.unpack_from('<10I',raw,header[6]+i*header[11]) for i in range(header[12])]
    table=next(s for s in sections if s[1]==2);strings=sections[table[6]];names=raw[strings[4]:strings[4]+strings[5]];symbols=[]
    for offset in range(table[4],table[4]+table[5],table[9]):
        key,address,size,info,other,index=struct.unpack_from('<IIIBBH',raw,offset);symbols.append((names[key:].split(b'\0',1)[0].decode(),address,size,index))
    name,start,size,index=next(s for s in symbols if s[0]=='pm_tim_recover_32k_rc');start&=~1;code=sections[index];data=raw[code[4]+start:code[4]+start+size]
    expected={52:'pm_long_suspend',56:'tick_32k_cur',60:'tick_32k_calib',64:'tick_cur'};relocations={}
    for section in sections:
        if section[1]!=9 or section[7]!=index:continue
        for offset in range(section[4],section[4]+section[5],section[9]):
            address,info=struct.unpack_from('<II',raw,offset)
            if start<=address<start+size:
                if info&255!=2:raise ValueError('Unexpected SDK PM relocation type')
                relocations[address-start]=symbols[info>>8][0]
    if size!=68 or len(data)!=size or relocations!=expected or data[52:]!=bytes(16) or hashlib.sha256(data[:52]).hexdigest()!='fc26e286a950bef48a27287fb5f6c013c4fd64a677e6cb97086631190a1aefff':raise ValueError('Unexpected SDK PM recovery layout; use the pinned SDK commit')
    source=work/'pm_recovery.S';source.write_text('.section .ram_code.pm_recovery,"ax"\n.code 16\n.balign 4\n.global pm_tim_recover_32k_rc\n.thumb_func\n.type pm_tim_recover_32k_rc,%function\npm_tim_recover_32k_rc:\n.byte '+','.join(str(b) for b in data[:52])+'\n'+''.join('.word '+expected[i]+'\n' for i in sorted(expected))+'.size pm_tim_recover_32k_rc,.-pm_tim_recover_32k_rc\n')
    return source

def build(output,plugin=None,drivers=(),imports=True,quiet=False,defines=()):
    base=SDK/'chip/B87/drivers'; demo=SDK/'demo/vendor/USB_Demo'; fw=ROOT/'firmware'
    output.mkdir(parents=True,exist_ok=True)
    if not (base/'lib/libdriver.a').is_file(): raise FileNotFoundError('Set U2C_SDK to the pinned Telink Platform SDK checkout')
    if not (TC/'tc32-elf-gcc').is_file(): raise FileNotFoundError('Set U2C_TC to the TC32 bin directory')
    if subprocess.check_output(['git','-C',str(SDK),'rev-parse','HEAD'],text=True).strip()!=SDK_COMMIT: raise ValueError('Use Telink Platform SDK commit '+SDK_COMMIT)
    with tempfile.TemporaryDirectory(prefix='u2c-lab-') as temporary:
        work=Path(temporary); local=work/'USB_Demo'; shutil.copytree(demo,local)
        shutil.copy2(fw/'app_config.h',local/'app_config.h')
        defaults=local/'usb_default.h'; text=defaults.read_text()
        text=text.replace('L"Telink CDC"','L"Ultimate 2C Lab"').replace('L"CDC demo "','L"U2C-LAB-1"')
        defaults.write_text(text)
        usb=local/'application/usbstd/usb.c'; text=usb.read_text()
        for old,new in [('void usb_cdc_irq_data_process(void)\n{','void sdk_usb_cdc_irq_data_process(void)\n{'),('case CDC_REQ_SetControlLine_State:\n\n\t\tbreak;','case CDC_REQ_SetControlLine_State:\n\t\tlab_usb_control(value_l);\n\t\tbreak;')]:
            if text.count(old)!=1: raise ValueError('Unexpected SDK CDC source; use the pinned SDK commit')
            text=text.replace(old,new)
        usb.write_text('void lab_usb_control(unsigned state);\n'+text)
        calibration=SDK/'demo/vendor/common/B87/calibration'
        flags=['-Os','-std=gnu99','-Werror=implicit-function-declaration','-fpack-struct','-fshort-enums','-fshort-wchar','-fms-extensions','-ffreestanding','-fno-builtin','-ffunction-sections','-fdata-sections','-fcommon','-DMCU_CORE_B87=1','-DMCU_STARTUP_SRAM=1','-I'+str(fw),'-I'+str(base),'-I'+str(SDK/'common'),'-I'+str(local),'-I'+str(calibration)]
        sdk_flags=list(flags);flags += ['-D'+value for value in defines]
        resident=REPO/'build/standalone'
        if plugin:
            sources=[Path(plugin).expanduser().resolve()]
            for driver in drivers:
                if driver not in {str(p.relative_to(base).with_suffix('')) for p in base.rglob('*.c')}: raise ValueError('Unknown SDK driver: '+driver)
                sources.append(base/(driver+'.c'))
        else:
            sources=[fw/name for name in ('startup.S','main.c','commands.c','radio.c','storage.c','protocol.c','crypto.c','clock_probe.c','native.c')]
            sources.append(sdk_pm_recovery(base,work))
            aes=work/'aes.c';text=(base/'aes.c').read_text();old='while(reg_dma_tx_rdy0 & FLD_DMA_CHN_AES_OUT);'
            if text.count(old)!=2: raise ValueError('Unexpected SDK AES source; use the pinned SDK commit')
            aes.write_text(text.replace(old,'unsigned start=clock_time(); while(reg_dma_tx_rdy0 & FLD_DMA_CHN_AES_OUT) { if(clock_time_exceed(start,100000)) return 1; }'))
            adc=work/'adc.c';adc.write_text((base/'adc.c').read_text().replace('gpio_set_func(pin, AS_GPIO);','BM_SET(reg_gpio_func(pin), pin & 0xff);'))
            sources += [base/(name+'.c') for name in ('analog','timer','clock','flash','gpio','watchdog','bsp','usbhw')]
            sources += [adc,aes,base/'flash/flash_mid1160c8.c']
            sources += [SDK/'common/string.c',SDK/'common/div_mod.S',calibration/'calibration.c']
            sources += [local/'application/usbstd/usb.c',local/'application/usbstd/usbdesc.c',local/'application/usb_app/usbcdc.c']
        objects=[]
        for i,source in enumerate(sources):
            source=sdk_source(source,base,work)
            obj=work/f'{i}.o'; subprocess.run([str(TC/'tc32-elf-gcc'),*flags,'-c',str(source),'-o',str(obj)],check=True); objects.append(str(obj))
        extra=[]; firmware_hash=None
        if plugin and imports:
            if not (resident/'sdk-image.elf').is_file(): raise FileNotFoundError('Build the resident firmware before building SDK plugins')
            meta=json.loads((resident/'manifest.json').read_text());resident_image,_=elf_image(resident/'sdk-image.elf')
            if hashlib.sha256(resident_image).hexdigest()!=meta['sha256']: raise ValueError('Resident ELF does not match its manifest; rebuild the firmware')
            firmware_hash=hashlib.sha256((resident/'application.bin').read_bytes()).hexdigest()
            if firmware_hash!=meta['application_sha256']: raise ValueError('Resident application does not match its manifest; rebuild the firmware')
            extra=['--just-symbols='+str(resident/'sdk-image.elf')]
        if plugin:
            archive=REPO/'build/standalone-sdk/libsource.a'; archive.parent.mkdir(parents=True,exist_ok=True)
            sdk_sources=sorted(base.rglob('*.c'))+[SDK/'common/string.c',SDK/'common/div_mod.S']
            sdk_inputs=sdk_sources+sorted(base.rglob('*.h'))+[base/'lib/libdriver.a',fw/'app_config.h']
            fingerprint=hashlib.sha256(('mdec-irq-ack-v1 '+' '.join(sdk_flags).replace(str(local),str(demo))+str(TC)).encode()+b''.join(p.read_bytes() for p in sdk_inputs)).hexdigest()
            stamp=archive.with_suffix('.sha256')
            if not archive.exists() or not stamp.exists() or stamp.read_text()!=fingerprint:
                sdk_objects=[]
                for i,source in enumerate(sdk_sources):
                    source=sdk_source(source,base,work)
                    obj=work/f'sdk-{i}.o';subprocess.run([str(TC/'tc32-elf-gcc'),*sdk_flags,'-c',str(source),'-o',str(obj)],check=True);sdk_objects.append(str(obj))
                temporary_archive=work/'libsource.a';subprocess.run([str(TC/'tc32-elf-ar'),'rcs',str(temporary_archive),*sdk_objects],check=True)
                archive.write_bytes(temporary_archive.read_bytes());stamp.write_text(fingerprint)
            extra += ['--start-group',str(archive),str(base/'lib/libdriver.a'),'--end-group']
        else: extra=[str(base/'lib/libdriver.a')]
        elf=work/'firmware.elf'; link=fw/('plugin.ld' if plugin else 'lab.ld')
        subprocess.run([str(TC/'tc32-elf-ld'),'--gc-sections','-Map',str(output/'link.map'),'-T',str(link),*objects,*extra,'-o',str(elf)],check=True)
        data,sections=elf_image(elf,bool(plugin)); output.mkdir(parents=True,exist_ok=True)
        stem='plugin' if plugin else 'sdk-image'
        (output/(stem+'.elf')).write_bytes(elf.read_bytes()); (output/(stem+'.bin')).write_bytes(data)
        with (output/(stem+'.lst')).open('w') as file: subprocess.run([str(TC/'tc32-elf-objdump'),'-x','-d',str(elf)],stdout=file,check=True)
        manifest={'sdk_commit':SDK_COMMIT,'sections':sections,'size':len(data),'sha256':hashlib.sha256(data).hexdigest()}
        if firmware_hash: manifest['firmware_sha256']=firmware_hash
        if not plugin:
            if data[8:12]!=b'KNLT': raise ValueError('Startup magic mismatch')
            load=(int.from_bytes(data[12:16],'little')-0x880000)*16
            if load!=len(data): raise ValueError(f'Startup copy size {load} differs from image size {len(data)}')
            bank=bytearray(b'\xff'*0xa000); bank[:len(data)]=data
            bank[2]=103; bank[20:24]=(0x80b6).to_bytes(4,'little'); bank[24:28]=(0x9f44).to_bytes(4,'little')
            bank[0x9f00:0x9f08]=b'U2CLAB1\0'
            bank[0x9f40:0x9f44]=((~zlib.crc32(bank[:0x9f40]))&0xffffffff).to_bytes(4,'little')
            (output/'application.bin').write_bytes(bank); manifest['application_sha256']=hashlib.sha256(bank).hexdigest()
        (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
        if not quiet: print(json.dumps(manifest,indent=2))
        return data

if __name__=='__main__':
    parser=argparse.ArgumentParser(); parser.add_argument('--output',type=Path,default=REPO/'build/standalone'); parser.add_argument('--plugin',type=Path); parser.add_argument('--driver',action='append',default=[]); args=parser.parse_args()
    build(args.output,args.plugin,args.driver)
    if not args.plugin: build(args.output/'flash-control',ROOT/'examples/flash_control.c',('flash','flash/flash_mid1160c8'),imports=False)
