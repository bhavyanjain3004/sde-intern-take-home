"""FastAPI application factory, routes, and safe exception mapping."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Path as ApiPath, Request
from fastapi.exceptions import RequestValidationError
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import authenticate_caller
from app.registry import TOOL_REGISTRY, get_tool_catalog
from app.responses import ToolDomainError, error_response, success_response
from app.schemas import (
    ToolCatalogItem,
    ToolErrorResponse,
    ToolRequest,
    ToolSuccessResponse,
)
from app.store import Store

logger = logging.getLogger("alcovia.tools")


def create_app(
    data_dir: Path | None = None,
    log_path: Path | None = None,
    *,
    clean_start_on_lifespan: bool = False,
) -> FastAPI:
    """Create the FastAPI application with an isolated Store and strict error mapping."""

    @asynccontextmanager
    async def lifespan(application: FastAPI):
        if clean_start_on_lifespan:
            application.state.store.reset()
        yield

    application = FastAPI(title="Alcovia Tool Layer", lifespan=lifespan)
    application.state.store = Store(data_dir=data_dir, log_path=log_path)

    @application.exception_handler(RequestValidationError)
    async def handle_request_validation_error(
        request: Request, exc: RequestValidationError
    ) -> JSONResponse:
        return error_response("invalid_request", "Invalid request.", status_code=400)

    @application.exception_handler(StarletteHTTPException)
    async def handle_http_exception(
        request: Request, exc: StarletteHTTPException
    ) -> JSONResponse:
        if exc.status_code == 404:
            return error_response("not_found", "Not found.", status_code=404)
        return error_response("invalid_request", "Invalid request.", status_code=exc.status_code)

    @application.exception_handler(Exception)
    async def handle_unexpected_exception(
        request: Request, exc: Exception
    ) -> JSONResponse:
        logger.error("Unhandled server error (%s)", type(exc).__name__)
        return error_response("invalid_request", "Internal server error.", status_code=500)

    @application.get(
        "/tools",
        response_model=list[ToolCatalogItem],
        responses={
            500: {"model": ToolErrorResponse, "description": "Unexpected internal server error."}
        },
    )
    def list_tools() -> list[dict[str, Any]]:
        return get_tool_catalog()

    @application.post(
        "/reset",
        response_model=ToolSuccessResponse,
        responses={
            500: {"model": ToolErrorResponse, "description": "Unexpected internal server error."}
        },
    )
    def reset_store(request: Request) -> JSONResponse:
        store: Store = request.app.state.store
        store.reset()
        return success_response({})

    @application.post(
        "/tools/{tool_name}",
        response_model=ToolSuccessResponse | ToolErrorResponse,
        response_description="Tool result (ok: true) or business-level refusal (ok: false).",
        responses={
            400: {
                "model": ToolErrorResponse,
                "description": "Malformed JSON, invalid request envelope, or invalid tool arguments.",
            },
            404: {
                "model": ToolErrorResponse,
                "description": "Unknown tool name.",
            },
            500: {
                "model": ToolErrorResponse,
                "description": "Unexpected internal server error.",
            },
        },
    )
    def invoke_tool(
        request: Request,
        req: ToolRequest,
        tool_name: str = ApiPath(
            description="Registered tool name (see GET /tools).",
            examples=["list_students"],
        ),
    ) -> JSONResponse:
        spec = TOOL_REGISTRY.get(tool_name)
        if spec is None:
            return error_response("not_found", "Unknown tool.", status_code=404)

        store: Store = request.app.state.store
        try:
            with store.lock:
                caller = authenticate_caller(store, req.caller_id, req.role)
                try:
                    args = spec.args_model.model_validate(req.args)
                except ValidationError:
                    return error_response(
                        "invalid_request", "Invalid tool arguments.", status_code=400
                    )
                data = spec.handler(store, caller, args)
        except ToolDomainError as exc:
            return error_response(exc.code, exc.message, status_code=exc.status_code)

        return success_response(data)

    def custom_openapi() -> dict[str, Any]:
        if application.openapi_schema:
            return application.openapi_schema
        schema = get_openapi(
            title=application.title,
            version=application.version,
            routes=application.routes,
        )
        tool_post = (
            schema.get("paths", {})
            .get("/tools/{tool_name}", {})
            .get("post", {})
            .get("responses", {})
        )
        tool_post.pop("422", None)
        comp_schemas = schema.get("components", {}).get("schemas", {})
        comp_schemas.pop("HTTPValidationError", None)
        comp_schemas.pop("ValidationError", None)
        application.openapi_schema = schema
        return application.openapi_schema

    application.openapi = custom_openapi  # type: ignore[method-assign]

    return application


app = create_app(clean_start_on_lifespan=True)
