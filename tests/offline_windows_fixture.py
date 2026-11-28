"""TEST SUPPORT ONLY: new synthetic Windows ACL/SQLite fixtures, no deploy API."""
import ctypes
import hashlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from contextlib import closing
from pathlib import Path
from ctypes import wintypes as w

from core.models import DDL_STATEMENTS, REQUIRED_TABLES
from core.schema_only_migration import data_fingerprint, schema, other_objects
from tests.test_59_crash_safe_generations import MISSING


class WindowsFixture:
    def __init__(self):
        if os.name!='nt':raise RuntimeError('WINDOWS_FIXTURE_REQUIRED')
        self.k=ctypes.WinDLL('kernel32',use_last_error=True)
        self.a=ctypes.WinDLL('advapi32',use_last_error=True)
        self.k.GetCurrentProcess.restype=w.HANDLE
        self.k.GetCurrentThread.restype=w.HANDLE
        self.k.CloseHandle.argtypes=[w.HANDLE];self.k.CloseHandle.restype=w.BOOL
        self.k.LocalFree.argtypes=[ctypes.c_void_p];self.k.LocalFree.restype=ctypes.c_void_p
        self.a.OpenProcessToken.argtypes=[w.HANDLE,w.DWORD,ctypes.POINTER(w.HANDLE)];self.a.OpenProcessToken.restype=w.BOOL
        self.a.GetTokenInformation.argtypes=[w.HANDLE,ctypes.c_int,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD)];self.a.GetTokenInformation.restype=w.BOOL
        self.a.ConvertSidToStringSidW.argtypes=[ctypes.c_void_p,ctypes.POINTER(w.LPWSTR)];self.a.ConvertSidToStringSidW.restype=w.BOOL
        self.a.ConvertStringSecurityDescriptorToSecurityDescriptorW.argtypes=[w.LPCWSTR,w.DWORD,ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p];self.a.ConvertStringSecurityDescriptorToSecurityDescriptorW.restype=w.BOOL
        self.k.CreateDirectoryW.argtypes=[w.LPCWSTR,ctypes.c_void_p];self.k.CreateDirectoryW.restype=w.BOOL
        self.k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE];self.k.CreateFileW.restype=w.HANDLE
        self.k.CreateHardLinkW.argtypes=[w.LPCWSTR,w.LPCWSTR,ctypes.c_void_p];self.k.CreateHardLinkW.restype=w.BOOL
        self.k.DeleteFileW.argtypes=[w.LPCWSTR];self.k.DeleteFileW.restype=w.BOOL
        self.a.ImpersonateAnonymousToken.argtypes=[w.HANDLE];self.a.ImpersonateAnonymousToken.restype=w.BOOL
        self.a.RevertToSelf.restype=w.BOOL
        self.a.OpenThreadToken.argtypes=[w.HANDLE,w.DWORD,w.BOOL,ctypes.POINTER(w.HANDLE)];self.a.OpenThreadToken.restype=w.BOOL
        self.a.GetNamedSecurityInfoW.argtypes=[w.LPWSTR,ctypes.c_int,w.DWORD,ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p),ctypes.c_void_p,ctypes.POINTER(ctypes.c_void_p)];self.a.GetNamedSecurityInfoW.restype=w.DWORD
        self.a.ConvertSecurityDescriptorToStringSecurityDescriptorW.argtypes=[ctypes.c_void_p,w.DWORD,w.DWORD,ctypes.POINTER(w.LPWSTR),ctypes.c_void_p];self.a.ConvertSecurityDescriptorToStringSecurityDescriptorW.restype=w.BOOL

    def sid_string(self,ptr):
        out=w.LPWSTR()
        if not self.a.ConvertSidToStringSidW(ptr,ctypes.byref(out)):raise ctypes.WinError(ctypes.get_last_error())
        try:return out.value
        finally:self.k.LocalFree(out)

    def process_sid(self):
        token=w.HANDLE()
        if not self.a.OpenProcessToken(self.k.GetCurrentProcess(),8,ctypes.byref(token)):raise ctypes.WinError(ctypes.get_last_error())
        try:
            size=w.DWORD();self.a.GetTokenInformation(token,1,None,0,ctypes.byref(size))
            buffer=ctypes.create_string_buffer(size.value)
            if not self.a.GetTokenInformation(token,1,buffer,len(buffer),ctypes.byref(size)):raise ctypes.WinError(ctypes.get_last_error())
            return self.sid_string(ctypes.cast(buffer,ctypes.POINTER(ctypes.c_void_p))[0])
        finally:self.k.CloseHandle(token)

    def create_directory(self,path,*,public=False):
        path=Path(path).absolute()
        if not path.is_relative_to(Path(tempfile.gettempdir()).resolve()) or path.exists():raise PermissionError('NEW_TEMP_FIXTURE_DIRECTORY_ONLY')
        sid=self.process_sid();sddl='O:'+sid+'D:P(A;OICI;FA;;;'+sid+')(A;OICI;FA;;;SY)'
        if public:sddl+='(A;OICI;FA;;;AN)(A;OICI;FA;;;RC)'
        descriptor=ctypes.c_void_p()
        if not self.a.ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl,1,ctypes.byref(descriptor),None):raise ctypes.WinError(ctypes.get_last_error())
        class Attributes(ctypes.Structure):
            _fields_=[('length',w.DWORD),('descriptor',ctypes.c_void_p),('inherit',w.BOOL)]
        attrs=Attributes(ctypes.sizeof(Attributes),descriptor,False)
        try:
            if not self.k.CreateDirectoryW(str(path),ctypes.byref(attrs)):raise ctypes.WinError(ctypes.get_last_error())
        finally:self.k.LocalFree(descriptor)
        return path

    def descriptor(self,path):
        owner=ctypes.c_void_p();dacl=ctypes.c_void_p();sd=ctypes.c_void_p()
        error=self.a.GetNamedSecurityInfoW(str(path),1,5,ctypes.byref(owner),None,ctypes.byref(dacl),None,ctypes.byref(sd))
        if error:raise ctypes.WinError(error)
        text=w.LPWSTR()
        try:
            if not self.a.ConvertSecurityDescriptorToStringSecurityDescriptorW(sd,1,5,ctypes.byref(text),None):raise ctypes.WinError(ctypes.get_last_error())
            return {'owner_is_operator':self.sid_string(owner)==self.process_sid(),'sddl':text.value}
        finally:
            if text:self.k.LocalFree(text)
            self.k.LocalFree(sd)

    def open_probe(self,path,access,disposition=3):
        handle=self.k.CreateFileW(str(path),access,7,None,disposition,0x00200000,None)
        if handle==ctypes.c_void_p(-1).value:return {'allowed':False,'winerror':ctypes.get_last_error()}
        self.k.CloseHandle(handle);return {'allowed':True,'winerror':0}

    def hardlink_probe(self,source,destination):
        ok=self.k.CreateHardLinkW(str(destination),str(source),None)
        return {'allowed':bool(ok),'winerror':0 if ok else ctypes.get_last_error()}


