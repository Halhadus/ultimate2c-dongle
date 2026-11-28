import contextlib,io,sys,tempfile
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT));import lab
from host.client import u32

class Receiver:
    active=0;chip=0x5563fa00;marker=b'U2CLAB1\0';seen=[]
    def __init__(self,*args):self.seen=[]
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def info(self):raise AssertionError('INFO called on update CLI path')
    def request(self,op,data=b''):
        self.seen.append(op)
        if op=='stats':return u32(0,0,0,0,0,0,0,self.active)
        if op=='read':assert data==u32(0x80007c,4);return u32(self.chip)
        if op=='flash_info':return u32(0x1160c8,0x1c,0,0,0,0)
        if op=='native_info':return u32(0x6000,0x846000,4096,0)
        raise AssertionError('Unexpected/mutating operation: '+op)
    def read_flash(self,address,size):assert (address,size)==(0xff00,8);return self.marker

with tempfile.TemporaryDirectory() as directory:
    bank=Path(directory)/'bank.bin';bank.write_bytes((ROOT.parent/'build/standalone/application.bin').read_bytes())
    with patch.object(lab,'Client',Receiver),patch.object(sys,'argv',['lab.py','flash',str(bank)]),contextlib.redirect_stdout(io.StringIO()):assert lab.main()==0
    receiver=Receiver()
    with contextlib.redirect_stdout(io.StringIO()):assert lab.identify_for_update(receiver)['arena']==0x846000
    assert receiver.chunk==32 and receiver.gap==0.003 and receiver.seen==['stats','read','flash_info','native_info']
    for field,value in (('active',1),('chip',0),('marker',b'wrong!!!')):
        receiver=Receiver();setattr(receiver,field,value)
        try:
            with contextlib.redirect_stdout(io.StringIO()):lab.identify_for_update(receiver)
        except (ValueError,RuntimeError):pass
        else:raise AssertionError('Invalid receiver accepted: '+field)
        assert not any(op in receiver.seen for op in ('write','native_load','native_call','update_begin'))
print('PASS: flash CLI never calls INFO, short-reply identification, active update/identity/marker rejection before writes')
