"""Lectura de perfiles públicos de robertsspaceindustries.com (RSI).

RSI no ofrece una API pública oficial para perfiles, así que se lee el HTML
público. Si RSI cambia el diseño de la web, lo que habría que ajustar está
aquí (funciones parse_*).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

import aiohttp
from bs4 import BeautifulSoup

BASE = "https://robertsspaceindustries.com"
HANDLE_RE = re.compile(r"^[A-Za-z0-9_-]{3,60}$")
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; SC-Discord-Verify-Bot/1.0)"}


class RSIError(Exception):
    """Error al consultar RSI (red, perfil inexistente, etc.)."""


class ProfileNotFound(RSIError):
    pass


@dataclass
class OrgMembership:
    sid: str
    name: str = ""
    rank: str = ""
    main: bool = False  # True si es su organización principal


@dataclass
class Profile:
    handle: str  # handle con mayúsculas/minúsculas tal como está en RSI
    bio: str
    page_text: str
    orgs: list[OrgMembership] = field(default_factory=list)


def valid_handle(handle: str) -> bool:
    return bool(HANDLE_RE.match(handle))


def _value_after_label(soup: BeautifulSoup, label: str):
    """Busca <span class="label">label</span> y devuelve el .value hermano."""
    for span in soup.select(".label"):
        if span.get_text(strip=True).lower() == label.lower():
            parent = span.parent
            value = parent.select_one(".value") if parent else None
            if value is not None:
                return value
    return None


def parse_profile(html: str) -> tuple[str, str, str]:
    """Devuelve (handle, bio, texto completo de la página)."""
    soup = BeautifulSoup(html, "html.parser")
    handle_el = _value_after_label(soup, "Handle name")
    handle = handle_el.get_text(strip=True) if handle_el else ""
    bio_el = soup.select_one(".entry.bio .value") or _value_after_label(soup, "Bio")
    bio = bio_el.get_text("\n", strip=True) if bio_el else ""
    return handle, bio, soup.get_text(" ", strip=True)


def parse_orgs(html: str) -> list[OrgMembership]:
    """Lee la página /citizens/<handle>/organizations.

    Las organizaciones ocultas o "redacted" por el usuario no aparecen con SID,
    así que no se pueden detectar desde aquí.
    """
    soup = BeautifulSoup(html, "html.parser")
    result: list[OrgMembership] = []
    boxes = soup.select(".box-content.org") or soup.select(".org")
    for box in boxes:
        sid_el = _value_after_label(box, "Spectrum Identification (SID)")
        if sid_el is None:
            continue
        sid = sid_el.get_text(strip=True).upper()
        if not sid:
            continue
        name_el = box.select_one("a.value") or box.select_one(".info .entry .value")
        rank_el = _value_after_label(box, "Organization rank")
        classes = " ".join(box.get("class", []))
        result.append(
            OrgMembership(
                sid=sid,
                name=name_el.get_text(strip=True) if name_el else "",
                rank=rank_el.get_text(strip=True) if rank_el else "",
                main="main" in classes,
            )
        )
    return result


class RSIClient:
    def __init__(self, session: aiohttp.ClientSession):
        self.session = session

    async def _get(self, url: str) -> str:
        try:
            async with self.session.get(url, headers=HEADERS, timeout=aiohttp.ClientTimeout(total=20)) as r:
                if r.status == 404:
                    raise ProfileNotFound(url)
                if r.status != 200:
                    raise RSIError(f"RSI respondió {r.status}")
                return await r.text()
        except aiohttp.ClientError as e:
            raise RSIError(str(e)) from e

    async def fetch_profile(self, handle: str) -> Profile:
        if not valid_handle(handle):
            raise ProfileNotFound(handle)
        html = await self._get(f"{BASE}/citizens/{handle}")
        real_handle, bio, text = parse_profile(html)
        if not real_handle:
            raise ProfileNotFound(handle)
        orgs_html = await self._get(f"{BASE}/citizens/{real_handle}/organizations")
        return Profile(handle=real_handle, bio=bio, page_text=text, orgs=parse_orgs(orgs_html))

    async def find_in_org_member_list(self, org_sid: str, handle: str) -> tuple[bool, str]:
        """Comprobación alternativa: busca el handle en la lista pública de
        miembros de la organización. Devuelve (encontrado, rango).
        No ve a los miembros ocultos."""
        payload = {"symbol": org_sid, "search": handle, "pagesize": 32, "page": 1}
        try:
            async with self.session.post(
                f"{BASE}/api/orgs/getOrgMembers", json=payload, headers=HEADERS,
                timeout=aiohttp.ClientTimeout(total=20),
            ) as r:
                if r.status != 200:
                    return False, ""
                data = await r.json(content_type=None)
        except (aiohttp.ClientError, ValueError):
            return False, ""
        return parse_member_list((data or {}).get("data", {}).get("html", "") or "", handle)


def parse_member_list(html: str, handle: str) -> tuple[bool, str]:
    soup = BeautifulSoup(html, "html.parser")
    for nick in soup.select(".nick"):
        if nick.get_text(strip=True).lower() == handle.lower():
            item = nick.find_parent("li") or nick.parent
            rank_el = item.select_one(".rank") if item else None
            return True, rank_el.get_text(strip=True) if rank_el else ""
    return False, ""
