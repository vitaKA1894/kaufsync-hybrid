import json
import socket
import time
from datetime import datetime
from unittest.mock import MagicMock, patch

from fastapi.testclient import TestClient
import pytest
import requests

import auth
import models
import recipe_service
import tiktok_recipe_parser as ttp
from database import SessionLocal
from main import app

client = TestClient(app)


def _create_test_user(prefix: str = "tiktok_user"):
    db = SessionLocal()
    try:
        user = models.User(
            email=f"{prefix}_{datetime.now().timestamp()}@example.com",
            password_hash=auth.get_password_hash("password123"),
            display_name=prefix,
            status="active",
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        token = auth.create_access_token(data={"sub": user.id})
        return {"Authorization": f"Bearer {token}"}
    finally:
        db.close()


def _make_response(status_code=200, text="", json_data=None, headers=None):
    resp = MagicMock()
    resp.status_code = status_code
    resp.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
    resp._content_consumed = True
    if json_data is not None:
        resp.json.return_value = json_data
        resp.text = json.dumps(json_data)
    else:
        resp.text = text
    return resp


def test_tiktok_url_extraction_and_domain_detection():
    samples = [
        ("https://www.tiktok.com/@chef/video/7345678901234567890", True),
        ("https://www.tiktok.com/@chef/photo/7345678901234567890?is_from_webapp=1", True),
        ("https://m.tiktok.com/v/7345678901234567890.html", True),
        ("Schau mal dieses Rezept 😍 https://vm.tiktok.com/ZGe12345/, #pasta", True),
        ("Hier entlang: vt.tiktok.com/ZSabc99/!", True),
        ("https://www.tiktok.com/t/ZT8abcdef/", True),
        ("https://tiktok.com.evil.example/@chef/video/1", False),
        ("https://www.chefkoch.de/rezepte/12345/pasta.html", False),
    ]
    for raw, expected_is_tt in samples:
        extracted = ttp.extract_url_from_input(raw)
        assert extracted.startswith("http"), f"Expected http URL for {raw}, got {extracted}"
        assert not extracted.endswith((",", "!", ".")), f"Trailing punctuation left in {extracted}"
        assert ttp.is_tiktok_url(raw) is expected_is_tt


def test_ssrf_and_redirect_host_validation():
    with pytest.raises(ttp.TikTokFetchError) as exc:
        ttp.validate_safe_tiktok_url("http://127.0.0.1:8000/@user/video/1")
    assert exc.value.code == "invalid_url"

    with pytest.raises(ttp.TikTokFetchError):
        ttp.validate_safe_tiktok_url("https://169.254.169.254/latest/meta-data")

    with pytest.raises(ttp.TikTokFetchError):
        ttp.validate_safe_tiktok_url("https://localhost/admin")

    with pytest.raises(ttp.TikTokFetchError):
        ttp.validate_safe_tiktok_url("https://tiktok.com.attacker.org/@user/video/1")

    # Reject short-link redirect hopping onto disallowed host or private IP
    with patch("tiktok_recipe_parser.requests.get") as mock_get:
        mock_get.return_value = _make_response(
            status_code=302,
            headers={"Location": "http://127.0.0.1/internal-secret"},
        )
        with pytest.raises(ttp.TikTokFetchError) as redir_exc:
            ttp.resolve_tiktok_url("https://vm.tiktok.com/ZGeEvilRedirect/")
        assert redir_exc.value.code == "invalid_url"
        assert mock_get.call_count == 1

    # Reject DNS resolving to private network
    with patch("tiktok_recipe_parser.socket.getaddrinfo", return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("10.0.0.5", 0))]):
        with pytest.raises(ttp.TikTokFetchError) as dns_exc:
            ttp.validate_safe_tiktok_url("https://www.tiktok.com/@chef/video/123")
        assert dns_exc.value.code == "invalid_url"


