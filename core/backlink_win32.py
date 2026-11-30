"""Win32 handle protection for the managed Backlink SQLite directory."""
import ctypes as ct
import struct
from contextlib import contextmanager
from ctypes import wintypes as w
from functools import lru_cache

STORAGE_ISOLATION_BLOCKED = "STORAGE_ISOLATION_BLOCKED"

_GENERIC_READ = 0x80000000
_WRITE_DAC = 0x00040000
_MAXIMUM_ALLOWED = 0x02000000
_SHARE_READ_WRITE = 0x3
_OPEN_EXISTING = 3
_OPEN_ALWAYS = 4
_OPEN_REPARSE_POINT = 0x00200000
_BACKUP_SEMANTICS = 0x02000000
_DIRECTORY = 0x10
_REPARSE_POINT = 0x400
_INVALID_HANDLE = ct.c_void_p(-1).value
_DACL = 4
_OWNER = 1
_PROTECTED_DACL = 0x80000000
_SE_FILE_OBJECT = 1


class _FileInfo(ct.Structure):
    _fields_ = [
        ("attributes", w.DWORD), ("creation", w.FILETIME), ("access", w.FILETIME),
        ("write", w.FILETIME), ("volume", w.DWORD), ("size_high", w.DWORD),
        ("size_low", w.DWORD), ("links", w.DWORD), ("index_high", w.DWORD), ("index_low", w.DWORD),
    ]


class _FileId(ct.Structure):
    _fields_ = [("volume", ct.c_ulonglong), ("identifier", ct.c_ubyte * 16)]

    @property
    def identity(self):
        return self.volume, int.from_bytes(self.identifier, "little")


class _StandardInfo(ct.Structure):
    _fields_ = [("allocation_size", ct.c_longlong), ("end_of_file", ct.c_longlong),
                ("links", w.DWORD), ("delete_pending", ct.c_ubyte), ("directory", ct.c_ubyte)]


class _SecurityAttributes(ct.Structure):
    _fields_ = [("length", w.DWORD), ("descriptor", w.LPVOID), ("inherit_handle", w.BOOL)]


def _function(dll, name, result, *args):
    func = getattr(dll, name)
    func.argtypes = args
    func.restype = result
    return func


@lru_cache
def _kernel():
    kernel = ct.WinDLL("kernel32", use_last_error=True)
    _function(kernel, "CreateFileW", w.HANDLE, w.LPCWSTR, w.DWORD, w.DWORD, w.LPVOID, w.DWORD, w.DWORD, w.HANDLE)
    _function(kernel, "CloseHandle", w.BOOL, w.HANDLE)
    _function(kernel, "GetFileInformationByHandle", w.BOOL, w.HANDLE, ct.POINTER(_FileInfo))
    _function(kernel, "GetFileInformationByHandleEx", w.BOOL, w.HANDLE, ct.c_int, w.LPVOID, w.DWORD)
    _function(kernel, "GetDriveTypeW", w.UINT, w.LPCWSTR)
    _function(kernel, "GetVolumeInformationW", w.BOOL, w.LPCWSTR, w.LPWSTR, w.DWORD, w.LPVOID,
              w.LPVOID, w.LPVOID, w.LPWSTR, w.DWORD)
    _function(kernel, "GetCurrentProcess", w.HANDLE)
    _function(kernel, "LocalFree", w.LPVOID, w.LPVOID)
    _function(kernel, "CreateDirectoryW", w.BOOL, w.LPCWSTR, ct.POINTER(_SecurityAttributes))
    return kernel


