"""Deterministic preview noise. The Art Tools manual does not specify its kernel."""
import math


def random_value(x,y=0,z=0,seed=0):
    n=(x*374761393+y*668265263+z*2147483647+seed*1274126177)&0xffffffff
    n=((n^(n>>13))*1274126177)&0xffffffff
    return ((n^(n>>16))/4294967295.)*2.-1.


def noise(point,seed=0):
    cell=[math.floor(v) for v in point]
    weights=[v-c for v,c in zip(point,cell)]
    weights=[v*v*(3.-2.*v) for v in weights]
    result=0.
    for x in (0,1):
        for y in (0,1):
            for z in (0,1):
                weight=math.prod(weights[i] if bit else 1.-weights[i] for i,bit in enumerate((x,y,z)))
                result+=weight*random_value(cell[0]+x,cell[1]+y,cell[2]+z,seed)
    return result


def offset(point,seconds,age,amplitude,frequency,cohesion,edge):
    fade=min(1.,max(0.,age)/edge) if edge>0 else 1.
    drift=cohesion*seconds
    coordinate=[p*frequency+drift*r for p,r in zip(point,(1.,.73,.37))]
    return tuple(noise(coordinate,axis+1)*amplitude*fade for axis in range(3))
