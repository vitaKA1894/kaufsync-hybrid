import contextlib
import html
import ipaddress
import json
import logging
import re
import socket
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

try:
    import urllib3.util.connection as _urllib3_conn
except Exception:
    _urllib3_conn = None

logger = logging.getLogger(__name__)

TOTAL_FETCH_BUDGET_SECONDS = 9.0
MAX_REDIRECT_HOPS = 5
MAX_HTML_BYTES = 2 * 1024 * 1024
SCRIPT_CLOSE_BYTES = b"</script>"

_IPV6_ROUTE_CACHE: Optional[bool] = None
_GAI_LOCK = threading.Lock()
_GAI_DEPTH = 0
_ORIG_ALLOWED_GAI = None

SOCIAL_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "de-DE,de;q=0.9,en-US;q=0.8,en;q=0.7",
}

URL_IN_TEXT_RE = re.compile(r"https?://[^\s<>\"'`]+", re.IGNORECASE)

# Unicode emoji, keycap digits, & pictograph block ranges used to separate inline items and clean captions
KEYCAP_EMOJI_RE = re.compile(r"[0-9#*]\uFE0F?\u20E3")
EMOJI_SEPARATOR_RE = re.compile(
    r"[\U0001F300-\U0001FAFF\u2600-\u27BF]+(?:\uFE0F|\u200D[\U0001F300-\U0001FAFF\u2600-\u27BF])*[\uFE0F]?"
)
BULLET_SEPARATOR_RE = re.compile(r"[•●◦▪▸▹►✓✔✅👉➕🔸🔹📌★☆➤➢❖]+")
LEADING_DECORATION_RE = re.compile(r"^[\s\-–—*+•●◦▪▸▹►✓✔·:|/\\~]+")

INLINE_METADATA_RE = re.compile(
    r"(?<=\S)(?<!\d)\s+((?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|"
    r"Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:)",
    re.IGNORECASE,
)

INLINE_PREP_HEADER_RE = re.compile(
    r"(?<=\S)\s+((?:Zubereitung|Anleitung|So\s+geht'?s|So\s+wird'?s\s+gemacht|"
    r"Instructions|Method|Directions|Steps)(?:\s*\([^)]{1,30}\))?(?:\s*:|(?=\s+(?:[A-ZÄÖÜ0-9]|[\U0001F300-\U0001FAFF]))))",
    re.IGNORECASE,
)

INLINE_SUB_HEADER_RE = re.compile(
    r"(?<=\S)\s+((?:Für\s+(?:den|die|das)\s+[^\n:]{2,35}|"
    r"Zum\s+(?:Servieren|Garnieren|Bestreuen|Braten|Anbraten|Verfeinern|Dekorieren|Tunken|Dippen|Abschmecken)|"
    r"Soße|Sauce|Dressing|Teig|Boden|Füllung|Belag|Topping|Marinade|Glasur|Dip)\s*:)",
    re.IGNORECASE,
)

INLINE_ALTERNATIVE_RE = re.compile(
    r"(?<=\S)\s+((?:oder\s+)?alternativ(?:e(?:n)?)?\s*:)",
    re.IGNORECASE,
)

INLINE_ING_HEADER_CANDIDATE_RE = re.compile(
    r"(?:([A-Za-zÄÖÜäöüß]+)\s+)?\b((?:Zutaten(?:\s+(?:für|for)\s+[^\n:]{1,35}|\s+(?:ca\.?\s*)?\d{1,2}(?:\s*[-–—]\s*\d{1,2})?\s*(?:Portion(?:en)?|Personen|Pers\.?|Servings))?(?:\s*\([^)]{1,30}\))?|"
    r"Ingredients(?:\s+(?:for)\s+[^\n:]{1,35})?(?:\s*\([^)]{1,30}\))?|"
    r"Was\s+du\s+brauchst|Du\s+brauchst|Ihr\s+braucht)(?:\s*:|(?=\s+(?:\d|[½¼¾⅓⅔⅛]|[A-ZÄÖÜ]))))",
    re.IGNORECASE,
)

_NON_HEADER_PREV_WORDS = {
    "alle", "alles", "die", "der", "den", "das", "restlichen", "übrigen",
    "diese", "diesen", "dieser", "mit", "und", "ohne", "weitere", "allem",
}

