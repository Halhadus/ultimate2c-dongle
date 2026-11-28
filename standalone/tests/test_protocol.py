import ctypes, os, pty, struct, subprocess, sys, tempfile, termios, threading, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'host'))
from client import Client, encode, u32

with tempfile.TemporaryDirectory() as directory:
    library=Path(directory)/'protocol.so'
    subprocess.run(['cc','-std=c99','-Wall','-Wextra','-Werror','-shared','-fPIC',str(ROOT/'firmware/protocol.c'),'-o',str(library)],check=True)
    c=ctypes.CDLL(str(library));c.lab_frame_valid.argtypes=[ctypes.c_char_p,ctypes.c_uint];c.lab_frame_make.argtypes=[ctypes.c_void_p,ctypes.c_uint16,ctypes.c_uint16,ctypes.c_char_p,ctypes.c_uint]
    for n in (0,1,31,48,63,64,128,256):
        data=bytes((i*37+n)&255 for i in range(n));packet=encode(1,65535,data)
        assert c.lab_frame_valid(packet,len(packet))==1
        out=ctypes.create_string_buffer(280);count=c.lab_frame_make(out,1,65535,data,n)
        assert out.raw[:count]==packet
        assert c.lab_frame_valid(packet[:-1],len(packet)-1)==0
        for index in range(12):
            broken=bytearray(packet);broken[index]^=1;assert c.lab_frame_valid(bytes(broken),len(broken))==0
        if data:
            broken=bytearray(packet);broken[-1]^=1;assert c.lab_frame_valid(bytes(broken),len(broken))==0
    master,slave=pty.openpty();error=[];requests=[]
    def emulate():
        try:
            data=bytearray()
            while len(data)<16: data.extend(os.read(master,1024))
            size=struct.unpack_from('<H',data,10)[0]
            while len(data)<16+size: data.extend(os.read(master,1024))
            op,seq=struct.unpack_from('<HH',data,6);requests.append(bytes(data));reply=encode(op|0x8000,seq,u32(0)+data[16:])
            os.write(master,b'noise')
            for i in range(0,len(reply),3): os.write(master,reply[i:i+3]);time.sleep(0.001)
        except Exception as exc:error.append(exc)
    with Client(os.ttyname(slave),timeout=2) as client:
        assert not termios.tcgetattr(client.fd)[2]&termios.HUPCL
        assert termios.tcgetattr(client.fd)[2]&termios.CLOCAL
        thread=threading.Thread(target=emulate);thread.start();assert client.request('ping',b'fragmented frame')==b'fragmented frame';thread.join()
    os.close(master);os.close(slave);assert not error and len(requests)==1
print('PASS: C/Python wire format, payload boundaries, CRC rejection, fragmented CDC reply, single request')

master,slave=pty.openpty();errors=[];seen=[]
def negotiate():
    try:
        for index in range(6):
            packet=bytearray()
            while len(packet)<16:packet.extend(os.read(master,1024))
            op,seq,size=struct.unpack_from('<HHH',packet,6)
            while len(packet)<16+size:packet.extend(os.read(master,1024))
            seen.append(op)
            if op==2:payload=u32(0)+u32(0x3142414c,1 if index<4 else 2,*range(14))
            else:
                assert op==0x10;address,count=struct.unpack_from('<II',packet,16)
                assert count==(32 if index<4 else 256);payload=u32(0)+bytes((address+i)&255 for i in range(count))
            reply=bytearray(encode(op|0x8000,seq,payload))
            if index==0:reply[-1]^=1
            os.write(master,reply)
    except BaseException as error:errors.append(error)
with Client(os.ttyname(slave),timeout=1) as client:
    thread=threading.Thread(target=negotiate);thread.start()
    assert client.info()['abi']==1 and client.info_retries==1 and client.chunk==32
    assert client.read_memory(0,64)==bytes(range(64))
    assert client.info()['abi']==2 and client.chunk==256 and client.gap==0
    assert client.read_memory(0,256)==bytes(range(256));thread.join()
os.close(master);os.close(slave);assert not errors and seen==[2,2,0x10,0x10,2,0x10]
print('PASS: read-only INFO recovery, legacy 32-byte reads, revision 2 full-size reads and persistent connection')
