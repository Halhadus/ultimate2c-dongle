#!/usr/bin/env python3
"""Capture receiver SRAM and wake state through Telink USB DevSys."""
import argparse,hashlib,json,struct,sys,time
from pathlib import Path

ROOT=Path(__file__).resolve().parent;BUILD=ROOT.parent/'build/standalone'
ANALOG=(0x05,0x06,0x1f,0x26,0x35,0x36,0x37,0x38,0x39,0x3a,0x3b,0x3c,0x44,0x7e,0x7f)
PHASES={0x10:'low-entry',0x20:'C-handler',0x30:'CRC-recorded',0x40:'startup',0xa0:'armed'}
WAKE_FIELDS=('magic','resident_crc_before','resident_crc_after','program_crc_before','program_crc_after','canary_errors','raw_wakeup','raw_retention')

def swap16(value):return ((value&255)<<8)|((value>>8)&255)
def find_device(bus=None,address=None):
    import usb.core
    found=[d for d in usb.core.find(find_all=True,idVendor=0x248a,idProduct=0x5320) if (bus is None or d.bus==bus) and (address is None or d.address==address)]
    if len(found)!=1:raise RuntimeError(f'Expected one 248a:5320 USB DevSys receiver, found {len(found)}; use --bus and --address when needed')
    return found[0]

class DebugUSB:
    def __init__(self,device,timeout=1500,utility=None,keep_detached=False,read_delay=0.001,read_attempts=4):
        if read_delay<0 or not 1<=read_attempts<=8:raise ValueError('Read delay must be nonnegative; attempts must be 1..8')
        self.device=device;self.timeout=timeout;self.utility=utility;self.keep_detached=keep_detached;self.read_delay=read_delay;self.read_attempts=read_attempts;self.detached=False;self.claimed=False;self.verified=False;self.driver_was_active=None;self.read_stats={'words':0,'retry_attempts':0,'errors':0,'recent_errors':[]}
    def __enter__(self):
        if self.utility is None:
            import usb.util
            self.utility=usb.util
        try:
            self.driver_was_active=self.device.is_kernel_driver_active(0)
            if self.driver_was_active:self.device.detach_kernel_driver(0);self.detached=True
            self.utility.claim_interface(self.device,0);self.claimed=True
        except BaseException:self.close();raise
        return self
    def close(self):
        try:
            if self.claimed:self.utility.release_interface(self.device,0);self.claimed=False
        finally:
            try:
                if self.detached and not self.keep_detached:self.device.attach_kernel_driver(0);self.detached=False
            finally:
                if self.utility is not None:self.utility.dispose_resources(self.device)
    def __exit__(self,*args):self.close()
    def _select(self):
        # BDT ReadUSBMemCheck3_l selects the upper extension for each read transaction.
        self._input('extension select',0xc1,0xa0,0,9)
    def _input(self,label,kind,request,value,length,index=0):
        if self.read_delay:time.sleep(self.read_delay)
        try:return bytes(self.device.ctrl_transfer(kind,request,value,index,length,timeout=self.timeout))
        except Exception as error:raise RuntimeError(f'{label}: bmRequestType={kind:#04x}, bRequest={request:#04x}, wValue={value:#06x}, wIndex={index:#06x}, wLength={length}: {type(error).__name__}: {error}') from error
    def iter_read(self,address,size):
        if not 0<=address<=0xfffff or not 0<=size<=32768 or address+size>0x100000:raise ValueError('Core read outside the supported 20-bit window')
        offset=0
        while offset<size:
            current=address+offset;count=min(4,size-offset,0x10000-(current&65535))
            for attempt in range(self.read_attempts):
                try:
                    self._select();data=self._input('memory read',0xc1,0x80|((current>>16)&15),swap16(current),count+8);break
                except Exception as error:
                    cause=error.__cause__ or error;retryable=getattr(cause,'errno',None) in (4,5,110) or getattr(cause,'backend_error_code',None) in (-1,-7,-10)
                    if getattr(cause,'errno',None)==32 or getattr(cause,'backend_error_code',None)==-9:retryable=True
                    self.read_stats['errors']+=1;self.read_stats['recent_errors'].append({'address':hex(current),'attempt':attempt+1,'error':str(error)});self.read_stats['recent_errors']=self.read_stats['recent_errors'][-16:]
                    if not retryable or attempt+1==self.read_attempts:raise RuntimeError(f'DevSys read {current:#x}, {count} bytes after {attempt+1} attempt(s): {type(error).__name__}: {error}') from error
                    self.read_stats['retry_attempts']+=1;time.sleep(0.005*(attempt+1))
            if len(data)!=count:raise RuntimeError(f'DevSys read {current:#x}: expected {count} bytes, received {len(data)} ({data[:16].hex()})')
            self.read_stats['words']+=1;offset+=count;yield data
    def read(self,address,size):return b''.join(self.iter_read(address,size))
    def verify(self):
        chip=int.from_bytes(self.read(0x7c,4),'little')
        if chip!=0x5563fa00:raise RuntimeError(f'DevSys chip ID {chip:#010x} does not match the receiver')
        self.verified=True;return chip
    def _controller_write(self,address,value):
        if not self.verified:raise RuntimeError('Verify the chip before accessing the analog controller')
        if address not in (0xb8,0xba) or not 0<=value<=255 or (address==0xba and value not in (0,0x40)):raise ValueError('Only analog address/read-control writes are allowed')
        # BDT WriteUSBMem uses the legacy eight-byte header, followed by the payload.
        packet=bytes((0x80,address>>8,address&255))+bytes([value])*6
        count=self.device.ctrl_transfer(0x41,2,address,0,packet,timeout=self.timeout)
        if count!=len(packet):raise RuntimeError('Short analog-controller setup transfer')
    def analog_read(self,address):
        if not 0<=address<=255:raise ValueError('Analog address out of range')
        if self.read(0xba,1)[0]&1:raise RuntimeError('Analog controller was already busy; capture stopped without interrupting it')
        previous=self.read(0xb8,1)[0];self._controller_write(0xb8,address)
        try:
            self._controller_write(0xba,0x40);deadline=time.monotonic()+0.2
            while self.read(0xba,1)[0]&1:
                if time.monotonic()>=deadline:raise TimeoutError('DevSys analog read timed out')
            return self.read(0xb9,1)[0]
        finally:self._controller_write(0xba,0);self._controller_write(0xb8,previous)

