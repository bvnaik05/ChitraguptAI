import os
from contextlib import asynccontextmanager

from opentelemetry import trace
from opentelemetry.trace import SpanKind, Status, StatusCode


tracer = trace.get_tracer(__name__)


@asynccontextmanager
async def lifespan(_app):
    if os.environ.get("CHITRAGUPT_TRACE_STDOUT") != "1":
        yield
        return

    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor, ConsoleSpanExporter

    provider = TracerProvider(resource=Resource({"service.name": "chitragupt-api"}))
    provider.add_span_processor(BatchSpanProcessor(ConsoleSpanExporter()))
    trace.set_tracer_provider(provider)
    try:
        yield
    finally:
        provider.shutdown()


async def trace_request(request, call_next):
    if request.url.path in ("/health/live", "/health/ready"):
        return await call_next(request)
    with tracer.start_as_current_span(
        "http.request", kind=SpanKind.SERVER, record_exception=False, set_status_on_exception=False,
    ) as span:
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            if span.is_recording():
                response.headers["X-Trace-Id"] = f"{span.get_span_context().trace_id:032x}"
            return response
        finally:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            method = request.method
            if method not in ("GET", "HEAD", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"):
                method = "_OTHER"
            span.set_attributes({
                "http.request.method": method,
                "http.route": route,
                "http.response.status_code": status,
            })
            if status >= 500:
                span.set_status(Status(StatusCode.ERROR))
