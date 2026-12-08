import contextlib
import html
import json
import logging
import re
import socket
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlparse, urlunparse

import requests

from social_recipe_parser import (
    MAX_HTML_BYTES,
    MAX_REDIRECT_HOPS,
    SOCIAL_HEADERS,
    SocialFetchError,
    TOTAL_FETCH_BUDGET_SECONDS,
    _HTML_META_TAG_RE,
    _detect_servings_from_text,
    _urllib3_conn,
    extract_canonical_url_from_html as _extract_canonical_url_from_html,
    extract_script_json_by_id as _extract_script_json_by_id,
    extract_social_caption_candidates,
    extract_url_from_input as _shared_extract_url_from_input,
    has_ipv6_route as _shared_has_ipv6_route,
    ipv4_resilience_context as _shared_ipv4_ctx,
    is_media_content_type as _is_media_content_type,
    parse_html_tag_attrs as _parse_html_tag_attrs,
    read_bounded_html as _shared_read_bounded_html,
    remaining_timeout as _shared_remaining_timeout,
    safe_close_response as _safe_close_response,
    validate_safe_external_url,
)

logger = logging.getLogger(__name__)

REHYDRATION_MARKER_BYTES = b"__universal_data_for_rehydration__"
TIKTOK_HEADERS = SOCIAL_HEADERS
OEMBED_URL = "https://www.tiktok.com/oembed"

TRACKING_QUERY_PARAMS = {
    "_t", "_r", "is_from_webapp", "sender_device", "sender_web_id",
    "u_code", "share_item_id", "share_app_id", "checksum", "sec_user_id",
    "tt_from", "social_sharing", "enable_checksum", "enter_from", "refer",
    "utm_source", "utm_medium", "utm_campaign", "share_link_id",
}

BARE_TIKTOK_RE = re.compile(
    r"\b(?:(?:www|m|vm|vt|v)\.)?tiktok\.com/[^\s<>\"'`]+",
    re.IGNORECASE,
)

# Backwards-compatible aliases used by existing unit tests
TikTokFetchError = SocialFetchError
_has_ipv6_route = _shared_has_ipv6_route


@contextlib.contextmanager
def _ipv4_resilience_context():
    with _shared_ipv4_ctx(has_ipv6_route_fn=lambda: _has_ipv6_route()):
        yield


def _tiktok_get(url: str, **kwargs):
    with _ipv4_resilience_context():
        return requests.get(url, **kwargs)


def extract_url_from_input(raw_text: str) -> str:
    return _shared_extract_url_from_input(
        raw_text,
        prefer_host_fn=is_tiktok_host,
        bare_patterns=(BARE_TIKTOK_RE,),
    )


def is_tiktok_host(hostname: Optional[str]) -> bool:
    host = (hostname or "").strip().lower().rstrip(".")
    return host == "tiktok.com" or host.endswith(".tiktok.com")


def is_tiktok_url(raw_input: str) -> bool:
    candidate = extract_url_from_input(raw_input)
    if not candidate:
        return False
    if not re.match(r"^https?://", candidate, re.IGNORECASE):
        candidate = f"https://{candidate}"
    try:
        parsed = urlparse(candidate)
        return is_tiktok_host(parsed.hostname)
    except Exception:
        return False


def validate_safe_tiktok_url(raw_url: str) -> str:
    return validate_safe_external_url(
        raw_url,
        allowed_host_fn=is_tiktok_host,
        platform_label="TikTok",
        error_cls=TikTokFetchError,
        getaddrinfo_fn=lambda *args, **kwargs: socket.getaddrinfo(*args, **kwargs),
    )


def canonicalize_tiktok_url(url: str) -> str:
    parsed = urlparse(url)
    kept_params = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    new_query = urlencode(kept_params) if kept_params else ""
    scheme = "https" if parsed.scheme.lower() in ("http", "https") else parsed.scheme
    return urlunparse((scheme, parsed.netloc, parsed.path, "", new_query, ""))


def _read_bounded_html(resp: Any, deadline: Optional[float] = None, max_bytes: int = MAX_HTML_BYTES) -> str:
    return _shared_read_bounded_html(
        resp,
        deadline=deadline,
        max_bytes=max_bytes,
        early_stop_markers=(REHYDRATION_MARKER_BYTES,),
        fallback_markers=(b"sigi_state", b"og:description"),
        media_error_message="Dieser TikTok-Link verweist direkt auf eine Mediendatei und kann nicht als Beschreibung geladen werden.",
        timeout_error_message="TikTok hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
        error_cls=TikTokFetchError,
    )


