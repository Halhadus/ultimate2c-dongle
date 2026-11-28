from pathlib import Path
import ramloader as r
class Mock(r.Loader):
    def __init__(self): super().__init__(None); self.mem=bytearray(r.SIZE)
    def rpc(self,addr):
        op=addr>>24;i=((addr>>16)&255)*2
        if op==0xc1:self.mem[i:i+2]=(addr&65535).to_bytes(2,'little');return addr&65535
        if op==0xc3:return int.from_bytes(self.mem[i:i+2],'little')
        if op==0xc4:return r.SLOT
        if op==0xc5:
            if self.mem[1]==0xa0:return self.mem[0]
            return addr&65535
        raise AssertionError(hex(addr))
m=Mock();m.handshake();m.verify_execution();assert not m.loaded and m.selector==0xc5
r.compile_payload=lambda path: bytes.fromhex('00 00')
assert m.read_words('sram',4,8)==bytes.fromhex('04 00 00 00 08 00 00 00')
for args in [('reg',-4,4),('sram',0x7ffc,8),('sram',1,4),('reg',0,3)]:
    try:m.read_words(*args)
    except ValueError:pass
    else:raise AssertionError(args)
print('PASS: session execution verification, absolute selector, memory read loop and bounds')