@lru_cache
def _security():
    api = ct.WinDLL("advapi32", use_last_error=True)
    pointer = ct.POINTER(w.LPVOID)
    _function(api, "OpenProcessToken", w.BOOL, w.HANDLE, w.DWORD, ct.POINTER(w.HANDLE))
    _function(api, "GetTokenInformation", w.BOOL, w.HANDLE, ct.c_int, w.LPVOID, w.DWORD, ct.POINTER(w.DWORD))
    _function(api, "ConvertSidToStringSidW", w.BOOL, w.LPVOID, pointer)
    _function(api, "ConvertStringSecurityDescriptorToSecurityDescriptorW", w.BOOL, w.LPCWSTR, w.DWORD, pointer, w.LPVOID)
    _function(api, "GetSecurityDescriptorDacl", w.BOOL, w.LPVOID, ct.POINTER(w.BOOL), pointer, ct.POINTER(w.BOOL))
    _function(api, "GetSecurityDescriptorControl", w.BOOL, w.LPVOID, ct.POINTER(w.WORD), ct.POINTER(w.DWORD))
    _function(api, "GetSecurityInfo", w.DWORD, w.HANDLE, ct.c_int, w.DWORD, pointer,
              w.LPVOID, pointer, w.LPVOID, pointer)
    _function(api, "SetSecurityInfo", w.DWORD, w.HANDLE, ct.c_int, w.DWORD, w.LPVOID,
              w.LPVOID, w.LPVOID, w.LPVOID)
    return api


def _sid_string(sid):
    name = w.LPVOID()
    if not _security().ConvertSidToStringSidW(sid, ct.byref(name)):
        raise PermissionError(STORAGE_ISOLATION_BLOCKED)
    try:
        return ct.wstring_at(name)
    finally:
        _kernel().LocalFree(name)


@lru_cache
def _principals():
    kernel, api = _kernel(), _security()
    token = w.HANDLE()
    if not api.OpenProcessToken(kernel.GetCurrentProcess(), 8, ct.byref(token)):
        raise PermissionError(STORAGE_ISOLATION_BLOCKED)
    try:
        size = w.DWORD()
        api.GetTokenInformation(token, 1, None, 0, ct.byref(size))
        if not size.value:
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)
        data = ct.create_string_buffer(size.value)
        if not api.GetTokenInformation(token, 1, data, len(data), ct.byref(size)):
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)
        user = _sid_string(ct.cast(data, ct.POINTER(w.LPVOID))[0])
        return tuple(dict.fromkeys((user, "S-1-5-18", "S-1-5-32-544")))
    finally:
        kernel.CloseHandle(token)


@contextmanager
def _private_descriptor(directory):
    descriptor = w.LPVOID()
    inherit = "OICI" if directory else ""
    sddl = "D:P" + "".join(f"(A;{inherit};FA;;;{sid})" for sid in _principals())
    if not _security().ConvertStringSecurityDescriptorToSecurityDescriptorW(sddl, 1, ct.byref(descriptor), None):
        raise PermissionError(STORAGE_ISOLATION_BLOCKED)
    try:
        yield descriptor
    finally:
        _kernel().LocalFree(descriptor)


def _acl_entries(acl):
    _, _, count = struct.unpack("<BBxxHxx", ct.string_at(acl, 8))
    offset = 8
    entries = set()
    for _ in range(count):
        kind, flags, size = struct.unpack("<BBH", ct.string_at(acl + offset, 4))
        entries.add((kind, flags & ~0x10, ct.string_at(acl + offset + 4, size - 4)))
        offset += size
    return entries


def _dacl_matches(handle, expected, directory):
    api = _security()
    owner, actual, descriptor = w.LPVOID(), w.LPVOID(), w.LPVOID()
    if api.GetSecurityInfo(handle, _SE_FILE_OBJECT, _OWNER | _DACL, ct.byref(owner), None,
                           ct.byref(actual), None, ct.byref(descriptor)):
        raise PermissionError(STORAGE_ISOLATION_BLOCKED)
    try:
        if _sid_string(owner) not in _principals():
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)
        control, revision = w.WORD(), w.DWORD()
        if not api.GetSecurityDescriptorControl(descriptor, ct.byref(control), ct.byref(revision)):
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)
        return (actual.value and (not directory or control.value & 0x1000)
                and _acl_entries(actual.value) == _acl_entries(expected.value))
    finally:
        _kernel().LocalFree(descriptor)