def compare_ram(ram):
    result={};meta=BUILD/'manifest.json';image=BUILD/'sdk-image.bin'
    if meta.is_file() and image.is_file():
        manifest=json.loads(meta.read_text());expected=image.read_bytes();offsets=[]
        for section in manifest['sections']:
            if section['name'] in ('.vectors','.text','.rodata'):offsets.extend(range(section['offset'],section['offset']+section['size']))
        changed=[i for i in offsets if ram[i]!=expected[i]];outside=[i for i in changed if not 0x20<=i<0x90]
        result['resident']={'changed_bytes':len(changed),'changed_outside_wake_entry':len(outside),'first_changed_offsets':[hex(i) for i in changed[:16]],'first_outside_offsets':[hex(i) for i in outside[:16]]}
    folder=BUILD/'programs/power_reset'
    if (folder/'manifest.json').is_file() and (folder/'plugin.bin').is_file():
        manifest=json.loads((folder/'manifest.json').read_text());expected=(folder/'plugin.bin').read_bytes();text=next(s for s in manifest['sections'] if s['name']=='.text');count=text['size']
        result['program']={'code_bytes':count,'changed_bytes':sum(a!=b for a,b in zip(ram[0x6000:0x6000+count],expected[:count]))}
    values=struct.unpack_from('<8I',ram,0x77c0)
    result['wake_result']=dict(zip(WAKE_FIELDS,values));result['wake_result_committed']=values[0]==0x31525055
    result['reset_entry_hex']=ram[0x20:0x90].hex();result['header_hex']=ram[:32].hex()
    result['upper_canaries']=[hex(struct.unpack_from('<I',ram,0x7100+256*i)[0]) for i in range(7)]
    return result

