"""Failed export must restore all output files and converted material sources."""
import unittest
from pathlib import Path
from unittest.mock import patch
import bpy
from sc2_m3.blender import dds_write, exporter, m3a_export, split_export
import test_blender_dds_pipeline as base


class TestExportTransaction(unittest.TestCase):
    setUp = base.TestTexturePackage.setUp
    image = base.TestTexturePackage.image

    def configure(self):
        image = self.image('base.png', (.2, .4, .6, 1.))
        node = self.mat.node_tree.nodes.new('ShaderNodeTexImage')
        node.label = 'diff'; node.image = image
        normal = self.image('normal.png', (.8, .5, .9, 1.))
        self.mat['sc2_m3_layer_norm'] = {'path': normal.filepath, 'constant': False, 'channels': 0}
        scene = bpy.context.scene
        scene[dds_write.MAKE_DDS_PROP] = True
        scene[dds_write.PACKAGE_PROP] = True
        scene['sc2_m3_commit_path'] = str(Path(self.path).parent / 'commit')
        return image

    def snapshot(self):
        root = Path(self.path).parent
        return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob('*') if p.is_file()}

    def state(self, image):
        return (image.filepath, image.name, image.colorspace_settings.name,
                tuple(image.pixels[:]), self.mat.get(dds_write.PROVENANCE),
                self.mat['sc2_m3_layer_norm'].to_dict())

    def export(self, kind, target):
        if kind == 'm3': return exporter.export_m3(bpy.context, self.arm, str(target))
        if kind == 'm3a': return m3a_export.export_m3a(bpy.context, self.arm, str(target))
        return split_export.export_split(bpy.context, self.arm, 'particles', str(target))

    def test_commit_conflict_restores_sources_scene_and_all_export_variants(self):
        image = self.configure()
        root = Path(self.path).parent
        conflict = root / 'commit/Assets/Textures/base.dds'
        conflict.parent.mkdir(parents=True); conflict.write_bytes(b'user texture')
        for kind in ('m3', 'm3a', 'split'):
            with self.subTest(kind=kind):
                target = root / ('export.' + kind); target.write_bytes(b'previous model')
                before = self.snapshot(); state = self.state(image)
                with self.assertRaisesRegex(ValueError, '提交贴图名称冲突'):
                    self.export(kind, target)
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.state(image), state)
        conflict.unlink()
        for kind in ('m3', 'm3a', 'split'):
            target = root / ('export.' + kind)
            self.export(kind, target)
            from sc2_m3.core.document import M3Document
            self.assertTrue(M3Document.load(target).model)
            self.assertEqual(target.read_bytes(), (root / 'commit' / target.name).read_bytes())

    def test_io_failure_mid_commit_restores_existing_and_new_files_then_retry(self):
        image = self.configure(); root = Path(self.path).parent
        target = root / 'model.m3'
        self.export('m3', target)
        # Change a source without updating the converted DDS; also add a new texture.
        self.image('normal.png', (.2, .5, .9, 1.))
        extra = self.image('extra.png', (.8, .1, .2, 1.))
        self.mat['sc2_m3_layer_emis1'] = {'path': extra.filepath, 'constant': False, 'channels': 0}
        before = self.snapshot(); state = self.state(image)
        import os
        replace = os.replace; failed = []
        def fail_once(source, destination):
            if Path(destination).resolve() == (root / 'commit/Assets/Textures/normal.dds').resolve() and not failed:
                failed.append(True); raise OSError('injected disk failure')
            return replace(source, destination)
        with patch('os.replace', side_effect=fail_once):
            with self.assertRaisesRegex(OSError, 'injected disk failure'):
                self.export('m3', target)
        self.assertTrue(failed)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.state(image), state)
        self.export('m3', target)
        self.assertNotEqual((root / 'normal.dds').read_bytes(), before['normal.dds'])
        self.assertEqual((root / 'commit/model.m3').read_bytes(), target.read_bytes())
        self.assertEqual((root / 'Assets/Textures/extra.dds').read_bytes(),
                         (root / 'commit/Assets/Textures/extra.dds').read_bytes())
        self.assertFalse(any(p.name.startswith('.sc2_') for p in root.rglob('*')))

    def test_model_write_failure_restores_conversion_and_package(self):
        image = self.configure(); root = Path(self.path).parent
        before = self.snapshot(); state = self.state(image)
        with patch.object(exporter, 'write_document', side_effect=OSError('model write failed')):
            with self.assertRaisesRegex(OSError, 'model write failed'):
                self.export('m3', root / 'new.m3')
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.state(image), state)

    def test_standalone_conversion_failure_restores_earlier_textures(self):
        image = self.configure(); before = self.snapshot(); state = self.state(image)
        import os
        replace = os.replace
        def fail_stamp(source, destination):
            if Path(destination).name == 'normal.dds.sc2.json': raise OSError('stamp write failed')
            return replace(source, destination)
        with patch('os.replace', side_effect=fail_stamp):
            with self.assertRaisesRegex(OSError, 'stamp write failed'): dds_write.convert_materials(self.arm)
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.state(image), state)

    def test_same_output_and_commit_directory_and_repeated_export(self):
        self.configure(); root = Path(self.path).parent
        bpy.context.scene['sc2_m3_commit_path'] = str(root)
        self.export('m3', root / 'model.m3'); before = self.snapshot()
        self.export('m3', root / 'model.m3')
        self.assertEqual(self.snapshot(), before)

    def test_failed_restore_retains_backup_and_restores_other_files(self):
        from sc2_m3.blender.export_transaction import ExportTransaction
        import os
        root = Path(self.path).parent
        blocked = root / 'blocked.m3'; blocked.write_bytes(b'original')
        other = root / 'other.dds'; other.write_bytes(b'old texture')
        replace = os.replace
        def fail_restore(source, destination):
            if Path(destination).resolve() == blocked.resolve(): raise OSError('locked during restore')
            return replace(source, destination)
        with self.assertRaisesRegex(RuntimeError, '部分恢复失败') as caught:
            with patch('os.replace', side_effect=fail_restore):
                with ExportTransaction() as transaction:
                    # Write first using the real replace, then simulate a later lock.
                    with patch('os.replace', side_effect=replace):
                        transaction.write(blocked, b'new model')
                        transaction.write(other, b'new texture')
                    raise ValueError('export failed')
        self.assertIsInstance(caught.exception.__cause__, ValueError)
        backups = list(root.glob('.sc2_backup_*'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), b'original')
        self.assertIn(str(backups[0].resolve()), str(caught.exception))
        self.assertEqual(other.read_bytes(), b'old texture')

    def test_backup_cleanup_failure_does_not_report_export_as_failed(self):
        from sc2_m3.blender.export_transaction import ExportTransaction
        target=Path(self.path);target.write_bytes(b'original')
        unlink=Path.unlink
        def locked_backup(path,*args,**kwargs):
            if path.name.startswith('.sc2_backup_'):raise PermissionError('backup is locked')
            return unlink(path,*args,**kwargs)
        with self.assertLogs('sc2_m3.blender.export_transaction',level='WARNING'):
            with patch.object(Path,'unlink',locked_backup):
                with ExportTransaction() as transaction:transaction.write(target,b'new model')
        self.assertEqual(target.read_bytes(),b'new model')
        self.assertEqual(next(target.parent.glob('.sc2_backup_*')).read_bytes(),b'original')

    def test_process_interruption_recovers_multiple_files_and_protects_user_edits(self):
        import subprocess
        from sc2_m3.blender import export_transaction as transactions
        root=Path(self.path).parent;old=root/'old.m3';new=root/'new.dds';old.write_bytes(b'old version')
        script=root/'interrupt.py'
        script.write_text('import sys,os\n'+f'sys.path.insert(0,{str(Path(transactions.__file__).parents[2])!r})\n'+
            'from sc2_m3.blender.export_transaction import ExportTransaction\n'+
            'with ExportTransaction() as tx:\n'+f'    tx.write({str(old)!r},b"updated")\n'+
            f'    tx.write({str(new)!r},b"new texture")\n'+'    os._exit(23)\n')
        result=subprocess.run([bpy.app.binary_path,'--background','--factory-startup','--python',str(script)],
                              stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=45)
        self.assertEqual(result.returncode,23,result.stdout.decode(errors='replace'))
        journal=next(root.glob('.sc2_transaction_*.json'));old.write_bytes(b'user subsequent edit')
        with self.assertRaisesRegex(ValueError,'已被修改'):transactions.recover(journal)
        self.assertEqual(new.read_bytes(),b'new texture');self.assertEqual(old.read_bytes(),b'user subsequent edit')
        old.write_bytes(b'updated');self.assertEqual(transactions.recover(journal),2)
        self.assertEqual(old.read_bytes(),b'old version');self.assertFalse(new.exists())
        self.assertFalse(list(root.glob('.sc2_*')))

    def test_recovery_rejects_external_paths_and_commit_cleanup_keeps_new_files(self):
        from sc2_m3.blender.export_transaction import ExportTransaction,recover
        import json
        root=Path(self.path).parent;target=root/'output.m3';target.write_bytes(b'old')
        transaction=ExportTransaction();transaction.write(target,b'new');transaction.checkpoint('committed')
        journal=transaction.journal
        saved=journal.read_bytes();record=json.loads(saved);record['files'][0]['path']=str(root.parent/'outside.m3')
        journal.write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError,'超出'):recover(journal)
        self.assertEqual(target.read_bytes(),b'new')
        journal.write_bytes(saved);recover(journal)
        self.assertEqual(target.read_bytes(),b'new');self.assertFalse(list(root.glob('.sc2_*')))
