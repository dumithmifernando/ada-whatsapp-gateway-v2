import hashlib
import hmac
import json
import secrets
from dataclasses import dataclass
from fastapi import Depends, Header, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.key_hashing import verify_api_key
from app.db.session import get_db
from app.models.entities import Project, Reseller


def _safe_equal(a: str | None, b: str | None) -> bool:
    if not a or not b:
        return False
    return secrets.compare_digest(a, b)


def sign_reseller_webhook(secret: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()


def verify_reseller_webhook_signature(secret: str, body: bytes, signature: str | None) -> bool:
    if not signature:
        return False
    return hmac.compare_digest(sign_reseller_webhook(secret, body), signature)


@dataclass(frozen=True)
class TenantContext:
    scope: str
    project: Project | None = None
    reseller: Reseller | None = None


def project_scopes(project: Project) -> set[str]:
    if not project.api_key_scopes_json:
        return {"internal:text", "internal:voice"} if project.tenant_type == "internal" else set()
    try:
        scopes = json.loads(project.api_key_scopes_json)
    except (TypeError, json.JSONDecodeError):
        return set()
    return {str(scope) for scope in scopes} if isinstance(scopes, list) else set()


def ensure_project_scope(project: Project, scope: str) -> None:
    if scope not in project_scopes(project):
        raise HTTPException(status_code=403, detail=f"Missing required scope: {scope}")
    category = scope.split(":", 1)[0]
    if project.tenant_type != category:
        raise HTTPException(status_code=403, detail="API key scope does not match tenant type")


def require_scope(scope: str):
    """Create a dependency that authenticates a project key and checks one scope."""
    async def dependency(
        db: AsyncSession = Depends(get_db),
        x_project_code: str | None = Header(default=None),
        x_project_key: str | None = Header(default=None),
        x_admin_key: str | None = Header(default=None),
    ) -> TenantContext:
        if scope == "admin":
            if not _safe_equal(x_admin_key, settings.admin_api_key):
                raise HTTPException(status_code=403, detail="Missing required scope: admin")
            return TenantContext(scope=scope)
        project = await authenticate_project(db, x_project_code, x_project_key)
        ensure_project_scope(project, scope)
        reseller = None
        if project.api_key_reseller_id is not None:
            reseller = (
                await db.execute(select(Reseller).where(Reseller.id == project.api_key_reseller_id))
            ).scalar_one_or_none()
        return TenantContext(scope=scope, project=project, reseller=reseller)

    return dependency


def require_quota(scope: str, units: int = 1):
    async def dependency(
        db: AsyncSession = Depends(get_db),
        x_project_code: str | None = Header(default=None),
        x_project_key: str | None = Header(default=None),
        x_admin_key: str | None = Header(default=None),
    ) -> TenantContext:
        context = await require_scope(scope)(
            db=db,
            x_project_code=x_project_code,
            x_project_key=x_project_key,
            x_admin_key=x_admin_key,
        )
        if context.project is not None and context.project.tenant_type == "reseller":
            from app.services.metering import enforce_reseller_quota
            await enforce_reseller_quota(db, context.project, units)
        return context

    return dependency


def require_any_scope(scopes: list[str]):
    async def dependency(
        db: AsyncSession = Depends(get_db),
        x_project_code: str | None = Header(default=None),
        x_project_key: str | None = Header(default=None),
    ) -> TenantContext:
        project = await authenticate_project(db, x_project_code, x_project_key)
        if not any(scope in project_scopes(project) for scope in scopes):
            raise HTTPException(status_code=403, detail=f"Missing required scope: one of {scopes}")
        if project.tenant_type != "reseller":
            raise HTTPException(status_code=403, detail="A reseller tenant is required")
        reseller = (
            await db.execute(select(Reseller).where(Reseller.id == project.api_key_reseller_id))
        ).scalar_one_or_none()
        if reseller is None:
            raise HTTPException(status_code=403, detail="Reseller account is not configured")
        return TenantContext(scope=next(scope for scope in scopes if scope in project_scopes(project)), project=project, reseller=reseller)

    return dependency


async def require_admin_key(x_admin_key: str | None = Header(default=None)):
    if not _safe_equal(x_admin_key, settings.admin_api_key):
        raise HTTPException(status_code=401, detail="Invalid admin API key")


async def authenticate_project(
    db: AsyncSession,
    project_code: str | None,
    project_key: str | None,
) -> Project:
    if not project_code or not project_key:
        raise HTTPException(status_code=401, detail="X-Project-Code and X-Project-Key are required")

    q = await db.execute(
        select(Project).where(
            Project.code == project_code,
            Project.enabled.is_(True),
            Project.archived_at.is_(None),
        )
    )
    project = q.scalar_one_or_none()
    if not project:
        raise HTTPException(status_code=404, detail="Project not found or disabled")

    if project.api_key_hash:
        valid = verify_api_key(project_key, project.api_key_hash)
    elif project.api_key:
        # Transitional fallback for databases before the key migration runs.
        valid = _safe_equal(project_key, project.api_key)
    else:
        valid = _safe_equal(project_key, settings.internal_shared_secret)
    if not valid:
        raise HTTPException(status_code=401, detail="Invalid project API key")
    return project
