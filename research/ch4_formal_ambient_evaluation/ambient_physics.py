"""Bind the registered ambient temperature at the frozen post-search handoff."""
import inspect


def install(tr, temperature):
    """Call once inside the isolated timed child, before constructing its instance.

    The registered Flow already passes the ambient boundary to search, native
    scheduling and certification. Only the fourth-engine constructor in build
    overwrites that boundary. Keep the frozen pre/postconditions and replayer.
    """
    if temperature not in (25, 35, 45):
        raise ValueError(f"Unregistered ambient temperature {temperature}")
    if temperature == 35:
        return
    native_build = tr.m.build
    source = inspect.getsource(native_build)
    old = 'fourth.CFG["instances"][case]=[list(obj["word"]),1,35,1]'
    new = 'fourth.CFG["instances"][case]=[list(obj["word"]),1,obj["ambient"],1]'
    if source.count(old) != 1:
        raise RuntimeError("The frozen m6a handoff boundary no longer matches the audited source")
    local = {}
    exec(compile(source.replace(old,new),"<registered ambient in frozen m6a build>","exec"),
         native_build.__globals__, local)
    tr.m.build = local["build"]

