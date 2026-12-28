"""A Windows Job Object per session, so the session's whole process tree dies with it.

Claude Code's own children (MCP servers, dev servers, bash tools) are often detached from the console, so closing
the pseudo-console doesn't end them, and killing only Claude leaves them running. A job with
JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE ends every process in it when its last handle closes, and Windows closes the
handle when Gyrus's process ends, however it ends (exit, crash, End task). Processes the child starts afterwards
join the job; processes it started before it was assigned (a few milliseconds of its life) don't.

Only processes assigned here, and their descendants, are ever touched."""

import ctypes
import logging
from ctypes import wintypes

log = logging.getLogger(__name__)

_KILL_ON_JOB_CLOSE = 0x2000
_EXTENDED_LIMIT_INFORMATION = 9
_PROCESS_SET_QUOTA = 0x0100
_PROCESS_TERMINATE = 0x0001


class _BasicLimits(ctypes.Structure):
    _fields_ = [("PerProcessUserTimeLimit", ctypes.c_int64), ("PerJobUserTimeLimit", ctypes.c_int64),
                ("LimitFlags", wintypes.DWORD), ("MinimumWorkingSetSize", ctypes.c_size_t),
                ("MaximumWorkingSetSize", ctypes.c_size_t), ("ActiveProcessLimit", wintypes.DWORD),
                ("Affinity", ctypes.c_size_t), ("PriorityClass", wintypes.DWORD),
                ("SchedulingClass", wintypes.DWORD)]


class _IoCounters(ctypes.Structure):
    _fields_ = [(n, ctypes.c_uint64) for n in ("ReadOperationCount", "WriteOperationCount", "OtherOperationCount",
                                              "ReadTransferCount", "WriteTransferCount", "OtherTransferCount")]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [("BasicLimitInformation", _BasicLimits), ("IoInfo", _IoCounters),
                ("ProcessMemoryLimit", ctypes.c_size_t), ("JobMemoryLimit", ctypes.c_size_t),
                ("PeakProcessMemoryUsed", ctypes.c_size_t), ("PeakJobMemoryUsed", ctypes.c_size_t)]


def _kernel32():
    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.CreateJobObjectW.restype = wintypes.HANDLE
    k.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    k.SetInformationJobObject.argtypes = (wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD)
    k.OpenProcess.restype = wintypes.HANDLE
    k.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
    k.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    k.TerminateJobObject.argtypes = (wintypes.HANDLE, wintypes.UINT)
    k.CloseHandle.argtypes = (wintypes.HANDLE,)
    return k


def _create_job() -> int:
    """A new unnamed job whose processes all end when its last handle closes. OSError if it can't be made."""
    k = _kernel32()
    job = k.CreateJobObjectW(None, None)
    if not job:
        raise ctypes.WinError(ctypes.get_last_error())
    info = _ExtendedLimits()
    info.BasicLimitInformation.LimitFlags = _KILL_ON_JOB_CLOSE
    if not k.SetInformationJobObject(job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(info), ctypes.sizeof(info)):
        err = ctypes.get_last_error()
        k.CloseHandle(job)
        raise ctypes.WinError(err)
    return job


class ProcessJob:
    """One session's job. Never raises from assign/terminate/close: a failure leaves the session as it was before
    jobs (the child is still killed by kill(); only its detached descendants may outlive it)."""

    def __init__(self):
        self._handle = 0
        try:
            self._handle = _create_job()
        except OSError as e:
            log.warning("no job object for this session (%s): its children may outlive it", e)

    def assign(self, pid: int) -> bool:
        """Put the process (and so everything it starts from now on) in the job."""
        if not self._handle:
            return False
        try:
            k = _kernel32()
            proc = k.OpenProcess(_PROCESS_SET_QUOTA | _PROCESS_TERMINATE, False, int(pid))
            if not proc:
                return False
            try:
                ok = bool(k.AssignProcessToJobObject(self._handle, proc))
                if not ok:
                    log.warning("could not put process %s in its job (error %s)", pid, ctypes.get_last_error())
                return ok
            finally:
                k.CloseHandle(proc)
        except Exception:
            return False

    def terminate(self) -> None:
        """End every process in the job."""
        if self._handle:
            try:
                _kernel32().TerminateJobObject(self._handle, 1)
            except Exception:
                pass

    def close(self) -> None:
        """Let go of the job; with its handle gone, anything still in it ends (kill on close)."""
        handle, self._handle = self._handle, 0
        if handle:
            try:
                _kernel32().CloseHandle(handle)
            except Exception:
                pass
