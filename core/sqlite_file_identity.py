"""Windows local-NTFS lifetime pins. No writable SQLite path opens.

Fails closed elsewhere. Not a sandbox against privileged same-process code.
"""
import os,re,ctypes,threading
from functools import wraps
from pathlib import Path

MAX_IMAGE_BYTES=256*1024*1024

def exclusive_operation(method):
    @wraps(method)
    def guarded(self,*args,**kwargs):
        lock=getattr(self,'_operation_lock',None)
        if lock is None:
            if method.__name__=='close' and getattr(self,'closed',True):return
            raise PermissionError('OPERATION_GUARD_UNAVAILABLE')
        if not lock.acquire(blocking=False):raise PermissionError('CONCURRENT_OR_REENTRANT_OPERATION_BLOCKED')
        try:return method(self,*args,**kwargs)
        finally:lock.release()
    return guarded


class PinnedFile:
    def __init__(self,path,*,create=False):
        self._operation_lock=threading.Lock()
        if os.name!='nt':raise PermissionError('IDENTITY_PIN_PLATFORM_UNSUPPORTED')
        from ctypes import wintypes as w
        self.k=ctypes.WinDLL('kernel32',use_last_error=True);self.handles=[];self.closed=False;self.writable=create
        raw=os.fspath(path)
        if raw.startswith('\\') or not re.match(r'^[A-Za-z]:[\\/]',raw) or '..' in Path(raw).parts or ':' in raw[2:]:raise PermissionError('IDENTITY_PIN_PATH_NAMESPACE_UNSUPPORTED')
        self.path=Path(os.path.abspath(raw))
        k=self.k
        k.CreateFileW.argtypes=[w.LPCWSTR,w.DWORD,w.DWORD,ctypes.c_void_p,w.DWORD,w.DWORD,w.HANDLE];k.CreateFileW.restype=w.HANDLE
        k.CloseHandle.argtypes=[w.HANDLE];k.CloseHandle.restype=w.BOOL
        k.GetFinalPathNameByHandleW.argtypes=[w.HANDLE,w.LPWSTR,w.DWORD,w.DWORD];k.GetFinalPathNameByHandleW.restype=w.DWORD
        k.GetDriveTypeW.argtypes=[w.LPCWSTR];k.GetDriveTypeW.restype=w.UINT
        k.GetVolumeInformationW.argtypes=[w.LPCWSTR,w.LPWSTR,w.DWORD,ctypes.c_void_p,ctypes.c_void_p,ctypes.c_void_p,w.LPWSTR,w.DWORD];k.GetVolumeInformationW.restype=w.BOOL
        class Info(ctypes.Structure):
            _fields_=[('attributes',w.DWORD),('created',w.FILETIME),('accessed',w.FILETIME),('written',w.FILETIME),('volume',w.DWORD),('size_hi',w.DWORD),('size_lo',w.DWORD),('links',w.DWORD),('id_hi',w.DWORD),('id_lo',w.DWORD)]
        self.Info=Info;k.GetFileInformationByHandle.argtypes=[w.HANDLE,ctypes.POINTER(Info)];k.GetFileInformationByHandle.restype=w.BOOL
        k.SetFilePointerEx.argtypes=[w.HANDLE,ctypes.c_longlong,ctypes.c_void_p,w.DWORD];k.SetFilePointerEx.restype=w.BOOL
        k.ReadFile.argtypes=[w.HANDLE,ctypes.c_void_p,w.DWORD,ctypes.POINTER(w.DWORD),ctypes.c_void_p];k.ReadFile.restype=w.BOOL
        k.WriteFile.argtypes=k.ReadFile.argtypes;k.WriteFile.restype=w.BOOL
        k.SetEndOfFile.argtypes=[w.HANDLE];k.SetEndOfFile.restype=w.BOOL
        k.FlushFileBuffers.argtypes=[w.HANDLE];k.FlushFileBuffers.restype=w.BOOL
        fs=ctypes.create_unicode_buffer(32)
        if k.GetDriveTypeW(self.path.anchor)!=3 or not k.GetVolumeInformationW(self.path.anchor,None,0,None,None,None,fs,32) or fs.value!='NTFS':raise PermissionError('IDENTITY_PIN_LOCAL_NTFS_REQUIRED')
        try:
            for directory in reversed(self.path.parents):
                handle=self._open(directory,0,3,3,0x02200000) # no DELETE share, open reparse point itself
                self._verify(handle,directory,directory=True)
            self.handle=self._open(self.path,0xC0000000 if create else 0x80000000,1,1 if create else 3,0x00200000)
            info=self._verify(self.handle,self.path);self.identity=(info.volume,info.id_hi,info.id_lo)
            self._verify_owned()
        except BaseException:self.close();raise

    def _open(self,path,access,share,disposition,flags):
        h=self.k.CreateFileW(str(path),access,share,None,disposition,flags,None)
        if h==ctypes.c_void_p(-1).value:raise ctypes.WinError(ctypes.get_last_error())
        self.handles.append(h);return h

    def _verify(self,handle,path,*,directory=False):
        info=self.Info()
        if not self.k.GetFileInformationByHandle(handle,ctypes.byref(info)):raise ctypes.WinError(ctypes.get_last_error())
        if info.attributes&0x400 or bool(info.attributes&0x10)!=directory or (not directory and info.links!=1):raise PermissionError('IDENTITY_PIN_REPARSE_OR_HARDLINK')
        buf=ctypes.create_unicode_buffer(32768);n=self.k.GetFinalPathNameByHandleW(handle,buf,len(buf),0)
        if not n or n>=len(buf):raise PermissionError('IDENTITY_PIN_FINAL_PATH_UNKNOWN')
        final=buf.value
        if final.startswith(chr(92)*2+'?'+chr(92)):final=final[4:]
        if os.path.normcase(final.rstrip('\\'))!=os.path.normcase(str(path).rstrip('\\')):raise PermissionError('IDENTITY_PIN_FINAL_PATH_MISMATCH')
        return info

    def _verify_owned(self):
        if self.closed:raise PermissionError('IDENTITY_PIN_CLOSED')
        i=self._verify(self.handle,self.path)
        if (i.volume,i.id_hi,i.id_lo)!=self.identity:raise PermissionError('IDENTITY_PIN_CHANGED')
        for suffix in ('-wal','-shm','-journal'):
            if os.path.lexists(str(self.path)+suffix):raise PermissionError('IDENTITY_PIN_SIDECAR_PRESENT')
        return i

    @exclusive_operation
    def verify(self):return self._verify_owned()

    @exclusive_operation
    def seal(self):
        """Revoke this API's write capability; not an OS security boundary."""
        self._verify_owned();self.writable=False

    @exclusive_operation
    def read(self):return self._read_unlocked()

    def _read_unlocked(self):
        from ctypes import wintypes as w
        i=self._verify_owned();size=(i.size_hi<<32)|i.size_lo
        if size>MAX_IMAGE_BYTES:raise ValueError('SQLITE_IMAGE_TOO_LARGE')
        if not self.k.SetFilePointerEx(self.handle,0,None,0):raise ctypes.WinError(ctypes.get_last_error())
        chunks=[];remaining=size
        while remaining:
            buffer=ctypes.create_string_buffer(min(remaining,1024*1024));got=w.DWORD()
            if not self.k.ReadFile(self.handle,buffer,len(buffer),ctypes.byref(got),None) or not got.value:raise OSError('IDENTITY_PIN_SHORT_READ')
            chunks.append(buffer.raw[:got.value]);remaining-=got.value
        self._verify_owned();return b''.join(chunks)

    @exclusive_operation
    def write(self,data):
        from ctypes import wintypes as w
        if not self.writable or not isinstance(data,bytes) or len(data)>MAX_IMAGE_BYTES:raise PermissionError('IDENTITY_PIN_WRITE_NOT_ALLOWED')
        self._verify_owned()
        if not self.k.SetFilePointerEx(self.handle,0,None,0):raise ctypes.WinError(ctypes.get_last_error())
        offset=0
        while offset<len(data):
            chunk=data[offset:offset+1024*1024];buffer=ctypes.create_string_buffer(chunk);written=w.DWORD()
            if not self.k.WriteFile(self.handle,buffer,len(chunk),ctypes.byref(written),None) or not written.value:raise OSError('IDENTITY_PIN_SHORT_WRITE')
            offset+=written.value
        if not self.k.SetEndOfFile(self.handle) or not self.k.FlushFileBuffers(self.handle):raise ctypes.WinError(ctypes.get_last_error())
        if self._read_unlocked()!=data:raise OSError('IDENTITY_PIN_READBACK_MISMATCH')

    @exclusive_operation
    def close(self):
        if getattr(self,'closed',True):return
        for h in reversed(self.handles):self.k.CloseHandle(h)
        self.handles=[];self.closed=True
    def __enter__(self):return self
    def __exit__(self,*_):self.close()
    def __del__(self):
        try:self.close()
        except PermissionError:pass
