import hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/'host'))
from crypto import HardwareCrypto,P256_G,P256_N,P256_P

def add(a,b):
    if a is None:return b
    if b is None:return a
    x,y=a;u,v=b
    if x==u and (y+v)%P256_P==0:return None
    slope=((3*x*x-3)*pow(2*y,-1,P256_P) if a==b else (v-y)*pow(u-x,-1,P256_P))%P256_P
    q=(slope*slope-x-u)%P256_P;return q,(slope*(x-q)-y)%P256_P
def multiply(k,p):
    out=None
    while k:
        if k&1:out=add(out,p)
        p=add(p,p);k>>=1
    return out
class Model(HardwareCrypto):
    def __init__(self):super().__init__(None,Path('.'));self.operations=[]
    def invoke(self,name,op,data):
        self.operations.append((name,op))
        if name=='pke_math':
            m,x,y=[int.from_bytes(data[i:i+32],'little') for i in range(0,96,32)]
            value=((x+y)%m,(x-y)%m,(x*y)%m,pow(x,-1,m))[op];return value.to_bytes(32,'little')
        values=[int.from_bytes(data[i:i+32],'little') for i in range(0,len(data),32)]
        point=multiply(values[0],tuple(values[1:])) if name=='ecc_mul' else add(tuple(values[:2]),tuple(values[2:]))
        return b''.join(v.to_bytes(32,'little') for v in point)
model=Model();digest=hashlib.sha256(b'abc').digest();signature=model.sign(digest,3,2)
r=int.from_bytes(signature[:32],'big');s=int.from_bytes(signature[32:],'big')
assert r==multiply(2,P256_G)[0]%P256_N and s==pow(2,-1,P256_N)*(int.from_bytes(digest,'big')+3*r)%P256_N
assert any(op==('pke_math',3) for op in model.operations) and any(op==('ecc_mul',0) for op in model.operations)
assert model.math(1,1,2)==P256_N-1 and model.add(P256_G,multiply(2,P256_G))==multiply(3,P256_G)
for scalar in (0,P256_N):
    try:model.point(scalar)
    except ValueError:pass
    else:raise AssertionError('Out-of-range scalar accepted')
assert model.verify(digest,P256_G,b'\0'*64) is False
print('PASS: host PKE/ECC composition, P-256 signature oracle, byte order and scalar/signature boundaries')
