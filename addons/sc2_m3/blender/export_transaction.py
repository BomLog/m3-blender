"""Restore an export's files and scene references when a Python operation fails.

Backups and a durable journal live beside destinations. Process interruption
can be rolled back explicitly, with hashes protecting subsequently edited files.
"""
import os
import logging
from pathlib import Path
import shutil
import tempfile
import json
import hashlib
import uuid


def atomic(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.sc2_write_', delete=False) as handle:
            temporary = handle.name
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        if temporary and os.path.exists(temporary):
            try:
                os.unlink(temporary)
            except OSError:
                pass


class ExportTransaction:
    def __init__(self):
        self.files = {}
        self.replaced = set()
        self.directories = []
        self.undo = []
        self.journal = None
        self.records = {}

    def checkpoint(self,status='pending'):
        if self.journal is not None:
            atomic(self.journal,json.dumps({'version':1,'status':status,'files':list(self.records.values())},indent=2).encode())

    def __enter__(self):
        return self

    def write(self, path, data):
        path = Path(path).resolve()
        if path not in self.files:
            missing = []
            parent = path.parent
            while not parent.exists():
                missing.append(parent)
                parent = parent.parent
            for directory in reversed(missing):
                directory.mkdir()
                self.directories.append(directory)
            backup = None
            if path.exists():
                with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.sc2_backup_', delete=False) as handle:
                    backup = Path(handle.name)
                try:
                    shutil.copy2(path, backup)
                    with backup.open('r+b') as handle:os.fsync(handle.fileno())
                except BaseException:
                    backup.unlink()
                    raise
            self.files[path] = backup
            self.records[path]={'path':str(path),'backup':str(backup) if backup else None,
                'before':hashlib.sha256(backup.read_bytes()).hexdigest() if backup else None,'after':[]}
        if self.journal is None:self.journal=path.parent/('.sc2_transaction_'+uuid.uuid4().hex+'.json')
        digest=hashlib.sha256(data).hexdigest()
        if digest not in self.records[path]['after']:self.records[path]['after'].append(digest)
        self.checkpoint()
        atomic(path, data)
        self.replaced.add(path)

    def __exit__(self, kind, error, traceback):
        failures = []
        if kind is not None:
            for path, backup in reversed(list(self.files.items())):
                try:
                    if path not in self.replaced:
                        if backup is not None:
                            backup.unlink()
                    elif backup is None:
                        path.unlink(missing_ok=True)
                    else:
                        os.replace(backup, path)
                except OSError as exc:
                    failures.append(f'{path} (备份: {backup}): {exc}')
            for restore in reversed(self.undo):
                try:
                    restore()
                except Exception as exc:
                    failures.append(f'场景恢复: {exc}')
            for directory in reversed(self.directories):
                try:
                    directory.rmdir()
                except OSError:
                    pass  # Never remove unrelated files added to the directory.
        else:
            # Record completion before deleting backups: a crash during cleanup
            # must never roll back only part of a successfully committed batch.
            try:self.checkpoint('committed')
            except BaseException as failure:
                self.__exit__(type(failure),failure,failure.__traceback__)
                raise
            for backup in self.files.values():
                if backup is not None:
                    try:
                        backup.unlink()
                    except OSError:
                        failures.append(str(backup))
                        logging.getLogger(__name__).warning('导出已完成，但旧备份未能删除：%s', backup)
        if not failures and self.journal is not None:
            try:self.journal.unlink(missing_ok=True)
            except OSError:logging.getLogger(__name__).warning('导出恢复日志未能删除：%s',self.journal)
        if failures and kind is not None:
            raise RuntimeError('导出失败且部分恢复失败；请保留备份：\n' + '\n'.join(failures)) from error
        return False


def recover(journal,allowed_roots=()):
    """Validate the whole journal before restoring any file; safe to retry."""
    journal=Path(journal).resolve()
    if not journal.name.startswith('.sc2_transaction_'):raise ValueError('请选择 SC2 导出恢复日志')
    roots=[journal.parent]+[Path(root).resolve() for root in allowed_roots]
    data=json.loads(journal.read_text(encoding='utf-8'))
    if data.get('version')!=1 or data.get('status') not in ('pending','committed'):raise ValueError('不支持的恢复日志')
    plans=[];seen=set()
    for record in data['files']:
        path=Path(record['path']).resolve();backup=Path(record['backup']).resolve() if record['backup'] else None
        if path in seen or path==journal or not any(path.is_relative_to(root) for root in roots):
            raise ValueError('恢复目标超出所选目录或重复：'+str(path))
        seen.add(path)
        if backup and (backup.parent!=path.parent or not backup.name.startswith('.sc2_backup_')):
            raise ValueError('恢复备份路径无效：'+str(backup))
        current=hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        before=record['before']
        if data['status']=='pending' and current!=before and current not in record['after']:
            raise ValueError('中断后文件已被修改，保留现状：'+str(path))
        if backup and backup.exists() and hashlib.sha256(backup.read_bytes()).hexdigest()!=before:
            raise ValueError('备份校验失败：'+str(backup))
        if data['status']=='pending' and current!=before and backup and not backup.is_file():
            raise ValueError('恢复备份缺失：'+str(backup))
        plans.append((path,backup,current!=before))
    for path,backup,changed in reversed(plans):
        if data['status']=='pending' and changed:
            if backup:os.replace(backup,path)
            else:path.unlink(missing_ok=True)
        if backup:backup.unlink(missing_ok=True)
    journal.unlink()
    return len(plans)
