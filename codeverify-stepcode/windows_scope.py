"""Local NTFS handles kept open without delete sharing during each read."""
from contextlib import contextmanager, ExitStack
from pathlib import Path
import ctypes
import os
import pywintypes
import win32api
import win32con as con
import win32file as files
import win32security as sec


def require(ok, reason="需本地 NTFS 私有目录和单链接文件"):
    if not ok:
        raise ValueError(reason)


def private(handle):
    sd = sec.GetSecurityInfo(handle, sec.SE_FILE_OBJECT,
                             sec.OWNER_SECURITY_INFORMATION | sec.DACL_SECURITY_INFORMATION)
    token = sec.OpenProcessToken(win32api.GetCurrentProcess(), con.TOKEN_QUERY)
    try:
        user = sec.GetTokenInformation(token, sec.TokenUser)[0]
    finally:
        token.Close()
    acl = sd.GetSecurityDescriptorDacl()
    owner = sd.GetSecurityDescriptorOwner()
    # Elevated Windows accounts may create files owned by the Administrators group.
    admin_owner = (sec.ConvertSidToStringSid(owner) == "S-1-5-32-544"
                   and sec.CheckTokenMembership(None, owner))
    require(owner == user or admin_owner, "请使用当前用户拥有的目录或文件")
    require(acl is not None, "文件权限未受保护")
    # Python 3.13 creates mode 0700 folders with an OWNER RIGHTS ACE.
    # Accept it only after verifying the actual owner above.
    trusted = {sec.ConvertSidToStringSid(user), "S-1-5-18", "S-1-5-32-544", "S-1-3-4"}
    for i in range(acl.GetAceCount()):
        ace = acl.GetAce(i)
        kind, flags = ace[0]
        if flags & 8 or kind == 1:  # inherit-only or deny
            continue
        require(kind == 0, "无法识别此访问控制项")
        if ace[1] & 0x500D0156:  # generic all/write, delete, change ACL/owner, file mutations
            require(sec.ConvertSidToStringSid(ace[-1]) in trusted, "目录或文件允许其他账户写入")


@contextmanager
def opened(path, folder, own=True):
    try:
        share = con.FILE_SHARE_READ | (con.FILE_SHARE_WRITE if folder else 0)
        rights = (0x80 if folder else con.GENERIC_READ) | (0x20000 if own else 0)
        handle = files.CreateFile(str(path), rights, share, None, con.OPEN_EXISTING,
                                  0x02200000, None)  # backup semantics + open reparse point
        try:
            info = files.GetFileInformationByHandle(handle)
            require(not info[0] & (0x400 | 0x1000 | 0x40000 | 0x400000), "不允许链接、占位文件或脱机目录")
            require(bool(info[0] & 0x10) == folder, "目录或文件类型不符")
            if own:
                private(handle)
            if not folder:
                require(info[7] == 1 and files.GetFileType(handle) == 1)
            yield handle, info
        finally:
            handle.Close()
    except pywintypes.error as exc:
        if exc.winerror in (2, 3):
            raise FileNotFoundError("文件不存在") from exc
        raise PermissionError("无法核实 Windows 文件权限") from exc


@contextmanager
def directory(root):
    home = Path.home()
    require(root.is_relative_to(home) and len(root.drive) == 2 and ".." not in root.parts)
    require(ctypes.windll.kernel32.GetDriveTypeW(str(root.anchor)) == 3, "需要本机固定磁盘")
    try:
        require(win32api.GetVolumeInformation(root.anchor)[-1] == "NTFS", "请使用 NTFS 卷")
    except pywintypes.error as exc:
        raise PermissionError("无法核实本地卷") from exc
    with ExitStack() as locks:
        path = Path(root.anchor)
        for part in root.parts[1:]:
            path /= part
            _, info = locks.enter_context(opened(path, True, path.is_relative_to(home) and path != home))
        yield (root, [info[4], info[8], info[9]])


def read(anchor, relative, limit):
    root, pin = anchor
    require(not relative.anchor and ".." not in relative.parts)
    with directory(root / relative.parent):
        with directory(root) as now:
            require(now[1] == pin)
            with opened(root / relative, False) as (handle, info):
                size = (info[5] << 32) | info[6]
                require(size <= limit)
                data = files.ReadFile(handle, size)[1] if size else b""
                after = files.GetFileInformationByHandle(handle)
                require(len(data) == size and after[3:] == info[3:], "文件在读取期间发生变化")
                return data


def write(anchor, name, data):
    with (anchor[0] / name).open("xb") as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
