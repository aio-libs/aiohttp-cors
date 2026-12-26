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
from aiohttp_cors import CorsConfig, CorsViewMixin, ResourceOptions, setup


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


def test_unmerged_resources_preflight(app):
    """Test preflight when separate resources share the same path."""
    cors = CorsConfig(app)
    post_route = app.router.add_route("POST", "/a", _handler)
    get_route = app.router.add_route("GET", "/b", _handler)
    put_route = app.router.add_route("PUT", "/a", _handler)

    cors.add(post_route, {"http://post.example.org": ResourceOptions()})
    cors.add(get_route, {"http://get.example.org": ResourceOptions()})
    cors.add(put_route, {"http://put.example.org": ResourceOptions()})

    async def verify():
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            resp_post = await client.options(
                "/a",
                headers={
                    hdrs.ORIGIN: "http://post.example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "POST",
                },
            )
            assert resp_post.status == 200
            assert (
                resp_post.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://post.example.org"
            )

            resp_put = await client.options(
                "/a",
                headers={
                    hdrs.ORIGIN: "http://put.example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "PUT",
                },
            )
            assert resp_put.status == 200
            assert (
                resp_put.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://put.example.org"
            )

            resp_delete = await client.options(
                "/a",
                headers={
                    hdrs.ORIGIN: "http://put.example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "DELETE",
                },
            )
            assert resp_delete.status == 403

    asyncio.run(verify())


def test_overlapping_dynamic_resources_preflight(app, cors):
    """Test preflight when a generic dynamic resource precedes a specific one."""
    generic = app.router.add_resource("/items/{a}/{b}")
    cors.add(generic.add_route("GET", _handler))

    specific = app.router.add_resource("/items/{a}/merge")
    cors.add(specific.add_route("PUT", _handler))

    async def verify():
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            resp = await client.options(
                "/items/123/merge",
                headers={
                    hdrs.ORIGIN: "http://example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "PUT",
                },
            )
            assert resp.status == 200
            assert (
                resp.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://example.org"
            )

            resp_denied = await client.options(
                "/items/123/other",
                headers={
                    hdrs.ORIGIN: "http://example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "PUT",
                },
            )
            assert resp_denied.status == 403

    asyncio.run(verify())


def test_unmerged_resource_without_cors_denied(app, cors):
    """Preflight must deny a method handled by a non-CORS resource."""
    cors.add(app.router.add_route("POST", "/a", _handler))
    cors.add(app.router.add_route("GET", "/b", _handler))
    app.router.add_route("PUT", "/a", _handler)

    async def verify():
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            resp = await client.options(
                "/a",
                headers={
                    hdrs.ORIGIN: "http://example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "PUT",
                },
            )
            assert resp.status == 403

    asyncio.run(verify())


def test_unmerged_resources_with_web_view_preflight(app):
    """Test preflight for method-specific and wildcard web.View routes."""
    cors = setup(app)

    class PutView(web.View, CorsViewMixin):
        cors_config = {"http://view.example.org": ResourceOptions()}

        async def put(self):
            return web.Response(text="Done")

    cors.add(
        app.router.add_route("POST", "/a", _handler),
        {"http://post.example.org": ResourceOptions()},
    )
    cors.add(app.router.add_route("GET", "/b", _handler))
    cors.add(app.router.add_route("*", "/a", PutView))
    cors.add(
        app.router.add_route("GET", "/single", _View),
        {"http://explicit.example.org": ResourceOptions()},
    )

    async def verify():
        async with test_utils.TestClient(test_utils.TestServer(app)) as client:
            resp_view = await client.options(
                "/a",
                headers={
                    hdrs.ORIGIN: "http://view.example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "PUT",
                },
            )
            assert resp_view.status == 200
            assert (
                resp_view.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://view.example.org"
            )

            resp_missing = await client.options(
                "/a",
                headers={
                    hdrs.ORIGIN: "http://view.example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "DELETE",
                },
            )
            assert resp_missing.status == 403

            resp_method_view = await client.options(
                "/single",
                headers={
                    hdrs.ORIGIN: "http://explicit.example.org",
                    hdrs.ACCESS_CONTROL_REQUEST_METHOD: "GET",
                },
            )
            assert resp_method_view.status == 200
            assert (
                resp_method_view.headers.get(hdrs.ACCESS_CONTROL_ALLOW_ORIGIN)
                == "http://explicit.example.org"
            )

    asyncio.run(verify())


async def _preflight(client, path, origin, method, **kwargs):
    headers = {hdrs.ORIGIN: origin, hdrs.ACCESS_CONTROL_REQUEST_METHOD: method}
    return await client.options(path, headers=headers, **kwargs)


async def test_web_view_preflight_uses_resource_config(app, aiohttp_client):
    """Test preflight for wildcard web.View allowed by options of its resource."""
    cors = setup(app)
    resource = cors.add(
        app.router.add_resource("/a"),
        {"http://example.org": ResourceOptions(allow_methods="*")},
    )
    cors.add(resource.add_route("*", _View))
    client = await aiohttp_client(app)

    resp = await _preflight(client, "/a", "http://example.org", "GET")
    assert resp.status == 200


async def test_web_view_preflight_checks_allow_methods(app, aiohttp_client):
    """Test preflight for wildcard web.View without explicit configuration."""

    class View(_View):
        cors_config = {"http://example.org": ResourceOptions()}

        async def put(self):
            return web.Response(text="Done")

    cors = setup(app)
    resource = cors.add(
        app.router.add_resource("/a"),
        {"http://example.org": ResourceOptions(allow_methods=["GET"])},
    )
    resource.add_route("*", View)
    client = await aiohttp_client(app)

    resp = await _preflight(client, "/a", "http://example.org", "GET")
    assert resp.status == 200
    resp = await _preflight(client, "/a", "http://example.org", "PUT")
    assert resp.status == 403


async def test_sub_app_preflight(app, aiohttp_client):
    """Test preflight for a method that a sub-application handles."""
    sub_app = web.Application()
    setup(sub_app).add(
        sub_app.router.add_route("PUT", "/a", _handler),
        {"http://example.org": ResourceOptions(max_age=600)},
    )
    cors = setup(app, defaults={"*": ResourceOptions(allow_methods="*")})
    cors.add(app.router.add_route("POST", "/api/a", _handler))
    app.add_subapp("/api", sub_app)
    client = await aiohttp_client(app)

    resp = await _preflight(client, "/api/a", "http://example.org", "PUT")
    assert resp.status == 200
    assert resp.headers[hdrs.ACCESS_CONTROL_MAX_AGE] == "600"


async def test_preflight_after_body_was_read(aiohttp_client):
    """Test preflight when a middleware reads the request body."""

    @web.middleware
    async def read_body(request, handler):
        await request.read()
        return await handler(request)

    app = web.Application(middlewares=[read_body])
    cors = CorsConfig(app, defaults={"*": ResourceOptions()})
    cors.add(app.router.add_route("PUT", "/a", _handler))
    client = await aiohttp_client(app)

    resp = await _preflight(client, "/a", "http://example.org", "PUT")
    assert resp.status == 200
    resp = await _preflight(client, "/a", "http://example.org", "PUT", data=b"body")
    assert resp.status == 403