def _remaining_timeout(deadline: float, connect_cap: float = 2.5, read_cap: float = 3.0) -> Tuple[float, float]:
    return _shared_remaining_timeout(
        deadline,
        connect_cap=connect_cap,
        read_cap=read_cap,
        timeout_message="TikTok hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
        error_cls=TikTokFetchError,
    )


def resolve_tiktok_url(raw_input: str, deadline: Optional[float] = None) -> Tuple[str, Optional[str]]:
    """
    Extracts and validates a TikTok URL from raw input or share text and safely follows
    short-link redirects (vm.tiktok.com, vt.tiktok.com, /t/) strictly within TikTok domains.
    Returns (resolved_canonical_url, optional_prefetched_html).
    """
    if deadline is None:
        deadline = time.monotonic() + TOTAL_FETCH_BUDGET_SECONDS

    extracted = extract_url_from_input(raw_input)
    current = validate_safe_tiktok_url(extracted)
    parsed = urlparse(current)
    host = (parsed.hostname or "").lower()
    is_short_or_mobile = (
        host in ("vm.tiktok.com", "vt.tiktok.com", "v.tiktok.com", "m.tiktok.com")
        or parsed.path.startswith("/t/")
    )

    if not is_short_or_mobile:
        return canonicalize_tiktok_url(current), None

    prefetched_html: Optional[str] = None
    for _ in range(MAX_REDIRECT_HOPS + 1):
        timeout = _remaining_timeout(deadline, connect_cap=2.5, read_cap=2.5)
        resp = None
        try:
            resp = _tiktok_get(
                current,
                headers=TIKTOK_HEADERS,
                timeout=timeout,
                allow_redirects=False,
                stream=True,
            )
            status = getattr(resp, "status_code", 0)
            if _is_media_content_type(resp):
                raise TikTokFetchError(
                    "blocked_or_unavailable",
                    "Dieser TikTok-Beitrag liefert keine lesbare Textbeschreibung.",
                    status_code=403,
                )

            if status in (301, 302, 303, 307, 308):
                loc = (getattr(resp, "headers", None) or {}).get("Location") or (
                    getattr(resp, "headers", None) or {}
                ).get("location")
                if not isinstance(loc, str) or not loc.strip():
                    break
                next_url = urljoin(current, loc.strip())
                validate_safe_tiktok_url(next_url)
                current = next_url
                continue

            if status in (401, 403, 429):
                raise TikTokFetchError(
                    "blocked_or_unavailable",
                    "TikTok blockiert derzeit den automatischen Abruf. Du kannst die Zutaten einfach manuell als Text einfügen.",
                    status_code=403,
                    source_url=canonicalize_tiktok_url(current),
                )

            if status in (404, 410):
                raise TikTokFetchError(
                    "blocked_or_unavailable",
                    "Dieser TikTok-Beitrag wurde nicht gefunden oder ist privat.",
                    status_code=404,
                    source_url=canonicalize_tiktok_url(current),
                )

            if status == 200:
                html_text = _read_bounded_html(resp, deadline=deadline)
                if html_text:
                    prefetched_html = html_text
                    canon_url = _extract_canonical_url_from_html(html_text)
                    if canon_url:
                        try:
                            canon_candidate = validate_safe_tiktok_url(canon_url)
                            current = canon_candidate
                        except TikTokFetchError:
                            pass
                break

            break
        except TikTokFetchError:
            raise
        except requests.Timeout:
            raise TikTokFetchError(
                "blocked_or_unavailable",
                "Zeitüberschreitung beim Abrufen des TikTok-Links. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
                status_code=504,
                source_url=canonicalize_tiktok_url(current),
            )
        except requests.RequestException:
            raise TikTokFetchError(
                "blocked_or_unavailable",
                "TikTok konnte gerade nicht erreicht werden. Bitte prüfe deine Verbindung oder nutze „Text manuell einfügen“.",
                status_code=502,
                source_url=canonicalize_tiktok_url(current),
            )
        finally:
            if resp is not None:
                _safe_close_response(resp)

    return canonicalize_tiktok_url(current), prefetched_html