def read_sram(client,path,progress=None):
    data=bytearray()
    with Path(path).open('xb',buffering=0) as file:
        for part in client.iter_read(0x40000,32768):
            file.write(part);data.extend(part)
            if progress and len(data)%4096==0:progress(len(data),32768)
    return bytes(data)

def elf_symbols(path):
    raw=Path(path).read_bytes()
    if raw[:6]!=b'\x7fELF\x01\x01':raise ValueError('Expected ELF32 little endian')
    header=struct.unpack_from('<16sHHIIIIIHHHHHH',raw);sections=[struct.unpack_from('<10I',raw,header[6]+i*header[11]) for i in range(header[12])];result={}
    for section in sections:
        if section[1]!=2:continue
        strings=sections[section[6]];names=raw[strings[4]:strings[4]+strings[5]]
        for offset in range(section[4],section[4]+section[5],section[9]):
            key,address,size,info,other,index=struct.unpack_from('<IIIBBH',raw,offset);name=names[key:].split(b'\0',1)[0].decode()
            if name and index:result[name]=(address,size,info&15)
    return result

def startup_state(client,report,save):
    symbols={};elf=BUILD/'sdk-image.elf'
    try:
        symbols=elf_symbols(elf);report['symbol_source']={'path':str(elf),'sha256':hashlib.sha256(elf.read_bytes()).hexdigest()}
    except (OSError,ValueError,struct.error) as error:report['symbol_error']=f'{type(error).__name__}: {error}'
    report['pc_samples']=[];report['sdk_state']={}
    def read(label,address,size):
        row={'address':hex(address),'expected_bytes':size,'data_hex':'','complete':False};data=bytearray()
        try:
            for part in client.iter_read(address,size):data.extend(part);row['data_hex']=data.hex()
            row['complete']=True
        except Exception as error:row['error']=f'{type(error).__name__}: {error}'
        return row
    for i in range(8):
        sample={};report['pc_samples'].append(sample)
        # BDT get_pc reads core 0x6BC directly in USB mode; no halt command is needed.
        for name,address in (('pc',0x6bc),('system_tick',0x740),('timer2_tick',0x638),('timer_control',0x620),('analog_controller',0xb8)):
            row=read(name,address,4);sample[name]=row
            if row['complete']:
                value=int.from_bytes(bytes.fromhex(row['data_hex']),'little');row['value']=value
                if name=='pc':
                    matches=[(n,a,s) for n,(a,s,t) in symbols.items() if t==2 and s and (a&~1)<=(value&~1)<(a&~1)+s]
                    if matches:name,a,size=min(matches,key=lambda x:x[2]);row['symbol']=name;row['offset']=(value&~1)-(a&~1)
            save()
        if i<7:time.sleep(0.025)
    for name in ('pmParam','pm_tim_recover','cpu_sleep_wakeup','pm_timRecover'):
        if name in symbols:
            address,size,kind=symbols[name]
            if 0x840000<=address and 0<size<=64 and address+size<=0x846000:report['sdk_state'][name]=read(name,address-0x800000,size);save()
    report['svc_stack']=read('svc-stack',0x47f00,256);save()
    rows=[r for sample in report['pc_samples'] for r in sample.values()]+list(report['sdk_state'].values())+[report['svc_stack']]
    return all(row['complete'] for row in rows)

