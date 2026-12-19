# -*- coding: utf-8 -*-
"""The CPU particle simulator (no Blender needed)."""

import unittest

from _support import core

particle_sim = core.particle_sim

IDENTITY = particle_sim.IDENTITY


def emitter_record(**overrides):
    record = {
        'index': 0,
        'name': 'Particle00',
        'bone': 0,
        'emit_rate': 100.0,
        'emit_speed': 1.0,
        'emit_speed_random': 0.0,
        'emit_angle_x': 0.0,
        'emit_angle_y': 0.0,
        'emit_spread_x': 0.0,
        'emit_spread_y': 0.0,
        'lifespan': 1.0,
        'lifespan_random': 0.0,
        'size': (0.2, 0.2, 0.2),
        'color_init': (1.0, 0.0, 0.0, 1.0),
        'color_end': (0.0, 0.0, 1.0, 0.0),
        'gravity': 0.0,
        'drag': 0.0,
        'world_space': False,
        'distance_limit': 0.0,
        'flags': 0,
    }
    record.update(overrides)
    return record


class TestParticleSim(unittest.TestCase):

    def test_mesh_particles_follow_emitter_only_in_local_space(self):
        for world in (False,True):
            emitter=particle_sim.Emitter(emitter_record(world_space=world,emit_shape=7,emit_type=4,emit_rate=10,emit_speed=2))
            # Rotated and nonuniformly scaled emitter; sampler supplies world coordinates.
            emitter.matrix=((0,-2,0,3),(1,0,0,4),(0,0,3,5),(0,0,0,1))
            emitter.mesh_sampler=lambda rng:((3,6,5),(0,0,1))
            emitter.step(.1,.1);particle=emitter.particles[0]
            self.assertEqual(tuple(round(v,6) for v in particle.position(.1)),(3,6,5))
            self.assertEqual(tuple(round(v,6) for v in particle.velocity(.1)),(0,0,2))
            emitter.matrix=((0,-2,0,8),(1,0,0,4),(0,0,3,5),(0,0,0,1))
            self.assertAlmostEqual(particle.position(.1)[0],3. if world else 8.)

    def test_local_particles_follow_emitter_while_world_particles_stay(self):
        for world in (False,True):
            emitter=particle_sim.Emitter(emitter_record(world_space=world,emit_rate=10,emit_speed=0))
            emitter.matrix=((1,0,0,3),(0,1,0,0),(0,0,1,0),(0,0,0,1))
            emitter.step(.1,.1);particle=emitter.particles[0]
            self.assertAlmostEqual(particle.position(.1)[0],3.)
            emitter.matrix=((1,0,0,8),(0,1,0,0),(0,0,1,0),(0,0,0,1))
            self.assertAlmostEqual(particle.position(.2)[0],3. if world else 8.)

    def test_burst_keys_crossed_between_steps_and_global_budget(self):
        from types import SimpleNamespace as NS
        import importlib
        anim=importlib.import_module(particle_sim.__package__+'.animations')
        track=anim.TrackKeys('sds6',[0,20,30,40,50,70],[0,3,3,0,4,0],0)
        clip=NS(start_ms=0,end_ms=1000,flags=1,tracks={7:track})
        record=emitter_record(emit_rate=0,refs={'emit_count':NS(header=NS(id=7),default=0)})
        simulator=particle_sim.Simulator([record],clip=clip)
        simulator.advance(.1)
        self.assertEqual(simulator.particle_count,7)
        self.assertEqual(sorted(round(p.birth,3) for p in simulator.emitters[0].particles),[.02]*3+[.05]*4)
        simulator.advance(.1);self.assertEqual(simulator.particle_count,7)
        simulator=particle_sim.Simulator([emitter_record(index=i,emit_rate=1000) for i in range(3)])
        simulator.advance(.1,budget=11)
        self.assertEqual(simulator.particle_count,11)

    def test_reset_replays_same_particle_randomness(self):
        sim=particle_sim.Simulator([emitter_record(emit_type=3)],seed=12)
        sim.advance(.1);first=sim.positions()
        sim.reset();sim.advance(.1)
        self.assertEqual(sim.positions(),first)

    def test_noise_is_post_motion_deterministic_with_lifetime_edge(self):
        emitter=particle_sim.Emitter(emitter_record(emit_speed=0,world_space=True,lifespan=2,
            noise_amplitude=2,noise_frequency=1,noise_cohesion=0,noise_edge=.5))
        particle=emitter._spawn(0)
        self.assertEqual(particle.position(0),(0,0,0))
        a=particle.position(.5);b=particle.position(1.)
        self.assertTrue(any(abs(v)>.01 for v in b))
        for x,y in zip(a,b):self.assertAlmostEqual(x*2,y)
        particle.position(1.7);self.assertEqual(particle.position(.5),a)
        self.assertEqual(particle.velocity(1.),(0,0,0))

    def test_random_ranges_require_toggle_and_overlay_is_frozen_at_birth(self):
        record=emitter_record(emit_speed=2.,emit_speed_random=9.,lifespan=3.,lifespan_random=8.,
            speed_var_shape=1,speed_var_amplitude=1.,speed_var_frequency=1.)
        emitter=particle_sim.Emitter(record,seed=9)
        particle=emitter._spawn(.25)
        self.assertAlmostEqual(particle.life,3.)
        self.assertAlmostEqual(sum(v*v for v in (particle.vx,particle.vy,particle.vz))**.5,3.)
        emitter.record.update(emit_speed_randomize=1,lifespan_randomize=1,speed_var_shape=0)
        particles=[emitter._spawn(0) for _ in range(40)]
        self.assertTrue(all(3<=p.life<=8 for p in particles))
        self.assertTrue(all(2<=sum(v*v for v in (p.vx,p.vy,p.vz))**.5<=9 for p in particles))
        self.assertAlmostEqual(particle.life,3.)

    def test_smoothing_hold_and_overlay_curves(self):
        import importlib,random
        curves=importlib.import_module(particle_sim.__package__+'.particle_curves')
        for mode in range(5):
            self.assertAlmostEqual(curves.ramp(0,(1,20,2),.3,.1,mode),1)
            self.assertAlmostEqual(curves.ramp(1,(1,20,2),.3,.1,mode),2)
        for mode in (3,4):
            self.assertEqual(curves.ramp(.25,(1,20,2),.3,.1,mode),20)
            self.assertEqual(curves.ramp(.35,(1,20,2),.3,.1,mode),20)
        self.assertAlmostEqual(curves.ramp(.5,(1,20,2),.3,0,2),20)
        rng=random.Random(1)
        self.assertAlmostEqual(curves.overlay(1,3,1,.25,rng),3)
        self.assertAlmostEqual(curves.overlay(2,3,1,0,rng),3)
        self.assertAlmostEqual(curves.overlay(3,3,1,0,rng),-3)
        self.assertAlmostEqual(curves.overlay(4,3,1,.75,rng),-3)
        self.assertLess(abs(curves.overlay(6,1,1,.4999,rng)-curves.overlay(6,1,1,.5001,rng)),.001)

    def test_spawn_rate(self):
        simulator = particle_sim.Simulator([emitter_record(emit_rate=100.0,
                                                           lifespan=5.0)])
        for _ in range(30):
            simulator.advance(1.0 / 30.0)

        # one second at 100/s, minus the accumulator remainder
        self.assertGreaterEqual(simulator.particle_count, 95)
        self.assertLessEqual(simulator.particle_count, 105)

    def test_particles_expire(self):
        simulator = particle_sim.Simulator([emitter_record(emit_rate=50.0,
                                                           lifespan=0.3)])
        # advance() clamps a single step to 0.1 s, so step in small slices
        for _ in range(3):
            simulator.advance(0.1)
        self.assertGreater(simulator.particle_count, 0)

        # stop emitting and let the existing particles age out
        simulator.emitters[0].rate = 0.0
        for _ in range(6):
            simulator.advance(0.1)
        self.assertEqual(simulator.particle_count, 0)

    def test_speed_moves_particles_along_the_emitter_direction(self):
        simulator = particle_sim.Simulator([emitter_record(emit_rate=10.0,
                                                           emit_speed=2.0,
                                                           lifespan=5.0)])
        for _ in range(10):
            simulator.advance(0.1)
        points, _colors, _sizes = simulator.positions()
        self.assertTrue(points)
        # the game's emission formula sends angle 0 along +Z in bone space
        self.assertGreater(max(point[2] for point in points), 0.1)

    def test_gravity_pulls_particles_down(self):
        simulator = particle_sim.Simulator([emitter_record(emit_rate=10.0,
                                                           emit_speed=0.0,
                                                           gravity=-9.8,
                                                           lifespan=5.0)])
        for _ in range(5):
            simulator.advance(0.1)
        points, _colors, _sizes = simulator.positions()
        self.assertTrue(points)
        self.assertLess(min(point[2] for point in points), -0.01)

    def test_bone_matrix_places_the_emitter(self):
        simulator = particle_sim.Simulator([emitter_record(emit_rate=10.0,
                                                           emit_speed=0.0,
                                                           lifespan=5.0)])
        offset = ((1.0, 0.0, 0.0, 5.0),
                  (0.0, 1.0, 0.0, 0.0),
                  (0.0, 0.0, 1.0, 0.0),
                  (0.0, 0.0, 0.0, 1.0))
        simulator.set_matrix(0, offset)
        simulator.advance(0.2)

        points, _colors, _sizes = simulator.positions()
        self.assertTrue(points)
        for x, _y, _z in points:
            self.assertGreater(x, 4.0)

    def test_deterministic_with_the_same_seed(self):
        first = particle_sim.Simulator([emitter_record()], seed=7)
        second = particle_sim.Simulator([emitter_record()], seed=7)
        for _ in range(10):
            first.advance(1.0 / 30.0)
            second.advance(1.0 / 30.0)
        self.assertEqual(first.positions()[0], second.positions()[0])

    def test_particle_budget_is_respected(self):
        simulator = particle_sim.Simulator([emitter_record(emit_rate=5000.0,
                                                           lifespan=100.0)])
        simulator.advance(0.5, budget=50)
        self.assertLessEqual(simulator.particle_count, 50)

    def test_colors_and_sizes_shrink_with_age(self):
        simulator = particle_sim.Simulator([emitter_record(emit_rate=10.0,
                                                           lifespan=2.0)])
        for _ in range(20):
            simulator.advance(0.1)

        emitter = simulator.emitters[0]
        now = simulator.time
        oldest = max(emitter.particles, key=lambda item: item.age(now))
        self.assertGreater(oldest.age(now), 0.6)
        self.assertNotEqual(oldest.color(now), emitter.colors[0])
        self.assertLess(oldest.size(now), emitter.sizes[0] * 0.5)

    def test_reset_clears_everything(self):
        simulator = particle_sim.Simulator([emitter_record()])
        simulator.advance(0.5)
        self.assertGreater(simulator.particle_count, 0)
        simulator.reset()
        self.assertEqual(simulator.particle_count, 0)


if __name__ == '__main__':
    unittest.main()