def fetch_tiktok_oembed(url: str, deadline: float) -> Optional[Dict[str, Any]]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.4:
        return None
    timeout = (min(2.0, remaining), min(2.5, remaining))
    endpoint = f"{OEMBED_URL}?url={quote(url, safe='')}"
    resp = None
    try:
        resp = _tiktok_get(
            endpoint,
            headers={**TIKTOK_HEADERS, "Accept": "application/json, */*"},
            timeout=timeout,
            allow_redirects=False,
        )
        if getattr(resp, "status_code", 0) != 200:
            return None
        data = resp.json() if callable(getattr(resp, "json", None)) else json.loads(resp.text)
        if not isinstance(data, dict):
            return None
        title_val = html.unescape(str(data.get("title") or "")).strip()
        author_val = html.unescape(str(data.get("author_name") or "")).strip()
        thumb_val = data.get("thumbnail_url")
        return {
            "title": title_val,
            "author": author_val,
            "image": thumb_val if isinstance(thumb_val, str) else None,
        }
    except Exception as exc:
        logger.debug(f"TikTok oEmbed Stage 1 skipped/failed for {url}: {exc}")
        return None
    finally:
        if resp is not None:
            _safe_close_response(resp)


def _find_item_struct_in_json(obj: Any, depth: int = 0) -> Optional[Dict[str, Any]]:
    if depth > 8:
        return None
    if isinstance(obj, dict):
        if "itemStruct" in obj and isinstance(obj["itemStruct"], dict):
            return obj["itemStruct"]
        if "desc" in obj and ("author" in obj or "imagePost" in obj or "video" in obj or "contents" in obj):
            return obj
        for val in obj.values():
            if isinstance(val, (dict, list)):
                found = _find_item_struct_in_json(val, depth + 1)
                if found:
                    return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_item_struct_in_json(item, depth + 1)
            if found:
                return found
    return None


def _extract_caption_from_item_struct(item_struct: Dict[str, Any]) -> Tuple[str, Optional[str], Optional[str]]:
    desc = str(item_struct.get("desc") or "").strip()

    contents_parts: List[str] = []
    if isinstance(item_struct.get("contents"), list):
        for entry in item_struct["contents"]:
            if isinstance(entry, dict):
                part_desc = str(entry.get("desc") or "").strip()
                if part_desc:
                    contents_parts.append(part_desc)
    contents_desc = "\n".join(contents_parts).strip()

    image_post = item_struct.get("imagePost")
    photo_title = ""
    image_url = None
    if isinstance(image_post, dict):
        photo_title = str(image_post.get("title") or "").strip()
        images = image_post.get("images")
        if isinstance(images, list) and images:
            first_img = images[0]
            if isinstance(first_img, dict):
                url_list = (first_img.get("imageURL") or {}).get("urlList")
                if isinstance(url_list, list) and url_list:
                    image_url = str(url_list[0])

    if not image_url and isinstance(item_struct.get("video"), dict):
        vid = item_struct["video"]
        image_url = vid.get("cover") or vid.get("originCover") or vid.get("dynamicCover")

    best_desc = desc
    if len(contents_desc) > len(best_desc):
        best_desc = contents_desc

    if photo_title and photo_title.lower() not in best_desc.lower():
        best_desc = f"{photo_title}\n{best_desc}".strip() if best_desc else photo_title

    author = None
    author_obj = item_struct.get("author")
    if isinstance(author_obj, dict):
        author = (author_obj.get("nickname") or author_obj.get("uniqueId") or "").strip() or None
    elif isinstance(author_obj, str):
        author = author_obj.strip() or None

    return html.unescape(best_desc).strip(), author, image_url


def _clean_meta_description(meta_val: str) -> str:
    text = html.unescape(meta_val or "").strip()
    if not text:
        return ""
    quoted = re.search(r"TikTok[^\n:]{0,160}:\s*[„\"](.+)[“\"]$", text, re.DOTALL | re.IGNORECASE)
    if quoted:
        return quoted.group(1).strip()
    return text