INGREDIENT_HEADER_RE = re.compile(
    r"^(?:zutaten(?:\s+liste)?|was\s+du\s+brauchst|was\s+ihr\s+braucht|"
    r"du\s+brauchst|ihr\s+braucht|man\s+brauchst|man\s+braucht|das\s+brauchst\s+du|"
    r"einkaufsliste|fürs\s+rezept|für\s+das\s+rezept|"
    r"ingredients(?:\s+list)?|you\s+need|what\s+you\s+need|shopping\s+list)"
    r"(?:\s*\([^)]*\))?"
    r"(?:\s*(?:(?:für|ergibt|reicht\s+für|for)\s+)?(?:ca\.?\s*|circa\s+|zirka\s+|etwa\s+)?\d{1,2}(?:\s*[-–—]\s*\d{1,2})?\s*(?:portion(?:en)?|personen|pers\.?|servings))?"
    r"(?:\s+(?:für|for)\s+[^:\n]{1,35})?"
    r"(?:\s*\([^)]*\))?"
    r"\s*:?\s*(.*)$",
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

ALTERNATIVE_PREFIX_RE = re.compile(
    r"^(?:oder\s+)?alternativ(?:e(?:n)?)?\s*:\s*(.+)$",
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

SERIES_OR_PROMO_LINE_RE = re.compile(
    r"^(?:"
    r"(?:teil|folge|part|episode|kapitel)\s*\d+(?:\s*[|:\-–—•].*)?$"
    r"|(?:unbezahlte\s+)?(?:anzeige|werbung|kooperation|sponsoring|promotion|eigenwerbung)(?:\b.*|$)"
    r")",
    re.IGNORECASE,
)

SOCIAL_FILLER_RE = re.compile(
    r"(?:\blink\s+in\s+(?:der\s+)?bio\b|\bmehr\s+rezepte\b|\bfolge?\s+mir\b|\bfolgt\s+mir\b|"
    r"\bfollow\s+(?:me|for\s+more)\b|\bspeichern\s+nicht\s+vergessen\b|\babspeichern\b|"
    r"\bmerk\s+dir\s+(?:das|dieses)\b|\bsave\s+this\b|\babonniere?t?\b|\bkommentiere?t?\b|"
    r"\bmarkiere\s+(?:jemanden|freunde)\b|\brezept\s+(?:gibt'?s\s+)?im\s+(?:video|kommentar)\b|"
    r"\bzutaten\s+im\s+(?:video|kommentar)\b|\bschau\s+dir\s+das\s+video\b|"
    r"\berster\s+kommentar\b|\bkommentare?\b.*\bzutaten\b|"
    r"\bunbezahlte\s+werbung\b|\bwerbung\b|\banzeige\b|\brabattcode\b|\bgutscheincode\b|\baffiliate\b|"
    r"\bguten\s+appetit\b|\bviel\s+spaß\s+beim\s+(?:nachkochen|nachmachen|ausprobieren)\b|"
    r"\blasst\s+es\s+euch\s+schmecken\b|\bstory\s+time\b|\bfoodie?\b|"
    r"\b(?:teil|folge|part|episode)\s+\d+\s*[|:\-–—])",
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

BARE_SERVINGS_LINE_RE = re.compile(
    r"^\d{1,2}\s*(?:[-–—]\s*\d{1,2}\s*)?(?:portion(?:en)?|personen|pers\.?|servings)\s*:?$",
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

_UNCOUNTED_QTY_WORD_RE = re.compile(
    r"^(?:etwas|prise|spritzer|schuss|handvoll|wenig|reichlich|viel)\b",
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

_HTML_META_TAG_RE = re.compile(r"<meta\b[^>]*>", re.IGNORECASE)
_HTML_LINK_TAG_RE = re.compile(r"<link\b[^>]*>", re.IGNORECASE)
_HTML_TAG_ATTR_RE = re.compile(
    r"""(?:^|[\s/])([a-zA-Z_:][\w:.-]*)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+))"""
)


class SocialFetchError(Exception):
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


def has_ipv6_route() -> bool:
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
def ipv4_resilience_context(has_ipv6_route_fn: Optional[Callable[[], bool]] = None):
    """
    When running inside a container/host without external IPv6 routing, temporarily force
    urllib3 DNS family to AF_INET so remote connects never stall waiting on IPv6 timeouts.
    """
    global _GAI_DEPTH, _ORIG_ALLOWED_GAI
    route_check = has_ipv6_route_fn or has_ipv6_route
    if _urllib3_conn is None or route_check():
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


def is_disallowed_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_reserved
        or ip_obj.is_multicast
        or ip_obj.is_unspecified
    )


def extract_url_from_input(
    raw_text: str,
    prefer_host_fn: Optional[Callable[[Optional[str]], bool]] = None,
    bare_patterns: Optional[Sequence[re.Pattern]] = None,
) -> str:
    text = str(raw_text or "").strip()
    if not text:
        return ""

    matches = URL_IN_TEXT_RE.findall(text)
    cleaned_urls: List[str] = []
    for raw_url in matches:
        clean = raw_url.rstrip(".,!?;:\"'»)>]}")
        if clean:
            cleaned_urls.append(clean)

    if prefer_host_fn is not None:
        for u in cleaned_urls:
            try:
                if prefer_host_fn(urlparse(u).hostname):
                    return u
            except Exception:
                continue

    if cleaned_urls:
        return cleaned_urls[0]

    for pat in bare_patterns or ():
        bare_match = pat.search(text)
        if bare_match:
            clean_bare = bare_match.group(0).rstrip(".,!?;:\"'»)>]}")
            return f"https://{clean_bare}"

    return text


def validate_safe_external_url(
    raw_url: str,
    allowed_host_fn: Callable[[Optional[str]], bool],
    platform_label: str = "Social",
    error_cls: type = SocialFetchError,
    getaddrinfo_fn: Optional[Callable[..., Any]] = None,
) -> str:
    url = str(raw_url or "").strip()
    if not url:
        raise error_cls(
            "invalid_url",
            f"Die eingegebene {platform_label}-URL ist ungültig. Bitte prüfe den Link.",
            status_code=400,
        )
    if not re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", url):
        url = f"https://{url}"

    parsed = urlparse(url)
    if parsed.scheme.lower() not in ("http", "https"):
        raise error_cls(
            "invalid_url",
            f"Nur HTTP- oder HTTPS-{platform_label}-Links werden unterstützt.",
            status_code=400,
        )

    if parsed.username or parsed.password:
        raise error_cls(
            "invalid_url",
            f"Die eingegebene {platform_label}-URL enthält unzulässige Zugangsdaten.",
            status_code=400,
        )

    host = (parsed.hostname or "").strip().lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        raise error_cls(
            "invalid_url",
            "Lokale oder interne Adressen sind für den Import nicht zulässig.",
            status_code=400,
        )

    try:
        ip_literal = ipaddress.ip_address(host)
        if is_disallowed_ip(ip_literal) or not allowed_host_fn(host):
            raise error_cls(
                "invalid_url",
                f"IP-Adressen und fremde Ziele sind für {platform_label}-Links nicht zulässig.",
                status_code=400,
            )
    except ValueError:
        pass

    try:
        parsed_port = parsed.port
    except ValueError:
        raise error_cls(
            "invalid_url",
            f"Der angegebene Port ist für {platform_label}-Links nicht zulässig.",
            status_code=400,
        )

    if parsed_port not in (None, 80, 443):
        raise error_cls(
            "invalid_url",
            f"Der angegebene Port ist für {platform_label}-Links nicht zulässig.",
            status_code=400,
        )

    if not allowed_host_fn(host):
        raise error_cls(
            "invalid_url",
            f"Nur offizielle {platform_label}-Domains werden als Weiterleitung akzeptiert.",
            status_code=400,
        )

    dns_lookup = getaddrinfo_fn or socket.getaddrinfo
    try:
        infos = dns_lookup(host, None)
        for info in infos:
            addr = info[4][0].split("%")[0]
            try:
                ip_obj = ipaddress.ip_address(addr)
                if is_disallowed_ip(ip_obj):
                    raise error_cls(
                        "invalid_url",
                        "Diese Adresse verweist auf ein geschütztes internes Netzwerk.",
                        status_code=400,
                    )
            except ValueError:
                continue
    except socket.gaierror:
        pass

    return url


def safe_close_response(resp: Any) -> None:
    close_fn = getattr(resp, "close", None)
    if callable(close_fn):
        try:
            close_fn()
        except Exception:
            pass


def is_media_content_type(resp: Any) -> bool:
    headers = getattr(resp, "headers", None)
    if not headers or not hasattr(headers, "get"):
        return False
    raw_ct = headers.get("Content-Type") or headers.get("content-type") or ""
    if not isinstance(raw_ct, str):
        return False
    ct = raw_ct.split(";")[0].strip().lower()
    return ct.startswith(("video/", "audio/")) or ct == "application/octet-stream"


def remaining_timeout(
    deadline: float,
    connect_cap: float = 2.5,
    read_cap: float = 3.0,
    timeout_message: str = "Die Seite hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
    error_cls: type = SocialFetchError,
) -> Tuple[float, float]:
    remaining = deadline - time.monotonic()
    if remaining <= 0.1:
        raise error_cls(
            "blocked_or_unavailable",
            timeout_message,
            status_code=504,
        )
    return (min(connect_cap, remaining), min(read_cap, remaining))


def read_bounded_html(
    resp: Any,
    deadline: Optional[float] = None,
    max_bytes: int = MAX_HTML_BYTES,
    early_stop_markers: Sequence[bytes] = (b"__universal_data_for_rehydration__",),
    early_stop_close: bytes = SCRIPT_CLOSE_BYTES,
    fallback_markers: Sequence[bytes] = (b"sigi_state", b"og:description"),
    media_error_message: str = "Dieser Link verweist direkt auf eine Mediendatei und kann nicht als Beschreibung geladen werden.",
    timeout_error_message: str = "Die Seite hat nicht rechtzeitig geantwortet. Bitte füge den Rezepttext manuell über „Text manuell einfügen“ ein.",
    error_cls: type = SocialFetchError,
) -> str:
    if is_media_content_type(resp):
        raise error_cls(
            "blocked_or_unavailable",
            media_error_message,
            status_code=403,
        )

    if getattr(resp, "_content_consumed", None) is False and hasattr(resp, "iter_content"):
        buf = bytearray()
        lower_buf = bytearray()
        total = 0
        marker_pos = -1

        for chunk in resp.iter_content(chunk_size=16384):
            if chunk:
                remaining = max_bytes - total
                if remaining <= 0:
                    break
                piece = chunk[:remaining] if len(chunk) > remaining else chunk
                buf.extend(piece)
                lower_buf.extend(piece.lower())
                total += len(piece)

                if marker_pos == -1:
                    for marker in early_stop_markers:
                        pos = lower_buf.find(marker)
                        if pos != -1:
                            marker_pos = pos
                            break
                if marker_pos != -1 and lower_buf.find(early_stop_close, marker_pos) != -1:
                    break

            if deadline is not None and time.monotonic() >= deadline:
                has_fallback = marker_pos != -1 or any(fm in lower_buf for fm in fallback_markers)
                if not has_fallback:
                    raise error_cls(
                        "blocked_or_unavailable",
                        timeout_error_message,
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


def parse_html_tag_attrs(tag_html: str) -> Dict[str, str]:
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


def extract_canonical_url_from_html(html_text: str) -> Optional[str]:
    if not html_text:
        return None
    for tag_match in _HTML_LINK_TAG_RE.finditer(html_text):
        attrs = parse_html_tag_attrs(tag_match.group(0))
        rel_tokens = attrs.get("rel", "").lower().split()
        if "canonical" in rel_tokens:
            href = html.unescape((attrs.get("href") or "").strip())
            if re.match(r"^https?://", href, re.IGNORECASE):
                return href
    return None


def extract_script_json_by_id(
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


def extract_js_assigned_json(
    html_text: str,
    var_name: str,
    lower_html: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    Extract JSON object assigned to a JS global/window variable (e.g. `var ytInitialPlayerResponse = {...};`)
    using linear str.find + stdlib JSONDecoder.raw_decode (immune to ReDoS regardless of HTML size).
    """
    if not html_text or not var_name:
        return None
    lh = lower_html if lower_html is not None else html_text.lower()
    target = var_name.lower()
    decoder = json.JSONDecoder()
    search_from = 0

    while True:
        pos = lh.find(target, search_from)
        if pos == -1:
            return None
        search_from = pos + len(target)

        if pos > 0 and (lh[pos - 1].isalnum() or lh[pos - 1] == "_"):
            continue
        after_name = pos + len(target)
        if after_name >= len(lh):
            continue
        if lh[after_name].isalnum() or lh[after_name] == "_":
            continue

        eq_pos = lh.find("=", after_name, min(len(lh), after_name + 16))
        if eq_pos == -1 or html_text[after_name:eq_pos].strip():
            continue

        brace_pos = eq_pos + 1
        while brace_pos < len(html_text) and html_text[brace_pos].isspace():
            brace_pos += 1
        if brace_pos >= len(html_text) or html_text[brace_pos] != "{":
            continue

        try:
            obj, _ = decoder.raw_decode(html_text, brace_pos)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue


# --- SHARED SOCIAL DESCRIPTION & CAPTION PARSER ---

def _strip_social_tokens(text: str) -> str:
    s = str(text or "").replace("\r\n", "\n").replace("\r", "\n").replace("\xa0", " ").replace("\u200b", "")
    s = URL_IN_TEXT_RE.sub(" ", s)
    s = re.sub(r"(?:^|\s)#[A-Za-zÄÖÜäöüß0-9_]+", " ", s)
    s = re.sub(r"(?:^|\s)@[A-Za-z0-9._-]+", " ", s)
    return s


def _split_collapsed_sections(text: str) -> str:
    s = KEYCAP_EMOJI_RE.sub("\n", text)
    s = INLINE_METADATA_RE.sub(r"\n\1", s)
    s = INLINE_PREP_HEADER_RE.sub(r"\n\1", s)
    s = INLINE_SUB_HEADER_RE.sub(r"\n\1", s)
    s = INLINE_ALTERNATIVE_RE.sub(r"\n\1", s)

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


def _split_inline_dash_star_bullets(line: str) -> List[Tuple[str, bool]]:
    if not line:
        return []
    if SERIES_OR_PROMO_LINE_RE.match(line.strip()):
        return [(line.strip(), False)]
    split_points: List[int] = []
    for m in _INLINE_DASH_STAR_BULLET_RE.finditer(line):
        pos = m.start()
        prefix = line[:pos]
        if prefix.count("(") > prefix.count(")"):
            continue
        sym = m.group(1)
        stripped_prefix = prefix.rstrip()
        after = line[m.end():].lstrip()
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
        return [(line, bool(LEADING_DECORATION_RE.match(line)))]

    out: List[Tuple[str, bool]] = []
    prev = 0
    for idx, pt in enumerate(split_points):
        chunk = line[prev:pt].strip()
        if chunk:
            is_bullet = idx > 0 or bool(LEADING_DECORATION_RE.match(chunk))
            out.append((chunk, is_bullet))
        m_after = _INLINE_DASH_STAR_BULLET_RE.match(line, pt)
        prev = m_after.end() if m_after else pt
    tail = line[prev:].strip()
    if tail:
        out.append((tail, True))
    return out or [(line, bool(LEADING_DECORATION_RE.match(line)))]


def _expand_inline_emoji_and_bullets_with_meta(raw_line: str) -> List[Tuple[str, bool]]:
    s_norm = raw_line or ""
    has_emoji_or_bullet = bool(
        KEYCAP_EMOJI_RE.search(s_norm)
        or EMOJI_SEPARATOR_RE.search(s_norm)
        or BULLET_SEPARATOR_RE.search(s_norm)
    )
    s = KEYCAP_EMOJI_RE.sub("\n", s_norm)
    s = EMOJI_SEPARATOR_RE.sub("\n", s)
    s = BULLET_SEPARATOR_RE.sub("\n", s)

    expanded: List[Tuple[str, bool]] = []
    for seg_idx, part in enumerate(s.split("\n")):
        for sub_text, sub_bullet in _split_inline_dash_star_bullets(part):
            had_b = sub_bullet or (has_emoji_or_bullet and seg_idx > 0) or bool(re.match(r"^\s*[-–—*•●◦▪▸▹►✓✔✳]+", sub_text))
            expanded.append((sub_text, had_b))

    out: List[Tuple[str, bool]] = []
    for part, had_b in expanded:
        had_leading_deco = had_b or bool(re.match(r"^\s*[-–—*+•●◦▪▸▹►✓✔]+", part))
        cleaned = LEADING_DECORATION_RE.sub("", part).strip()
        cleaned = re.sub(r"^(\d+(?:[.,/]\d+)?)\s*[x×]\s+", r"\1 ", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"^\d+\s*[.)]\s+(?=\d|[½¼¾⅓⅔⅛⅜⅝⅞])", "", cleaned)
        cleaned = re.sub(r"\s+", " ", cleaned).strip()
        if cleaned:
            out.append((cleaned, had_leading_deco))
    return out


def _expand_inline_emoji_and_bullets(raw_line: str) -> List[str]:
    return [txt for txt, _ in _expand_inline_emoji_and_bullets_with_meta(raw_line)]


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
    if not line or (len(line) < 28 and line.count(" ") < 3):
        return [line] if line else []

    split_points: List[int] = []
    for m in _INLINE_QTY_START_RE.finditer(line):
        pos = m.start()
        prefix = line[:pos]
        if prefix.count("(") > prefix.count(")"):
            continue
        stripped_prefix = prefix.rstrip()
        if not stripped_prefix or stripped_prefix[-1] in ("-", "–", "—", "/", ":", "×", "x", "("):
            continue
        prev_word = stripped_prefix.split()[-1].lower()
        if prev_word in _PRECEDING_NON_SPLIT_TOKENS:
            continue

        qty_token = m.group(1) or ""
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


def _split_alternative_entries(body: str) -> List[str]:
    clean_body = re.sub(r"\s+", " ", (body or "")).strip(" :-–—•")
    if not clean_body:
        return []
    raw_comma_parts = [p.strip() for p in re.split(r"(?:(?<!\d),|,(?!\d))", clean_body) if p.strip()]
    entries: List[str] = []
    for part in raw_comma_parts:
        for sub in re.split(r"\s*(?:&|\bund\b)\s*", part, flags=re.IGNORECASE):
            cleaned = sub.strip(" .")
            if cleaned and not re.match(r"^(?:etc\.?|usw\.?|u\.?\s*ä\.?)$", cleaned, re.IGNORECASE):
                entries.append(cleaned)
    return entries


def _split_inline_commas_and_pairs(
    line: str,
    in_explicit_ingredients: bool,
    taxonomy_match_fn: Optional[Callable[[str], Tuple[Optional[Dict[str, Any]], float]]] = None,
) -> List[str]:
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

    if len(parts) == 2 and PREP_MODIFIER_ONLY_RE.match(parts[1]):
        return [line]

    quantified_parts = sum(1 for p in parts if LEADING_QUANTITY_RE.match(p))
    if quantified_parts >= 2:
        return parts

    if in_explicit_ingredients or quantified_parts >= 1 or (taxonomy_match_fn and 2 <= len(parts) <= 6):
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
    if re.match(r"^[\d\s.,/+\-–—½¼¾⅓⅔⅛⅜⅝⅞]+$", line):
        return True
    if SERIES_OR_PROMO_LINE_RE.match(line):
        return True
    if SOCIAL_FILLER_RE.search(line):
        return True
    if TIME_TEMP_LINE_RE.match(line):
        return True
    if BARE_SERVINGS_LINE_RE.match(line):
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
        if len(words) > 12 or len(line) > 90:
            return True

    return False


_TITLE_SERIES_SEGMENT_RE = re.compile(
    r"^(?:teil|folge|part|episode|kapitel)\s*\d+\b.*|^(?:unbezahlte\s+)?(?:anzeige|werbung|shorts?|rezepte?)$",
    re.IGNORECASE,
)


def _clean_social_title(raw_title: Optional[str]) -> str:
    s = _strip_social_tokens(raw_title or "")
    s = KEYCAP_EMOJI_RE.sub(" ", s)
    s = EMOJI_SEPARATOR_RE.sub(" ", s)
    s = BULLET_SEPARATOR_RE.sub(" ", s)
    s = re.sub(r"\s+", " ", s).strip()
    if not s:
        return ""
    if "|" in s:
        segments = [seg.strip(" :-–—!?.") for seg in s.split("|") if seg.strip(" :-–—!?.")]
        kept = [seg for seg in segments if not _TITLE_SERIES_SEGMENT_RE.match(seg)]
        if kept:
            s = kept[0]
    s = re.sub(r"^(?:rezept|recipe)\s*:\s*", "", s, flags=re.IGNORECASE).strip(" :-–—!?.")
    s = re.sub(r"\s+", " ", s).strip()
    return s


def _derive_recipe_title(
    cleaned_lines: List[str],
    fallback_title: Optional[str] = None,
    fallback_author: Optional[str] = None,
    default_title: str = "Importiertes Rezept",
) -> str:
    for line in cleaned_lines:
        if INGREDIENT_HEADER_RE.match(line) or PREP_HEADER_RE.match(line) or SUB_INGREDIENT_HEADER_RE.match(line):
            break
        if re.match(r"^(?:Portion(?:en)?|Personen|Servings|Zeit|Arbeitszeit|Zubereitungszeit|Kochzeit|Backzeit|Gesamtzeit|Schwierigkeit|Aufwand|Nährwerte)\s*:", line, re.IGNORECASE):
            continue
        if SERIES_OR_PROMO_LINE_RE.match(line):
            continue
        if SOCIAL_FILLER_RE.search(line):
            continue
        if LEADING_QUANTITY_RE.match(line):
            continue
        candidate = _clean_social_title(line)
        if 3 <= len(candidate) <= 80 and not SERIES_OR_PROMO_LINE_RE.match(candidate) and not re.match(r"^(?:part|teil|folge)\s*\d+$", candidate, re.IGNORECASE):
            return candidate

    cleaned_fb_title = _clean_social_title(fallback_title)
    if 3 <= len(cleaned_fb_title) <= 100:
        return cleaned_fb_title
    if fallback_author:
        return f"Rezept von {fallback_author}"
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


def _is_clean_explicit_bullet_ingredient(line: str, had_bullet: bool, is_alternative: bool) -> bool:
    if not (had_bullet or is_alternative or _UNCOUNTED_QTY_WORD_RE.match(line)):
        return False
    if line.endswith((".", "!", "?", ":")):
        return False
    if re.match(r"^(?:etc\.?|usw\.?|u\.?\s*ä\.?)$", line, re.IGNORECASE):
        return False
    if PREP_MODIFIER_ONLY_RE.match(line):
        return False
    clean_no_purpose = _PURPOSE_PHRASE_RE.sub(" ", line).strip()
    words = clean_no_purpose.split()
    if not (1 <= len(words) <= 4) or len(line) > 45:
        return False
    if NARRATIVE_PRONOUN_RE.search(clean_no_purpose):
        return False
    return True


def extract_social_caption_candidates(
    raw_caption: str,
    taxonomy_match_fn: Optional[Callable[[str], Tuple[Optional[Dict[str, Any]], float]]] = None,
    has_user_mapping_fn: Optional[Callable[[str], bool]] = None,
    is_section_header_fn: Optional[Callable[[str], bool]] = None,
    fallback_title: Optional[str] = None,
    fallback_author: Optional[str] = None,
    default_title: str = "Importiertes Rezept",
) -> Dict[str, Any]:
    """
    Platform-agnostic deterministic rule- and taxonomy-based social description/caption extractor.
    Shared by TikTok, YouTube, and manual text import.
    """
    raw_text = str(raw_caption or "").strip()
    if not raw_text:
        return {"title": default_title, "servings": 4.0, "lines": [], "items": []}

    stripped = _split_collapsed_sections(_strip_social_tokens(raw_text))
    expanded_with_meta: List[Tuple[str, bool]] = []
    for raw_l in stripped.splitlines():
        expanded_with_meta.extend(_expand_inline_emoji_and_bullets_with_meta(raw_l))

    expanded_lines = [txt for txt, _ in expanded_with_meta]
    servings = _detect_servings_from_text("\n".join(expanded_lines))
    title = _derive_recipe_title(
        expanded_lines,
        fallback_title=fallback_title,
        fallback_author=fallback_author,
        default_title=default_title,
    )

    has_explicit_ingredient_header = any(INGREDIENT_HEADER_RE.match(l) for l in expanded_lines)
    in_ingredient_section = not has_explicit_ingredient_header
    in_prep_section = False

    section_filtered_lines: List[Tuple[str, bool]] = []
    for line, had_bullet in expanded_with_meta:
        ing_hdr = INGREDIENT_HEADER_RE.match(line)
        if ing_hdr:
            in_ingredient_section = True
            in_prep_section = False
            trailing = (ing_hdr.group(1) or "").strip()
            if trailing:
                # Re-expand trailing portion in case e.g. "- 2 EL Öl" or "200g Mehl" followed ':'
                for t_txt, t_bullet in _expand_inline_emoji_and_bullets_with_meta(trailing):
                    section_filtered_lines.append((t_txt, t_bullet))
            continue

        prep_hdr = PREP_HEADER_RE.match(line)
        if prep_hdr:
            in_prep_section = True
            in_ingredient_section = False
            continue

        if SUB_INGREDIENT_HEADER_RE.match(line):
            in_ingredient_section = True
            in_prep_section = False
            section_filtered_lines.append((line, had_bullet))
            continue

        if in_prep_section:
            continue

        if has_explicit_ingredient_header and not in_ingredient_section:
            continue

        section_filtered_lines.append((line, had_bullet))

    sentence_split_lines: List[Tuple[str, bool]] = []
    for line, had_bullet in section_filtered_lines:
        parts = _split_sentence_before_implicit_prep(line)
        for p_idx, part in enumerate(parts):
            sentence_split_lines.append((part, had_bullet if p_idx == 0 else False))

    prep_trimmed_lines: List[Tuple[str, bool]] = []
    seen_ing_candidates = 0
    in_implicit_prep = False
    for line, had_bullet in sentence_split_lines:
        if SUB_INGREDIENT_HEADER_RE.match(line):
            in_implicit_prep = False
            prep_trimmed_lines.append((line, had_bullet))
            continue
        if in_implicit_prep:
            continue
        if _is_implicit_prep_line(line, seen_ing_candidates, has_explicit_ingredient_header):
            in_implicit_prep = True
            continue
        seen_ing_candidates += 1
        prep_trimmed_lines.append((line, had_bullet))

    # Expand alternative lines ("alternativ: ..."), space-separated lines, and commas/"Salz & Pfeffer" pairs
    # while tracking is_alternative and had_bullet flags
    expanded_candidates: List[Tuple[str, bool, bool]] = []
    for line, had_bullet in prep_trimmed_lines:
        alt_match = ALTERNATIVE_PREFIX_RE.match(line)
        if alt_match:
            for alt_entry in _split_alternative_entries(alt_match.group(1)):
                expanded_candidates.append((alt_entry, True, True))
            continue

        sub_lines = _split_collapsed_ingredient_line(line) if has_explicit_ingredient_header else [line]
        for s_line in sub_lines:
            for split_cand in _split_inline_commas_and_pairs(
                s_line,
                in_explicit_ingredients=has_explicit_ingredient_header,
                taxonomy_match_fn=taxonomy_match_fn,
            ):
                expanded_candidates.append((split_cand, had_bullet, False))

    final_lines: List[str] = []
    final_items: List[Dict[str, Any]] = []
    for cand, had_bullet, is_alt in expanded_candidates:
        c = LEADING_DECORATION_RE.sub("", cand).strip()
        c = re.sub(r"\s+", " ", c).strip()
        if not c:
            continue

        if is_section_header_fn and is_section_header_fn(c):
            continue
        if SUB_INGREDIENT_HEADER_RE.match(c) or INGREDIENT_HEADER_RE.match(c) or PREP_HEADER_RE.match(c):
            continue

        has_qty = bool(LEADING_QUANTITY_RE.match(c))
        if _is_instruction_or_prose(c, has_quantity=has_qty):
            continue

        if has_qty:
            final_lines.append(c)
            final_items.append({"text": c, "is_alternative": is_alt, "had_bullet": had_bullet})
            continue

        matched_ok = False
        if has_user_mapping_fn and has_user_mapping_fn(c):
            matched_ok = True
        elif taxonomy_match_fn:
            m_tax, conf = taxonomy_match_fn(c)
            if m_tax and conf >= 0.8:
                matched_ok = True

        if not matched_ok and has_explicit_ingredient_header:
            if _is_clean_explicit_bullet_ingredient(c, had_bullet=had_bullet, is_alternative=is_alt):
                matched_ok = True

        if matched_ok:
            final_lines.append(c)
            final_items.append({"text": c, "is_alternative": is_alt, "had_bullet": had_bullet})

    return {
        "title": title,
        "servings": servings,
        "lines": final_lines,
        "items": final_items,
    }