def anonymous_probe(root):
    """Disposable child only. Reversion failure exits without executing more code."""
    root=Path(root);api=WindowsFixture();before=api.process_sid();result={}
    ok=api.a.ImpersonateAnonymousToken(api.k.GetCurrentThread())
    if not ok:
        return {'status':'NOT_VERIFIED','impersonation_error':ctypes.get_last_error()}
    try:
        token=w.HANDLE();opened=api.a.OpenThreadToken(api.k.GetCurrentThread(),8,True,ctypes.byref(token))
        result['anonymous_token_query_error']=0 if opened else ctypes.get_last_error()
        if opened:
            size=w.DWORD();api.a.GetTokenInformation(token,1,None,0,ctypes.byref(size));buf=ctypes.create_string_buffer(size.value)
            if not api.a.GetTokenInformation(token,1,buf,len(buf),ctypes.byref(size)):raise ctypes.WinError(ctypes.get_last_error())
            sid=api.sid_string(ctypes.cast(buf,ctypes.POINTER(ctypes.c_void_p))[0])
            result['effective_user_is_anonymous']=sid=='S-1-5-7';result['effective_user_is_operator']=sid==before
            for klass,label in [(8,'effective_token_type'),(9,'effective_impersonation_level')]:
                value=w.DWORD();length=w.DWORD()
                ok=api.a.GetTokenInformation(token,klass,ctypes.byref(value),ctypes.sizeof(value),ctypes.byref(length))
                result[label]=value.value if ok else {'error':ctypes.get_last_error()}
            api.k.CloseHandle(token)
        result['public_create']=api.open_probe(root/'public'/'anonymous_created.txt',0x40000000,1)
        result['public_read']=api.open_probe(root/'public'/'public_sentinel.txt',0x80000000)
        result['public_hardlink']=api.hardlink_probe(root/'public'/'public_sentinel.txt',root/'public'/'anonymous_public_link.txt')
        result['private_read']=api.open_probe(root/'isolated'/'source.db',0x80000000)
        result['private_write']=api.open_probe(root/'isolated'/'source.db',0x40000000)
        result['private_delete_access']=api.open_probe(root/'isolated'/'source.db',0x10000)
        result['private_create']=api.open_probe(root/'isolated'/'unauthorized.db',0x40000000,1)
        result['private_hardlink']=api.hardlink_probe(root/'isolated'/'source.db',root/'public'/'anonymous_private_link.db')
    finally:
        if not api.a.RevertToSelf():os._exit(91)
    result['restored_process_sid']=api.process_sid()==before
    token=w.HANDLE();opened=api.a.OpenThreadToken(api.k.GetCurrentThread(),8,True,ctypes.byref(token))
    result['restored_thread_token_error']=0 if opened else ctypes.get_last_error()
    if opened:api.k.CloseHandle(token)
    result['status']='PROBED'
    return result


