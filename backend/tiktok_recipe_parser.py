import contextlib
import html
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import parse_qsl, quote, urlencode, urljoin, urlparse, urlunparse

import requests

try:
    import urllib3.util.connection as _urllib3_conn
except Exception:
    _urllib3_conn = None

logger = logging.getLogger(__name__)

TOTAL_FETCH_BUDGET_SECONDS = 9.0
MAX_REDIRECT_HOPS = 5
MAX_HTML_BYTES = 2 * 1024 * 1024
REHYDRATION_MARKER_BYTES = b"__universal_data_for_rehydration__"
SCRIPT_CLOSE_BYTES = b"</script>"

_IPV6_ROUTE_CACHE: Optional[bool] = None
_GAI_LOCK = threading.Lock()
_GAI_DEPTH = 0
_ORIG_ALLOWED_GAI = None


def _has_ipv6_route() -> bool:
    global _IPV6_ROUTE_CACHE
    if _IPV6_ROUTE_CACHE is not None:
        return _IPV6_ROUTE_CACHE
    sock = None
    try:
        sock = socket.socket(socket.AF_INET6, socket.SOCK_DGRAM)
        sock.settimeout(0.2)
        sock.connect(("2001:4860:4860::8888", 80))
        _IPV6_ROUTE_CACHE = True
    except OSError:
        _IPV6_ROUTE_CACHE = False
    except Exception:
        _IPV6_ROUTE_CACHE = True
    finally:
        if sock is not None:
            try:
                sock.close()
            except Exception:
                pass
    return _IPV6_ROUTE_CACHE


@contextlib.contextmanager
def _ipv4_resilience_context():
    """
    When running inside a container/host without external IPv6 routing, temporarily force
    urllib3 DNS family to AF_INET so TikTok connects never stall waiting on IPv6 timeouts.
    """
    global _GAI_DEPTH, _ORIG_ALLOWED_GAI
    if _urllib3_conn is None or _has_ipv6_route():
        yield
        return

    with _GAI_LOCK:
        if _GAI_DEPTH == 0:
            _ORIG_ALLOWED_GAI = _urllib3_conn.allowed_gai_family
            _urllib3_conn.allowed_gai_family = lambda: socket.AF_INET
        _GAI_DEPTH += 1
    try:
        yield
    finally:
        with _GAI_LOCK:
            _GAI_DEPTH = max(0, _GAI_DEPTH - 1)
            if _GAI_DEPTH == 0 and _ORIG_ALLOWED_GAI is not None:
                _urllib3_conn.allowed_gai_family = _ORIG_ALLOWED_GAI
                _ORIG_ALLOWED_GAI = None


def _tiktok_get(url: str, **kwargs):
    with _ipv4_resilience_context():
        return requests.get(url, **kwargs)

TIKTOK_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
}

OEMBED_URL = "https://www.tiktok.com/oembed"

TRACKING_QUERY_PARAMS = {
    "_t", "_r", "is_from_webapp", "sender_device", "sender_web_id",
    "u_code", "share_item_id", "share_app_id", "checksum", "sec_user_id",
    "tt_from", "social_sharing", "enable_checksum", "enter_from", "refer",
    "utm_source", "utm_medium", "utm_campaign", "share_link_id",
}

URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)
BARE_TIKTOK_RE = re.compile(
    r"\b(?:(?:www|m|vm|vt|v)\.)?tiktok\.com/[^\s<>\"'`]+",
    re.IGNORECASE,
)

# Unicode emoji, keycap digits, & pictograph block ranges used to separate inline items and clean captions
KEYCAP_EMOJI_RE = re.compile(r"[0-9#*]\uFE0F?\u20E3")
EMOJI_SEPARATOR_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+(?:\uFE0F|\u200D[\U0001F300-\U0001FAFF\u2600-\u27BF])*[\uFE0F]?"
)
BULLET_SEPARATOR_RE = re.compile(r"[•●◦▪▸▹►✓✔✅👉➕🔸🔹📌★☆➤➢❖]+")
LEADING_DECORATION_RE = re.compile(r"^[\s\-–—*+•●◦▪▸▹►✓✔·:|/\\~]+")

INLINE_METADATA_RE = re.compile(
    r"(?<=\S)\s+((?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|"
    r"Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:)",
    re.IGNORECASE,
)

INLINE_PREP_HEADER_RE = re.compile(
    r"(?<=\S)\s+((?:Zubereitung|Anleitung|So\s+geht'?s|So\s+wird'?s\s+gemacht|"
    r"Instructions|Method|Directions|Steps)(?:\s*\([^)]{1,30}\))?(?:\s*:|(?=\s+(?:[A-ZÄÖÜ0-9]|[\U0001F300-\U0001FAFF]))))",
    re.IGNORECASE,
)

INLINE_SUB_HEADER_RE = re.compile(
    r"(?<=\S)\s+((?:Für\s+(?:den|die|das)\s+[^\n:]{2,35}|Zum\s+(?:Servieren|Garnieren|Bestreuen|Braten|Anbraten|Verfeinern|Dekorieren|Tunken|Dippen|Abschmecken)|Soße|Sauce|Dressing|Teig|Boden|Füllung|Belag|Topping|Marinade|Glasur|Dip)\s*:)",
    re.IGNORECASE,
)

INLINE_ING_HEADER_CANDIDATE_RE = re.compile(
    r"(?:([A-Za-zÄÖÜäöüß]+)\s+)?\b((?:Zutaten(?:\s*\([^)]{1,30}\))?|Ingredients(?:\s*\([^)]{1,30}\))?|"
    r"Was\s+du\s+brauchst|Du\s+brauchst|Ihr\s+braucht)(?:\s*:|(?=\s+(?:\d|[½¼¾⅓⅔⅛]|[A-ZÄÖÜ]))))",
    re.IGNORECASE,
)

