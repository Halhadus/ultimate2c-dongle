#!/usr/bin/env python3
import argparse, hashlib, json, os, statistics, struct, subprocess, sys, time, zlib
from pathlib import Path
ROOT=Path(__file__).resolve().parent; REPO=ROOT.parent
sys.path.insert(0,str(ROOT/'host'))
from client import Client, OPS, PHY_NAMES, POWER_DBM, u32, words

def number(value): return int(value,0)
def json_print(value): print(json.dumps(value,indent=2))

def validate_application(bank):
    if len(bank)!=0xa000 or bank[2]!=103 or bank[8:12]!=b'KNLT' or int.from_bytes(bank[24:28],'little')!=0x9f44: raise ValueError('Expected a receiver 1.03-format application bank')
    if int.from_bytes(bank[0x9f40:0x9f44],'little')!=((~zlib.crc32(bank[:0x9f40]))&0xffffffff): raise ValueError('Application CRC mismatch')

def flash_control(client,arg):
    folder=REPO/'build/standalone/flash-control';data=(folder/'plugin.bin').read_bytes();meta=json.loads((folder/'manifest.json').read_text())
    if hashlib.sha256(data).hexdigest()!=meta['sha256']: raise ValueError('Flash control plugin hash mismatch; rebuild first')
    result=native(client,data,arg)
    if result['return']: raise RuntimeError(f"Flash control plugin returned {result['return']:#x}; no application erase issued")
    mid,before,after,status=words(bytes.fromhex(result['data']))
    print(f'Flash protection: MID={mid:06x}, SR={before:02x}->{after:02x}, SDK result={status}',flush=True)
    if result['return'] or mid!=0x1160c8 or status!=1: raise RuntimeError('Flash protection change failed; application update not started')
    expected=0 if arg==1 else (arg&0x1c if arg&0x100 else before&0x1c)
    if after&0x1c!=expected or (before^after)&0xe0: raise RuntimeError('Unexpected Flash status change')
    return before,after

def update_state(client):
    result={'stats':words(client.request('stats'))}
    try: result['updater']=words(client.request('update_status'))
    except Exception as error: result['updater_status_error']=str(error)
    bank=client.read_flash(0x6000,0xa000);result['application_sha256']=hashlib.sha256(bank).hexdigest()
    try: validate_application(bank);result['valid_application']=True
    except ValueError: result['valid_application']=False
    json_print(result)

def identify_for_update(client):
    client.chunk=32;client.gap=0.003
    stats=words(client.request('stats'))
    if len(stats)!=8 or stats[7]: raise RuntimeError('An update is active; run update-status before reconnecting')
    chip=words(client.request('read',u32(0x80007c,4)))
    flash=words(client.request('flash_info'));arena=words(client.request('native_info'))
    if chip!=[0x5563fa00] or len(flash)!=6 or flash[0]!=0x1160c8 or len(arena)!=4 or arena[:3]!=[0x6000,0x846000,4096]: raise ValueError('Unexpected receiver identity')
    if client.read_flash(0xff00,8)!=b'U2CLAB1\0': raise ValueError('Expected a Lab application bank')
    print(f'Receiver verified: chip={chip[0]:08x}, JEDEC={flash[0]:06x}, short-reply transport',flush=True)
    return {'chip':chip[0],'jedec':flash[0],'arena':arena[1]}

