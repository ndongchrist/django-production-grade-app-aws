import os
import socket

from django.http import HttpResponse, JsonResponse

PAGE = """<!doctype html>
<html lang="fr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>DevOps 60 jours</title>
  <style>
    body {{ font-family: system-ui, sans-serif; background: #0f172a; color: #e2e8f0;
           display: grid; place-items: center; min-height: 100vh; margin: 0; }}
    .card {{ background: #1e293b; padding: 2.5rem 3rem; border-radius: 16px; text-align: center;
            box-shadow: 0 10px 30px rgba(0,0,0,.4); }}
    h1 {{ margin: 0 0 .5rem; }}
    .tag {{ display: inline-block; margin-top: 1rem; padding: .4rem .9rem; border-radius: 999px;
           background: #f97316; color: #0f172a; font-weight: 700; }}
    small {{ display: block; margin-top: 1rem; color: #94a3b8; }}
  </style>
</head>
<body>
  <div class="card">
    <h1>🚀 Déployé avec GitHub Actions par GoldenBrain</h1>
    <p>Django sur Amazon EKS — Jour 52/60</p>
    <span class="tag">Version {version}</span>
    <small>Servi par le pod {pod}</small>
  </div>
</body>
</html>"""


def home(request):
    version = os.environ.get("APP_VERSION", "locale")
    return HttpResponse(PAGE.format(version=version, pod=socket.gethostname()))


def health(request):
    # Kubernetes appelle cette URL pour savoir si le pod est prêt et en bonne santé
    return JsonResponse({"status": "ok"})
