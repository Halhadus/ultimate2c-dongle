#!/usr/bin/env python3
import argparse,contextlib,hashlib,json,sys,time
from pathlib import Path
from types import SimpleNamespace

ROOT=Path(__file__).resolve().parent;REPO=ROOT.parent
sys.path.insert(0,str(ROOT/'host'))
from client import Client,DeviceError,TRANSPORT_ERRORS,u32,words,PHY_NAMES
from runtime import Program,Instrument
from crypto import HardwareCrypto,P256_G,P256_N,P256_P
from build import build,SDK,TC

PROGRAMS={name:(name+'.c',()) for name in ('services','trng','pke_math','decoders','io','audio','power','power_reset','power_status','adc_input','x25519','smartcard','rf_sdk','waveform','oscillators','dma_uart','rf_iq')}
for name,op in (('ecc_mul',0),('ecdh',1),('ecc_add',2),('ecc_verify',3)): PROGRAMS[name]=('ecc.c',(f'ECC_OPERATION={op}',))
for name,op in (('spi',0),('i2c',1),('uart',2),('uart_loopback',10),('spi_loopback',11),('i2c_read',12)): PROGRAMS[name]=('serial.c',(f'SERIAL_OPERATION={op}',))
for name,op in (('i2s_input',0),('i2s_output',1)):PROGRAMS[name]=('i2s.c',(f'I2S_TX={op}',))
OUTPUT=REPO/'build/standalone/programs'
EXTERNAL={
    'mdec.frame':('decoders',2,'Manchester source on a bonded MDEC input; args: selector, unused, timeout_us'),
    'qdec.steps':('decoders',3,'Quadrature source; args: channel-A selector, channel-B selector, duration_us'),
    'gpio.levels':('io',10,'Selected GPIO connected to measurement fixture; args: SDK pin, dwell_us'),
    'comparator.voltage':('io',11,'Known input voltage on a comparator channel; args: channel'),
    'ir.capture':('io',12,'Known pulse source; args: SDK pin, duration_us'),
    'uart.loopback':('uart_loopback',10,'Wired TX/RX loopback; args: TX pin, RX pin, baud, timeout_us; payload appended'),
    'spi.loopback':('spi_loopback',11,'Wired MOSI/MISO; args: SCLK, CS, SDO, SDI SDK pins; payload appended'),
    'i2c.read':('i2c_read',12,'Known I2C slave; args: SDA, SCL, wire-format ID, byte address, byte count'),
    'adc.voltage':('adc_input',0,'Known input voltage; args: SDK ADC GPIO pin'),
    'audio.amic':('audio',10,'Microphone/input source; args: sample-rate enum, duration_us'),
    'audio.dmic':('audio',11,'Digital microphone and bonded pins; args: sample-rate enum, duration_us'),
    'audio.sdm':('audio',12,'Output measurement fixture; args: sample-rate enum, duration_us, SDM pin-group enum'),
    'smartcard.atr':('smartcard',10,'Compatible card and level/power interface; args: RST GPIO, VCC-control GPIO, TRX enum'),
    'rf.iq':('rf_iq',0,'Known CTE transmitter; args: frequency_MHz, access_code, timeout_us; single-antenna IQ capture'),
    'audio.i2s-input':('i2s_input',10,'I2S source on SDK PD2/PD3/PD7 routing; args: duration_us; package dependent'),
    'audio.i2s-output':('i2s_output',10,'I2S output instrument on SDK PD2/PD4/PD7 routing; args: duration_us; package dependent'),
}
for phy in PHY_NAMES:EXTERNAL['rf.peer.'+phy]=(None,0,'Known matching transmitter; phy, mhz, access, timeout_us, offset and expect_hex')

