"""Art Tools appendix 51/52: birth-time offsets and lifetime interpolation."""
import math


def noise_value(index,seed=0):
    n=(index*374761393+seed*1274126177)&0xffffffff
    n=((n^(n>>13))*1274126177)&0xffffffff
    return ((n^(n>>16))/4294967295)*2-1


def overlay(shape,amplitude,frequency,seconds,rng,seed=0):
    phase=seconds*frequency;fraction=phase-math.floor(phase)
    if shape==1:value=math.sin(2*math.pi*phase)
    elif shape==2:value=math.cos(2*math.pi*phase)
    elif shape==3:value=2*fraction-1
    elif shape==4:value=1. if fraction<.5 else -1.
    elif shape==5:value=rng.uniform(-1,1)
    elif shape==6:
        t=fraction*fraction*(3-2*fraction);cell=math.floor(phase)
        value=noise_value(cell,seed)*(1-t)+noise_value(cell+1,seed)*t
    else:value=0.
    return amplitude*value


def ramp(age,values,mid=.5,hold=0.,mode=0):
    age=max(0.,min(1.,age));mid=max(.0001,min(.9999,mid))
    start,middle,end=values
    if mode==2:
        control=2*middle-(start+end)/2
        return (1-age)**2*start+2*(1-age)*age*control+age**2*end
    low=max(0.,mid-max(0.,hold)) if mode in (3,4) else mid
    high=min(1.,mid+max(0.,hold)) if mode in (3,4) else mid
    if age<low:a,b,t=start,middle,age/max(.0001,low)
    elif age<=high:return middle
    else:a,b,t=middle,end,(age-high)/max(.0001,1-high)
    if mode in (1,4):t=t*t*(3-2*t)
    return a+(b-a)*t