def diagnose(client,path):
    """Record standard USB requests and BDT chip-ID read formats; no OUT transfers."""
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():raise FileExistsError(f'Report already exists: {path}')
    device=client.device
    report={'usb':{'vid':'248a','pid':'5320','bus':device.bus,'address':device.address,'ep0_max_packet':getattr(device,'bMaxPacketSize0',None),'bcd_device':getattr(device,'bcdDevice',None)},'driver_was_active':client.driver_was_active,'keep_detached':client.keep_detached,'status':'diagnosing','transfers':[],'identity':[]}
    def save():path.write_text(json.dumps(report,indent=2)+'\n')
    def transfer(label,kind,request,value,length):
        row={'label':label,'bmRequestType':kind,'bRequest':request,'wValue':value,'wIndex':0,'wLength':length};report['transfers'].append(row);start=time.monotonic()
        try:
            data=bytes(device.ctrl_transfer(kind,request,value,0,length,timeout=client.timeout));row.update(received=len(data),data_hex=data.hex());return data
        except Exception as error:
            row.update(error=f'{type(error).__name__}: {error}',errno=getattr(error,'errno',None),backend_error_code=getattr(error,'backend_error_code',None));return None
        finally:row['elapsed_ms']=round((time.monotonic()-start)*1000,3);save()
    save()
    try:
        for label,kind,request,length in (('device-status',0x80,0,2),('configuration',0x80,8,1),('interface',0x81,10,1)):transfer(label,kind,request,0,length)
        # Chip-ID read formats used by Telink BDT 1.6.4 and Web BDT.
        for name,select,request,value,length in (('bdt-extended',True,0x80,0x7c00,12),('bdt-direct',False,0x80,0x7c00,12),('bdt-legacy',False,2,0x7c,12),('web-bdt',False,2,0x7c,14)):
            row={'format':name,'chip_match':False,'repeat_match':False};report['identity'].append(row)
            for attempt in range(2):
                if select and transfer(f'{name}.{attempt+1}.select',0xc1,0xa0,0,9) is None:break
                data=transfer(f'{name}.{attempt+1}.chip',0xc1,request,value,length)
                valid=data is not None and len(data)==4 and int.from_bytes(data,'little')==0x5563fa00
                row['chip_match' if attempt==0 else 'repeat_match']=valid
                if not valid:break
            if row['repeat_match'] and request==0x80:
                if not select or transfer(f'{name}.sram-select',0xc1,0xa0,0,9) is not None:transfer(f'{name}.sram',0xc1,0x84,0,12)
            save()
        report['identity_verified']=any(row['chip_match'] and row['repeat_match'] for row in report['identity']);report['status']='diagnosed'
    except KeyboardInterrupt:report['status']='interrupted'
    finally:save()
    return report