def update(client,bank,write):
    validate_application(bank); info=identify_for_update(client)
    print('Application SHA256:',hashlib.sha256(bank).hexdigest())
    if not write: print('PLAN ONLY; add --write to apply.'); return
    for cycle in range(4):
        for size in (0,1,16,31,32):
            payload=bytes((i+cycle)&255 for i in range(size))
            if client.request('ping',payload)!=payload: raise RuntimeError('USB preflight echo mismatch; no update started')
    payload=bytes(range(240));client.request('write',u32(info['arena'])+payload)
    if client.read_memory(info['arena'],len(payload))!=payload: raise RuntimeError('USB preflight SRAM mismatch; no update started')
    print('USB preflight passed.',flush=True)
    before=client.read_flash(0x6000,len(bank))
    if client.read_flash(0x6000,len(bank))!=before: raise RuntimeError('Application backup reads differ; no update started')
    validate_application(before)
    if before==bank: print('Application already matches.');return
    folder=REPO/'build/recovery';folder.mkdir(parents=True,exist_ok=True)
    path=folder/f'application-before-update-{time.time_ns()}.bin'
    with path.open('xb') as file: file.write(before)
    path.chmod(0o600);print('Application backup:',path,flush=True)
    original_status,_=flash_control(client,0)
    metadata={'backup':str(path),'before_sha256':hashlib.sha256(before).hexdigest(),'target_sha256':hashlib.sha256(bank).hexdigest(),'flash_status':original_status}
    path.with_suffix('.json').write_text(json.dumps(metadata,indent=2)+'\n')
    started=False;finished=False
    try:
        flash_control(client,1)
        print('Checking scratch erase/program/readback before application erase.',flush=True)
        scratch_test(client,folder)
        print('Flash preflight passed; scratch restored.',flush=True)
        started=True;client.request('update_begin',u32(len(bank),zlib.crc32(bank)))
        if client.read_flash(0x6000,4096)!=b'\xff'*4096: raise RuntimeError('Application sector erase verification failed before programming')
        for offset in range(0,len(bank),240):
            data=bank[offset:offset+240];answer=words(client.request('update_write',u32(offset)+data))
            if answer!=[offset+len(data)]: raise RuntimeError('Update offset mismatch')
            if offset%3840==0: print(f'write: {offset*100//len(bank)}%',flush=True)
        if words(client.request('update_finish'))!=[zlib.crc32(bank)]: raise RuntimeError('Update CRC mismatch')
        if client.read_flash(0x6000,len(bank))!=bank: raise RuntimeError('Application readback mismatch')
        finished=True;flash_control(client,0x100|(original_status&0x1c))
    except (Exception,KeyboardInterrupt):
        if not started:
            flash_control(client,0x100|(original_status&0x1c))
            print('Application update was not started.',flush=True)
        else:
            print('Update interrupted. Keep the receiver connected; inspecting application.',flush=True)
            try:
                current=client.read_flash(0x6000,len(bank));saved=folder/f'application-after-error-{time.time_ns()}.bin'
                with saved.open('xb') as file:file.write(current)
                print('Application unchanged:',current==before,'target complete:',current==bank,'saved:',saved,flush=True)
            except Exception as error: print('Readback unavailable:',error,flush=True)
        raise
    if finished:
        print('Application written and verified; protection restored. Rebooting.');client.request('reboot')

def native(client,data,arg=0,buffer=b''):
    if not 4<=len(data)<=4096: raise ValueError('Native image must be 4..4096 bytes')
    for offset in range(0,len(data),240):
        chunk=data[offset:offset+240]
        if words(client.request('native_load',u32(offset)+chunk))!=[offset+len(chunk)]: raise RuntimeError('Native upload offset mismatch')
    reply=client.request('native_call',u32(len(data),zlib.crc32(data),arg)+buffer)
    return {'return':words(reply[:4])[0],'ticks':words(reply[4:8])[0],'data':reply[8:].hex()}

