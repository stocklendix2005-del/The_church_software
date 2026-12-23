"""Custom error handlers. They never include exception details or tracebacks."""
from django.http import HttpResponseServerError
from django.shortcuts import render
from django.template.loader import render_to_string


def error_403(request, exception=None):
    return render(request, "errors/403.html", status=403)


def error_404(request, exception=None):
    return render(request, "errors/404.html", status=404)


def error_500(request):
    # Rendered without request context so a broken context processor or database
    # cannot cause a second failure while reporting the first one.
    return HttpResponseServerError(render_to_string("errors/500.html"))


def csrf_failure(request, reason=""):
    return render(request, "errors/403.html", status=403)