def extract_metadata_from_tiktok_html(html_text: str) -> Dict[str, Any]:
    if not html_text:
        return {"description": "", "author": None, "image": None, "canonical_url": None, "blocked": False}

    best_desc = ""
    author: Optional[str] = None
    image: Optional[str] = None
    lower_html = html_text.lower()

    canonical_url = _extract_canonical_url_from_html(html_text)

    # 1. __UNIVERSAL_DATA_FOR_REHYDRATION__ JSON (primary full unclipped metadata source)
    uni_raw = _extract_script_json_by_id(html_text, "__UNIVERSAL_DATA_FOR_REHYDRATION__", lower_html=lower_html)
    if uni_raw:
        try:
            uni_json = json.loads(uni_raw)
            item_struct = _find_item_struct_in_json(uni_json)
            if item_struct:
                d, a, img = _extract_caption_from_item_struct(item_struct)
                if d:
                    best_desc = d
                if a:
                    author = a
                if img:
                    image = img
        except Exception as exc:
            logger.debug(f"Failed parsing __UNIVERSAL_DATA_FOR_REHYDRATION__: {exc}")

    # 2. SIGI_STATE legacy/fallback hydration JSON
    if not best_desc:
        sigi_raw = _extract_script_json_by_id(html_text, "SIGI_STATE", lower_html=lower_html)
        if sigi_raw:
            try:
                sigi_json = json.loads(sigi_raw)
                item_module = sigi_json.get("ItemModule") if isinstance(sigi_json, dict) else None
                if isinstance(item_module, dict) and item_module:
                    first_item = next(iter(item_module.values()))
                    if isinstance(first_item, dict):
                        d, a, img = _extract_caption_from_item_struct(first_item)
                        if d:
                            best_desc = d
                        if a and not author:
                            author = a
                        if img and not image:
                            image = img
            except Exception as exc:
                logger.debug(f"Failed parsing SIGI_STATE: {exc}")

    # 3. HTML meta tags fallback (tag-bounded and completely skipped once primary JSON supplied both description & image)
    if not best_desc or not image:
        og_desc_raw: Optional[str] = None
        meta_desc_raw: Optional[str] = None
        og_img_raw: Optional[str] = None
        need_desc = not best_desc
        need_img = not image

        for tag_match in _HTML_META_TAG_RE.finditer(html_text):
            attrs = _parse_html_tag_attrs(tag_match.group(0))
            prop = (attrs.get("property") or "").strip().lower()
            name = (attrs.get("name") or "").strip().lower()
            content = attrs.get("content")
            if not content or not content.strip():
                continue

            if need_img and not og_img_raw and prop == "og:image":
                og_img_raw = content
            elif need_desc:
                if not og_desc_raw and prop == "og:description":
                    og_desc_raw = content
                elif not meta_desc_raw and name == "description":
                    meta_desc_raw = content

            if (not need_img or og_img_raw) and (
                not need_desc or (og_desc_raw and meta_desc_raw)
            ):
                break

        if need_img and og_img_raw:
            image = html.unescape(og_img_raw.strip()) or None

        if need_desc:
            candidates = []
            for raw_m in (og_desc_raw, meta_desc_raw):
                cleaned_m = _clean_meta_description(raw_m or "")
                if cleaned_m:
                    candidates.append(cleaned_m)
            if candidates:
                best_desc = max(candidates, key=len)

    blocked = False
    if not best_desc:
        if any(
            marker in lower_html
            for marker in (
                "tiktok-verify-page",
                "captcha-verify",
                '"statuscode":10203',
                '"statuscode":10204',
                '"statuscode":10222',
                "video currently unavailable",
                "dieses video ist nicht verfügbar",
                "account is private",
            )
        ):
            blocked = True

    return {
        "description": best_desc,
        "author": author,
        "image": image,
        "canonical_url": canonical_url,
        "blocked": blocked,
    }


def _fetch_tiktok_html_stage2(resolved_url: str, deadline: float) -> Dict[str, Any]:
    current = validate_safe_tiktok_url(resolved_url)
    for _ in range(MAX_REDIRECT_HOPS + 1):
        timeout = _remaining_timeout(deadline, connect_cap=2.5, read_cap=3.0)
        resp = None
        try:
            resp = _tiktok_get(
                current,
                headers=TIKTOK_HEADERS,
                timeout=timeout,
                allow_redirects=False,
                stream=True,
            )
            status = getattr(resp, "status_code", 0)
            if status in (301, 302, 303, 307, 308):
                loc = (getattr(resp, "headers", None) or {}).get("Location") or (
                    getattr(resp, "headers", None) or {}
                ).get("location")
                if not isinstance(loc, str) or not loc.strip():
                    break
                next_url = urljoin(current, loc.strip())
                validate_safe_tiktok_url(next_url)
                current = next_url
                continue

            if status in (401, 403, 429):
                raise TikTokFetchError(
                    "blocked_or_unavailable",
                    "TikTok blockiert derzeit den automatischen Abruf. Nutze einfach „Text manuell einfügen“.",
                    status_code=403,
                    source_url=canonicalize_tiktok_url(current),
                )

            if status in (404, 410):
                raise TikTokFetchError(
                    "blocked_or_unavailable",
                    "Dieser TikTok-Beitrag existiert nicht mehr oder ist privat.",
                    status_code=404,
                    source_url=canonicalize_tiktok_url(current),
                )

            if status != 200:
                raise TikTokFetchError(
                    "blocked_or_unavailable",
                    "Die TikTok-Beschreibung konnte nicht abgerufen werden. Bitte nutze „Text manuell einfügen“.",
                    status_code=502,
                    source_url=canonicalize_tiktok_url(current),
                )

            html_text = _read_bounded_html(resp, deadline=deadline)
            meta = extract_metadata_from_tiktok_html(html_text)
            if meta.get("canonical_url"):
                try:
                    meta["canonical_url"] = canonicalize_tiktok_url(validate_safe_tiktok_url(meta["canonical_url"]))
                except TikTokFetchError:
                    meta["canonical_url"] = canonicalize_tiktok_url(current)
            else:
                meta["canonical_url"] = canonicalize_tiktok_url(current)
            return meta
        except TikTokFetchError:
            raise
        except requests.Timeout:
            raise TikTokFetchError(
                "blocked_or_unavailable",
                "Zeitüberschreitung beim Abrufen von TikTok. Bitte nutze „Text manuell einfügen“.",
                status_code=504,
                source_url=canonicalize_tiktok_url(current),
            )
        except requests.RequestException:
            raise TikTokFetchError(
                "blocked_or_unavailable",
                "TikTok konnte nicht erreicht werden. Bitte prüfe deine Verbindung oder nutze „Text manuell einfügen“.",
                status_code=502,
                source_url=canonicalize_tiktok_url(current),
            )
        finally:
            if resp is not None:
                _safe_close_response(resp)

    return {"description": "", "author": None, "image": None, "canonical_url": canonicalize_tiktok_url(current), "blocked": True}


