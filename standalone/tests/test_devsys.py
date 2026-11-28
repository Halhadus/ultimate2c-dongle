import json,struct,sys,tempfile
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import devsys

def make_client(*args,**kwargs):kwargs.setdefault('read_delay',0);return devsys.DebugUSB(*args,**kwargs)

class Device:
    bus=3;address=65
    def __init__(self):
        self.calls=[];self.memory=bytearray(0x100000);self.memory[0x7c:0x80]=struct.pack('<I',0x5563fa00);self.memory[0x64]=255;self.analog={a:a for a in range(256)};self.analog[0x3a]=0xa0;self.selected=0;self.data=0;self.busy=0;self.active=True;self.short=False;self.fail_analog=False;self.extension=False;self.fail_core=None
        resident=(devsys.BUILD/'sdk-image.bin').read_bytes();self.memory[0x40000:0x40000+len(resident)]=resident
        program=(devsys.BUILD/'programs/power_reset/plugin.bin').read_bytes();self.memory[0x46000:0x46000+len(program)]=program
    def ctrl_transfer(self,kind,request,value,index,payload,timeout):
        self.calls.append((kind,request,value,index,payload));assert index==0 and timeout>0
        if (kind,request)==(0xc1,0xa0):assert (value,payload)==(0,9);self.extension=True;return b'\0'
        if kind==0xc1:
            assert self.extension and 0x80<=request<=0x8f and 8<payload<=12;self.extension=False
            address=((request&15)<<16)|devsys.swap16(value);count=payload-8
            if address==self.fail_core:raise OSError('core read failed')
            if address==0xb8 and count==1:return bytes([self.selected])
            if address==0xba and count==1:
                status=bool(self.busy);self.busy=max(0,self.busy-1);return bytes([status])
            if address==0xb9 and count==1:
                if self.fail_analog:raise OSError('analog transport failure')
                return bytes([self.data])
            data=bytes(self.memory[address:address+count]);return data[:-1] if self.short else data
        assert (kind,request)==(0x41,2) and value in (0xb8,0xba)
        assert isinstance(payload,bytes) and len(payload)==9 and payload[:3]==bytes([0x80,0,value]) and payload[3:]==bytes([payload[-1]])*6
        data=payload[-1]
        if value==0xb8:self.selected=data
        else:
            assert data in (0,0x40)
            if data==0x40:self.busy=1;self.data=self.analog[self.selected]
            else:self.busy=0
        return 9
    def is_kernel_driver_active(self,index):assert index==0;return self.active
    def detach_kernel_driver(self,index):assert index==0;self.active=False
    def attach_kernel_driver(self,index):assert index==0;self.active=True

class Utility:
    def __init__(self,fail=False):self.calls=[];self.fail=fail
    def claim_interface(self,device,index):
        self.calls.append('claim')
        if self.fail:raise RuntimeError('claim failed')
    def release_interface(self,device,index):self.calls.append('release')
    def dispose_resources(self,device):self.calls.append('dispose')

device=Device();client=make_client(device);assert client.read(0,0)==b'' and not device.calls
assert client.verify()==0x5563fa00
assert device.calls[:2]==[(0xc1,0xa0,0,0,9),(0xc1,0x80,0x7c00,0,12)]
client.read(0x4fffe,6);assert [c[1:3] for c in device.calls[-4:]]==[(0xa0,0),(0x84,0xfeff),(0xa0,0),(0x85,0)]
before=dict(device.analog);assert client.analog_read(0x3a)==0xa0 and device.analog==before and device.selected==0 and device.busy==0
for address,value in ((0xb9,1),(0x6f,0x20),(0xba,0x60),(0xb8,256)):
    count=len(device.calls)
    try:client._controller_write(address,value)
    except ValueError:pass
    else:raise AssertionError('Forbidden memory/analog-data write accepted')
    assert len(device.calls)==count
bad=Device();bad.memory[0x7c]=1;unverified=make_client(bad)
try:unverified.verify()
except RuntimeError:pass
else:raise AssertionError('Wrong chip accepted')
try:unverified._controller_write(0xb8,0x3a)
except RuntimeError:pass
else:raise AssertionError('Write before chip verification accepted')
assert all(c[0]==0xc1 for c in bad.calls)
short=Device();short.short=True
try:make_client(short).verify()
except RuntimeError as error:assert 'expected 4 bytes, received 3' in str(error)
else:raise AssertionError('Truncated data accepted')
with tempfile.TemporaryDirectory() as directory:
    path=Path(directory)/'capture.json';device=Device()
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path)
    assert report['status']=='captured' and report['sram']['stable'] and report['wake_trace']['phase']=='armed'
    assert report['sram']['comparison']['resident']['changed_outside_wake_entry']==0 and report['sram']['comparison']['program']['changed_bytes']==0
    assert len(Path(report['sram']['path']).read_bytes())==32768 and json.loads(path.read_text())==report and device.active
    device=Device();device.fail_analog=True;path=Path(directory)/'partial.json'
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path)
    assert report['status']=='failed' and 'analog transport failure' in report['error'] and Path(report['sram']['path']).is_file() and json.loads(path.read_text())==report
    assert device.active and device.selected==0 and device.busy==0
    device=Device();device.memory[0x64]=2;path=Path(directory)/'clock-disabled.json'
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path)
    assert report['status']=='failed' and not report['analog_clock_enabled'] and 'clock is disabled' in report['error'] and Path(report['sram']['path']).is_file()
    assert all(c[0]==0xc1 for c in device.calls)
    device=Device();device.fail_core=0x60;path=Path(directory)/'core-failure.json'
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path)
    assert report['status']=='partial' and '0x60' in report['core_errors'] and '0x60, 4 bytes after 1 attempt(s)' in report['core_errors']['0x60'] and report['sram']['stable'] and report['wake_trace']['phase']=='armed'
    device=Device();device.fail_core=0x40104;path=Path(directory)/'sram-interrupted.json'
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path)
    assert report['status']=='failed' and '0x40104, 4 bytes after 1 attempt(s)' in report['error'] and report['sram']['partial'] and report['sram']['bytes']==260
    assert len(Path(report['sram']['path']).read_bytes())==260