def build_programs():
    result={}
    for name,(source,defines) in PROGRAMS.items():
        image=build(OUTPUT/name,ROOT/'programs'/source,quiet=True,defines=defines)
        result[name]=json.loads((OUTPUT/name/'manifest.json').read_text());print(f'{name}: {len(image)} bytes',flush=True)
    import subprocess,re
    base=SDK/'chip/B87/drivers';headers={}
    for path in sorted(base.rglob('*.h')):
        # An index into the pinned public headers; declarations and inline functions keep their SDK signatures.
        text=path.read_text(errors='replace');text=re.sub(r'/\*.*?\*/|//[^\n]*','',text,flags=re.S)
        headers[str(path.relative_to(base))]=sorted(set(re.findall(r'\b([A-Za-z_]\w*)\s*\([^;{}]*\)\s*(?:;|\{)',text)) - {'if','for','while','switch','sizeof'})
    raw=subprocess.check_output([str(TC/'tc32-elf-nm'),'-g','--defined-only',str(base/'lib/libdriver.a'),str(REPO/'build/standalone-sdk/libsource.a')],text=True)
    symbols=sorted(set(line.split()[-1] for line in raw.splitlines() if len(line.split())==3 and line.split()[1].upper() in ('T','D','B','R')))
    index={'sdk_commit':'19fbf0cd289e558a4c299734380746e91ebdcd3f','headers':headers,'linkable_symbols':symbols,'programs':result}
    OUTPUT.mkdir(parents=True,exist_ok=True);(OUTPUT/'index.json').write_text(json.dumps(index,indent=2)+'\n');return index

def checked(result):
    if result['return']: raise RuntimeError(f'Native status {result["return"]:#010x}; data {result["data"].hex()}')
    return result['data']

def exact(actual,expected):
    if actual!=expected: raise AssertionError(f'{actual!r} != {expected!r}')

def suspend_result(data):
    if len(data)!=8:raise AssertionError(f'Suspend result length {len(data)}; expected 8 bytes; data={data.hex()}')
    status,ticks=words(data)
    return {'status':status,'status_hex':hex(status),'timer_wakeup':bool(status&2),'entered_suspend':bool(status&(1<<30)),'gpio_error':bool(status&256),'elapsed_ticks':ticks,'elapsed_ms':ticks/16000}

def check_suspend(data):
    result=suspend_result(data)
    if not result['timer_wakeup']:raise AssertionError(f'Suspend timer-wakeup bit missing; status={result["status_hex"]}, elapsed_ticks={result["elapsed_ticks"]}')
    if not 100000<=result['elapsed_ticks']<=1600000:raise AssertionError(f'Suspend elapsed_ticks={result["elapsed_ticks"]} outside 100000..1600000; status={result["status_hex"]}')

def check_fixture(data,spec):
    if 'expect_hex' not in spec and not spec.get('expect_words'):raise ValueError('External cases require expect_hex or expect_words from the fixture')
    if 'expect_hex' in spec:exact(data,bytes.fromhex(spec['expect_hex']))
    for i,expected in enumerate(spec.get('expect_words',[])):
        if len(data)<4*i+4:raise AssertionError('Fixture word is missing from the result')
        value=int.from_bytes(data[4*i:4*i+4],'little',signed=isinstance(expected,dict) and expected.get('signed',False))
        if isinstance(expected,dict):exact(expected['min']<=value<=expected['max'],True)
        else:exact(value,expected)