def test_tiktok_media_payload_blocked_without_download():
    with patch("tiktok_recipe_parser.requests.get") as mock_get:
        mock_get.return_value = _make_response(
            status_code=200,
            headers={"Content-Type": "video/mp4"},
        )
        with pytest.raises(ttp.TikTokFetchError) as exc:
            ttp.resolve_tiktok_url("https://vm.tiktok.com/ZGeMedia/")
        assert exc.value.code == "blocked_or_unavailable"


def test_caption_parser_rules_sections_taxonomy_and_prose_filtering():
    caption = """
    Cremige Zitronen-Knoblauch-Pasta 😍🍋
    Dieses Rezept müsst ihr heute unbedingt ausprobieren! Link in Bio für mehr #pasta #fyp #kochen @foodblogger

    Zutaten (2 Portionen):
    • 250 g Spaghetti
    • ½ Zitrone
    • 2 EL Olivenöl
    • 3 Knoblauchzehen
    • 100 ml Sahne
    • Salz & Pfeffer
    • frischer Basilikum
    • geriebener Parmesan

    Zubereitung:
    1. Nudeln in Salzwasser 10 Minuten kochen.
    2. Knoblauch in einer Pfanne kurz anbraten und mit Sahne ablöschen.
    3. Alles bei 180 Grad noch 5 Min überbacken und heiß servieren!
    """

    headers = _create_test_user("tt_parser")
    res = recipe_service.parse_recipe_text(caption)
    assert res["servings"] == 2.0
    assert "Zitronen-Knoblauch-Pasta" in res["title"]

    names = [i["name"].lower() for i in res["ingredients"]]
    assert any("spaghetti" in n or "nudeln" in n for n in names)
    assert any("zitrone" in n for n in names)
    assert any("olivenöl" in n for n in names)
    assert any("knoblauch" in n for n in names)
    assert any("sahne" in n for n in names)
    assert any("salz" == n for n in names)
    assert any("pfeffer" == n for n in names)
    assert any("basilikum" in n for n in names)
    assert any("parmesan" in n for n in names)

    # Instruction sentences, times/temps, hashtags, mentions, and promo prose must NEVER leak into preview
    joined = " | ".join(names)
    for forbidden in ("link", "bio", "fyp", "kochen", "anbraten", "grad", "minuten", "pfanne", "foodblogger", "servieren"):
        assert forbidden not in joined, f"Unexpected non-ingredient '{forbidden}' leaked into {joined}"

    # Verify API /api/recipes/parse-text produces the same clean preview for copied TikTok comments
    api_res = client.post("/api/recipes/parse-text", json={"text": caption}, headers=headers)
    assert api_res.status_code == 200
    body = api_res.json()
    assert len(body["ingredients"]) == len(res["ingredients"])