def scratch_test(client,folder):
    address=0x1d000; original=client.read_flash(address,4096); folder.mkdir(parents=True,exist_ok=True)
    path=folder/('scratch-before-'+str(time.time_ns())+'.bin')
    with path.open('xb') as f: f.write(original)
    os.chmod(path,0o600)
    pattern=bytes((i*73+19)&255 for i in range(4096))
    dirty=False
    try:
        dirty=True; client.request('scratch_erase',u32(address))
        for i in range(0,4096,240): client.request('scratch_write',u32(address+i)+pattern[i:i+240])
        if client.read_flash(address,4096)!=pattern: raise RuntimeError('Flash scratch verification failed')
    finally:
        if dirty:
            client.request('scratch_erase',u32(address))
            for i in range(0,4096,240):
                data=original[i:i+240]
                if data!=b'\xff'*len(data): client.request('scratch_write',u32(address+i)+data)
            if client.read_flash(address,4096)!=original: raise RuntimeError(f'Scratch restore failed; original is {path}')
    return {'bytes':4096,'restored':True,'backup':str(path)}

def selftest(args):
    cases=[]; key=bytes.fromhex('000102030405060708090a0b0c0d0e0f'); plain=bytes.fromhex('00112233445566778899aabbccddeeff'); cipher=bytes.fromhex('69c4e0d86a7b0430d8cdb78070b4c55a')
    def exact(observed,expected):
        if observed!=expected: raise AssertionError(f'{observed!r} != {expected!r}')
    def echo(c):
        for n in (0,1,31,44,48,63,64,108,128,172,236,252,256):
            data=bytes((i*37+n)&255 for i in range(n));exact(c.request('ping',data),data)
        return {'lengths':[0,1,31,44,48,63,64,108,128,172,236,252,256]}
    def memory(c):
        value=words(c.request('memtest',u32(4096,0)));exact(value[0],0);return {'errors':value[0],'ticks':value[1]}
    def aes(c): exact(c.request('aes',u32(0)+key+plain),cipher);exact(c.request('aes',u32(1)+key+cipher),plain);return 'NIST AES-128 ECB vector'
    def dma(c):
        for size in range(16,129,16):
            exact(c.request('aes_dma',u32(0)+key+plain*(size//16)),cipher*(size//16))
            exact(c.request('aes_dma',u32(1)+key+cipher*(size//16)),plain*(size//16))
        return {'sizes':list(range(16,129,16)),'encrypt_decrypt':True}
    def dma_max(c):
        results=[]
        for size in (16,128,256,272,480,496,512,768,1008,1024,1536,2016,2032):
            times=[]
            for decrypt,source,target in ((0,plain,cipher),(1,cipher,plain)):
                data=source*(size//16);expected=target*(size//16)
                for offset in range(0,size,240): c.request('write',u32(0x846000+offset)+data[offset:offset+240])
                crc,ticks=words(c.request('aes_dma_arena',u32(decrypt,size)+key))
                exact(crc,zlib.crc32(expected));exact(c.read_memory(0x846800,size),expected);times.append(ticks)
            results.append({'bytes':size,'encrypt_ticks':times[0],'decrypt_ticks':times[1],'dma_jobs_per_direction':(size+255)//256})
        aes(c)
        return {'dma_buffer_bytes':2048,'payload_max':2032,'dma_job_payload_max':256,'cases':results,'risc_after_dma':True}
    def rng(c):
        data=c.request('random',u32(256));count=len(set(words(data)))
        if count<16: raise AssertionError('Low sample diversity')
        return {'bytes':len(data),'distinct_words':count,'assessment':'variation check only'}
    def timing(c):
        ticks=words(c.request('delay',u32(1000)))[0]
        if not 16000<=ticks<20000: raise AssertionError(f'Unexpected 1ms delay: {ticks} ticks')
        return {'ticks_1ms':ticks}
    def adc(c,mode):
        value,ref=words(c.request('adc',u32(mode)));value=struct.unpack('<i',u32(value))[0] if mode else value
        if not ((-40<=value<=125) if mode else (500<=value<=5500)): raise AssertionError(f'Implausible ADC result {value}')
        return {'value':value,'unit':'C_estimate' if mode else 'mV','vref_mV':ref}
    def rf(c,phy='private-1m'):
        c.configure_rf(phy);data=c.request('rf_rssi',u32(2402,1,2480,16,150));exact(len(data),158)
        peaks=list(data[::2]);c.request('rf_stop')
        if not any(0<v<=127 for v in peaks): raise AssertionError('No valid RSSI values')
        return {'phy':phy,'channels':79,'raw_min':min(peaks),'raw_max':max(peaks),'distinct_peaks':len(set(peaks)),'assessment':'RF configuration and energy readings; packet reception unverified'}
    def timer(c,index):
        delta,ticks,hz=words(c.request('timer',u32(index,1000)))
        if not hz//1000<=delta<hz//1000+hz//100: raise AssertionError(f'Timer {index}: {delta}')
        return {'counter':delta,'system_ticks':ticks,'clock_hz':hz}
    def timer2(c):
        c.request('watchdog',u32(0,0))
        try: return timer(c,2)
        finally: c.request('watchdog',u32(2000,0))
    def plugin(c): exact(native(c,bytes.fromhex('2aa07007'))['return'],42);exact(native(c,bytes.fromhex('63a07007'))['return'],99);return '42 / 99'
    def pke(c):
        modulus=(1<<256)-(1<<32)-977
        data=u32(0)+modulus.to_bytes(32,'little')+(2).to_bytes(32,'little')+(3).to_bytes(32,'little')
        exact(int.from_bytes(c.request('pke',data),'little'),5);return '256-bit modular addition'
    def clock_case(c,mhz):
        probe=c.clock_probe(mhz,10000)
        hz,ticks,counter,checksum,selected,restored,restore_reg,loops=probe['result']
        exact(hz,mhz*1000000);exact(restored,24000000);exact(restore_reg,0x42);exact(checksum,1707857622)
        measured=round(counter*16000000/ticks)
        if abs(measured-hz)>hz//10: raise AssertionError(f'Clock measurement {measured} differs from {hz}')
        data=bytes(range(256));exact(c.request('ping',data),data)
        return {'mhz':mhz,'measured_hz':measured,'system_ticks':ticks,'cpu_ticks':counter,'checksum':checksum,'clock_register':selected,'restored_hz':restored,'loops':loops,'reply_recovered':probe['reply_recovered'],'generation':probe['generation']}
    cases += [('usb.framing',echo),('chip',lambda c:exact(words(c.read_memory(0x80007c,4)),[0x5563fa00])),('flash.jedec',lambda c:exact(words(c.request('flash_info')[:4]),[0x1160c8])),('sram.patterns',memory),('native.execution',plugin),('cpu.bench',lambda c:words(c.request('bench',u32(100000)))),('timer.delay',timing),('timer.0',lambda c:timer(c,0)),('timer.1',lambda c:timer(c,1)),('timer.2',timer2),('aes.ecb',aes),('aes.dma',dma),('aes.dma-max',dma_max),('rng.variation',rng),('adc.vbat',lambda c:adc(c,0)),('adc.temperature',lambda c:adc(c,1)),('gpio.snapshot',lambda c:c.request('gpio').hex()),('pwm.internal',lambda c:words(c.request('pwm',u32(1,1000000,1000,250)))),('power.stall',lambda c:words(c.request('power',u32(1000)))),('rf.rssi',rf)]
    if args.clocks: cases += [(f'clock.{mhz}',lambda c,m=mhz:clock_case(c,m)) for mhz in (4,6,8,12,16,24,32,48)]
    if args.rf_modes: cases += [('rf.'+phy,lambda c,p=phy:rf(c,p)) for phy in PHY_NAMES]
    if args.pke: cases.append(('pke.mod-add',pke))
    if args.flash: cases.append(('flash.scratch',lambda c:scratch_test(c,args.report.parent)))
    if args.tx:
        def transmit(c):
            c.configure_rf('private-1m',2440,-30); payload=bytes([16])+bytes(range(16));result=c.request('rf_tx',u32(len(payload))+payload);c.request('rf_tone',u32(10000));return {'tx_ticks':words(result)[0],'tone_us':10000,'assessment':'TX-complete flag; radiated signal unmeasured'}
        cases.append(('rf.tx',transmit))
    report={'format':1,'started':time.strftime('%Y-%m-%dT%H:%M:%S%z'),'results':[]}
    client=None; interrupted=False
    try:
        for name,operation in cases:
            row={'name':name,'stage':'transport'};start=time.monotonic();recovered=True
            try:
                if client is None: client=Client(args.port)
                retries=client.info_retries;client.info();row['info_retries']=client.info_retries-retries
                row['stage']='operation';row['result']=operation(client);row['status']='pass'
            except KeyboardInterrupt:
                row['status']='interrupted';interrupted=True;recovered=False
            except Exception as error:
                row['status']='blocked' if row['stage']=='transport' else 'fail';row['error']=f'{type(error).__name__}: {error}'
                if client is not None: client.close();client=None
                recovered=False;until=time.monotonic()+(0 if isinstance(error,PermissionError) else 8)
                while time.monotonic()<until:
                    try:
                        client=Client(args.port,timeout=0.5);client.info();recovered=True;break
                    except (OSError,RuntimeError,TimeoutError):
                        if client is not None: client.close();client=None
                        time.sleep(0.2)
                row['transport_recovered']=recovered
            row['seconds']=round(time.monotonic()-start,3);report['results'].append(row)
            args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text(json.dumps(report,indent=2)+'\n')
            print(name,row['status'],row.get('result',row.get('error')),flush=True)
            if not recovered:
                report['stopped_at']=name;report['remaining']=len(cases)-len(report['results'])
                args.report.write_text(json.dumps(report,indent=2)+'\n');break
    finally:
        if client is not None: client.close()
    if interrupted: return 130
    passed=sum(r['status']=='pass' for r in report['results']);print(f'{passed}/{len(cases)} passed; report: {args.report}')
    return 0 if passed==len(cases) else 1

def main():
    p=argparse.ArgumentParser();p.add_argument('--port');sub=p.add_subparsers(dest='command',required=True)
    for name in ('info','stats','gpio','flash-info','reboot','update-status','clock-result'): sub.add_parser(name)
    test=sub.add_parser('selftest');test.add_argument('--report',type=Path,default=REPO/'build/standalone/hardware.json')
    for flag in ('clocks','rf-modes','pke','flash','tx'): test.add_argument('--'+flag,action='store_true')
    read=sub.add_parser('read');read.add_argument('address',type=number);read.add_argument('size',type=number)
    write=sub.add_parser('write');write.add_argument('address',type=number);write.add_argument('hex')
    analog=sub.add_parser('analog');analog.add_argument('address',type=number);analog.add_argument('size',type=number,nargs='?',default=16);analog.add_argument('--write-hex')
    for name in ('bench','clock','delay','random','power'):
        q=sub.add_parser(name);q.add_argument('value',type=number)
    probe=sub.add_parser('clock-probe');probe.add_argument('mhz',type=number);probe.add_argument('--loops',type=int,default=10000)
    timer=sub.add_parser('timer');timer.add_argument('index',type=int,choices=(0,1,2));timer.add_argument('--us',type=int,default=1000)
    pwm=sub.add_parser('pwm');pwm.add_argument('channel',type=int);pwm.add_argument('clock',type=int);pwm.add_argument('period',type=int);pwm.add_argument('duty',type=int)
    adc=sub.add_parser('adc');adc.add_argument('channel',choices=('vbat','temperature'))
    aes=sub.add_parser('aes');aes.add_argument('key');aes.add_argument('hex');aes.add_argument('--decrypt',action='store_true');aes.add_argument('--dma',action='store_true')
    rf=sub.add_parser('rf-config');rf.add_argument('--phy',choices=PHY_NAMES,default='private-1m');rf.add_argument('--mhz',type=int,default=2440);rf.add_argument('--power',type=float,choices=POWER_DBM,default=-0.28);rf.add_argument('--access',type=number,default=0x8e89bed6);rf.add_argument('--no-filter',action='store_true')
    scan=sub.add_parser('scan');scan.add_argument('--start',type=int,default=2402);scan.add_argument('--end',type=int,default=2480);scan.add_argument('--step',type=int,default=1);scan.add_argument('--samples',type=int,default=16);scan.add_argument('--dwell',type=int,default=150)
    receive=sub.add_parser('rf-rx');receive.add_argument('--us',type=int,default=100000)
    tx=sub.add_parser('rf-tx');tx.add_argument('hex');tx.add_argument('--raw',action='store_true')
    tone=sub.add_parser('rf-tone');tone.add_argument('us',type=int)
    sub.add_parser('rf-stop')
    watchdog=sub.add_parser('watchdog');watchdog.add_argument('ms',type=int);watchdog.add_argument('--trigger',action='store_true')
    run=sub.add_parser('run');run.add_argument('source',type=Path);run.add_argument('--arg',type=number,default=0);run.add_argument('--driver',action='append',default=[])
    run.add_argument('--data-hex',default='');run.add_argument('--define',action='append',default=[])
    for name in ('flash','restore'):
        q=sub.add_parser(name);q.add_argument('file',type=Path);q.add_argument('--write',action='store_true')
    backup=sub.add_parser('backup');backup.add_argument('file',type=Path)
    raw=sub.add_parser('rpc');raw.add_argument('op',choices=OPS);raw.add_argument('hex',nargs='?',default='')
    stress=sub.add_parser('stress');stress.add_argument('--seconds',type=int,default=60);stress.add_argument('--report',type=Path,default=REPO/'build/standalone/stress.json')
    a=p.parse_args()
    if a.command=='stress' and a.seconds<=0:p.error('--seconds must be positive')
    if a.command=='selftest': return selftest(a)
    plugin=None
    if a.command=='run':
        sys.path.insert(0,str(ROOT));from build import build
        plugin=build(REPO/'build/standalone-plugin',a.source,a.driver,defines=a.define)
    with Client(a.port) as c:
        if a.command=='update-status': update_state(c);return 0
        if a.command=='clock-result': json_print(c.clock_result());return 0
        info=None if a.command in ('flash','restore') else c.info()
        if a.command=='info': json_print(info)
        elif a.command=='clock-probe': json_print(c.clock_probe(a.mhz,a.loops))
        elif a.command in ('stats','gpio','flash-info','reboot'): print(c.request(a.command.replace('-','_')).hex())
        elif a.command=='read': print(c.read_memory(a.address,a.size).hex(' '))
        elif a.command=='write': print(c.request('write',u32(a.address)+bytes.fromhex(a.hex)).hex())
        elif a.command=='analog': print(c.request('analog_write',u32(a.address)+bytes.fromhex(a.write_hex)).hex() if a.write_hex else c.request('analog_read',u32(a.address,a.size)).hex(' '))
        elif a.command in ('bench','clock','delay','random','power'): print(c.request(a.command,u32(a.value)).hex())
        elif a.command=='timer': print(words(c.request('timer',u32(a.index,a.us))))
        elif a.command=='pwm': print(words(c.request('pwm',u32(a.channel,a.clock,a.period,a.duty))))
        elif a.command=='adc': print(words(c.request('adc',u32(a.channel=='temperature'))))
        elif a.command=='aes':
            key=bytes.fromhex(a.key);data=bytes.fromhex(a.hex)
            if len(key)!=16 or not data or len(data)%16: raise ValueError('AES requires a 16-byte key and complete 16-byte blocks')
            if not a.dma and len(data)!=16: raise ValueError('ECB command takes one 16-byte block; use --dma for multiple blocks')
            if a.dma and len(data)>128:
                if len(data)>2032: raise ValueError('DMA payload limit is 2032 bytes; each 2048-byte buffer includes its length header and alignment')
                for offset in range(0,len(data),240): c.request('write',u32(0x846000+offset)+data[offset:offset+240])
                crc,_=words(c.request('aes_dma_arena',u32(a.decrypt,len(data))+key));result=c.read_memory(0x846800,len(data))
                if zlib.crc32(result)!=crc: raise RuntimeError('AES DMA readback CRC mismatch')
                print(result.hex())
            else: print(c.request('aes_dma' if a.dma else 'aes',u32(a.decrypt)+key+data).hex())
        elif a.command=='rf-config': print(c.configure_rf(a.phy,a.mhz,a.power,a.access,not a.no_filter))
        elif a.command=='scan':
            data=c.request('rf_rssi',u32(a.start,a.step,a.end,a.samples,a.dwell))
            for i,mhz in enumerate(range(a.start,a.end+1,a.step)): print(mhz,data[2*i]-110,data[2*i+1]-110)
        elif a.command=='rf-rx': print(c.request('rf_rx',u32(a.us)).hex())
        elif a.command=='rf-tx':
            data=bytes.fromhex(a.hex)
            if not a.raw: data=u32(len(data)+1)+bytes([len(data)])+data
            print(c.request('rf_tx',data).hex())
        elif a.command=='rf-tone': print(c.request('rf_tone',u32(a.us)).hex())
        elif a.command=='rf-stop': c.request('rf_stop')
        elif a.command=='watchdog': c.request('watchdog',u32(a.ms,int(a.trigger)))
        elif a.command=='run':
            from runtime import Program
            result=Program(c,REPO/'build/standalone-plugin').load().call(a.arg,bytes.fromhex(a.data_hex));result['data']=result['data'].hex();json_print(result)
        elif a.command in ('flash','restore'):
            data=a.file.read_bytes()
            if a.command=='restore':
                meta=json.loads(Path(str(a.file)+'.json').read_text())
                if len(data)!=0x20000 or meta.get('sha256')!=hashlib.sha256(data).hexdigest() or meta.get('target')!='dongle': raise ValueError('Backup metadata mismatch')
                if c.read_flash(0,0x6000)!=data[:0x6000] or c.read_flash(0x1e000,0x40)!=data[0x1e000:0x1e040]: raise ValueError('Backup belongs to a different receiver')
                data=data[0x6000:0x10000]
            update(c,data,a.write)
        elif a.command=='backup':
            if a.file.exists() or Path(str(a.file)+'.json').exists(): raise FileExistsError(a.file)
            data=c.read_flash(0,0x20000)
            if c.read_flash(0,0x20000)!=data: raise RuntimeError('Backup reads differ')
            a.file.parent.mkdir(parents=True,exist_ok=True)
            with a.file.open('xb') as f:f.write(data)
            a.file.chmod(0o600);Path(str(a.file)+'.json').write_text(json.dumps({'target':'dongle','size':len(data),'sha256':hashlib.sha256(data).hexdigest()},indent=2)+'\n')
        elif a.command=='rpc': print(c.request(a.op,bytes.fromhex(a.hex)).hex())
        elif a.command=='stress':
            end=time.monotonic()+a.seconds;count=0;latencies=[];payload=bytes(range(256))
            while time.monotonic()<end:
                start=time.monotonic()
                if c.request('ping',payload)!=payload: raise RuntimeError('Stress echo mismatch')
                latencies.append(time.monotonic()-start);count+=1
            result={'exchanges':count,'payload_bytes':count*512,'median_ms':statistics.median(latencies)*1000,'max_ms':max(latencies)*1000,'stats':words(c.request('stats'))}
            a.report.parent.mkdir(parents=True,exist_ok=True);a.report.write_text(json.dumps(result,indent=2)+'\n');json_print(result)
    return 0

if __name__=='__main__': sys.exit(main())
