from client import u32
from runtime import Program

P256_P=0xffffffff00000001000000000000000000000000ffffffffffffffffffffffff
P256_N=0xffffffff00000000ffffffffffffffffbce6faada7179e84f3b9cac2fc632551
P256_G=(0x6b17d1f2e12c4247f8bce6e563a440f277037d812deb33a0f4a13945d898c296,
        0x4fe342e2fe1a7f9b8ee7eb4a7c0f9e162bce33576b315ececbb6406837bf51f5)

class HardwareCrypto:
    def __init__(self,client,folder): self.client=client;self.folder=folder
    def invoke(self,name,arg,data):
        result=Program(self.client,self.folder/name).load().call(arg,data)
        if result['return']: raise RuntimeError(f'{name}: SDK status {result["return"]:#x}')
        return result['data']
    def math(self,op,x,y=0,modulus=P256_N):
        if not 0<=x<modulus or not 0<=y<modulus: raise ValueError('PKE operands must be reduced modulo the modulus')
        data=b''.join(v.to_bytes(32,'little') for v in (modulus,x,y))
        return int.from_bytes(self.invoke('pke_math',op,data),'little')
    def point(self,k,point=P256_G):
        if not 0<k<P256_N: raise ValueError('P-256 scalar outside 1..n-1')
        data=b''.join(v.to_bytes(32,'little') for v in (k,*point));out=self.invoke('ecc_mul',0,data)
        return int.from_bytes(out[:32],'little'),int.from_bytes(out[32:],'little')
    def add(self,a,b):
        out=self.invoke('ecc_add',0,b''.join(v.to_bytes(32,'little') for v in (*a,*b)))
        return int.from_bytes(out[:32],'little'),int.from_bytes(out[32:],'little')
    def sign(self,digest,private,nonce):
        if len(digest)!=32 or not 0<private<P256_N or not 0<nonce<P256_N: raise ValueError('P-256 sign requires a 32-byte digest and valid private scalar/nonce')
        r=self.point(nonce)[0]%P256_N
        s=self.math(2,self.math(3,nonce),self.math(0,int.from_bytes(digest,'big')%P256_N,self.math(2,r,private)))
        if not r or not s: raise ValueError('Degenerate signature; select another nonce')
        return r.to_bytes(32,'big')+s.to_bytes(32,'big')
    def verify(self,digest,public,signature):
        if len(digest)!=32 or len(signature)!=64: return False
        r,s=int.from_bytes(signature[:32],'big'),int.from_bytes(signature[32:],'big')
        if not 0<r<P256_N or not 0<s<P256_N: return False
        result=Program(self.client,self.folder/'ecc_verify').load().call(0,b''.join(v.to_bytes(32,'little') for v in public))
        if result['return']: return False
        inv=self.math(3,s);a=self.math(2,int.from_bytes(digest,'big')%P256_N,inv);b=self.math(2,r,inv)
        if not a: point=self.point(b,public)
        else: point=self.add(self.point(a),self.point(b,public))
        return point[0]%P256_N==r
