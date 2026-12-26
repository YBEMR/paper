"""Use D283's original dual-availability fallback after Exact's exact_menu, only on empty."""
import types
import candidate as original
local=original.local
old_menu=original.old_menu
old_modes=original.old_modes
# Rebind just the regular feeder of generate. The function returns immediately
# for non-empty regular menus, before the two-label prefix pass.
generate=types.FunctionType(original.generate.__code__,
    dict(original.generate.__globals__,build_menu=old_menu),name='generate')
assert generate.__globals__['prefixes']is original.prefixes
def menu(n,dl,tail):
    # Exact constructs its own conventional modes unmodified. Decode stored
    # assignments only in the downstream per-request mode callback.
    local.modes=old_modes
    try:
        z=generate(n,dl,tail,original.explicit,original.log)
    finally:
        local.modes=decode
    original.menus[n]=len(z)
    return z
def decode(j,ix,recipe):
    if recipe[2+(len(recipe)-2)//3]>=0:return old_modes(j,ix,recipe)
    return original.assignment(j,ix,recipe)
def enable(family):
    original.enable(family=='Hybrid')
    if family=='ExactPlus':
        local.exact_menu=menu
        local.modes=decode
    assert local.exact_menu is {'Exact':old_menu,'ExactPlus':menu,'Hybrid':original.menu}[family]
    assert local.modes is {'Exact':old_modes,'ExactPlus':decode,'Hybrid':original.assignment}[family]
