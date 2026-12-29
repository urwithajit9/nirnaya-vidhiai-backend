"""Runs the backend on Modal: modal deploy modal_app.py (from this folder)."""

import modal

image = (
    modal.Image.debian_slim(python_version="3.12")
    .pip_install_from_requirements("requirements.txt")
    # Store the search model in the image, so a cold start downloads nothing.
    .run_commands(
        "python -c \"from sentence_transformers import SentenceTransformer; SentenceTransformer('all-MiniLM-L6-v2')\""
    )
    .env({"HF_HUB_OFFLINE": "1"})
)
# Only the code folders are copied, so .env never reaches the image.
for folder in ("api", "core", "hs"):
    image = image.add_local_dir(folder, f"/root/{folder}", ignore=["**/__pycache__"])

app = modal.App("nirnayo-backend", image=image)


@app.function(secrets=[modal.Secret.from_name("nirnayo-backend")])
def migrate():
    """Creates or updates the user tables: modal run modal_app.py::migrate"""
    import os

    os.environ.setdefault("DJANGO_SETTINGS_MODULE", "core.settings")
    from django.core.management import execute_from_command_line

    execute_from_command_line(["manage.py", "migrate", "api"])


# shortcut: one container keeps costs capped and rate limits exact, raise max_containers
# (and move the throttle to a shared cache) when requests start to queue
@app.function(
    secrets=[modal.Secret.from_name("nirnayo-backend")],
    cpu=0.5,
    memory=1024,
    timeout=300,
    min_containers=0,
    max_containers=1,
    scaledown_window=300,
)
@modal.concurrent(max_inputs=8)
@modal.wsgi_app(label="nirnayo-api")
def web():
    from core.wsgi import application
    from api.services.vector_service import VectorService

    VectorService.get_model()
    return application