_NON_HEADER_PREV_WORDS = {
    "alle", "alles", "die", "der", "den", "das", "restlichen", "übrigen",
    "diese", "diesen", "dieser", "mit", "und", "ohne", "weitere", "allem",
}

INGREDIENT_HEADER_RE = re.compile(
    r"^(?:zutaten(?:\s+liste|\s+für.*)?|was\s+du\s+brauchst|was\s+ihr\s+braucht|"
    r"du\s+brauchst|ihr\s+braucht|man\s+brauchst|man\s+braucht|das\s+brauchst\s+du|"
    r"einkaufsliste|fürs\s+rezept|für\s+das\s+rezept|"
    r"ingredients(?:\s+list|\s+for.*)?|you\s+need|what\s+you\s+need|shopping\s+list)"
    r"(?:\s*\([^)]*\))?\s*:?\s*(.*)$",
    re.IGNORECASE,
)

SUB_INGREDIENT_HEADER_RE = re.compile(
    r"^(?:für\s+(?:den|die|das)\s+[^\n:]{2,35}|zum\s+(?:garnieren|bestreuen|servieren|braten|verfeinern|dekorieren|tunken|dippen)|"
    r"soße|sauce|dressing|teig|boden|füllung|belag|topping|marinade|glasur|dip|salat)\s*:?\s*$",
    re.IGNORECASE,
)

PREP_HEADER_RE = re.compile(
    r"^(?:zubereitung|anleitung|so\s+geht'?s|so\s+wird'?s\s+gemacht|"
    r"schritte|arbeitsschritte|step\s*by\s*step|steps|instructions|"
    r"method|directions|preparation|vorbereitung|hinweis(?:e)?|tipp(?:s)?)"
    r"(?:\s*\([^)]*\))?\s*:?\s*(.*)$",
    re.IGNORECASE,
)

SERVINGS_RE = re.compile(
    r"(?:"
    r"\b(?:portion(?:en)?|personen|pers\.?|servings)\s*:\s*"
    r"(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\b"
    r"(?!\s*(?:min\.?|minute(?:n)?|sek\.?|sekunde(?:n)?|std\.?|stunde(?:n)?|grad|°|g\b|kg\b|ml\b|l\b))"
    r"|\b(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\s*"
    r"(?:portion(?:en)?|personen|pers\.?|servings)\b"
    r"|\b(?:für|ergibt|reicht\s+für)\s*:?\s*"
    r"(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?(?:(\d{1,2})\s*(?:[-–—]|bis)\s*)?(\d{1,2})\s*"
    r"(?=$|[):,;!?.])"
    r")",
    re.IGNORECASE,
)

SOCIAL_FILLER_RE = re.compile(
    r"(?:\blink\s+in\s+(?:der\s+)?bio\b|\bmehr\s+rezepte\b|\bfolge?\s+mir\b|\bfolgt\s+mir\b|"
    r"\bfollow\s+(?:me|for\s+more)\b|\bspeichern\s+nicht\s+vergessen\b|\babspeichern\b|"
    r"\bmerk\s+dir\s+(?:das|dieses)\b|\bsave\s+this\b|\babonniere?\b|\bkommentiere?\b|"
    r"\bmarkiere\s+(?:jemanden|freunde)\b|\brezept\s+(?:gibt'?s\s+)?im\s+(?:video|kommentar)\b|"
    r"\bzutaten\s+im\s+(?:video|kommentar)\b|\bschau\s+dir\s+das\s+video\b|"
    r"\berster\s+kommentar\b|\bkommentare?\b.*\bzutaten\b|"
    r"\bunbezahlte\s+werbung\b|\bwerbung\b|\banzeige\b|\bguten\s+appetit\b|"
    r"\bviel\s+spaß\s+beim\s+(?:nachkochen|nachmachen|ausprobieren)\b|\blasst\s+es\s+euch\s+schmecken\b|"
    r"\bstory\s+time\b|\bfoodie?\b)",
    re.IGNORECASE,
)

STEP_OR_TIME_PREFIX_RE = re.compile(
    r"^(?:schritt\s+\d+|\d+\s*[.)]\s+(?:alles|nun|dann|jetzt|zuerst|danach|anschließend|in\s+einer?|auf\s+|bei\s+|\S+\s+(?:anbraten|kochen|backen|verrühren|schneiden|waschen|erhitzen|servieren)))",
    re.IGNORECASE,
)

TIME_TEMP_LINE_RE = re.compile(
    r"^\d+(?:[.,\-–—]\d+)?\s*(?:min\.?|minute(?:n)?|sek\.?|sekunde(?:n)?|std\.?|stunde(?:n)?|grad|°\s*[cf]?)\b",
    re.IGNORECASE,
)

COOKING_INSTRUCTION_VERB_RE = re.compile(
    r"\b(?:anschwitzen|schwitzen|anrösten|rösten|anbraten|braten|köcheln|aufkochen|einkochen|abgießen|ablöschen|vorheizen|umrühren|verrühren|unterrühren|rühren|"
    r"unterheben|abschmecken|beträufeln|bestreichen|ausrollen|belegen|anrichten|servieren|genießen|zubereiten|"
    r"kochen|backen|dünsten|erhitzen|schneiden|pürieren|zerkleinern|mischen|vermengen|"
    r"hinzufügen|dazugeben|zugeben|rein\s*geben|legen|stellen|ziehen\s+lassen|schmecken\s+lassen|"
    r"schmeckt|probiert|probieren|nachmachen|nachkochen|gelingt|braucht|brauchen|kommt|kommen|"
    r"müsst|musst|könnt|kannst|solltet|habt|habe|lieben|liebe|gemacht)\b",
    re.IGNORECASE,
)

