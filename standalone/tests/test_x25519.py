import ctypes,shutil,subprocess,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
with tempfile.TemporaryDirectory() as directory:
    work=Path(directory);(work/'lib/include/pke').mkdir(parents=True)
    for name in ('runtime.h','plugin.h','protocol.h'):shutil.copy2(ROOT/'firmware'/name,work/name)
    shutil.copy2(ROOT/'programs/x25519.c',work/'x25519.c')
    (work/'driver.h').write_text('#include <stdint.h>\nunsigned clock_time_exceed(unsigned,unsigned);\n')
    (work/'lib/include/pke/x25519.h').write_text('int x25519_get_pubkey_from_prikey(unsigned char *,unsigned char *);int x25519_compute_key(unsigned char *,unsigned char *,unsigned char *,unsigned,unsigned);\n')
    (work/'mock.c').write_text('''#include "runtime.h"
#include <assert.h>
unsigned calls;uint32_t entry(struct lab_call *);
int x25519_get_pubkey_from_prikey(unsigned char *key,unsigned char *out){calls++;for(unsigned i=0;i<32;i++)out[i]=key[i];return 0;}
int x25519_compute_key(unsigned char *key,unsigned char *peer,unsigned char *out,unsigned size,unsigned kdf){calls++;assert(size==32&&!kdf);for(unsigned i=0;i<32;i++)out[i]=key[i]^peer[i];return 0;}
unsigned run(unsigned op,unsigned length){unsigned char data[248]={0};struct lab_api api={.abi=2,.size=sizeof(struct lab_api)};struct lab_call call={&api,op,data,length,248};unsigned status=entry(&call);if(!status)assert(call.length==32);return status;}
''')
    output=work/'x25519.so';subprocess.run(['cc','-std=gnu99','-shared','-fPIC',str(work/'x25519.c'),str(work/'mock.c'),'-o',str(output)],check=True)
    library=ctypes.CDLL(str(output));library.run.restype=ctypes.c_uint
    assert library.run(0,32)==0 and library.run(1,64)==0
    for op,size in ((0,64),(1,32),(2,64),(1,0),(0,31),(1,63)):
        assert library.run(op,size)==0xfffffffd
    assert ctypes.c_uint.in_dll(library,'calls').value==2
print('PASS: X25519 operation/length validation rejects missing peer keys before SDK access')
