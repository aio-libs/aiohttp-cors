import collections
from collections.abc import Mapping
from typing import Any, Callable, Optional, TypeVar

from .preflight_handler import _PreflightHandler
from .resource_options import ResourceOptions

_F = TypeVar("_F", bound=Callable[..., Any])


def custom_cors(config: Mapping[str, ResourceOptions]) -> Callable[[_F], _F]:
    def wrapper(function):
        name = f"{function.__name__}_cors_config"
        setattr(function, name, config)
        return function

    return wrapper


class CorsViewMixin(_PreflightHandler):
    cors_config: Optional[Mapping[str, ResourceOptions]] = None

    @classmethod
    def get_request_config(cls, request, request_method):
        try:
            from . import APP_CONFIG_KEY

            cors = request.app[APP_CONFIG_KEY]
        except KeyError:
            raise ValueError("aiohttp-cors is not configured.")

        method = getattr(cls, request_method.lower(), None)

        if not method:
            raise KeyError()

        config_property_key = f"{request_method.lower()}_cors_config"

        custom_config = getattr(method, config_property_key, None)
        if not custom_config:
            custom_config = {}

        class_config = cls.cors_config
        if not class_config:
            class_config = {}

        return collections.ChainMap(custom_config, class_config, cors.defaults)

    async def _get_config(self, request, origin, request_method):
        return self.get_request_config(request, request_method)

    async def options(self):
        response = await self._preflight_handler(self.request)
        return response