device=Device();utility=Utility(True)
try:
    with make_client(device,utility=utility):raise AssertionError('Failed claim accepted')
except RuntimeError:pass
assert device.active and utility.calls==['claim','dispose']
device=Device();utility=Utility()
with make_client(device,utility=utility,keep_detached=True):pass
assert not device.active and utility.calls==['claim','release','dispose']

class ProbeDevice(Device):
    def ctrl_transfer(self,kind,request,value,index,payload,timeout):
        self.calls.append((kind,request,value,index,payload));assert kind&0x80 and index==0
        if kind in (0x80,0x81):return bytes(payload)
        if request==0xa0:raise OSError(5,'select failed')
        if request==0x80:raise OSError(5,'extended read failed')
        assert request==2 and value==0x7c and payload in (12,14)
        return struct.pack('<I',0x5563fa00) if payload==12 else bytes(4)

with tempfile.TemporaryDirectory() as directory:
    class ExtendedProbe(Device):
        def ctrl_transfer(self,kind,request,value,index,payload,timeout):
            if kind in (0x80,0x81):self.calls.append((kind,request,value,index,payload));return bytes(payload)
            if request==2:raise OSError(5,'legacy unavailable')
            return super().ctrl_transfer(kind,request,value,index,payload,timeout)
    device=ExtendedProbe();path=Path(directory)/'extended.json'
    with make_client(device,utility=Utility()) as client:report=devsys.diagnose(client,path)
    assert report['identity_verified'] and report['identity'][0]['repeat_match'] and not report['identity'][1]['chip_match']
    assert next(r for r in report['transfers'] if r['label']=='bdt-extended.sram')['data_hex']==device.memory[0x40000:0x40004].hex()
    assert json.loads(path.read_text())==report and all(c[0]&0x80 for c in device.calls)
    device=ProbeDevice();path=Path(directory)/'diagnose.json'
    with make_client(device,utility=Utility(),keep_detached=True) as client:report=devsys.diagnose(client,path)
    assert report['status']=='diagnosed' and report['identity_verified'] and report['driver_was_active'] and not device.active
    assert [r['format'] for r in report['identity'] if r['repeat_match']]==['bdt-legacy']
    errors=[r for r in report['transfers'] if 'error' in r]
    assert len(errors)==2 and errors[0]['label']=='bdt-extended.1.select' and errors[0]['errno']==5 and errors[1]['label']=='bdt-direct.1.chip'
    assert json.loads(path.read_text())==report and all(c[0]&0x80 for c in device.calls)
    try:devsys.diagnose(client,path)
    except FileExistsError:pass
    else:raise AssertionError('Existing diagnostic report overwritten')
    class NoIdentity(ProbeDevice):
        def ctrl_transfer(self,*args,**kwargs):
            data=super().ctrl_transfer(*args,**kwargs);return bytes(len(data))
    device=NoIdentity();path=Path(directory)/'no-identity.json'
    with make_client(device,utility=Utility()) as client:report=devsys.diagnose(client,path)
    assert not report['identity_verified'] and device.active and json.loads(path.read_text())==report
device=Device();device.fail_core=0x7c
try:make_client(device).verify()
except RuntimeError as error:assert 'memory read: bmRequestType=0xc1, bRequest=0x80, wValue=0x7c00' in str(error)
else:raise AssertionError('Failed memory read accepted')
class FlakyDevice(Device):
    def __init__(self,stage='read',failures=1,errno=5):super().__init__();self.stage=stage;self.failures=failures;self.errno=errno
    def ctrl_transfer(self,kind,request,value,index,payload,timeout):
        if self.failures and kind==0xc1 and (request==0xa0 if self.stage=='select' else request==0x80):
            self.failures-=1;self.calls.append((kind,request,value,index,payload));self.extension=False;raise OSError(self.errno,'injected transfer failure')
        return super().ctrl_transfer(kind,request,value,index,payload,timeout)