_PURPOSE_PHRASE_RE = re.compile(
    r"\bzum\s+(?:anbraten|braten|anrösten|rösten|garnieren|bestreuen|servieren|verfeinern|kochen|abschmecken|backen|dünsten|einfetten|ablöschen|beträufeln)\b",
    re.IGNORECASE,
)

NARRATIVE_PRONOUN_RE = re.compile(
    r"\b(?:ich|mein(?:e|en|er|es)?|mich|mir|wir|uns|ihr|euch|euer|du|dich|dir|"
    r"dieses|heute|gestern|unbedingt|wirklich|richtig|einfach|super|mega|absolut|lecker)\b",
    re.IGNORECASE,
)

LEADING_QUANTITY_RE = re.compile(
    r"^(?:"
    r"\d+\s+(?:\d+/\d+|[½¼¾⅓⅔⅛⅜⅝⅞])(?:\s*[-–—]\s*\d+(?:\s*(?:\d+/\d+|[½¼¾⅓⅔⅛⅜⅝⅞]))?)?"
    r"|\d+(?:[.,/]\d+)?(?:\s*[-–—]\s*\d+(?:[.,/]\d+)?)?(?=\s|$|[a-zA-ZäöüÄÖÜß])"
    r"|[½¼¾⅓⅔⅛⅜⅝⅞](?=\s|$|[a-zA-ZäöüÄÖÜß])"
    r"|(?:ein(?:e|en|em|er|es)?|halbe(?:r|s|n)?|zwei|drei|vier|fünf|sechs)\b"
    r")",
    re.IGNORECASE,
)

PREP_MODIFIER_ONLY_RE = re.compile(
    r"^(?:fein\s+gewürfelt|gewürfelt|fein\s+gehackt|grob\s+gehackt|gehackt|"
    r"fein\s+gerieben|gerieben|geschält|entkernt|halbiert|geviertelt|"
    r"in\s+scheiben|in\s+stücken?|in\s+streifen|gekocht|blanchiert|aufgetaut|"
    r"getrocknet|frisch|zimmerwarm|weich|flüssig|kalt|warm|heiß|lauwarm|"
    r"edelsüß|rosenscharf|scharf|mild|bio|laktosefrei|glutenfrei|"
    r"nach\s+(?:geschmack|belieben|wahl|bedarf)|optional|etwas|ca\.?|circa|zirka|"
    r"zum\s+(?:anbraten|braten|anrösten|rösten|garnieren|bestreuen|servieren|verfeinern|abschmecken))$",
    re.IGNORECASE,
)


class TikTokFetchError(Exception):
    def __init__(
        self,
        code: str,
        user_message: str,
        status_code: int = 400,
        raw_description: Optional[str] = None,
        title: Optional[str] = None,
        source_url: Optional[str] = None,
    ):
        super().__init__(user_message)
        self.code = code
        self.user_message = user_message
        self.status_code = status_code
        self.raw_description = raw_description
        self.title = title
        self.source_url = source_url


def extract_url_from_input(raw_text: str) -> str:
    text = str(raw_text or "").strip()
    if not text:
        return ""

    matches = URL_IN_TEXT_RE.findall(text)
    cleaned_urls: List[str] = []
    for raw_url in matches:
        clean = raw_url.rstrip(".,!?;:\"'»)>]}")
        if clean:
            cleaned_urls.append(clean)

    for u in cleaned_urls:
        try:
            if is_tiktok_host(urlparse(u).hostname):
                return u
        except Exception:
            continue

    if cleaned_urls:
        return cleaned_urls[0]

    bare_match = BARE_TIKTOK_RE.search(text)
    if bare_match:
        clean_bare = bare_match.group(0).rstrip(".,!?;:\"'»)>]}")
        return f"https://{clean_bare}"

    return text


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


def _is_disallowed_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    )


def validate_safe_tiktok_url(raw_url: str) -> str:
    url = str(raw_url or "").strip()
    if not url:
        raise TikTokFetchError(
            "invalid_url",
            "Die eingegebene TikTok-URL ist ungültig. Bitte prüfe den Link.",
            status_code=400,
        )
    if not re.match(r"^https?://", url, re.IGNORECASE):
        url = f"https://{url}"

    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise TikTokFetchError(
            "invalid_url",
            "Nur HTTP- oder HTTPS-TikTok-Links werden unterstützt.",
            status_code=400,
        )

    if parsed.username or parsed.password:
        raise TikTokFetchError(
            "invalid_url",
            "Die eingegebene TikTok-URL enthält unzulässige Zugangsdaten.",
            status_code=400,
        )

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise TikTokFetchError(
            "invalid_url",
            "Lokale oder interne Adressen sind für den Import nicht zulässig.",
            status_code=400,
        )

    try:
        ip_literal = ipaddress.ip_address(host)
        if _is_disallowed_ip(ip_literal) or not is_tiktok_host(host):
            raise TikTokFetchError(
                "invalid_url",
                "IP-Adressen und fremde Ziele sind für TikTok-Links nicht zulässig.",
                status_code=400,
            )
    except ValueError:
        pass

    if parsed.port not in (None, 80, 443):
        raise TikTokFetchError(
            "invalid_url",
            "Der angegebene Port ist für TikTok-Links nicht zulässig.",
            status_code=400,
        )

    if not is_tiktok_host(host):
        raise TikTokFetchError(
            "invalid_url",
            "Nur offizielle TikTok-Domains werden als TikTok-Weiterleitung akzeptiert.",
            status_code=400,
        )

    # Best-effort DNS check against SSRF / DNS rebinding (gracefully skip if offline mock has no DNS)
    try:
        infos = socket.getaddrinfo(host, None)
        for info in infos:
            addr = info[4][0].split("%")[0]
            try:
                ip_obj = ipaddress.ip_address(addr)
                if _is_disallowed_ip(ip_obj):
                    raise TikTokFetchError(
                        "invalid_url",
                        "Diese Adresse verweist auf ein geschütztes internes Netzwerk.",
                        status_code=400,
                    )
            except ValueError:
                continue
    except socket.gaierror:
        pass

    return url


