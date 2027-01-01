import builtins

# FIXME: dirty hook for using logic without translations
# (see the same hook in src/codeplag/codeplagcli.py)
builtins.__dict__["_"] = builtins.__dict__.get("_", str)
