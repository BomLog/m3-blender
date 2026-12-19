"""DDS viewer emitter/environment UV equations expressed as shader nodes."""
import math


def split(g,value):
    n=g.nodes.new('ShaderNodeSeparateXYZ');g.put(n.inputs[0],value)
    return list(n.outputs)


def vector(g,values):
    n=g.nodes.new('ShaderNodeCombineXYZ')
    for socket,value in zip(n.inputs,values):g.put(socket,value)
    return n.outputs[0]


def transform(g,value,kind,source,target):
    n=g.nodes.new('ShaderNodeVectorTransform');n.vector_type=kind;n.convert_from=source;n.convert_to=target
    vec_in = n.inputs.get('Vector') or n.inputs[0]
    g.put(vec_in,value);return (n.outputs.get('Vector') or n.outputs[0])


def coordinates(g,geometry,source,layer,normal):
    uv=g.nodes.new('ShaderNodeTexCoord')
    if source in (0,1,6,9,10):
        node=g.nodes.new('ShaderNodeUVMap');node.uv_map=layer.get('uv_name',{0:'uv0',1:'uv1',6:'uv0',9:'uv2',10:'uv3'}[source])
        return node.outputs[0]
    world=geometry.outputs['Position']
    local=transform(g,world,'POINT','WORLD','OBJECT')
    if source in (4,5,11,12,13,14):
        values=split(g,local if source in (4,11,12) else world)
        a,b={4:(0,1),5:(0,1),11:(1,2),12:(0,2),13:(1,2),14:(0,2)}[source]
        # Viewer terrain defaults use the same 3/32 metre tiling.
        return vector(g,[g.math('MULTIPLY',values[a],.09375),g.math('SUBTRACT',1,g.math('MULTIPLY',values[b],.09375)),0])
    if source==15:
        x,y,z=split(g,uv.outputs['Window']);return vector(g,[x,g.math('SUBTRACT',1,y),0])
    if source in (2,3,7,8):
        n=transform(g,normal,'NORMAL','WORLD','CAMERA')
        if source in (2,3):
            incoming=transform(g,g.vector('SCALE',geometry.outputs['Incoming'],-1),'VECTOR','WORLD','CAMERA')
            n=g.vector('NORMALIZE',g.vector('REFLECT',incoming,n))
        x,y,z=split(g,n)
        # Blender camera uses Y up; the reference shader's environment lookup
        # uses X/Z with opposite vertical sign.
        return vector(g,[g.math('ADD',g.math('MULTIPLY',x,.5),.5),g.math('ADD',g.math('MULTIPLY',y,.5),.5),0])
    if source in (16,17,18):
        p=local if source==16 else world
        if source==18:
            x,y,_=split(g,world);_,_,z=split(g,local);p=vector(g,[x,y,z])
        return g.vector('MULTIPLY',g.vector('ADD',p,layer.get('uv_triplanar_offset',(0,0,0))),layer.get('uv_triplanar_scale',(1,1,1)))
    return (0,0,0)


def triplanar(g,image,position,normal,local=False):
    if local:normal=transform(g,normal,'NORMAL','WORLD','OBJECT')
    normal=g.vector('NORMALIZE',normal);n=split(g,normal);p=split(g,position)
    weights=[g.math('POWER',g.math('MINIMUM',1,g.math('MAXIMUM',0,g.math('MULTIPLY',7,g.math('SUBTRACT',g.math('ABSOLUTE',v),.2)))),3) for v in n]
    total=g.math('MAXIMUM',.00001,g.math('ADD',weights[0],g.math('ADD',weights[1],weights[2])))
    weights=[g.math('DIVIDE',w,total) for w in weights]
    width,height=[max(2,s) for s in image.size];sx=(width*.5-1)/width;sy=(height-1)/height
    calc=[g.math('ADD',g.math('MULTIPLY',g.math('FRACT',v),sx),.5/width) for v in p[:2]]
    rev=[g.math('ADD',g.math('MULTIPLY',g.math('FRACT',g.math('MULTIPLY',v,-1)),scale),offset)
         for v,scale,offset in zip((p[0],p[1],p[2],p[1]),(sx,sy,sy,sx),(.5/width,.5/height,.5/height,.5/width))]
    choose=lambda negative,positive,axis:g.math('ADD',negative,g.math('MULTIPLY',g.math('SUBTRACT',positive,negative),g.math('GREATER_THAN',n[axis],-1e-9)))
    coords=[(g.math('ADD',choose(rev[3],calc[1],0),.5),rev[2]),
            (g.math('ADD',choose(calc[0],rev[0],1),.5),rev[2]),(choose(rev[0],calc[0],2),rev[1])]
    rgb=(0,0,0);alpha=0.
    for coord,weight in zip(coords,weights):
        node=g.nodes.new('ShaderNodeTexImage');node.image=image;g.put(node.inputs['Vector'],vector(g,[*coord,0]))
        rgb=g.vector('ADD',rgb,g.vector('SCALE',node.outputs['Color'],weight))
        alpha=g.math('ADD',alpha,g.math('MULTIPLY',node.outputs['Alpha'],weight))
    return rgb,alpha