def _oembed_looks_incomplete(title_text: str, resolved_url: str) -> bool:
    path = urlparse(resolved_url).path.lower()
    if "/photo/" in path:
        return True
    cleaned = (title_text or "").strip()
    if not cleaned:
        return True
    if cleaned.endswith(("...", "…", "#")):
        return True
    return False


def fetch_tiktok_caption_cascade(
    raw_input: str,
    quick_has_ingredients_fn: Optional[Callable[[str], bool]] = None,
) -> Dict[str, Any]:
    """
    Executes the SSRF-guarded redirect resolution + Stage 1 (oEmbed) + Stage 2 (unclipped HTML metadata)
    cascade strictly without AI and strictly without downloading video/audio payloads.
    """
    deadline = time.monotonic() + TOTAL_FETCH_BUDGET_SECONDS
    resolved_url, prefetched_html = resolve_tiktok_url(raw_input, deadline=deadline)

    oembed_meta: Optional[Dict[str, Any]] = None
    if prefetched_html is None:
        oembed_meta = fetch_tiktok_oembed(resolved_url, deadline=deadline)

    oembed_desc = (oembed_meta or {}).get("title") or ""
    oembed_author = (oembed_meta or {}).get("author")
    oembed_image = (oembed_meta or {}).get("image")

    need_stage2 = False
    if prefetched_html is not None:
        need_stage2 = True
    elif not oembed_meta:
        need_stage2 = True
    elif _oembed_looks_incomplete(oembed_desc, resolved_url):
        need_stage2 = True
    elif quick_has_ingredients_fn and not quick_has_ingredients_fn(oembed_desc):
        need_stage2 = True

    stage2_meta: Optional[Dict[str, Any]] = None
    if need_stage2:
        if prefetched_html is not None:
            stage2_meta = extract_metadata_from_tiktok_html(prefetched_html)
            stage2_meta["canonical_url"] = stage2_meta.get("canonical_url") or resolved_url
        else:
            try:
                stage2_meta = _fetch_tiktok_html_stage2(resolved_url, deadline=deadline)
            except TikTokFetchError as exc:
                if oembed_desc:
                    stage2_meta = None
                else:
                    raise exc

    stage2_desc = (stage2_meta or {}).get("description") or ""
    final_desc = stage2_desc if len(stage2_desc) >= len(oembed_desc) else oembed_desc
    final_author = (stage2_meta or {}).get("author") or oembed_author
    final_image = (stage2_meta or {}).get("image") or oembed_image
    final_url = (stage2_meta or {}).get("canonical_url") or resolved_url

    if not final_desc:
        if stage2_meta and stage2_meta.get("blocked"):
            raise TikTokFetchError(
                "blocked_or_unavailable",
                "Dieses TikTok-Video ist privat, nicht verfügbar oder blockiert den Abruf. Nutze einfach „Text manuell einfügen“.",
                status_code=403,
                source_url=final_url,
            )
        if not oembed_meta and (not stage2_meta):
            raise TikTokFetchError(
                "blocked_or_unavailable",
                "Die TikTok-Beschreibung konnte nicht abgerufen werden. Bitte füge die Zutaten über „Text manuell einfügen“ ein.",
                status_code=502,
                source_url=final_url,
            )

    return {
        "source_url": final_url,
        "raw_description": final_desc,
        "author": final_author,
        "image": final_image,
    }
