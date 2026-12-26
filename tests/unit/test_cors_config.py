# Copyright 2015 Vladimir Rutsky <vladimir@rutsky.org>
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""aiohttp_cors.cors_config unit tests."""

import asyncio

import pytest

from aiohttp import hdrs, test_utils, web
from aiohttp_cors import CorsConfig, CorsViewMixin, ResourceOptions


async def _handler(request):
    return web.Response(text="Done")


class _View(web.View, CorsViewMixin):

    async def get(self):
        return web.Response(text="Done")


@pytest.fixture
def app():
    return web.Application()


@pytest.fixture
def cors(app):
    return CorsConfig(app, defaults={"*": ResourceOptions()})


@pytest.fixture
def get_route(app):
    return app.router.add_route("GET", "/get_path", _handler)


@pytest.fixture
def options_route(app):
    return app.router.add_route("OPTIONS", "/options_path", _handler)


def test_add_options_route(app, cors, options_route):
    """Test configuring OPTIONS route"""
    with pytest.raises(ValueError, match="already has OPTIONS handler"):
        cors.add(options_route.resource)


def test_plain_named_route(app, cors):
    """Test adding plain named route."""
    # Adding CORS routes should not introduce new named routes.
    assert len(app.router.keys()) == 0
    route = app.router.add_route("GET", "/{name}", _handler, name="dynamic_named_route")
    assert len(app.router.keys()) == 1
    cors.add(route)
    assert len(app.router.keys()) == 1


def test_dynamic_named_route(app, cors):
    """Test adding dynamic named route."""
    assert len(app.router.keys()) == 0
    route = app.router.add_route("GET", "/{name}", _handler, name="dynamic_named_route")
    assert len(app.router.keys()) == 1
    cors.add(route)
    assert len(app.router.keys()) == 1


def test_static_named_route(app, cors):
    """Test adding dynamic named route."""
    assert len(app.router.keys()) == 0
    route = app.router.add_static("/file", "/", name="dynamic_named_route")
    assert len(app.router.keys()) == 1
    cors.add(route)
    assert len(app.router.keys()) == 1


def test_static_resource(app, cors):
    """Test adding static resource."""
    assert len(app.router.keys()) == 0
    app.router.add_static("/file", "/", name="dynamic_named_route")
    assert len(app.router.keys()) == 1
    for resource in list(app.router.resources()):
        if isinstance(resource, web.StaticResource):
            cors.add(resource)
    assert len(app.router.keys()) == 1


def test_web_view_resource(app, cors):
    """Test adding resource with web.View as handler"""
    assert len(app.router.keys()) == 0
    route = app.router.add_route("GET", "/{name}", _View, name="dynamic_named_route")
    assert len(app.router.keys()) == 1
    cors.add(route)
    assert len(app.router.keys()) == 1


def test_web_view_warning(app, cors):
    """Test adding resource with web.View as handler"""
    route = app.router.add_route("*", "/", _View)
    with pytest.warns(DeprecationWarning):
        cors.add(route, webview=True)


def test_disable_bare_view(app, cors):
    class View(web.View):
        pass

    route = app.router.add_route("*", "/", View)
    with pytest.raises(ValueError):
        cors.add(route)


def test_any_method_route(app, cors):
    """Test adding a non-view route registered with '*' method."""
    route = app.router.add_route("*", "/graphql", _handler)
    cors.add(route)
    assert len(app.router.keys()) == 0

    async def verify():
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            preflight = await client.options(
                "/graphql",
                headers={
                    hdrs.ORIGIN: "http://example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "POST",
                },
            )
            assert preflight.status == 200
            assert (
                preflight.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://example.org"
            )
            assert preflight.headers.get(hdrs.ACCESS_CONTROL_ALLOW_METHODS) == "POST"

            resp = await client.post(
                "/graphql", headers={hdrs.ORIGIN: "http://example.org"}
            )
            assert resp.status == 200
            assert (
                resp.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://example.org"
            )

    asyncio.run(verify())


def test_any_method_route_per_route_config(app):
    """Test per-route CORS config on a '*' route when resource was added first."""
    cors = CorsConfig(app)
    resource = cors.add(app.router.add_resource("/graphql"))
    cors.add(
        resource.add_route("*", _handler),
        {"http://client.example.org": ResourceOptions()},
    )

    async def verify():
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            preflight = await client.options(
                "/graphql",
                headers={
                    hdrs.ORIGIN: "http://client.example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "POST",
                },
            )
            assert preflight.status == 200
            assert (
                preflight.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://client.example.org"
            )

            resp = await client.post(
                "/graphql", headers={hdrs.ORIGIN: "http://client.example.org"}
            )
            assert resp.status == 200
            assert (
                resp.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://client.example.org"
            )

    asyncio.run(verify())


def test_any_method_with_existing_options_route(app, cors):
    """Explicit OPTIONS handler alongside '*' still raises ValueError."""
    resource = app.router.add_resource("/graphql")
    resource.add_route("OPTIONS", _handler)
    resource.add_route("*", _handler)
    with pytest.raises(ValueError, match="already has OPTIONS handler"):
        cors.add(resource)


def test_any_method_route_next_to_other_route(app, cors):
    """Test '*' route of a resource that has another route."""
    app.router.add_route("GET", "/graphql", _handler)
    route = app.router.add_route("*", "/graphql", _handler)
    with pytest.raises(ValueError, match="already has a '\\*' handler"):
        cors.add(route)


async def test_any_method_route_config_not_shared(app, aiohttp_client):
    """Test that config of '*' route does not apply to other routes."""
    cors = CorsConfig(app)
    resource = cors.add(app.router.add_resource("/graphql"))
    resource.add_route("GET", _handler)
    cors.add(
        resource.add_route("*", _handler),
        {"http://client.example.org": ResourceOptions()},
    )
    client = await aiohttp_client(app)

    origin = "http://client.example.org"
    for method, allowed, status in (("GET", None, 403), ("POST", origin, 200)):
        headers = {hdrs.ORIGIN: origin}
        resp = await client.request(method, "/graphql", headers=headers)
        assert resp.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN) == allowed, method

        headers[hdrs.ACCESS_CONTROL_REQUEST_METHOD] = method
        resp = await client.options("/graphql", headers=headers)
        assert resp.status == status, method


async def test_any_method_route_after_other_resource(app, cors, aiohttp_client):
    """Test preflight when another resource handles one of the methods."""
    app.router.add_route("DELETE", "/graphql", _handler)
    app.router.add_route("GET", "/", _handler)
    cors.add(app.router.add_route("*", "/graphql", _handler))
    client = await aiohttp_client(app)

    for method, status in (("POST", 200), ("DELETE", 403), ("*", 403)):
        headers = {
            hdrs.ORIGIN: "http://example.org",
            hdrs.ACCESS_CONTROL_REQUEST_METHOD: method,
        }
        resp = await client.options("/graphql", headers=headers)
        assert resp.status == status, method
