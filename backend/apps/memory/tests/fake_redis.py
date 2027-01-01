import json

from redis.exceptions import ConnectionError as RedisConnectionError

from apps.memory.services.edit_lock import RELEASE_SCRIPT, RENEW_SCRIPT


class FakeRedisPipeline:
    def __init__(self, client):
        self.client = client
        self.commands = []

    def get(self, key):
        self.commands.append(key)
        return self

    def execute(self):
        self.client._raise_if_down()
        values = [self.client.data.get(key) for key in self.commands]
        self.commands.clear()
        return values


class FakeRedis:
    def __init__(self):
        self.data = {}
        self.ttls = {}
        self.fail = False

    def _raise_if_down(self):
        if self.fail:
            raise RedisConnectionError('redis unavailable')

    def set(self, key, value, nx=False, ex=None):
        self._raise_if_down()
        if nx and key in self.data:
            return None
        self.data[key] = value
        if ex is not None:
            self.ttls[key] = int(ex)
        return True

    def get(self, key):
        self._raise_if_down()
        return self.data.get(key)

    def eval(self, script, numkeys, key, *args):
        self._raise_if_down()
        raw = self.data.get(key)
        if not raw:
            return 0
        payload = json.loads(raw)
        token = args[0]
        if payload.get('token') != token:
            return 0
        if script == RENEW_SCRIPT:
            self.ttls[key] = int(args[1])
            return 1
        if script == RELEASE_SCRIPT:
            del self.data[key]
            self.ttls.pop(key, None)
            return 1
        raise AssertionError('Unexpected Redis script')

    def pipeline(self, transaction=False):
        return FakeRedisPipeline(self)
