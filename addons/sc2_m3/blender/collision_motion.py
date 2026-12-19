"""Read rigid collider object animation without changing the scene time."""
from mathutils import Matrix,Quaternion,Euler,Vector
from .scene_model import _curves_of


class Transform:
    def __init__(self,obj):
        data=obj.animation_data
        self.curves=[c for c in _curves_of(data.action,data.action_slot) if not c.mute] if data and data.action else []
        self.parent=Transform(obj.parent) if obj.parent else None
        self.animated=bool(self.curves) or bool(self.parent and self.parent.animated)
        self.fixed=obj.matrix_world.copy()
        if not self.animated:return
        if obj.constraints or obj.parent_type not in ('OBJECT',):
            raise ValueError(obj.name+'：运动碰撞体请先烘焙对象约束/骨骼父级')
        if data and (data.drivers or data.use_nla and any(not t.mute for t in data.nla_tracks)):
            raise ValueError(obj.name+'：运动碰撞体请先烘焙驱动器/NLA')
        self.mode=obj.rotation_mode;self.inverse=obj.matrix_parent_inverse.copy()
        fields=('location','rotation_euler','rotation_quaternion','rotation_axis_angle','scale',
                'delta_location','delta_rotation_euler','delta_rotation_quaternion','delta_scale')
        self.defaults={name:tuple(getattr(obj,name)) for name in fields}
        for curve in self.curves:
            if curve.data_path not in fields:raise ValueError(obj.name+'：运动碰撞体只能使用对象变换动画')

    def at(self,frame):
        if not self.animated:return self.fixed.copy()
        values={name:list(value) for name,value in self.defaults.items()}
        for curve in self.curves:values[curve.data_path][curve.array_index]=curve.evaluate(frame)
        if self.mode=='QUATERNION':
            rotation=Quaternion(values['rotation_quaternion']);delta=Quaternion(values['delta_rotation_quaternion'])
        elif self.mode=='AXIS_ANGLE':
            angle,*axis=values['rotation_axis_angle'];rotation=Quaternion(axis,angle)
            delta=Euler(values['delta_rotation_euler']).to_quaternion()
        else:
            rotation=Euler(values['rotation_euler'],self.mode).to_quaternion()
            delta=Euler(values['delta_rotation_euler'],self.mode).to_quaternion()
        position=Vector(values['location'])+Vector(values['delta_location'])
        scale=Vector([a*b for a,b in zip(values['scale'],values['delta_scale'])])
        local=Matrix.LocRotScale(position,delta@rotation,scale)
        return self.parent.at(frame)@self.inverse@local if self.parent else local