def create_source(path):
    with closing(sqlite3.connect(path)) as c:
        for table in REQUIRED_TABLES:
            if table not in MISSING:c.execute(DDL_STATEMENTS[table])
        c.execute("INSERT INTO websites(domain,name,updated_at) VALUES ('fixture.invalid','Final offline fixture','unchanged-fixture')")
        c.commit()


def snapshot(path):
    with closing(sqlite3.connect(Path(path).as_uri()+'?mode=ro',uri=True)) as c:
        return {'schema':schema(c),'data':data_fingerprint(c),'objects':other_objects(c),
            'user_version':c.execute('PRAGMA user_version').fetchone()[0],
            'application_id':c.execute('PRAGMA application_id').fetchone()[0],
            'integrity':c.execute('PRAGMA integrity_check').fetchall(),'foreign_keys':c.execute('PRAGMA foreign_key_check').fetchall()}


def online_backup_fixture(source,destination):
    """Online Backup API, never overwrite an existing destination."""
    destination=Path(destination)
    with destination.open('xb'):pass
    with closing(sqlite3.connect(Path(source).as_uri()+'?mode=ro',uri=True)) as src,closing(sqlite3.connect(destination)) as dst:
        src.backup(dst,pages=32)
    assert snapshot(source)==snapshot(destination)


def migrate_fixture(path,*,on_step=None):
    """Fixture experiment using existing DDL, not a production executor."""
    path=Path(path)
    if not path.is_relative_to(Path(tempfile.gettempdir()).resolve()):raise PermissionError('TEMP_FIXTURE_ONLY')
    with closing(sqlite3.connect(path,timeout=0)) as c:
        domains=c.execute('SELECT domain FROM websites').fetchall()
        if domains!=[('fixture.invalid',)]:raise PermissionError('SYNTHETIC_FIXTURE_ONLY')
        c.execute('PRAGMA journal_mode=DELETE');c.execute('PRAGMA synchronous=FULL');c.execute('PRAGMA foreign_keys=ON')
        before=snapshot(path);missing=[t for t in REQUIRED_TABLES if t not in before['schema']]
        if not missing:return {'status':'ALREADY_MIGRATED','tables':[]}
        if set(missing)!=MISSING:raise ValueError('EXACT_16_FIXTURE_TABLES_REQUIRED')
        c.execute('BEGIN EXCLUSIVE')
        try:
            for table in missing:
                c.execute(DDL_STATEMENTS[table])
                if on_step:on_step(table)
            after=data_fingerprint(c)
            if any(after[t]!=v for t,v in before['data'].items()):raise ValueError('OLD_DATA_CHANGED')
            if c.execute('PRAGMA integrity_check').fetchall()!=[('ok',)] or c.execute('PRAGMA foreign_key_check').fetchall():raise ValueError('INTEGRITY_FAILED')
            c.commit()
        except BaseException:c.rollback();raise
    return {'status':'MIGRATED_FIXTURE','tables':missing}


if __name__=='__main__':
    if len(sys.argv)==3 and sys.argv[1]=='anonymous':print(json.dumps(anonymous_probe(sys.argv[2])))
    else:raise SystemExit('TEST_SUPPORT_ONLY_NO_MIGRATION_CLI')