def canonicalize_tiktok_url(url: str) -> str:
    parsed = urlparse(url)
    kept_params = [
        (k, v) for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    new_query = urlencode(kept_params) if kept_params else ""
    scheme = "https" if parsed.scheme.lower() in ("http", "https") else parsed.scheme
    return urlunparse((scheme, parsed.netloc, parsed.path, "", new_query, ""))


def _safe_close_response(resp: Any) -> None:
    close_fn = getattr(resp, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def _is_media_content_type(resp: Any) -> bool:
    headers = getattr(resp, "headers", None)
    if not headers or not hasattr(headers, "get"):
        return False
    raw_ct = headers.get("Content-Type") or headers.get("content-type") or ""
    if not isinstance(raw_ct, str):
        return False
    ct = raw_ct.split(";")[0].strip().lower()
    return ct.startswith(("video/", "audio/")) or ct == "application/octet-stream"


def _read_bounded_html(resp: Any, deadline: Optional[float] = None, max_bytes: int = MAX_HTML_BYTES) -> str:
    if _is_media_content_type(resp):
        raise TikTokFetchError(
            "blocked_or_unavailable",
            "Dieser TikTok-Link verweist direkt auf eine Mediendatei und kann nicht als Beschreibung geladen werden.",
            status_code=403,
        )

    # In real requests with stream=True, _content_consumed is False until iterated.
    if getattr(resp, "_content_consumed", None) is False and hasattr(resp, "iter_content"):
        buf = bytearray()
        lower_buf = bytearray()
        total = 0
        rehydration_pos = -1

        for chunk in resp.iter_content(chunk_size=16384):
            if chunk:
                remaining = max_bytes - total
                if remaining <= 0:
                    break
                piece = chunk[:remaining] if len(chunk) > remaining else chunk
                buf.extend(piece)
                lower_buf.extend(piece.lower())
                total += len(piece)

                if rehydration_pos == -1:
                    rehydration_pos = lower_buf.find(REHYDRATION_MARKER_BYTES)
                if rehydration_pos != -1 and lower_buf.find(SCRIPT_CLOSE_BYTES, rehydration_pos) != -1:
                    # Complete __UNIVERSAL_DATA_FOR_REHYDRATION__ script received -> stop streaming immediately
                    break

            if deadline is not None and time.monotonic() >= deadline:
                # Only fail hard if no metadata marker arrived at all before the wall-clock deadline
                if rehydration_pos == -1 and b"sigi_state" not in lower_buf and b"og:description" not in lower_buf:
                    raise TikTokFetchError(
                        "blocked_or_unavailable",
                        "TikTok hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
                        status_code=504,
                    )
                break

        encoding = getattr(resp, "encoding", None) or "utf-8"
        return bytes(buf).decode(encoding, errors="replace")

    raw_text = getattr(resp, "text", None)
    if isinstance(raw_text, str):
        return raw_text[:max_bytes]

    raw_content = getattr(resp, "content", None)
    if isinstance(raw_content, (bytes, bytearray)):
        return bytes(raw_content[:max_bytes]).decode("utf-8", errors="replace")

    return ""


def _remaining_timeout(deadline: float, connect_cap: float = 2.5, read_cap: float = 3.0) -> Tuple[float, float]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.1:
        raise TikTokFetchError(
            "blocked_or_unavailable",
            "TikTok hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
            status_code=504,
        )
    return (min(connect_cap, remaining), min(read_cap, remaining))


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
                "TikTok hat nicht rechtzeitig geantwortet. Bitte füge das Rezept über „Text manuell einfügen“ ein.",
                status_code=504,
                source_url=canonicalize_tiktok_url(current),
            )
        except requests.RequestException:
            raise TikTokFetchError(
                "blocked_or_unavailable",
                "TikTok ist gerade nicht erreichbar. Du kannst die Zutaten einfach über „Text manuell einfügen“ eingeben.",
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
    # Strip standard TikTok SEO wrapper: "12K Likes, 34 Kommentare. TikTok-Video von @chef (...): „...“"
    quoted = re.search(r"TikTok[^\n:]{0,160}:\s*[„\"](.+)[“\"]$", text, re.DOTALL | re.IGNORECASE)
    if quoted:
        return quoted.group(1).strip()
    return text


_HTML_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_HTML_LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_HTML_TAG_ATTR_RE = re.compile(
    r"""(?:^|[\s/])([a-zA-Z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))"""
)


def _parse_html_tag_attrs(tag_html: str) -> Dict[str, str]:
    """Parse attributes from a single tag-bounded `<meta ...>` or `<link ...>` string in linear time."""
    attrs: Dict[str, str] = {}
    for m in _HTML_TAG_ATTR_RE.finditer(tag_html):
        key = m.group(1).lower()
        if m.group(2) is not None:
            val = m.group(2)
        elif m.group(3) is not None:
            val = m.group(3)
        else:
            val = m.group(4) or ""
        attrs[key] = val
    return attrs


def _extract_canonical_url_from_html(html_text: str) -> Optional[str]:
    if not html_text:
        return None
    for tag_match in _HTML_LINK_TAG_RE.finditer(html_text):
        attrs = _parse_html_tag_attrs(tag_match.group(0))
        rel_tokens = attrs.get("rel", "").lower().split()
        if "canonical" in rel_tokens:
            href = html.unescape((attrs.get("href") or "").strip())
            if re.match(r"^https?://", href, re.IGNORECASE):
                return href
    return None


def _extract_script_json_by_id(
    html_text: str,
    script_id: str,
    lower_html: Optional[str] = None,
) -> Optional[str]:
    """Locate `<script id="...">...</script>` using linear str.find so giant JSON blobs never trigger backtracking."""
    if not html_text or not script_id:
        return None
    lh = lower_html if lower_html is not None else html_text.lower()
    target = script_id.lower()
    search_from = 0
    while True:
        id_pos = lh.find(target, search_from)
        if id_pos == -1:
            return None
        search_from = id_pos + len(target)

        if id_pos == 0 or id_pos + len(target) >= len(lh):
            continue
        open_q = lh[id_pos - 1]
        close_q = lh[id_pos + len(target)]
        if open_q not in ('"', "'") or close_q != open_q:
            continue

        tag_open = lh.rfind("<", max(0, id_pos - 512), id_pos)
        if tag_open == -1 or not lh.startswith("<script", tag_open):
            continue
        after_script = tag_open + 7
        if after_script < len(lh) and not (lh[after_script].isspace() or lh[after_script] == ">"):
            continue
        if ">" in lh[tag_open:id_pos]:
            continue

        prefix_before_quote = lh[tag_open + 7:id_pos - 1].rstrip()
        if not prefix_before_quote.endswith("="):
            continue
        attr_region = prefix_before_quote[:-1].rstrip()
        if not attr_region.endswith("id"):
            continue
        before_id_idx = len(attr_region) - 2
        if before_id_idx > 0 and not (attr_region[before_id_idx - 1].isspace() or attr_region[before_id_idx - 1] in ('"', "'")):
            continue

        tag_close = lh.find(">", id_pos + len(target) + 1)
        if tag_close == -1:
            return None
        script_end = lh.find("</script", tag_close + 1)
        if script_end == -1:
            return None
        return html_text[tag_close + 1:script_end].strip()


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
                "Die Verbindung zu TikTok wurde unterbrochen. Bitte nutze „Text manuell einfügen“.",
                status_code=502,
                source_url=canonicalize_tiktok_url(current),
            )
        finally:
            if resp is not None:
                _safe_close_response(resp)

    raise TikTokFetchError(
        "blocked_or_unavailable",
        "Zu viele Weiterleitungen bei TikTok. Bitte nutze „Text manuell einfügen“.",
        status_code=502,
        source_url=canonicalize_tiktok_url(current),
    )


def _strip_social_tokens(text: str) -> str:
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").replace("\u200b", "")
    # Remove embedded URLs, #hashtags, and @mentions cleanly
    s = URL_IN_TEXT_RE.sub(" ", s)
    s = re.sub(r"(?:^|\s)#[A-Za-zÄÖÜäöüß0-9_]+", " ", s)
    s = re.sub(r"(?:^|\s)@[A-Za-z0-9._-]+", " ", s)
    return s


def _split_collapsed_sections(text: str) -> str:
    s = KEYCAP_EMOJI_RE.sub("\n", text)
    s = INLINE_METADATA_RE.sub(r"\n\1", s)
    s = INLINE_PREP_HEADER_RE.sub(r"\n\1", s)
    s = INLINE_SUB_HEADER_RE.sub(r"\n\1", s)

    def _ing_repl(m: re.Match) -> str:
        prev = (m.group(1) or "").strip()
        hdr = m.group(2)
        if prev and prev.lower() in _NON_HEADER_PREV_WORDS:
            return m.group(0)
        if prev:
            return f"{prev}\n{hdr}"
        return f"\n{hdr}"

    s = INLINE_ING_HEADER_CANDIDATE_RE.sub(_ing_repl, s)
    return s


_INLINE_DASH_STAR_BULLET_RE = re.compile(r"(?<=\S)\s+([-–—*])\s+(?=\S)")


def _split_inline_dash_star_bullets(line: str) -> List[str]:
    if not line:
        return []
    split_points: List[int] = []
    for m in _INLINE_DASH_STAR_BULLET_RE.finditer(line):
        pos = m.start()
        prefix = line[:pos]
        if prefix.count("(") > prefix.count(")"):
            continue
        sym = m.group(1)
        stripped_prefix = prefix.rstrip()
        after = line[m.end():].lstrip()
        # Keep spaced numeric ranges like "1 - 2 Karotten" or "ca. 5 - 6 Personen" intact
        if (
            sym in ("-", "–", "—")
            and re.search(r"(?:^|[:\-–—*•]|\bca\.?)\s*\d+(?:[.,/]\d+)?$", stripped_prefix, re.IGNORECASE)
            and re.match(r"^\d", after)
        ):
            continue
        if sym == "*" and stripped_prefix and stripped_prefix[-1].isdigit() and re.match(r"^\d", after):
            continue
        split_points.append(pos)

    if not split_points:
        return [line]

    out: List[str] = []
    prev = 0
    for pt in split_points:
        chunk = line[prev:pt].strip()
        if chunk:
            out.append(chunk)
        m_after = _INLINE_DASH_STAR_BULLET_RE.match(line, pt)
        prev = m_after.end() if m_after else pt
    tail = line[prev:].strip()
    if tail:
        out.append(tail)
    return out or [line]


def _expand_inline_emoji_and_bullets(raw_line: str) -> List[str]:
    # Convert keycaps, emoji runs, bullet symbols, and inline spaced '-' / '*' bullets into line boundaries
    s = KEYCAP_EMOJI_RE.sub("\n", raw_line)
    s = EMOJI_SEPARATOR_RE.sub("\n", s)
    s = BULLET_SEPARATOR_RE.sub("\n", s)
    expanded: List[str] = []
    for part in s.split("\n"):
        expanded.extend(_split_inline_dash_star_bullets(part))

    out: List[str] = []
    for part in expanded:
        cleaned = LEADING_DECORATION_RE.sub("", part).strip()
        # Clean common social count/list prefixes: "2x Eier" -> "2 Eier", "1) 200 g Mehl" -> "200 g Mehl"
        cleaned = re.sub(r"^(\d+(?:[.,/]\d+)?)\s*[x×]\s+", r"\1 ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^\d+\s*[.)]\s+(?=\d|[½¼¾⅓⅔⅛⅜⅝⅞])", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned:
            out.append(cleaned)
    return out


def _detect_servings_from_text(text: str) -> float:
    for line in (text or "").splitlines():
        m = SERVINGS_RE.search(line)
        if m:
            raw_num = m.group(2) or m.group(4) or m.group(6) or m.group(1) or m.group(3) or m.group(5)
            try:
                val = int(raw_num)
                if 1 <= val <= 24:
                    return float(val)
            except Exception:
                continue
    return 4.0


_INLINE_QTY_START_RE = re.compile(
    r"\s+(?=((?:\d+\s+(?:\d+/\d+|[½¼¾⅓⅔⅛⅜⅝⅞])|\d+(?:[.,/]\d+)?(?:\s*[-–—]\s*\d+(?:[.,/]\d+)?)?|[½¼¾⅓⅔⅛⅜⅝⅞])(?=\s*[a-zA-ZäöüÄÖÜß])))"
)
_PRECEDING_NON_SPLIT_TOKENS = {
    "à", "ca.", "ca", "circa", "zirka", "etwa", "oder", "bis", "min.", "auf", "bei", "für", "zu", "mit", "von", "x",
}
_TRAILING_PREP_BOUNDARY_RE = re.compile(
    r"((?:zum\s+(?:Servieren|Anbraten|Braten|Anrösten|Rösten|Garnieren|Bestreuen|Verfeinern|Kochen|Abschmecken)|"
    r"nach\s+(?:Wahl|Bedarf|Geschmack|Belieben)))\s+(?=(?:[Ee]twas\b|[Pp]rise\b|[Ss]pritzer\b|[Ss]chuss\b|[A-ZÄÖÜ]))",
    re.IGNORECASE,
)
_TRAILING_STAPLE_START_RE = re.compile(
    r"(?<=\S)\s+(?=(?:Salz\s*(?:&|und)\s*Pfeffer|Pfeffer\s*(?:&|und)\s*Salz|"
    r"Etwas\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß]+(?:\s+nach\s+(?:Bedarf|Geschmack|Belieben|Wahl))?|"
    r"Prise\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß]+)\b)",
    re.IGNORECASE,
)


def _split_collapsed_ingredient_line(line: str) -> List[str]:
    # Only split when line is long enough or contains multiple space-separated quantified items
    if not line or (len(line) < 28 and line.count(" ") < 3):
        return [line] if line else []

    split_points: List[int] = []
    for m in _INLINE_QTY_START_RE.finditer(line):
        pos = m.start()
        prefix = line[:pos]
        # Skip positions inside parentheses e.g. "(z. B. 400 g)" or "(1 Dose)"
        if prefix.count("(") > prefix.count(")"):
            continue
        stripped_prefix = prefix.rstrip()
        if not stripped_prefix or stripped_prefix[-1] in ("-", "–", "—", "/", ":", "×", "x", "("):
            continue
        prev_word = stripped_prefix.split()[-1].lower()
        if prev_word in _PRECEDING_NON_SPLIT_TOKENS:
            continue

        qty_token = m.group(1) or ""
        # Never split the fraction half of a mixed number like "1 1/2" or "1 ½"
        if re.search(r"(?:^|\s)\d+$", stripped_prefix) and re.match(r"^(?:\d+/\d+|[½¼¾⅓⅔⅛⅜⅝⅞])$", qty_token):
            continue

        after_qty_pos = m.end() + len(qty_token)
        after_qty = line[after_qty_pos:after_qty_pos + 16]
        if after_qty.startswith((":", "%", "°")) or re.match(
            r"\s*(?:%|grad|°|min\.?|minute(?:n)?|std\.?|stunde(?:n)?|sek\.?|sekunde(?:n)?)\b",
            after_qty,
            re.IGNORECASE,
        ):
            continue
        split_points.append(m.end())

    segments: List[str] = []
    if not split_points:
        segments = [line]
    else:
        prev = 0
        for pt in split_points:
            chunk = line[prev:pt].strip()
            if chunk:
                segments.append(chunk)
            prev = pt
        tail = line[prev:].strip()
        if tail:
            segments.append(tail)

    # Split trailing unquantified staples (e.g. "Salz und Pfeffer Etwas Wasser nach Bedarf") cleanly
    final_segments: List[str] = []
    for seg in segments:
        s1 = _TRAILING_PREP_BOUNDARY_RE.sub(r"\1\n", seg)
        for sub1 in s1.split("\n"):
            sub1_clean = sub1.strip()
            if not sub1_clean:
                continue
            s2 = _TRAILING_STAPLE_START_RE.sub("\n", sub1_clean)
            for sub2 in s2.split("\n"):
                c = sub2.strip()
                if c:
                    final_segments.append(c)

    return final_segments or [line]


def _split_inline_commas_and_pairs(
    line: str,
    in_explicit_ingredients: bool,
    taxonomy_match_fn: Optional[Callable[[str], Tuple[Optional[Dict[str, Any]], float]]] = None,
) -> List[str]:
    # Split "&" / "und" pairs like "Salz & Pfeffer" when both sides match taxonomy cleanly
    amp_match = re.match(r"^([^,&\d][^,&]{1,28})\s*(?:&|\bund\b)\s*([^,&\d][^,&]{1,28})$", line, re.IGNORECASE)
    if amp_match and taxonomy_match_fn:
        left = amp_match.group(1).strip()
        right = amp_match.group(2).strip()
        m_left, c_left = taxonomy_match_fn(left)
        m_right, c_right = taxonomy_match_fn(right)
        if m_left and c_left >= 0.85 and m_right and c_right >= 0.85:
            return [left, right]

    if "," not in line:
        return [line]

    parts = [p.strip() for p in re.split(r"(?:(?<!\d),|,(?!\d))", line) if p.strip()]
    if len(parts) > 1 and re.match(r"^(?:etc\.?|usw\.?|u\.?\s*ä\.?|und\s+so\s+weiter|u\.?\s*v\.?\s*m\.?)$", parts[-1], re.IGNORECASE):
        parts = parts[:-1]
    if len(parts) <= 1:
        return parts or [line]

    # Never split lines like "3 EL Paprikapulver, edelsüß" or "2 Zwiebeln, fein gewürfelt"
    if len(parts) == 2 and PREP_MODIFIER_ONLY_RE.match(parts[1]):
        return [line]

    quantified_parts = sum(1 for p in parts if LEADING_QUANTITY_RE.match(p))
    if quantified_parts >= 2:
        return parts

    if in_explicit_ingredients or quantified_parts >= 1 or (taxonomy_match_fn and 2 <= len(parts) <= 6):
        # Split if every part looks like a standalone ingredient (quantity OR taxonomy match)
        valid_split = True
        for idx, p in enumerate(parts):
            if idx > 0 and PREP_MODIFIER_ONLY_RE.match(p):
                valid_split = False
                break
            if LEADING_QUANTITY_RE.match(p):
                continue
            if taxonomy_match_fn:
                matched, conf = taxonomy_match_fn(p)
                if matched and conf >= 0.8:
                    continue
            valid_split = False
            break
        if valid_split:
            return parts

    return [line]


def _is_instruction_or_prose(line: str, has_quantity: bool) -> bool:
    if not line:
        return True
    if SOCIAL_FILLER_RE.search(line):
        return True
    if TIME_TEMP_LINE_RE.match(line):
        return True
    if STEP_OR_TIME_PREFIX_RE.match(line):
        return True
    verb_check_text = _PURPOSE_PHRASE_RE.sub(" ", line)
    if COOKING_INSTRUCTION_VERB_RE.search(verb_check_text):
        return True

    words = line.split()
    if not has_quantity:
        if len(words) > 5 or len(line) > 55:
            return True
        if line.endswith((".", "!", "?")) and len(words) > 2:
            return True
        if NARRATIVE_PRONOUN_RE.search(line) and len(words) >= 2:
            return True
    else:
        # Even lines starting with numbers shouldn't pass if clearly long instruction sentences
        if len(words) > 12 or len(line) > 90:
            return True

    return False


def _derive_recipe_title(cleaned_lines: List[str], fallback_author: Optional[str] = None, default_title: str = "TikTok-Rezept") -> str:
    for line in cleaned_lines:
        if INGREDIENT_HEADER_RE.match(line) or PREP_HEADER_RE.match(line) or SUB_INGREDIENT_HEADER_RE.match(line):
            break
        if re.match(r"^(?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:", line, re.IGNORECASE):
            continue
        if SOCIAL_FILLER_RE.search(line):
            continue
        if LEADING_QUANTITY_RE.match(line):
            continue
        # Remove wrapping emojis / trailing punctuation / "Rezept:" prefix
        candidate = re.sub(r"^(?:rezept|recipe)\s*:\s*", "", line, flags=re.IGNORECASE).strip(" :-–—!?.")
        if 3 <= len(candidate) <= 80 and not re.match(r"^(?:part|teil)\s*\d+$", candidate, re.IGNORECASE):
            return candidate
    if fallback_author:
        return f"TikTok-Rezept von {fallback_author}"
    return default_title


_NON_SENTENCE_END_ABBR = {
    "z.", "b.", "ca.", "d.", "h.", "u.", "a.", "o.", "ä.", "nr.", "min.", "sek.", "std.", "t.", "p.", "kl.", "gr.",
}


def _looks_like_implicit_prep_sentence(text: str) -> bool:
    if not text:
        return False
    if PREP_HEADER_RE.match(text) or STEP_OR_TIME_PREFIX_RE.match(text):
        return True
    no_parens = re.sub(r"\([^)]*\)", " ", text)
    prose_check = _PURPOSE_PHRASE_RE.sub(" ", no_parens).strip()
    words = prose_check.split()
    if len(words) < 4:
        return False
    if COOKING_INSTRUCTION_VERB_RE.search(prose_check):
        return True
    if len(words) >= 6 and NARRATIVE_PRONOUN_RE.search(prose_check):
        return True
    return False


def _split_sentence_before_implicit_prep(line: str) -> List[str]:
    if not line or len(line) < 20:
        return [line] if line else []
    for m in re.finditer(r"([.!?])\s+(?=[A-ZÄÖÜ])", line):
        punct_end = m.start(1) + 1
        prefix = line[:punct_end]
        if prefix.count("(") > prefix.count(")"):
            continue
        last_tok = prefix.split()[-1].lower()
        if last_tok in _NON_SENTENCE_END_ABBR:
            continue
        tail = line[m.end():].strip()
        if _looks_like_implicit_prep_sentence(tail):
            head = prefix.strip()
            return [part for part in (head, tail) if part]
    return [line]


def _is_implicit_prep_line(line: str, seen_count: int, has_explicit_ing_header: bool) -> bool:
    min_seen = 1 if has_explicit_ing_header else 2
    if seen_count < min_seen:
        return False
    if STEP_OR_TIME_PREFIX_RE.match(line):
        return True
    no_parens = re.sub(r"\([^)]*\)", " ", line)
    prose_check = _PURPOSE_PHRASE_RE.sub(" ", no_parens).strip()
    words = prose_check.split()
    has_qty = bool(LEADING_QUANTITY_RE.match(line))
    if not has_qty:
        if len(words) >= 4 and (
            COOKING_INSTRUCTION_VERB_RE.search(prose_check)
            or (len(words) >= 6 and NARRATIVE_PRONOUN_RE.search(prose_check))
        ):
            return True
    else:
        if (len(words) >= 9 or line.rstrip().endswith((".", "!"))) and COOKING_INSTRUCTION_VERB_RE.search(prose_check):
            return True
    return False


def extract_social_caption_candidates(
    raw_caption: str,
    taxonomy_match_fn: Optional[Callable[[str], Tuple[Optional[Dict[str, Any]], float]]] = None,
    has_user_mapping_fn: Optional[Callable[[str], bool]] = None,
    is_section_header_fn: Optional[Callable[[str], bool]] = None,
    fallback_author: Optional[str] = None,
    default_title: str = "TikTok-Rezept",
) -> Dict[str, Any]:
    """
    Deterministic rule- and taxonomy-based caption cleaner & candidate extractor.
    Separates ingredient sections vs preparation sections (including single-line collapsed posts),
    expands keycap/emoji/bullet/inline lists, strips hashtags/mentions/CTA prose,
    and enforces Rule 1 (quantity) & Rule 2 (taxonomy match).
    """
    raw_text = str(raw_caption or "").strip()
    if not raw_text:
        return {"title": default_title, "servings": 4.0, "lines": []}

    stripped = _split_collapsed_sections(_strip_social_tokens(raw_text))
    expanded_lines: List[str] = []
    for raw_l in stripped.splitlines():
        expanded_lines.extend(_expand_inline_emoji_and_bullets(raw_l))

    servings = _detect_servings_from_text("\n".join(expanded_lines))
    title = _derive_recipe_title(expanded_lines, fallback_author=fallback_author, default_title=default_title)

    has_explicit_ingredient_header = any(INGREDIENT_HEADER_RE.match(l) for l in expanded_lines)
    in_ingredient_section = not has_explicit_ingredient_header
    in_prep_section = False

    section_filtered_lines: List[str] = []
    for line in expanded_lines:
        ing_hdr = INGREDIENT_HEADER_RE.match(line)
        if ing_hdr:
            in_ingredient_section = True
            in_prep_section = False
            trailing = (ing_hdr.group(1) or "").strip()
            if trailing:
                section_filtered_lines.append(trailing)
            continue

        prep_hdr = PREP_HEADER_RE.match(line)
        if prep_hdr:
            in_prep_section = True
            in_ingredient_section = False
            continue

        if SUB_INGREDIENT_HEADER_RE.match(line):
            in_ingredient_section = True
            in_prep_section = False
            section_filtered_lines.append(line)
            continue

        if in_prep_section:
            continue

        if has_explicit_ingredient_header and not in_ingredient_section:
            continue

        section_filtered_lines.append(line)

    # Split attached prep sentences before cutting off implicit preparation prose/tips
    sentence_split_lines: List[str] = []
    for line in section_filtered_lines:
        sentence_split_lines.extend(_split_sentence_before_implicit_prep(line))

    prep_trimmed_lines: List[str] = []
    seen_ing_candidates = 0
    in_implicit_prep = False
    for line in sentence_split_lines:
        if SUB_INGREDIENT_HEADER_RE.match(line):
            in_implicit_prep = False
            prep_trimmed_lines.append(line)
            continue
        if in_implicit_prep:
            continue
        if _is_implicit_prep_line(line, seen_ing_candidates, has_explicit_ingredient_header):
            in_implicit_prep = True
            continue
        seen_ing_candidates += 1
        prep_trimmed_lines.append(line)

    # Expand space-separated collapsed ingredient lines FIRST, then commas & "Salz & Pfeffer" pairs
    collapsed_expanded: List[str] = []
    for line in prep_trimmed_lines:
        if has_explicit_ingredient_header:
            collapsed_expanded.extend(_split_collapsed_ingredient_line(line))
        else:
            collapsed_expanded.append(line)

    split_candidates: List[str] = []
    for line in collapsed_expanded:
        split_candidates.extend(
            _split_inline_commas_and_pairs(
                line,
                in_explicit_ingredients=has_explicit_ingredient_header,
                taxonomy_match_fn=taxonomy_match_fn,
            )
        )

    final_lines: List[str] = []
    for cand in split_candidates:
        c = LEADING_DECORATION_RE.sub("", cand).strip()
        c = re.sub(r"\s+", " ", c).strip()
        if not c:
            continue

        # Keep valid subsection labels (e.g. "Für die Soße:") as harmless section headers if section_header_fn recognizes them
        if is_section_header_fn and is_section_header_fn(c):
            continue

        has_qty = bool(LEADING_QUANTITY_RE.match(c))
        if _is_instruction_or_prose(c, has_quantity=has_qty):
            continue

        if has_qty:
            final_lines.append(c)
            continue

        # Rule 2: Short quantity-less candidate allowed when matched against product taxonomy or user mapping
        matched_ok = False
        if has_user_mapping_fn and has_user_mapping_fn(c):
            matched_ok = True
        elif taxonomy_match_fn:
            m_tax, conf = taxonomy_match_fn(c)
            if m_tax and conf >= 0.8:
                matched_ok = True

        if matched_ok:
            final_lines.append(c)

    return {
        "title": title,
        "servings": servings,
        "lines": final_lines,
    }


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
                # If Stage 1 already yielded a non-empty description, fall back gracefully to Stage 1 instead of hard failing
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