def capture(client,path,progress=None,memory_only=False,wake_state=False):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists():raise FileExistsError(f'Report already exists: {path}')
    memory_only=memory_only or wake_state
    report={'usb':{'vid':'248a','pid':'5320','bus':client.device.bus,'address':client.device.address},'status':'capturing','memory_only':memory_only,'wake_state':wake_state,'read_delay_ms':client.read_delay*1000,'read_attempts':client.read_attempts}
    def save():report['read_stats']=client.read_stats;path.write_text(json.dumps(report,indent=2)+'\n')
    save()
    try:
        report['chip']=hex(client.verify());save()
        report['focus']={}
        windows=[('wake-result',0x477c0,32),('reset-entry',0x40020,112),('header',0x40000,32),('program-entry',0x46000,32)]+[(f'canary-{i}',0x47100+256*i,4) for i in range(7)]
        for name,address,size in windows:
            row={'address':hex(address),'expected_bytes':size,'data_hex':'','complete':False};report['focus'][name]=row;data=bytearray()
            try:
                for part in client.iter_read(address,size):data.extend(part);row['data_hex']=data.hex();save()
                row['complete']=True
                if name=='wake-result':values=struct.unpack('<8I',data);row['decoded']=dict(zip(WAKE_FIELDS,values));row['committed']=values[0]==0x31525055
            except Exception as error:row['error']=f'{type(error).__name__}: {error}'
            save()
        report['core']={};report['core_errors']={}
        for address,size in ((0x60,32),(0xb8,4),(0x600,64)):
            try:report['core'][hex(address)]=client.read(address,size).hex()
            except Exception as error:report['core_errors'][hex(address)]=f'{type(error).__name__}: {error}'
            save()
        if wake_state:
            complete=startup_state(client,report,save)
            report['status']='captured' if complete and not report['core_errors'] and all(row['complete'] for row in report['focus'].values()) else 'partial';return report
        dump=path.with_name(path.stem+'-sram.bin')
        if dump.exists():raise FileExistsError(f'SRAM dump already exists: {dump}')
        report['sram']={'path':str(dump),'bytes':0};save()
        ram=read_sram(client,dump,progress)
        report['sram']={'path':str(dump),'bytes':len(ram),'sha256':hashlib.sha256(ram).hexdigest(),'comparison':compare_ram(ram)};save()
        second=path.with_name(path.stem+'-sram-repeat.bin');report['sram_repeat']={'path':str(second),'bytes':0};save()
        repeat=read_sram(client,second,progress);report['sram_repeat'].update(bytes=len(repeat),sha256=hashlib.sha256(repeat).hexdigest());report['sram']['repeat_sha256']=hashlib.sha256(repeat).hexdigest();report['sram']['stable']=ram==repeat
        report['sram']['changed_between_reads']=sum(a!=b for a,b in zip(ram,repeat));save()
        incomplete=bool(report['core_errors']) or any(not row['complete'] for row in report['focus'].values())
        if memory_only:report['status']='partial' if incomplete else 'captured';return report
        clock=client.read(0x64,1)[0];report['analog_clock_enabled']=bool(clock&8);report['clock1']=clock;save()
        if not report['analog_clock_enabled']:raise RuntimeError('Analog master clock is disabled; SRAM capture is complete and the clock was not changed')
        report['analog']={}
        for address in ANALOG:report['analog'][hex(address)]=client.analog_read(address);save()
        trace=report['analog']['0x3a'];report['wake_trace']={'raw':trace,'stage':trace&0xf0,'phase':PHASES.get(trace&0xf0,'unknown')};report['status']='partial' if incomplete else 'captured'
    except Exception as error:
        report['status']='failed';report['error']=f'{type(error).__name__}: {error}'
    except KeyboardInterrupt:report['status']='interrupted'
    finally:
        for key in ('sram','sram_repeat'):
            if key in report and 'sha256' not in report[key]:
                dump=Path(report[key]['path'])
                if dump.is_file():data=dump.read_bytes();report[key].update(bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),partial=True)
        save()
    return report

def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--bus',type=int);parser.add_argument('--address',type=int);parser.add_argument('--device-node',action='store_true');parser.add_argument('--report',type=Path);parser.add_argument('--diagnose',action='store_true',help='Record standard USB and BDT chip-ID read requests only');parser.add_argument('--keep-detached',action='store_true',help='Leave the kernel driver detached after releasing the interface')
    parser.add_argument('--memory-only',action='store_true',help='Capture core/SRAM without analog-controller writes');parser.add_argument('--wake-state',action='store_true',help='Read wake evidence, live PC samples, PM globals and stack without a full dump');parser.add_argument('--read-delay-ms',type=float,default=1,help='Delay before each memory IN transfer (default: 1 ms)');parser.add_argument('--read-attempts',type=int,default=4,help='Maximum attempts per memory word (default: 4)')
    args=parser.parse_args();device=find_device(args.bus,args.address)
    if args.device_node:print(f'/dev/bus/usb/{device.bus:03d}/{device.address:03d}');return 0
    path=args.report or ROOT.parent/f'build/recovery/devsys-{time.time_ns()}.json'
    with DebugUSB(device,keep_detached=args.keep_detached,read_delay=args.read_delay_ms/1000,read_attempts=args.read_attempts) as client:report=diagnose(client,path) if args.diagnose else capture(client,path,lambda done,total:print(f'SRAM: {done}/{total}',flush=True),args.memory_only,args.wake_state)
    print(json.dumps(report,indent=2));print('Report:',path);return not report.get('identity_verified',False) if args.diagnose else report['status']!='captured'

if __name__=='__main__':sys.exit(main())
