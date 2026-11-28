import sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'host'))
from client import Client,DeviceError,u32,words

class Peer(Client):
    def __init__(self,drop=False,stale=False,reboot=False,reject=False):
        self.abi=5;self.chunk=256;self.gap=0;self.info_retries=0;self.timeout=4;self.requested_port=None
        self.generation=7;self.state=2;self.result=[0]*8;self.drop=drop;self.stale=stale;self.reboot=reboot;self.reject=reject;self.calls=[];self.reconnects=0
    def request(self,op,data=b''):
        self.calls.append(op)
        if op=='clock_result':return u32(self.generation,self.state,*self.result)
        assert op=='clock_probe';mhz,n=words(data)
        if self.reject:raise DeviceError(op,-2,b'')
        self.result=[mhz*1000000,400000,100000,1707857622,0x4c,24000000,0x42,n]
        if not self.stale:self.generation+=1
        if self.reboot:self.generation=0;self.state=0;self.result=[0]*8
        if self.drop:raise TimeoutError('clock reply lost')
        return u32(*self.result)
    def reconnect(self):self.reconnects+=1

for drop in (False,True):
    client=Peer(drop=drop);result=client.clock_probe(4)
    assert result['reply_recovered']==drop and result['generation']==8 and result['result'][0]==4000000
    assert client.calls.count('clock_probe')==1 and client.timeout==4 and client.reconnects==int(drop)
for mode in ('stale','reboot','reject'):
    client=Peer(drop=True,**{mode:True})
    try:client.clock_probe(4)
    except (RuntimeError,DeviceError):pass
    else:raise AssertionError('Unverified result accepted: '+mode)
    assert client.calls.count('clock_probe')==1 and client.timeout==4
    if mode=='reject':assert client.reconnects==0
client=Client.__new__(Client);client.fd=-1;client.requested_port=None;client.timeout=0.6;client.abi=5;client.chunk=256;client.gap=0;client.info_retries=2
with patch.object(Client,'__init__',side_effect=RuntimeError('port absent')):
    try:client.reconnect()
    except RuntimeError:pass
assert (client.abi,client.chunk,client.gap,client.info_retries)==(5,256,0,2)
print('PASS: retained clock recovery, generation freshness, reboot/stale rejection, timeout restoration and no repeated clock command')