for stage in ('select','read'):
    device=FlakyDevice(stage);client=make_client(device,read_delay=0.001)
    with patch('devsys.time.sleep') as sleep:assert client.verify()==0x5563fa00
    assert client.read_stats['retry_attempts']==1 and client.read_stats['errors']==1 and sleep.call_count>=4
    assert device.calls[-2:]==[(0xc1,0xa0,0,0,9),(0xc1,0x80,0x7c00,0,12)]
device=FlakyDevice(failures=10);client=make_client(device,read_attempts=3)
with patch('devsys.time.sleep'):
    try:client.verify()
    except RuntimeError as error:assert 'after 3 attempt(s)' in str(error)
    else:raise AssertionError('Persistent I/O failure accepted')
assert client.read_stats['errors']==3 and client.read_stats['retry_attempts']==2
for errno in (13,19):
    device=FlakyDevice(errno=errno);client=make_client(device)
    try:client.verify()
    except RuntimeError:pass
    else:raise AssertionError('Permission/disconnect/stall error accepted')
    assert client.read_stats['errors']==1 and client.read_stats['retry_attempts']==0
for stage in ('select','read'):
    device=FlakyDevice(stage,errno=32);client=make_client(device)
    with patch('devsys.time.sleep'):assert client.verify()==0x5563fa00
    assert client.verified and client.read_stats['errors']==1 and client.read_stats['retry_attempts']==1 and all(c[0]==0xc1 for c in device.calls)
device=FlakyDevice('select',failures=20,errno=32);client=make_client(device,read_attempts=8)
with patch('devsys.time.sleep'):
    try:client.verify()
    except RuntimeError as error:assert 'after 8 attempt(s)' in str(error)
    else:raise AssertionError('Persistent pre-verification PIPE accepted')
assert not client.verified and client.read_stats['errors']==8 and client.read_stats['retry_attempts']==7 and len(device.calls)==8
assert all(c[0]==0xc1 for c in device.calls)
with tempfile.TemporaryDirectory() as directory:
    device=Device();device.fail_core=0x40004;path=Path(directory)/'first-word.json'
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path,memory_only=True)
    assert report['status']=='failed' and report['sram']['bytes']==4 and report['sram']['partial']
    assert Path(report['sram']['path']).read_bytes()==device.memory[0x40000:0x40004]
    assert report['focus']['wake-result']['complete'] and report['focus']['reset-entry']['complete'] and not report['focus']['header']['complete']
    assert all(c[0]==0xc1 for c in device.calls) and json.loads(path.read_text())==report
    device=Device();path=Path(directory)/'memory-only.json'
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path,memory_only=True)
    assert report['status']=='captured' and report['memory_only'] and report['sram']['stable'] and 'analog' not in report and all(c[0]==0xc1 for c in device.calls)
    assert Path(report['sram_repeat']['path']).read_bytes()==Path(report['sram']['path']).read_bytes()
    class RepeatFailure(Device):
        def __init__(self):super().__init__();self.ram_starts=0
        def ctrl_transfer(self,kind,request,value,index,payload,timeout):
            if kind==0xc1 and request==0x84 and value==0:self.ram_starts+=1
            if self.ram_starts==3 and kind==0xc1 and request==0x84 and value==0x400:self.fail_core=0x40004
            return super().ctrl_transfer(kind,request,value,index,payload,timeout)
    device=RepeatFailure();path=Path(directory)/'repeat-partial.json'
    with make_client(device,utility=Utility()) as client:report=devsys.capture(client,path,memory_only=True)
    assert report['status']=='failed' and report['sram']['bytes']==32768 and report['sram_repeat']['bytes']==4 and report['sram_repeat']['partial']
    symbols=devsys.elf_symbols(devsys.BUILD/'sdk-image.elf');device=Device();pc=symbols['cpu_wakeup_init'][0]+4;device.memory[0x6bc:0x6c0]=struct.pack('<I',pc);path=Path(directory)/'wake-state.json'
    with make_client(device,utility=Utility()) as client,patch('devsys.time.sleep'):report=devsys.capture(client,path,wake_state=True)
    assert report['status']=='captured' and report['memory_only'] and report['wake_state'] and 'sram' not in report and 'analog' not in report
    assert len(report['pc_samples'])==8 and all(s['pc']['symbol']=='cpu_wakeup_init' and s['pc']['offset']==4 for s in report['pc_samples'])
    assert report['svc_stack']['complete'] and len(bytes.fromhex(report['svc_stack']['data_hex']))==256 and 'pmParam' in report['sdk_state']
    assert all(c[0]==0xc1 for c in device.calls) and json.loads(path.read_text())==report
    device=Device();device.fail_core=0x6bc;path=Path(directory)/'pc-failure.json'
    with make_client(device,utility=Utility()) as client,patch('devsys.time.sleep'):report=devsys.capture(client,path,wake_state=True)
    assert report['status']=='partial' and len(report['pc_samples'])==8 and all('error' in s['pc'] for s in report['pc_samples']) and report['svc_stack']['complete']
print('PASS: DevSys reads/retries, per-word dumps, wake evidence, live PC/symbol capture, independent failures and driver lifecycle')
