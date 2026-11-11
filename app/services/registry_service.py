import ipaddress
from urllib.parse import urlparse

import httpx

from app.core.config import settings
from app.models.entities import Project


def validate_project_url(base_url: str, incoming_path: str) -> str:
    parsed = urlparse(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("base_url must be an absolute http or https URL")
    if parsed.username or parsed.password:
        raise ValueError("base_url must not contain credentials")
    hostname = (parsed.hostname or "").casefold().rstrip(".")

    is_production = settings.app_env.lower() in {"production", "prod"}
    # Dev-only escape hatch: allow localhost/private downstream URLs.
    # Ignored in production, even if the flag is set.
    allow_private = settings.allow_private_downstream and not is_production

    if not allow_private:
        if hostname in {"localhost", "host.docker.internal"} or hostname.endswith(
            (".local", ".internal")
        ):
            raise ValueError("base_url must not target a private or internal host")
        try:
            address = ipaddress.ip_address(hostname)
        except ValueError:
            address = None
        if address and (address.is_private or address.is_loopback or address.is_link_local):
            raise ValueError("base_url must not target a private or internal IP address")

    if is_production and parsed.scheme != "https":
        raise ValueError("base_url must use https in production")
    if not incoming_path.startswith("/"):
        raise ValueError("incoming_path must start with '/'")
    return base_url.rstrip("/") + incoming_path


async def check_project_health(project: Project) -> dict:
    validate_project_url(project.base_url, project.incoming_path)
    try:
        async with httpx.AsyncClient(timeout=5) as client:
            response = await client.get(project.base_url.rstrip("/"))
    except httpx.RequestError as error:
        return {
            "healthy": False,
            "reachable": False,
            "url": project.base_url,
            "error": f"{type(error).__name__}: {error}",
        }

    return {
        "healthy": response.status_code < 400,
        "reachable": response.status_code < 500,
        "url": project.base_url,
        "status_code": response.status_code,
        "response": response.text[:500],
    }