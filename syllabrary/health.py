"""A health check URL for load balancers and container platforms."""

from django.db import connection
from django.http import HttpResponse


class HealthCheckMiddleware:
    """Answer GET /healthz with 200 "ok" when the database is reachable.

    It runs before Django checks the Host header, because platforms such as
    AWS load balancers and Kubernetes probe the container by IP address.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path == "/healthz" and request.method in ("GET", "HEAD"):
            try:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1")
            except Exception:
                return HttpResponse("database unavailable", status=503, content_type="text/plain")
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)