def create_private_directory(path):
    with _private_descriptor(directory=True) as descriptor:
        attrs = _SecurityAttributes(ct.sizeof(_SecurityAttributes), descriptor, False)
        if not _kernel().CreateDirectoryW(str(path), ct.byref(attrs)) and ct.get_last_error() != 183:
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)


def private_acl(handle, *, directory=False, repair=False):
    """Verify the owner and DACL of the held object. Never recurse to child paths."""
    api = _security()
    with _private_descriptor(directory) as descriptor:
        present, defaulted, acl = w.BOOL(), w.BOOL(), w.LPVOID()
        if not api.GetSecurityDescriptorDacl(descriptor, ct.byref(present), ct.byref(acl),
                                            ct.byref(defaulted)) or not present or not acl:
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)
        if _dacl_matches(handle, acl, directory):
            return True
        if not repair:
            return False
        # Directories may be repaired only through a MAXIMUM_ALLOWED handle.
        # SetSecurityInfo does not propagate ACEs for that kind of handle.
        if (api.SetSecurityInfo(handle, _SE_FILE_OBJECT, _DACL | _PROTECTED_DACL,
                                None, None, acl, None) or not _dacl_matches(handle, acl, directory)):
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)
        return True


def require_ntfs(anchor):
    kernel = _kernel()
    _security()
    fs = ct.create_unicode_buffer(32)
    if (kernel.GetDriveTypeW(anchor) != 3
            or not kernel.GetVolumeInformationW(anchor, None, 0, None, None, None, fs, len(fs))
            or fs.value != "NTFS"):
        raise PermissionError(STORAGE_ISOLATION_BLOCKED)


@contextmanager
def pin(path, *, directory=False, create=False, secure_acl=False, maximum=False, sidecar=False, deny_write=False):
    """Hold a data-access handle with no delete sharing through SQLite close."""
    kernel = _kernel()
    flags = _OPEN_REPARSE_POINT | (_BACKUP_SEMANTICS if directory else 0)
    access = _MAXIMUM_ALLOWED if maximum else _GENERIC_READ | (_WRITE_DAC if secure_acl else 0)
    share = (1 if deny_write else _SHARE_READ_WRITE) | (4 if sidecar else 0)
    handle = kernel.CreateFileW(str(path), access, share, None,
                                _OPEN_ALWAYS if create else _OPEN_EXISTING, flags, None)
    if handle == _INVALID_HANDLE:
        error = ct.get_last_error()
        if sidecar and error in (2, 303):  # ERROR_FILE_NOT_FOUND, ERROR_DELETE_PENDING
            yield None
            return
        raise PermissionError(STORAGE_ISOLATION_BLOCKED)
    try:
        info = _FileInfo()
        file_id = _FileId()
        if (not kernel.GetFileInformationByHandle(handle, ct.byref(info))
                or not kernel.GetFileInformationByHandleEx(handle, 18, ct.byref(file_id), ct.sizeof(file_id))
                or not file_id.identity[1]):
            raise PermissionError(STORAGE_ISOLATION_BLOCKED)
        if info.attributes & _REPARSE_POINT or bool(info.attributes & _DIRECTORY) != directory:
            raise PermissionError("BACKLINK_UNSAFE_LOCAL_PATH")
        if not directory and info.links != 1:
            if sidecar and info.links == 0:
                # The SQLite VFS can unlink a journal while this share-delete
                # handle still refers to it. It is no longer a named sidecar.
                standard = _StandardInfo()
                if (kernel.GetFileInformationByHandleEx(handle, 1, ct.byref(standard), ct.sizeof(standard))
                        and standard.links == 0 and standard.delete_pending):
                    yield None
                    return
            raise PermissionError("BACKLINK_UNSAFE_LOCAL_PATH")
        yield handle, file_id.identity
    finally:
        kernel.CloseHandle(handle)