def test_tiktok_cascade_oembed_truncated_falls_back_to_unclipped_html_and_shortlink():
    full_caption = (
        "Schneller Gurkensalat 🥒✨\n"
        "Zutaten:\n"
        "🥕 2 Karotten\n"
        "🥒 1 Gurke\n"
        "🧄 2 Knoblauchzehen\n"
        "2 EL Sojasauce, 1 EL Sesamöl, Salz & Pfeffer\n"
        "Zubereitung:\nAlles schneiden und ziehen lassen!\n#salat #fyp"
    )
    universal_json = {
        "__DEFAULT_SCOPE__": {
            "webapp.video-detail": {
                "itemInfo": {
                    "itemStruct": {
                        "desc": full_caption,
                        "author": {"nickname": "KochStudio", "uniqueId": "kochstudio"},
                        "video": {"cover": "https://p16-sign.tiktokcdn-us.com/cover.jpg"},
                    }
                }
            }
        }
    }
    html_page = (
        f'<html><head><link rel="canonical" href="https://www.tiktok.com/@kochstudio/video/9876543210"/></head>'
        f'<body><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(universal_json)}</script></body></html>'
    )

    def fake_get(url, **kwargs):
        if "vm.tiktok.com" in url:
            return _make_response(
                status_code=302,
                headers={"Location": "https://www.tiktok.com/@kochstudio/video/9876543210?_t=abc&_r=1"},
            )
        if "/oembed" in url:
            # Stage 1 oEmbed returns character-truncated title without ingredient lines
            return _make_response(
                status_code=200,
                json_data={"title": "Schneller Gurkensalat...", "author_name": "KochStudio"},
                headers={"Content-Type": "application/json"},
            )
        return _make_response(status_code=200, text=html_page)

    headers = _create_test_user("tt_cascade")
    with patch("tiktok_recipe_parser.requests.get", side_effect=fake_get):
        resp = client.post(
            "/api/recipes/parse",
            json={"url": "Schau dir das an: https://vm.tiktok.com/ZGeShort99/ #viral"},
            headers=headers,
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["source_type"] == "tiktok"
    assert data["status"] == "ok"
    assert data["failure_reason"] is None
    assert data["source_url"] == "https://www.tiktok.com/@kochstudio/video/9876543210"
    assert "Gurkensalat" in data["title"]
    assert data["raw_description"] == full_caption
    names = [i["name"].lower() for i in data["ingredients"]]
    assert any("karotte" in n or "möhre" in n for n in names)
    assert any("gurke" in n for n in names)
    assert any("knoblauch" in n for n in names)
    assert any("sojasauce" in n for n in names)


def test_tiktok_photo_carousel_and_empty_description_fallback():
    empty_caption = "Dieses Gericht ist sooo gut 😍🔥 Das komplette Rezept ist im Video bzw. im 1. Kommentar! #foodie #fyp"
    universal_json = {
        "__DEFAULT_SCOPE__": {
            "webapp.video-detail": {
                "itemInfo": {
                    "itemStruct": {
                        "desc": empty_caption,
                        "imagePost": {"title": "Mein Lieblingsessen"},
                        "author": {"nickname": "Max"},
                    }
                }
            }
        }
    }
    html_page = f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(universal_json)}</script>'

    def fake_get(url, **kwargs):
        if "/oembed" in url:
            return _make_response(status_code=400)
        return _make_response(status_code=200, text=html_page)

    headers = _create_test_user("tt_empty")
    with patch("tiktok_recipe_parser.requests.get", side_effect=fake_get):
        resp = client.post(
            "/api/recipes/parse",
            json={"url": "https://www.tiktok.com/@max/photo/7399999999999999999"},
            headers=headers,
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["source_type"] == "tiktok"
    assert data["status"] == "no_ingredients_in_description"
    assert data["failure_reason"] == "no_ingredients_in_description"
    assert data["ingredients"] == []
    assert "Rezept" in (data["raw_description"] or "")


def test_tiktok_blocked_or_timeout_returns_structured_fallback():
    headers = _create_test_user("tt_blocked")

    def fake_timeout(url, **kwargs):
        if "/oembed" in url:
            return _make_response(status_code=403)
        raise requests.Timeout("timed out")

    with patch("tiktok_recipe_parser.requests.get", side_effect=fake_timeout):
        resp = client.post(
            "/api/recipes/parse",
            json={"url": "https://www.tiktok.com/@chef/video/1122334455"},
            headers=headers,
        )

    assert resp.status_code == 504
    detail = resp.json()["detail"]
    assert detail["code"] == "blocked_or_unavailable"
    assert detail["failure_reason"] == "blocked_or_unavailable"
    assert detail["source_type"] == "tiktok"
    assert "Failed to fetch" not in detail["message"]


def test_tiktok_collapsed_single_line_caption_with_endashes_and_inline_sections():
    collapsed_caption = (
        "Schmorbraten mit Nudeln "
        "Portionen: ca. 5–6 Personen "
        "Zeit: ca. 4 Stunden "
        "Schwierigkeit: Einfach "
        "Zutaten "
        "1 kg Rindfleisch (z. B. Rinderschulter) "
        "4-5 mittelgroße Zwiebeln "
        "1–2 Karotten "
        "2–3 Knoblauchzehen "
        "800 ml Rinderbrühe oder Gemüsebrühe "
        "400 g Nudeln nach Wahl "
        "2 EL Schmalz zum Anbraten "
        "150–200 g Schmand zum Servieren "
        "Salz und Pfeffer "
        "Etwas Wasser nach Bedarf "
        "Zubereitung "
        "Hallo meine Schönen! Heute zeige ich euch unseren Familienklassiker. "
        "Wolgadeutscher Tipp: Fleisch kräftig anbraten und dann 3–4 Stunden schmoren lassen!"
    )
    universal_json = {
        "__DEFAULT_SCOPE__": {
            "webapp.video-detail": {
                "itemInfo": {
                    "itemStruct": {
                        "desc": collapsed_caption,
                        "author": {"nickname": "OmaKocht"},
                    }
                }
            }
        }
    }
    html_page = f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(universal_json)}</script>'

    def fake_get(url, **kwargs):
        if "vm.tiktok.com" in url:
            return _make_response(
                status_code=302,
                headers={"Location": "https://www.tiktok.com/@omakocht/video/7400000000000000001"},
            )
        if "/oembed" in url:
            return _make_response(status_code=403)
        return _make_response(status_code=200, text=html_page)

    headers = _create_test_user("tt_collapsed")
    with patch("tiktok_recipe_parser.requests.get", side_effect=fake_get):
        resp = client.post(
            "/api/recipes/parse",
            json={"url": "https://vm.tiktok.com/ZGd4De9uo/"},
            headers=headers,
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["source_type"] == "tiktok"
    assert data["status"] == "ok"
    assert data["title"] == "Schmorbraten mit Nudeln"
    assert data["servings"] == 6.0

    by_name = {i["name"].lower(): i for i in data["ingredients"]}
    assert any("rind" in n for n in by_name), f"Expected Rindfleisch/Rindergulasch in {list(by_name)}"

    zwiebeln = next((v for k, v in by_name.items() if "zwiebel" in k), None)
    assert zwiebeln is not None and zwiebeln["quantity"] == 5.0

    karotten = next((v for k, v in by_name.items() if "karott" in k or "möhre" in k), None)
    assert karotten is not None and karotten["quantity"] == 2.0

    knoblauch = next((v for k, v in by_name.items() if "knoblauch" in k), None)
    assert knoblauch is not None and knoblauch["recipe_quantity"] == 3.0

    bruehe = next((v for k, v in by_name.items() if "brühe" in k), None)
    assert bruehe is not None and bruehe["recipe_quantity"] == 800.0 and bruehe["unit"] == "ml"

    nudeln = next((v for k, v in by_name.items() if "nudel" in k), None)
    assert nudeln is not None and nudeln["recipe_quantity"] == 400.0 and nudeln["unit"] == "g"

    schmalz = next((v for k, v in by_name.items() if "schmalz" in k), None)
    assert schmalz is not None and schmalz["recipe_quantity"] == 2.0 and schmalz["unit"] == "EL"

    schmand = next((v for k, v in by_name.items() if "schmand" in k), None)
    assert schmand is not None and schmand["recipe_quantity"] == 200.0 and schmand["unit"] == "g"

    assert any("salz" in k for k in by_name)
    assert any("pfeffer" in k for k in by_name)

    joined = " | ".join(by_name.keys())
    for forbidden in ("zubereitung", "hallo", "wolgadeutscher", "tipp", "schwierigkeit", "stunden"):
        assert forbidden not in joined


def test_tiktok_streaming_early_stop_and_deadline():
    consumed = []

    def early_stop_chunks(chunk_size=16384):
        consumed.append(1)
        yield b'<html><head></head><body><script id="__UNIVERSAL_DATA_FOR_REHYDRATION__">{"a":1}</script>'
        consumed.append(2)
        yield b'<div>trailing video bundles that must never be streamed</div>'
        raise AssertionError("Iterator should have stopped as soon as </script> arrived")

    resp = MagicMock()
    resp.headers = {"Content-Type": "text/html; charset=utf-8"}
    resp._content_consumed = False
    resp.encoding = "utf-8"
    resp.iter_content = early_stop_chunks

    html = ttp._read_bounded_html(resp, deadline=time.monotonic() + 5.0)
    assert consumed == [1]
    assert "__UNIVERSAL_DATA_FOR_REHYDRATION__" in html
    assert "trailing video bundles" not in html

    # Slow stream without metadata marker must abort promptly with 504 once deadline expires
    def slow_chunks(chunk_size=16384):
        time.sleep(0.03)
        yield b"<html><head><title>loading</title>"
        time.sleep(0.03)
        yield b"<body>still slow</body>"

    slow_resp = MagicMock()
    slow_resp.headers = {"Content-Type": "text/html; charset=utf-8"}
    slow_resp._content_consumed = False
    slow_resp.encoding = "utf-8"
    slow_resp.iter_content = slow_chunks

    with pytest.raises(ttp.TikTokFetchError) as exc_info:
        ttp._read_bounded_html(slow_resp, deadline=time.monotonic() + 0.01)
    assert exc_info.value.code == "blocked_or_unavailable"
    assert exc_info.value.status_code == 504


def test_tiktok_ipv4_timeout_budget_and_connect_read_tuples():
    assert ttp.TOTAL_FETCH_BUDGET_SECONDS <= 9.5

    recorded_timeouts = []

    def fake_get(url, **kwargs):
        recorded_timeouts.append(kwargs.get("timeout"))
        return _make_response(status_code=200, text="<html></html>")

    orig_gai = getattr(ttp._urllib3_conn, "allowed_gai_family", None) if ttp._urllib3_conn else None

    with patch.object(ttp, "_has_ipv6_route", return_value=False), patch(
        "tiktok_recipe_parser.requests.get", side_effect=fake_get
    ):
        resp = ttp._tiktok_get(
            "https://www.tiktok.com/@chef/video/123",
            timeout=ttp._remaining_timeout(time.monotonic() + ttp.TOTAL_FETCH_BUDGET_SECONDS),
        )
        assert resp.status_code == 200
        if ttp._urllib3_conn is not None and orig_gai is not None:
            # Restored cleanly once context exited
            assert ttp._urllib3_conn.allowed_gai_family is orig_gai

    assert len(recorded_timeouts) == 1
    assert isinstance(recorded_timeouts[0], tuple)
    assert len(recorded_timeouts[0]) == 2
    assert all(0.1 <= t <= ttp.TOTAL_FETCH_BUDGET_SECONDS for t in recorded_timeouts[0])


def test_tiktok_html_metadata_extraction_450kb_no_redos_and_short_circuit():
    head_metas = "\n".join(
        f'<meta content="TikTok meta filler {i} with &quot;quotes&quot; and attributes" name="meta_{i}">'
        for i in range(20)
    )
    large_json_padding = {
        f"field_{i}": f'Quoted value {i} with "nested" quotes and markers > <'
        for i in range(6200)
    }
    universal_json = {
        "__DEFAULT_SCOPE__": {
            "webapp.app-context": large_json_padding,
            "webapp.video-detail": {
                "itemInfo": {
                    "itemStruct": {
                        "desc": "Schmorbraten mit Nudeln Zutaten 1 kg Rindfleisch 1–2 Karotten Salz und Pfeffer",
                        "author": {"nickname": "OmaKocht"},
                        "video": {"cover": "https://p16-sign.tiktokcdn-us.com/thumb-cover.jpg"},
                    }
                }
            },
        }
    }
    html_450kb = (
        f"<html><head>{head_metas}"
        f'<link href="https://www.tiktok.com/@omakocht/video/7400000000000000002" rel="canonical"/>'
        f"</head><body>"
        f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">'
        f"{json.dumps(universal_json)}"
        f"</script></body></html>"
    )
    assert len(html_450kb.encode("utf-8")) >= 440_000

    # Spy on _HTML_META_TAG_RE to verify meta scanning is completely skipped once primary JSON supplied both desc & image
    orig_meta_re = ttp._HTML_META_TAG_RE
    meta_scans = 0

    class _MetaReSpy:
        def finditer(self, text):
            nonlocal meta_scans
            meta_scans += 1
            return orig_meta_re.finditer(text)

    with patch.object(ttp, "_HTML_META_TAG_RE", _MetaReSpy()):
        t0 = time.perf_counter()
        meta = ttp.extract_metadata_from_tiktok_html(html_450kb)
        elapsed_primary = time.perf_counter() - t0

    assert elapsed_primary < 0.2, f"Expected <0.2s, took {elapsed_primary:.3f}s"
    assert meta_scans == 0, "Meta tag scan must be short-circuited when primary JSON supplies description & image"
    assert "Schmorbraten mit Nudeln" in meta["description"]
    assert meta["author"] == "OmaKocht"
    assert meta["image"] == "https://p16-sign.tiktokcdn-us.com/thumb-cover.jpg"
    assert meta["canonical_url"] == "https://www.tiktok.com/@omakocht/video/7400000000000000002"

    # Fallback case: __UNIVERSAL_DATA_FOR_REHYDRATION__ absent, og:description (with reversed attr order) + og:image in <head>
    fallback_html = (
        f"<html><head>{head_metas}\n"
        f'<meta content="Ofen-Pasta &quot;Spezial&quot;\nZutaten:\n250 g Pasta\n2 Tomaten" property="og:description">\n'
        f'<meta content="https://p16-sign.tiktokcdn-us.com/fallback.jpg" property="og:image">\n'
        f"</head><body><script type=\"application/json\">{json.dumps(large_json_padding)}</script></body></html>"
    )
    assert len(fallback_html.encode("utf-8")) >= 440_000

    t1 = time.perf_counter()
    fb_meta = ttp.extract_metadata_from_tiktok_html(fallback_html)
    elapsed_fallback = time.perf_counter() - t1

    assert elapsed_fallback < 0.2, f"Fallback extraction took {elapsed_fallback:.3f}s (>= 0.2s)"
    assert 'Ofen-Pasta "Spezial"' in fb_meta["description"]
    assert "250 g Pasta" in fb_meta["description"]
    assert fb_meta["image"] == "https://p16-sign.tiktokcdn-us.com/fallback.jpg"


def test_tiktok_linsen_dal_dash_bullets_mixed_fractions_implicit_prep_and_servings():
    linsen_dal_caption = (
        "Schnell, lecker, easy & perfekt als #mealprep  Hier mein Linsen Dal in nur 30 min  "
        "#linsensuppe #dal #healthyfood #familyfood  Zutaten: - 2 EL Kokosöl - 2 TL getrocknete Zwiebeln "
        "(geschmacklich super Alternative zu frischen Zwiebeln) - 1 TL getrockneter Knoblauch "
        "- 2-3 TL Ingwer gerieben - 1 TL Kurkuma - 1 1/2 TL Paprikapulver süß - 1 1/2 TL Curry "
        "- 400g rote Linsen - 1 L Gemüsebrühe - 400ml Kokosmilch (1 Dose) - 300ml passierte Tomaten "
        "- 2 TL Dattelrohmasse  - Salz & Pfeffer zum Abschmecken Zum Servieren: - Zitrone oder Limette  "
        "- Sesam - Petersilie oder Koriander - Joghurt oder Schmand - Reis, Fladenbrot, etc.  "
        "Zwiebeln, Knoblauch und Ingwer mit dem Kokosöl für ca. 1 Min unter rühren anschwitzen. "
        "Die restlichen Gewürze ein paar Sek. anrösten und die Linsen (unter kaltem Wasser abgespült) "
        "dazugeben, gut unterheben und mit der Gemüsebrühe ablöschen. Zugedeckt für 10 Min leicht köcheln lassen. "
        "Kokosmilch & Tomaten unterheben und weitere 5-10 Min köcheln bis die Linsen durch sind. "
        "Mit Salz & Pfeffer abschmecken.  Servieren und schmecken lassen. Man fügt Pfeffer hinzu, "
        "weil schwarzer Pfeffer die Aufnahme von Kurkuma im Körper um das Bis zu 2000-fache steigert "
        "* Das Problem bei Kurkuma: ... * Etwas Fett dazugeben: Curcumin ist fettlöslich. "
        "Um die Aufnahme perfekt zu machen, solltest du das Gericht immer mit etwas gesundem Fett "
        "(wie Olivenöl, Kokosöl oder Ghee) zubereiten."
    )
    universal_json = {
        "__DEFAULT_SCOPE__": {
            "webapp.video-detail": {
                "itemInfo": {
                    "itemStruct": {
                        "desc": linsen_dal_caption,
                        "author": {"nickname": "MealprepMama"},
                    }
                }
            }
        }
    }
    html_page = f'<script id="__UNIVERSAL_DATA_FOR_REHYDRATION__" type="application/json">{json.dumps(universal_json)}</script>'

    def fake_get(url, **kwargs):
        if "vm.tiktok.com" in url:
            return _make_response(
                status_code=302,
                headers={"Location": "https://www.tiktok.com/@mealprep/video/7400000000000000099"},
            )
        if "/oembed" in url:
            return _make_response(status_code=403)
        return _make_response(status_code=200, text=html_page)

    headers = _create_test_user("tt_linsen_dal")
    with patch("tiktok_recipe_parser.requests.get", side_effect=fake_get):
        resp = client.post(
            "/api/recipes/parse",
            json={"url": "https://vm.tiktok.com/ZGd4yGeU1/"},
            headers=headers,
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["servings"] == 4.0  # Must NOT match "für ca. 1 Min" or "für 10 Min"

    by_name = {i["name"].lower(): i for i in data["ingredients"]}
    assert by_name["kokosöl"]["recipe_quantity"] == 2.0 and by_name["kokosöl"]["unit"] == "EL"
    assert by_name["zwiebeln"]["recipe_quantity"] == 2.0 and by_name["zwiebeln"]["unit"] == "TL"
    assert by_name["knoblauch"]["recipe_quantity"] == 1.0 and by_name["knoblauch"]["unit"] == "TL"
    assert by_name["ingwer"]["recipe_quantity"] == 3.0 and by_name["ingwer"]["unit"] == "TL"
    assert by_name["kurkuma"]["recipe_quantity"] == 1.0 and by_name["kurkuma"]["unit"] == "TL"
    assert by_name["paprikapulver"]["recipe_quantity"] == 1.5 and by_name["paprikapulver"]["unit"] == "TL"
    assert by_name["currypulver"]["recipe_quantity"] == 1.5 and by_name["currypulver"]["unit"] == "TL"
    assert by_name["linsen"]["recipe_quantity"] == 400.0 and by_name["linsen"]["unit"] == "g"
    assert by_name["gemüsebrühe"]["recipe_quantity"] == 1.0 and by_name["gemüsebrühe"]["unit"] == "l"
    assert by_name["kokosmilch"]["recipe_quantity"] == 400.0 and by_name["kokosmilch"]["unit"] == "ml"
    assert by_name["passierte tomaten"]["recipe_quantity"] == 300.0 and by_name["passierte tomaten"]["unit"] == "ml"
    assert by_name["dattelrohmasse"]["recipe_quantity"] == 2.0 and by_name["dattelrohmasse"]["unit"] == "TL"
    assert "salz" in by_name
    assert "pfeffer" in by_name
    assert "zitronen" in by_name
    assert "petersilie" in by_name
    assert "joghurt" in by_name
    assert "reis" in by_name
    assert "fladenbrot" in by_name

    # No prep prose/tips, oil leakage, or "mett" substring false positive
    joined = " | ".join(by_name.keys())
    for forbidden in ("mett", "olivenöl", "ghee", "wasser", "curcumin", "problem", "2000", "anschwitzen"):
        assert forbidden not in joined, f"Unexpected '{forbidden}' leaked into {joined}"

    # Unicode mixed fractions like "1 ½ TL" also parse as 1.5 TL
    unicode_mix = recipe_service.parse_ingredient_line("1 ½ TL Zucker")
    assert unicode_mix["quantity"] == 1.5 and unicode_mix["unit"] == "TL" and unicode_mix["name"] == "Zucker"
