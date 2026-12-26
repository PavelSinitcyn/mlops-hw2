"""Look up a four-component feature vector for an explicit feature key."""
import json
import os

from redis.asyncio import Redis

db = Redis(host=os.environ.get("DB_HOST", "features"),
           port=int(os.environ.get("DB_PORT", "6379")),
           username=os.environ.get("DB_USER", "default"),
           password=os.environ.get("DB_PASSWORD"),
           socket_connect_timeout=1, socket_timeout=1,
           decode_responses=True)


async def lookup(key):
    if not isinstance(key, str) or not 1 <= len(key) <= 64:
        raise ValueError("Invalid feature key")
    data = await db.get("iris:" + key)
    if data is None:
        raise KeyError(key)
    return json.loads(data)
