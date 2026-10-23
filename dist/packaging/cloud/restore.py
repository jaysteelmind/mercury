"""Verify and restore archived batches to a new directory; originals stay separate."""
import hashlib
import os
from pathlib import Path
import shutil
import tempfile

from common import canonical, digest, hex64, validate_manifest
from local import atomic, private_dir


def restore(get,batch_id,kind,store_id,destination):
    destination=Path(destination).absolute()
    if destination.exists() or destination.is_symlink(): raise FileExistsError('restore destination already exists')
    if not hex64(batch_id): raise ValueError('invalid restore batch identifier')
    staging=Path(tempfile.mkdtemp(prefix='.mercury-restore-',dir=destination.parent))
    batches,files,total,seen=0,0,0,set()
    expected_sequence=None
    try:
        while batch_id:
            if batch_id in seen: raise ValueError('archive manifest chain loops')
            seen.add(batch_id)
            raw=get('batches',batch_id)
            if raw is None or digest(raw)!=batch_id: raise ValueError('archive manifest missing or corrupt')
            manifest=validate_manifest(raw,kind,store_id)
            if expected_sequence is not None and manifest['sequence']!=expected_sequence:
                raise ValueError('archive manifest chain skips a batch')
            batch_path=private_dir(staging/('batch-%012d-%s'%(manifest['sequence'],batch_id)))
            for item in manifest['files']:
                target=batch_path/'files'/item['path']
                private_dir(target.parent)
                size,sha=0,hashlib.sha256()
                with target.open('xb') as output:
                    os.chmod(target,0o600)
                    for chunk in item['chunks']:
                        content=get('objects',chunk['sha256'])
                        if content is None or len(content)!=chunk['size'] or digest(content)!=chunk['sha256']:
                            raise ValueError('archive object missing or corrupt')
                        output.write(content); size+=len(content); sha.update(content)
                    output.flush(); os.fsync(output.fileno())
                if size!=item['size'] or sha.hexdigest()!=item['sha256']: raise ValueError('restored file digest mismatch')
                files+=1; total+=size
            atomic(batch_path/'manifest.json',raw)
            batches+=1; expected_sequence=manifest['sequence']-1; batch_id=manifest['previous']
        result={'schema':'mercury-cloud-restore-v1','batches':batches,'files':files,'bytes':total}
        atomic(staging/'verified.json',canonical(result))
        # Refuse a concurrently created destination, including an empty directory.
        destination.mkdir(mode=0o700)
        try:
            for child in staging.iterdir(): os.rename(child,destination/child.name)
        except Exception:
            shutil.rmtree(destination)
            raise
        staging.rmdir()
        return result
    finally:
        if staging.exists(): shutil.rmtree(staging)
