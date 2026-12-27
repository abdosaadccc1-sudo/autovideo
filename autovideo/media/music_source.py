"""Legacy import surface for the disabled background-music downloader."""


def ensure(work=None, log=print):
    """Return no track and never download music."""
    log("MUSIC: background music disabled; no track downloaded")
    return None
