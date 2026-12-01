import base64
from typing import Any, Dict, Optional
import httpx

from app.core.config import get_settings
from app.models import Publication, Site


async def trigger_github_pages_deploy(
    site: Site,
    publication: Publication,
    generator_result: Dict[str, Any],
) -> Dict[str, Any]:
    """Dispara repository_dispatch en GitHub para que GitHub Actions actualice GitHub Pages."""
    settings = get_settings()

    if not site.github_owner or not site.github_repo:
        return {
            "dispatched": False,
            "status": "SKIPPED_NO_REPO",
            "reason": "El sitio no tiene github_owner/github_repo configurados",
        }

    if not settings.github_token:
        return {
            "dispatched": False,
            "status": "SKIPPED_NO_TOKEN",
            "reason": "GITHUB_TOKEN no configurado en el servidor",
        }

    url = f"https://api.github.com/repos/{site.github_owner}/{site.github_repo}/dispatches"
    headers = {
        "Authorization": f"Bearer {settings.github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    body = {
        "event_type": settings.github_dispatch_event_type,
        "client_payload": {
            "publication_id": publication.id,
            "site_slug": site.slug,
            "slug": publication.slug,
            "title": publication.title,
            "branch": site.github_branch,
            "build_id": generator_result.get("build_id"),
            "output_url": generator_result.get("output_url"),
            "checksum_sha256": generator_result.get("checksum_sha256"),
        },
    }

    try:
        async with httpx.AsyncClient(timeout=15.0) as client:
            resp = await client.post(url, headers=headers, json=body)
            if resp.status_code in (200, 201, 204):
                return {"dispatched": True, "status": "DISPATCHED"}
            return {
                "dispatched": False,
                "status": f"GITHUB_HTTP_{resp.status_code}",
                "detail": resp.text,
            }
    except httpx.HTTPError as exc:
        return {
            "dispatched": False,
            "status": "GITHUB_ERROR",
            "detail": str(exc),
        }


async def commit_file_to_github(
    site: Site,
    file_path: str,
    content_bytes: bytes,
    commit_message: str,
) -> Dict[str, Any]:
    """Crea o actualiza un archivo (imagen, JSON o HTML) directamente en el repo de GitHub Pages."""
    settings = get_settings()

    if not site.github_owner or not site.github_repo:
        return {"committed": False, "status": "SKIPPED_NO_REPO"}
    if not settings.github_token:
        return {"committed": False, "status": "SKIPPED_NO_TOKEN"}

    clean_path = file_path.lstrip("/")
    url = f"https://api.github.com/repos/{site.github_owner}/{site.github_repo}/contents/{clean_path}"
    headers = {
        "Authorization": f"Bearer {settings.github_token}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            # Obtener SHA actual si el archivo ya existe en la rama
            existing_sha: Optional[str] = None
            get_resp = await client.get(url, headers=headers, params={"ref": site.github_branch})
            if get_resp.status_code == 200:
                existing_sha = get_resp.json().get("sha")

            body: Dict[str, Any] = {
                "message": commit_message,
                "content": base64.b64encode(content_bytes).decode("ascii"),
                "branch": site.github_branch,
            }
            if existing_sha:
                body["sha"] = existing_sha

            put_resp = await client.put(url, headers=headers, json=body)
            if put_resp.status_code in (200, 201):
                return {
                    "committed": True,
                    "status": "COMMITTED",
                    "path": clean_path,
                    "commit_sha": put_resp.json().get("commit", {}).get("sha"),
                }
            return {
                "committed": False,
                "status": f"GITHUB_HTTP_{put_resp.status_code}",
                "detail": put_resp.text,
            }
    except httpx.HTTPError as exc:
        return {"committed": False, "status": "GITHUB_ERROR", "detail": str(exc)}