def cases():
    result=[]
    def add(name,program,arg=0,data=b'',check=None,assessment='functional'):
        result.append({'name':name,'program':program,'arg':arg,'data':data,'check':check,'assessment':assessment})
    add('runtime.api','services',check=lambda d:exact(words(d),[2,52,24000000,0xcbf43926]))
    for index in range(3): add(f'irq.timer{index}','services',2,u32(index),lambda d:exact(5<=words(d)[0]<=20,True))
    add('trng.hardware','trng',data=u32(224,100000),assessment='Hardware RBG output, not a statistical entropy certification')
    add('uart.dma-tx','dma_uart',check=lambda d:exact(words(d)[0],1),assessment='DMA TX-complete without pin mux; external waveform unverified')
    for op,name in enumerate(('pwm.frame','pwm.dma','ir.timeout')): add(name,'waveform',op,check=lambda d:exact(words(d)[0]!=0,True),assessment='Internal peripheral completion flag; pins are not configured')
    for op,name in enumerate(('rc.32k','rc.24m','rc.48m')): add(name,'oscillators',op,check=lambda d:exact(words(d)[1],0x42),assessment='SDK oscillator calibration and clock restoration; accuracy unmeasured')
    for name,program,arg in [('qdec.registers','decoders',0),('mdec.registers','decoders',1),('pwm.channels-modes','io',0),('ir.registers','io',1),('comparator.registers','io',2),('dfifo.address','io',3),('spi.registers','spi',0),('i2c.registers','i2c',1),('audio.clock','audio',0),('smartcard.clock','smartcard',0)]:
        add(name,program,arg,check=lambda d:exact(words(d),[0]),assessment='Configuration/readback; external signal path unverified')
    add('uart.baud','uart',2,check=lambda d:exact(words(d)[0]!=0,True),assessment='Baud generator configuration; external signal path unverified')
    add('audio.i2s-clock','i2s_input',check=lambda d:exact(words(d),[0]),assessment='I2S clock configuration; package pins unverified')
    add('power.32k','power',0,check=lambda d:exact(100<=words(d)[0]<=1000,True))
    for timer in range(3): add(f'power.stall{timer}','power',timer+1,u32(1000),lambda d:exact(12000<=words(d)[0]<=50000,True))
    add('power.suspend','power',10,u32(10000),check_suspend,assessment='Timed suspend/wakeup; power consumption unmeasured')
    for op in range(4):
        for index,(a,b) in enumerate(((2,3),(P256_N-1,1),(0x123456789abcdef,0xfedcba987654321))):
            expected=((a+b)%P256_N,(a-b)%P256_N,(a*b)%P256_N,pow(a,-1,P256_N))[op]
            add(f'pke.{("add","sub","mul","inv")[op]}.{index}','pke_math',op,b''.join(v.to_bytes(32,'little') for v in (P256_N,a,b)),lambda d,e=expected:exact(int.from_bytes(d,'little'),e))
    gx,gy=P256_G;lam=(3*gx*gx-3)*pow(2*gy,-1,P256_P)%P256_P;x=(lam*lam-2*gx)%P256_P;y=(lam*(gx-x)-gy)%P256_P;twice=(x,y)
    add('ecc.p256-mul','ecc_mul',data=b''.join(v.to_bytes(32,'little') for v in (2,gx,gy)),check=lambda d:exact(d,b''.join(v.to_bytes(32,'little') for v in twice)))
    slope=(y-gy)*pow(x-gx,-1,P256_P)%P256_P;x3=(slope*slope-gx-x)%P256_P;y3=(slope*(gx-x3)-gy)%P256_P
    add('ecc.p256-add','ecc_add',data=b''.join(v.to_bytes(32,'little') for v in (gx,gy,x,y)),check=lambda d:exact(d,b''.join(v.to_bytes(32,'little') for v in (x3,y3))))
    add('ecc.p256-verify','ecc_verify',data=b''.join(v.to_bytes(32,'little') for v in P256_G),check=lambda d:exact(d,b''))
    add('ecdh.p256','ecdh',data=(1).to_bytes(32,'big')+b''.join(v.to_bytes(32,'big') for v in twice),check=lambda d:exact(d,x.to_bytes(32,'big')))
    private=bytes.fromhex('77076d0a7318a57d3c16c17251b26645df4c2f87ebc0992ab177fba51db92c2a')
    public=bytes.fromhex('8520f0098930a754748b7ddcb43ef75a0dbf3a0d26381af4eba4a98eaa9b4e6a')
    peer=bytes.fromhex('de9edb7d7b7dc1b4d35b61c2ece435373f8343c85b78674dadfc7e146f882b4f')
    shared=bytes.fromhex('4a5d9d5ba4ce2de1728e3bf480350f25e07e21c947d19e3376f09b3c1e161742')
    add('x25519.public','x25519',data=private,check=lambda d:exact(d,public))
    add('x25519.shared','x25519',1,private+peer,lambda d:exact(d,shared))
    add('rf.access-conversion','rf_sdk',data=u32(0x1234),check=lambda d:exact(words(d)[1],0x1234),assessment='Access-code conversion only')
    return result

