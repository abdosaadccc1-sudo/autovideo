"""fcntl shim for Windows.

The autovideo project was written on Android/Termux where fcntl exists.
Windows has no fcntl module, so importing it crashes the pipeline.
This shim provides the same names with no-op advisory locking, which is
enough for a single-instance setup on one machine.
"""

LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8

F_RDLCK = 0
F_WRLCK = 1
F_UNLCK = 2
F_GETLK = 5
F_SETLK = 6
F_SETLKW = 7

SEEK_SET = 0
SEEK_CUR = 1
SEEK_END = 2


def flock(fd, operation):
    """No-op advisory lock (always succeeds)."""
    return None


def lockf(fd, cmd, length=0, start=0, whence=0):
    return None


def fcntl(fd, cmd, arg=0):
    return 0


def ioctl(fd, request, arg=0, mutate_flag=True):
    return 0


def __getattr__(name):
    # Any constant we did not declare resolves to 0 instead of raising.
    return 0
