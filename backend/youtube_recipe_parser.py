import contextlib
import html
import json
import logging
import re
import socket
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import parse_qs, quote, urljoin, urlparse

import requests

from social_recipe_parser import (
    MAX_REDIRECT_HOPS,
    SOCIAL_HEADERS,
    SocialFetchError,
    TOTAL_FETCH_BUDGET_SECONDS,
    _HTML_META_TAG_RE,
    extract_canonical_url_from_html as _extract_canonical_url_from_html,
    extract_js_assigned_json,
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

YouTubeFetchError = SocialFetchError
_has_ipv6_route = _shared_has_ipv6_route

YOUTUBE_MAX_HTML_BYTES = 3 * 1024 * 1024
YOUTUBE_PLAYER_MARKER_BYTES = b"ytinitialplayerresponse"
YOUTUBE_CONSENT_COOKIE = (
    "SOCS=CAISNQgDEitib3FfaWRlbnRpdHlfZnJvbnRlbmRfdWlzZXJfMjAyMzA2MTUuMDdfUDEaAmRlGgYAiA2y2gE; "
    "CONSENT=YES+cb"
)

YOUTUBE_HEADERS = {
    **SOCIAL_HEADERS,
    "Cookie": YOUTUBE_CONSENT_COOKIE,
}

BARE_YOUTUBE_RE = re.compile(
    r"\b(?:(?:www|m)\.)?(?:youtube\.com/(?:watch|shorts/|embed/|live/)|youtu\.be/)[^\s<>\"'`]+",
    re.IGNORECASE,
)
_YOUTUBE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


@contextlib.contextmanager
def _ipv4_resilience_context():
    with _shared_ipv4_ctx(has_ipv6_route_fn=lambda: _has_ipv6_route()):
        yield


def _youtube_get(url: str, **kwargs):
    with _ipv4_resilience_context():
        return requests.get(url, **kwargs)


def _youtube_post(url: str, **kwargs):
    with _ipv4_resilience_context():
        return requests.post(url, **kwargs)


def is_youtube_host(hostname: Optional[str]) -> bool:
    host = (hostname or "").strip().lower().rstrip(".")
    return host == "youtube.com" or host.endswith(".youtube.com") or host == "youtu.be" or host == "www.youtu.be"


def extract_youtube_url_from_input(raw_text: str) -> str:
    return _shared_extract_url_from_input(
        raw_text,
        prefer_host_fn=is_youtube_host,
        bare_patterns=(BARE_YOUTUBE_RE,),
    )


def extract_youtube_video_id(raw_input: str) -> Optional[str]:
    candidate = extract_youtube_url_from_input(raw_input)
    if not candidate:
        return None
    if not re.match(r"^https?://", candidate, re.IGNORECASE):
        candidate = f"https://{candidate}"
    try:
        parsed = urlparse(candidate)
    except Exception:
        return None

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not is_youtube_host(host):
        return None

    path_parts = [p for p in (parsed.path or "").split("/") if p]
    if host in ("youtu.be", "www.youtu.be"):
        if path_parts and _YOUTUBE_ID_RE.match(path_parts[0]):
            return path_parts[0]
        return None

    lower_path = (parsed.path or "").lower()
    if lower_path.startswith("/watch") or parsed.query:
        qs = parse_qs(parsed.query, keep_blank_values=False)
        for v in qs.get("v", []):
            if _YOUTUBE_ID_RE.match(v.strip()):
                return v.strip()

    if len(path_parts) >= 2 and path_parts[0].lower() in ("shorts", "embed", "live", "v"):
        vid_cand = path_parts[1].strip()
        if _YOUTUBE_ID_RE.match(vid_cand):
            return vid_cand

    return None


def is_youtube_url(raw_input: str) -> bool:
    candidate = extract_youtube_url_from_input(raw_input)
    if not candidate:
        return False
    if not re.match(r"^https?://", candidate, re.IGNORECASE):
        candidate = f"https://{candidate}"
    try:
        parsed = urlparse(candidate)
        return is_youtube_host(parsed.hostname)
    except Exception:
        return False


def validate_safe_youtube_url(raw_url: str) -> str:
    return validate_safe_external_url(
        raw_url,
        allowed_host_fn=is_youtube_host,
        platform_label="YouTube",
        error_cls=YouTubeFetchError,
        getaddrinfo_fn=lambda *args, **kwargs: socket.getaddrinfo(*args, **kwargs),
    )


def canonicalize_youtube_url(video_id: str, is_short: bool = False) -> str:
    if is_short:
        return f"https://www.youtube.com/shorts/{video_id}"
    return f"https://www.youtube.com/watch?v={video_id}"


def _read_youtube_html(resp: Any, deadline: Optional[float] = None) -> str:
    return _shared_read_bounded_html(
        resp,
        deadline=deadline,
        max_bytes=YOUTUBE_MAX_HTML_BYTES,
        early_stop_markers=(YOUTUBE_PLAYER_MARKER_BYTES,),
        fallback_markers=(b"microformat", b"og:description"),
        media_error_message="Dieser YouTube-Link verweist direkt auf eine Mediendatei und kann nicht als Beschreibung geladen werden.",
        timeout_error_message="YouTube hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
        error_cls=YouTubeFetchError,
    )


def _remaining_timeout(deadline: float, connect_cap: float = 2.5, read_cap: float = 3.0) -> Tuple[float, float]:
    return _shared_remaining_timeout(
        deadline,
        connect_cap=connect_cap,
        read_cap=read_cap,
        timeout_message="YouTube hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
        error_cls=YouTubeFetchError,
    )


def _pick_best_thumbnail(thumbs: Any) -> Optional[str]:
    if not isinstance(thumbs, list) or not thumbs:
        return None
    for entry in reversed(thumbs):
        if isinstance(entry, dict) and isinstance(entry.get("url"), str) and entry["url"].strip():
            return entry["url"].strip()
    return None


def _find_attributed_description_in_initial_data(obj: Any, depth: int = 0) -> str:
    if depth > 10:
        return ""
    if isinstance(obj, dict):
        if "attributedDescription" in obj and isinstance(obj["attributedDescription"], dict):
            content = str(obj["attributedDescription"].get("content") or "").strip()
            if content:
                return content
        for val in obj.values():
            if isinstance(val, (dict, list)):
                found = _find_attributed_description_in_initial_data(val, depth + 1)
                if found:
                    return found
    elif isinstance(obj, list):
        for item in obj:
            found = _find_attributed_description_in_initial_data(item, depth + 1)
            if found:
                return found
    return ""


def _parse_player_payload(player_obj: Dict[str, Any]) -> Dict[str, Any]:
    title: Optional[str] = None
    best_desc = ""
    author: Optional[str] = None
    image: Optional[str] = None
    blocked = False

    playability = player_obj.get("playabilityStatus")
    if isinstance(playability, dict):
        status_val = str(playability.get("status") or "").strip().upper()
        if status_val in ("ERROR", "LOGIN_REQUIRED", "UNPLAYABLE", "CONTENT_CHECK_REQUIRED"):
            blocked = True

    vd = player_obj.get("videoDetails")
    if isinstance(vd, dict):
        if isinstance(vd.get("title"), str) and vd["title"].strip():
            title = html.unescape(vd["title"].strip())
        if isinstance(vd.get("author"), str) and vd["author"].strip():
            author = html.unescape(vd["author"].strip())
        short_desc = str(vd.get("shortDescription") or "").strip()
        if short_desc:
            best_desc = html.unescape(short_desc).strip()
        image = _pick_best_thumbnail((vd.get("thumbnail") or {}).get("thumbnails"))

    micro = (player_obj.get("microformat") or {}).get("playerMicroformatRenderer")
    if isinstance(micro, dict):
        if not title and isinstance((micro.get("title") or {}).get("simpleText"), str):
            title = html.unescape(micro["title"]["simpleText"].strip()) or None
        if not author and isinstance(micro.get("ownerChannelName"), str):
            author = html.unescape(micro["ownerChannelName"].strip()) or None
        micro_desc = str(((micro.get("description") or {}).get("simpleText")) or "").strip()
        if micro_desc and len(html.unescape(micro_desc)) > len(best_desc):
            best_desc = html.unescape(micro_desc).strip()
        if not image:
            image = _pick_best_thumbnail((micro.get("thumbnail") or {}).get("thumbnails"))

    return {
        "title": title,
        "description": best_desc,
        "author": author,
        "image": image,
        "blocked": blocked,
    }


def extract_metadata_from_youtube_html(html_text: str) -> Dict[str, Any]:
    """
    Fast, backtracking-free extraction of YouTube title, unclipped description, author, and thumbnail.
    Uses O(N) JS object slicing and tag-bounded `<meta>` fallback when primary JSON is incomplete.
    """
    if not html_text:
        return {
            "title": None,
            "description": "",
            "author": None,
            "image": None,
            "canonical_url": None,
            "blocked": False,
        }

    lower_html = html_text.lower()
    canonical_url = _extract_canonical_url_from_html(html_text)

    title: Optional[str] = None
    best_desc = ""
    author: Optional[str] = None
    image: Optional[str] = None
    blocked = False

    # 1. Primary embedded player response JSON
    player_obj = extract_js_assigned_json(html_text, "ytInitialPlayerResponse", lower_html=lower_html)
    if player_obj:
        parsed_player = _parse_player_payload(player_obj)
        title = parsed_player.get("title")
        best_desc = parsed_player.get("description") or ""
        author = parsed_player.get("author")
        image = parsed_player.get("image")
        blocked = bool(parsed_player.get("blocked"))

    # 2. Secondary initial data JSON if description was still absent
    if not best_desc:
        initial_data = extract_js_assigned_json(html_text, "ytInitialData", lower_html=lower_html)
        if initial_data:
            attr_desc = _find_attributed_description_in_initial_data(initial_data)
            if attr_desc:
                best_desc = html.unescape(attr_desc).strip()

    # 3. Tag-bounded <meta> fallback ONLY when primary JSON didn't supply everything needed
    if not best_desc or not image or not title:
        og_desc_raw: Optional[str] = None
        meta_desc_raw: Optional[str] = None
        og_img_raw: Optional[str] = None
        og_title_raw: Optional[str] = None

        need_desc = not best_desc
        need_img = not image
        need_title = not title

        for tag_match in _HTML_META_TAG_RE.finditer(html_text):
            attrs = _parse_html_tag_attrs(tag_match.group(0))
            prop = (attrs.get("property") or "").strip().lower()
            name = (attrs.get("name") or "").strip().lower()
            content = attrs.get("content")
            if not content or not content.strip():
                continue

            if need_img and not og_img_raw and prop == "og:image":
                og_img_raw = content
            elif need_title and not og_title_raw and prop == "og:title":
                og_title_raw = content
            elif need_desc:
                if not og_desc_raw and prop == "og:description":
                    og_desc_raw = content
                elif not meta_desc_raw and name == "description":
                    meta_desc_raw = content

            if (
                (not need_img or og_img_raw)
                and (not need_title or og_title_raw)
                and (not need_desc or (og_desc_raw and meta_desc_raw))
            ):
                break

        if need_img and og_img_raw:
            image = html.unescape(og_img_raw.strip()) or None
        if need_title and og_title_raw:
            title = html.unescape(og_title_raw.strip()) or None
        if need_desc:
            candidates = [html.unescape(m.strip()) for m in (og_desc_raw, meta_desc_raw) if m and m.strip()]
            if candidates:
                best_desc = max(candidates, key=len)

    if not best_desc and not blocked:
        if any(
            marker in lower_html
            for marker in (
                '"playabilitystatus":{"status":"error"',
                '"playabilitystatus":{"status":"login_required"',
                "this video is unavailable",
                "dieses video ist nicht verfügbar",
                "dieses video ist privat",
                "private video",
                "sign in to confirm your age",
                "consent.youtube.com",
            )
        ):
            blocked = True

    return {
        "title": title,
        "description": best_desc,
        "author": author,
        "image": image,
        "canonical_url": canonical_url,
        "blocked": blocked,
    }


def _fetch_youtube_html_stage(target_url: str, deadline: float, mobile: bool = False) -> Dict[str, Any]:
    current = validate_safe_youtube_url(target_url)
    headers = dict(YOUTUBE_HEADERS)
    if mobile:
        headers["User-Agent"] = (
            "Mozilla/5.0 (Linux; Android 14; Pixel 8) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Mobile Safari/537.36"
        )

    for _ in range(MAX_REDIRECT_HOPS + 1):
        timeout = _remaining_timeout(deadline, connect_cap=2.5, read_cap=3.5)
        resp = None
        try:
            resp = _youtube_get(
                current,
                headers=headers,
                timeout=timeout,
                allow_redirects=False,
                stream=True,
            )
            status = getattr(resp, "status_code", 0)
            if _is_media_content_type(resp):
                raise YouTubeFetchError(
                    "blocked_or_unavailable",
                    "Dieser YouTube-Link verweist direkt auf eine Mediendatei und kann nicht als Beschreibung geladen werden.",
                    status_code=403,
                )

            if status in (301, 302, 303, 307, 308):
                loc = (getattr(resp, "headers", None) or {}).get("Location") or (
                    getattr(resp, "headers", None) or {}
                ).get("location")
                if not isinstance(loc, str) or not loc.strip():
                    break
                next_url = urljoin(current, loc.strip())
                next_host = (urlparse(next_url).hostname or "").strip().lower()
                if next_host == "consent.youtube.com" or next_host.endswith(".consent.youtube.com"):
                    raise YouTubeFetchError(
                        "blocked_or_unavailable",
                        "YouTube hat eine Cookie-Einwilligungsseite ausgeliefert.",
                        status_code=403,
                    )
                validate_safe_youtube_url(next_url)
                current = next_url
                continue

            if status in (401, 403, 429):
                raise YouTubeFetchError(
                    "blocked_or_unavailable",
                    "YouTube blockiert derzeit den automatischen Abruf. Nutze einfach „Text manuell einfügen“.",
                    status_code=403,
                )

            if status in (404, 410):
                raise YouTubeFetchError(
                    "blocked_or_unavailable",
                    "Dieses YouTube-Video wurde nicht gefunden oder ist privat.",
                    status_code=404,
                )

            if status != 200:
                raise YouTubeFetchError(
                    "blocked_or_unavailable",
                    "Die YouTube-Beschreibung konnte nicht abgerufen werden. Bitte nutze „Text manuell einfügen“.",
                    status_code=502,
                )

            html_text = _read_youtube_html(resp, deadline=deadline)
            return extract_metadata_from_youtube_html(html_text)
        except YouTubeFetchError:
            raise
        except requests.Timeout:
            raise YouTubeFetchError(
                "blocked_or_unavailable",
                "Zeitüberschreitung beim Abrufen von YouTube. Bitte nutze „Text manuell einfügen“.",
                status_code=504,
            )
        except requests.RequestException:
            raise YouTubeFetchError(
                "blocked_or_unavailable",
                "YouTube konnte nicht erreicht werden. Bitte prüfe deine Verbindung oder nutze „Text manuell einfügen“.",
                status_code=502,
            )
        finally:
            if resp is not None:
                _safe_close_response(resp)

    return {"title": None, "description": "", "author": None, "image": None, "canonical_url": None, "blocked": True}


def _fetch_youtube_innertube_metadata(video_id: str, deadline: float) -> Optional[Dict[str, Any]]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.6:
        return None
    timeout = (min(2.0, remaining), min(2.5, remaining))
    endpoint = "https://www.youtube.com/youtubei/v1/player?prettyPrint=false"
    payload = {
        "videoId": video_id,
        "context": {
            "client": {
                "clientName": "WEB",
                "clientVersion": "2.20241126.01.00",
                "hl": "de",
                "gl": "DE",
            }
        },
    }
    resp = None
    try:
        resp = _youtube_post(
            endpoint,
            json=payload,
            headers={
                "User-Agent": SOCIAL_HEADERS["User-Agent"],
                "Content-Type": "application/json",
                "Accept-Language": "de-DE,de;q=0.9,en;q=0.8",
                "Origin": "https://www.youtube.com",
                "Cookie": YOUTUBE_CONSENT_COOKIE,
            },
            timeout=timeout,
            allow_redirects=False,
        )
        if getattr(resp, "status_code", 0) != 200:
            return None
        data = resp.json() if callable(getattr(resp, "json", None)) else json.loads(resp.text)
        if not isinstance(data, dict):
            return None
        return _parse_player_payload(data)
    except Exception as exc:
        logger.debug(f"YouTube public player fallback skipped/failed for {video_id}: {exc}")
        return None
    finally:
        if resp is not None:
            _safe_close_response(resp)


def fetch_youtube_oembed(canonical_url: str, deadline: float) -> Optional[Dict[str, Any]]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.4:
        return None
    timeout = (min(2.0, remaining), min(2.0, remaining))
    endpoint = f"https://www.youtube.com/oembed?url={quote(canonical_url, safe='')}&format=json"
    resp = None
    try:
        resp = _youtube_get(
            endpoint,
            headers={"User-Agent": SOCIAL_HEADERS["User-Agent"], "Accept": "application/json, */*"},
            timeout=timeout,
            allow_redirects=False,
        )
        if getattr(resp, "status_code", 0) != 200:
            return None
        data = resp.json() if callable(getattr(resp, "json", None)) else json.loads(resp.text)
        if not isinstance(data, dict):
            return None
        return {
            "title": html.unescape(str(data.get("title") or "")).strip() or None,
            "author": html.unescape(str(data.get("author_name") or "")).strip() or None,
            "image": data.get("thumbnail_url") if isinstance(data.get("thumbnail_url"), str) else None,
        }
    except Exception:
        return None
    finally:
        if resp is not None:
            _safe_close_response(resp)


def _description_looks_truncated(desc: str) -> bool:
    s = (desc or "").strip()
    if not s:
        return True
    if len(s) <= 170 and s.endswith(("...", "…")):
        return True
    return False


def fetch_youtube_description_cascade(raw_input: str) -> Dict[str, Any]:
    """
    Retrieves full unclipped YouTube video/Shorts description & metadata without API key
    and without downloading media streams.
    """
    deadline = time.monotonic() + TOTAL_FETCH_BUDGET_SECONDS
    extracted = extract_youtube_url_from_input(raw_input)
    validated = validate_safe_youtube_url(extracted)

    parsed_in = urlparse(validated)
    video_id = extract_youtube_video_id(validated)
    if not video_id:
        raise YouTubeFetchError(
            "invalid_url",
            "Dieser YouTube-Link enthält keine gültige Video-ID.",
            status_code=400,
        )

    is_short = "/shorts/" in (parsed_in.path or "").lower()
    canonical_url = canonicalize_youtube_url(video_id, is_short=is_short)
    watch_url = f"https://www.youtube.com/watch?v={video_id}&hl=de&gl=DE"
    mobile_url = f"https://m.youtube.com/watch?v={video_id}&hl=de&gl=DE"

    stage1_meta: Optional[Dict[str, Any]] = None
    stage1_err: Optional[YouTubeFetchError] = None
    try:
        stage1_meta = _fetch_youtube_html_stage(watch_url, deadline=deadline, mobile=False)
    except YouTubeFetchError as exc:
        stage1_err = exc

    s1_desc = (stage1_meta or {}).get("description") or ""
    need_stage2 = (
        stage1_meta is None
        or _description_looks_truncated(s1_desc)
        or (stage1_meta.get("blocked") and not s1_desc)
    )

    stage2_meta: Optional[Dict[str, Any]] = None
    stage2_mobile: Optional[Dict[str, Any]] = None
    if need_stage2 and (deadline - time.monotonic()) > 0.6:
        stage2_meta = _fetch_youtube_innertube_metadata(video_id, deadline=deadline)
        s2_desc = (stage2_meta or {}).get("description") or ""
        if (not s2_desc or _description_looks_truncated(s2_desc)) and not (stage2_meta or {}).get("blocked"):
            if (deadline - time.monotonic()) > 0.8:
                try:
                    stage2_mobile = _fetch_youtube_html_stage(mobile_url, deadline=deadline, mobile=True)
                except YouTubeFetchError:
                    stage2_mobile = None

    # Pick richest unclipped description across stages
    candidates_desc = [
        (stage1_meta or {}).get("description") or "",
        (stage2_meta or {}).get("description") or "",
        (stage2_mobile or {}).get("description") or "",
    ]
    final_desc = max(candidates_desc, key=len)

    final_title = (
        (stage1_meta or {}).get("title")
        or (stage2_meta or {}).get("title")
        or (stage2_mobile or {}).get("title")
    )
    final_author = (
        (stage1_meta or {}).get("author")
        or (stage2_meta or {}).get("author")
        or (stage2_mobile or {}).get("author")
    )
    final_image = (
        (stage1_meta or {}).get("image")
        or (stage2_meta or {}).get("image")
        or (stage2_mobile or {}).get("image")
    )

    # Supplement missing title/image via lightweight public oEmbed if remaining budget allows
    if (not final_title or not final_image) and not ((stage1_meta or {}).get("blocked") or (stage2_meta or {}).get("blocked")):
        oembed = fetch_youtube_oembed(canonical_url, deadline=deadline)
        if oembed:
            final_title = final_title or oembed.get("title")
            final_author = final_author or oembed.get("author")
            final_image = final_image or oembed.get("image")

    is_blocked = bool(
        (stage1_meta or {}).get("blocked")
        or (stage2_meta or {}).get("blocked")
        or (stage2_mobile or {}).get("blocked")
    )

    if not final_desc:
        if is_blocked:
            raise YouTubeFetchError(
                "blocked_or_unavailable",
                "Dieses YouTube-Video ist privat, nicht verfügbar oder blockiert den Abruf. Du kannst die Zutaten einfach manuell als Text einfügen.",
                status_code=403,
                source_url=canonical_url,
            )
        if stage1_err and stage2_meta is None and stage2_mobile is None:
            raise stage1_err
        if not final_title and not stage1_meta and not stage2_meta and not stage2_mobile:
            raise YouTubeFetchError(
                "blocked_or_unavailable",
                "Die YouTube-Beschreibung konnte nicht abgerufen werden. Bitte nutze „Text manuell einfügen“.",
                status_code=502,
                source_url=canonical_url,
            )

    return {
        "source_url": canonical_url,
        "title": final_title,
        "raw_description": final_desc,
        "author": final_author,
        "image": final_image,
    }