def run(args):
    reset={'reset.watchdog','reset.software','power.deep','power.retention32k','power.retention-entry'}
    available={case['name'] for case in cases()}|{'ecdsa.p256'}|{'rf.rx-idle.'+phy for phy in PHY_NAMES}|reset|set(EXTERNAL)
    selected=set(args.case or ())
    if selected-available:raise ValueError('Unknown test case: '+', '.join(sorted(selected-available)))
    if selected&reset and not args.reset_tests:raise ValueError('Selected reset cases require --reset-tests')
    profile=json.loads(args.external.read_text()) if args.external else {}
    if not isinstance(profile,dict) or set(profile)-set(EXTERNAL):raise ValueError('External profile must be an object keyed by supported external case names')
    report={'firmware_interface':7,'results':[]};args.report.parent.mkdir(parents=True,exist_ok=True)
    def record(row,display=True):
        report['results'].append(row);args.report.write_text(json.dumps(report,indent=2)+'\n')
        if display:
            print(row['name'],row['status'],row.get('error',''),flush=True)
            if 'diagnostics' in row:print(json.dumps(row['diagnostics']),flush=True)
            if row['name']=='power.suspend' and row['status']=='fail':print(json.dumps(row,indent=2),flush=True)
    if not args.no_base:
        import lab
        base=args.report.with_name(args.report.stem+'-base.json')
        status=lab.selftest(SimpleNamespace(port=args.port,report=base,clocks=True,rf_modes=True,pke=True,flash=True,tx=True))
        if base.exists():
            for row in json.loads(base.read_text())['results']: row['suite']='resident';record(row,False)
        if status==130 or not base.exists() or json.loads(base.read_text()).get('stopped_at'): return status
    with Client(args.port,timeout=4) as client:
        info=client.info();report['device']=info
        if info['abi']<7: raise RuntimeError('Install firmware interface 7 before running the extended suite')
        expected_abi=info['abi']
        def ram_case(case):
            name=case['name']
            if args.case and name not in args.case:return None
            row={'name':name,'suite':'ram','assessment':case['assessment']};start=time.monotonic()
            try:
                program=Program(client,OUTPUT/case['program']).load()
                if name=='power.suspend':
                    row['before_native']=words(client.request('native_info'));row['before_stats']=words(client.request('stats'))
                try:
                    result=program.call(case['arg'],case['data'])
                    row['data_hex']=result['data'].hex()
                    if name=='ir.timeout' and len(result['data'])==28:
                        row['diagnostics']=dict(zip(('status','input_level','count_mode','counter','high_ticks','cycle_ticks','registers'),words(result['data'])))
                    data=checked(result)
                except DeviceError: raise
                except TRANSPORT_ERRORS as error:
                    if name!='power.suspend': raise
                    row['call_error']=f'{type(error).__name__}: {error}';client.wait_ready()
                    row['after_native']=words(client.request('native_info'));row['after_stats']=words(client.request('stats'))
                    if row['after_native'][3]!=row['before_native'][3]:raise RuntimeError('Suspend did not preserve the uploaded RAM program') from error
                    saved=checked(program.call(11));exact(words(saved[:4]),[1]);data=saved[4:];row['reply_recovered']=True
                row['data_hex']=data.hex()
                if name=='power.suspend':row['suspend']=suspend_result(data)
                if case['check']: case['check'](data)
                if name=='runtime.api':
                    exact(words(checked(program.call(1))),[1]);exact(words(checked(program.call(1))),[2])
                if name=='trng.hardware':
                    exact(words(data[:4]),[224]);distinct=len(set(words(data[12:])));exact(distinct>=16,True);row['distinct_words']=distinct
                row.update(status='pass',data_hex=data.hex())
            except KeyboardInterrupt: row['status']='interrupted';record(row);return 130
            except Exception as error:
                row.update(status='fail',error=f'{type(error).__name__}: {error}')
                try: client.wait_ready()
                except Exception as recovery: row['recovery_error']=str(recovery);report['stopped_at']=name;record(row);return 1
            row['seconds']=round(time.monotonic()-start,3);record(row)
            return None
        for case in cases():
            if case['name']=='power.suspend':continue
            status=ram_case(case)
            if status is not None:return status
        if not args.case or 'ecdsa.p256' in args.case:
            row={'name':'ecdsa.p256','suite':'ram','assessment':'Host composes PKE modular and ECC hardware operations across RAM programs'}
            try:
                crypto=HardwareCrypto(client,OUTPUT);digest=hashlib.sha256(b'abc').digest();signature=crypto.sign(digest,3,2)
                r=crypto.point(2)[0]%P256_N;s=(pow(2,-1,P256_N)*(int.from_bytes(digest,'big')+r*3))%P256_N
                exact(signature,r.to_bytes(32,'big')+s.to_bytes(32,'big'));public=crypto.point(3);exact(crypto.verify(digest,public,signature),True)
                bad=bytearray(signature);bad[-1]^=1;exact(crypto.verify(digest,public,bytes(bad)),False)
                row.update(status='pass',signature_hex=signature.hex())
            except Exception as error:
                row.update(status='fail',error=f'{type(error).__name__}: {error}')
                try:client.wait_ready()
                except Exception as recovery:row['recovery_error']=str(recovery);report['stopped_at']=row['name'];record(row);return 1
            record(row)
        for phy in PHY_NAMES:
            name='rf.rx-idle.'+phy
            if args.case and name not in args.case: continue
            row={'name':name,'suite':'resident','assessment':'Bounded RX and USB recovery; no matching packet is required'}
            try:
                client.configure_rf(phy);data=client.request('rf_rx',u32(1000));client.request('rf_stop')
                exact(len(data) in (16,256),True);row.update(status='pass',received=words(data[:4])[0],crc_valid=words(data[4:8])[0])
            except Exception as error:
                row.update(status='fail',error=f'{type(error).__name__}: {error}')
                try:client.wait_ready()
                except Exception as recovery:row['recovery_error']=str(recovery);report['stopped_at']=name;record(row);return 1
            record(row)
        status=ram_case(next(case for case in cases() if case['name']=='power.suspend'))
        if status is not None:return status
        if args.reset_tests:
            for name,operation,payload in (('reset.watchdog','watchdog',u32(100,1)),('reset.software','reboot',b'')):
                if args.case and name not in args.case:continue
                row={'name':name,'suite':'reset','assessment':'Requested reset followed by re-enumeration and loss of the uploaded program'}
                try:
                    Program(client,OUTPUT/'services').load()
                    try:client.request(operation,payload)
                    except DeviceError:raise
                    except TRANSPORT_ERRORS:pass
                    info=client.wait_ready(require_empty=True);exact(info['abi'],expected_abi)
                    row['status']='pass'
                except Exception as error:
                    row.update(status='fail',error=f'{type(error).__name__}: {error}')
                    try:client.wait_ready()
                    except Exception as recovery:row['recovery_error']=str(recovery);report['stopped_at']=name;record(row);return 1
                record(row)
            power_cases=[(20,'power.deep'),(21,'power.retention32k')]
            if args.case and 'power.retention-entry' in args.case:power_cases.insert(0,(22,'power.retention-entry'))
            for arg,label in power_cases:
                name=label
                if args.case and name not in args.case: continue
                row={'name':name,'suite':'reset','assessment':'Timer wakeup, analog marker and re-enumeration; retention additionally checks SRAM CRCs and seven upper-SRAM canaries'}
                if arg==22:row['suite']='diagnostic';row['assessment']='Wake-entry, CRC/canary capture and startup without entering sleep'
                original=None;original_trace=None
                try:
                    original=client.request('analog_read',u32(0x38,1));row['marker_before']=original.hex()
                    if arg!=20:original_trace=client.request('analog_read',u32(0x3a,1));row['trace_before']=original_trace.hex()
                    program=Program(client,OUTPUT/'power_reset').load()
                    try: program.call(arg,u32(10000))
                    except DeviceError:raise
                    except TRANSPORT_ERRORS: pass
                    else:raise RuntimeError('Sleep call returned instead of restarting the receiver')
                    info=client.wait_ready(require_empty=True)
                    exact(info['abi'],expected_abi);marker=client.request('analog_read',u32(0x38,1));row['marker_after']=marker.hex()
                    if arg!=20:
                        trace=client.request('analog_read',u32(0x3a,1))[0];stage=trace&0xf0
                        row['wake_trace']={'raw':trace,'stage':stage,'phase':{0x10:'low-entry',0x20:'C-handler',0x30:'CRC-recorded',0x40:'startup',0xa0:'armed'}.get(stage,'unknown')}
                    wake=words(checked(Program(client,OUTPUT/'power_status').load().call()));row['wakeup']=wake
                    if arg!=20:
                        saved=words(client.read_memory(0x8477c0,32));row['retention']=dict(zip(('magic','resident_crc_before','resident_crc_after','program_crc_before','program_crc_after','canary_errors','raw_wakeup','raw_retention'),saved))
                        if marker!=b'\xa5':raise RuntimeError(f'Receiver reset before retention validation; last wake phase: {row["wake_trace"]["phase"]}')
                        exact(stage,0x40);exact(saved[0],0x31525055);exact(saved[1],saved[2]);exact(saved[3],saved[4]);exact(saved[5],0)
                        if arg==21:exact(bool(saved[6]&2),True);exact(wake[1],1)
                    else:exact(bool(wake[0]&2),True)
                    exact(marker,b'\xa5');row['status']='pass'
                except Exception as error:
                    row.update(status='fail',error=f'{type(error).__name__}: {error}')
                    try:client.wait_ready()
                    except Exception as recovery:row['recovery_error']=str(recovery);report['stopped_at']=name
                finally:
                    if original is not None:
                        try:client.request('analog_write',u32(0x38)+original)
                        except Exception as error:row.update(status='fail',restore_error=str(error))
                    if original_trace is not None:
                        try:
                            value=client.request('analog_read',u32(0x3a,1))[0];client.request('analog_write',u32(0x3a)+bytes([(value&15)|(original_trace[0]&0xf0)]))
                        except Exception as error:row.update(status='fail',trace_restore_error=str(error))
                record(row)
                if report.get('stopped_at') or (arg==22 and row['status']!='pass'):return 1
        for name,(program,arg,requirement) in EXTERNAL.items():
            if args.case and name not in args.case: continue
            row={'name':name,'suite':'external','requires':requirement}
            if name not in profile: row['status']='skipped'
            else:
                spec=profile[name]
                try:
                    if 'expect_hex' not in spec and not spec.get('expect_words'):raise ValueError('External cases require expect_hex or expect_words from the fixture')
                    if name in ('audio.sdm','audio.i2s-output') and 'instrument' not in spec:raise ValueError('Audio output cases require an instrument capture')
                    data=u32(*spec.get('args',[]))+bytes.fromhex(spec.get('payload_hex',''))
                    if program is None:
                        expected=bytes.fromhex(spec['expect_hex']);offset=spec.get('offset',0)
                        if not expected or offset<0 or offset+len(expected)>240:raise ValueError('RF fixture needs a nonempty known packet slice within the 240-byte capture')
                        client.configure_rf(name.removeprefix('rf.peer.'),spec.get('mhz',2440),spec.get('power',-30),spec.get('access',0x8e89bed6))
                        frame=client.request('rf_rx',u32(spec.get('timeout_us',100000)));client.request('rf_stop');exact(words(frame[:8]),[1,1]);observed=frame[16+offset:16+offset+len(expected)]
                    else:
                        loaded=Program(client,OUTPUT/program).load()
                        with Instrument(spec['instrument']) if 'instrument' in spec else contextlib.nullcontext() as instrument:
                            observed=checked(loaded.call(arg,data))
                            if instrument:row['instrument_hex']=instrument.result()
                    check_fixture(observed,spec);row.update(status='pass',data_hex=observed.hex())
                except Exception as error: row.update(status='fail',error=f'{type(error).__name__}: {error}')
            record(row)
    passed=sum(r['status']=='pass' for r in report['results']);failed=sum(r['status'] in ('fail','blocked') for r in report['results']);skipped=sum(r['status']=='skipped' for r in report['results'])
    print(f'{passed} passed, {failed} failed, {skipped} skipped; report: {args.report}');return bool(failed)

def main():
    p=argparse.ArgumentParser();sub=p.add_subparsers(dest='command',required=True);sub.add_parser('build');sub.add_parser('list')
    test=sub.add_parser('test');test.add_argument('--port');test.add_argument('--report',type=Path,default=REPO/'build/standalone/runtime-hardware.json');test.add_argument('--no-base',action='store_true');test.add_argument('--external',type=Path);test.add_argument('--case',action='append');test.add_argument('--reset-tests',action='store_true')
    args=p.parse_args()
    if args.command=='build': build_programs();return 0
    if args.command=='list':
        for case in cases():print('internal',case['name'],case['assessment'])
        print('internal ecdsa.p256 PKE/ECC composition')
        for phy in PHY_NAMES:print('internal','rf.rx-idle.'+phy,'Bounded RX; peer packet not required')
        for name in ('reset.watchdog','reset.software','power.deep','power.retention32k'):print('reset',name,'Enabled by reset-tests')
        print('diagnostic power.retention-entry Runs the wake handler without entering sleep; selected explicitly with case')
        for name,(_,_,requirement) in EXTERNAL.items():print('external',name,requirement)
        return 0
    return run(args)

if __name__=='__main__':sys.exit(main())
