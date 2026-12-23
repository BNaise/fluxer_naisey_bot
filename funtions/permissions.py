import functools
import os


def _owner_ids():
    # Read at call time so it works even if .env is loaded after this module is imported
    return {i.strip() for i in os.getenv("OWNER_IDS", "").split(",") if i.strip()}


def is_owner(ctx):
    return str(ctx.author.id) in _owner_ids()


def owner_only(func):
    @functools.wraps(func)
    async def wrapper(ctx, *args, **kwargs):
        if not is_owner(ctx):
            return  # silently ignore everyone else
        return await func(ctx, *args, **kwargs)
    return wrapper
