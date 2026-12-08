import json
import socket
import time
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

import auth
import main
import recipe_service
import youtube_recipe_parser as ytp


class _FakeResponse:
    def __init__(self, status_code=200, text="", headers=None, json_data=None, content=None):
        self.status_code = status_code
        self.text = text
        self.headers = headers or {"Content-Type": "text/html; charset=utf-8"}
        self._json_data = json_data
        self._content = content if content is not None else text.encode("utf-8")
        self.closed = False

    def iter_content(self, chunk_size=32768):
        for i in range(0, len(self._content), chunk_size):
            yield self._content[i : i + chunk_size]

    def json(self):
        if self._json_data is not None:
            return self._json_data
        return json.loads(self.text)

    def close(self):
        self.closed = True


def _public_dns_addrinfo(*_args, **_kwargs):
    return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("142.250.185.142", 443))]


def test_youtube_url_recognition_and_canonicalization():
    valid_cases = [
        ("https://www.youtube.com/watch?v=dQw4w9WgXcQ", "dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("https://www.youtube.com/shorts/AbCdEfGhIjK?feature=share", "AbCdEfGhIjK", "https://www.youtube.com/shorts/AbCdEfGhIjK"),
        ("https://m.youtube.com/watch?v=dQw4w9WgXcQ&list=PL123&t=45s", "dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("https://youtu.be/dQw4w9WgXcQ?si=track123", "dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("https://www.youtube.com/embed/dQw4w9WgXcQ?autoplay=1", "dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("https://www.youtube.com/live/dQw4w9WgXcQ?si=live123", "dQw4w9WgXcQ", "https://www.youtube.com/watch?v=dQw4w9WgXcQ"),
        ("Schau dir dieses Rezept an: https://youtu.be/XyZ_1234-ab?si=abc #orzo", "XyZ_1234-ab", "https://www.youtube.com/watch?v=XyZ_1234-ab"),
        ("youtube.com/shorts/ShortVid_12", "ShortVid_12", "https://www.youtube.com/shorts/ShortVid_12"),
    ]
    for raw, expected_id, expected_canon in valid_cases:
        assert ytp.is_youtube_url(raw) is True, f"Expected YouTube URL for {raw}"
        vid = ytp.extract_youtube_video_id(raw)
        assert vid == expected_id, f"Expected ID {expected_id}, got {vid} for {raw}"
        is_short = "/shorts/" in raw.lower()
        assert ytp.canonicalize_youtube_url(vid, is_short=is_short) == expected_canon

    invalid_cases = [
        "https://evil-youtube.com/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.attacker.org/shorts/dQw4w9WgXcQ",
        "https://www.tiktok.com/@chef/video/7345678901234567890",
        "https://www.chefkoch.de/rezepte/12345678/Orzo.html",
    ]
    for raw in invalid_cases:
        assert ytp.is_youtube_url(raw) is False
        assert ytp.extract_youtube_video_id(raw) is None

    # Channel homepage / malformed IDs yield no video ID
    assert ytp.extract_youtube_video_id("https://www.youtube.com/@kochkanal") is None
    assert ytp.extract_youtube_video_id("https://www.youtube.com/watch?v=too_short") is None
    assert ytp.extract_youtube_video_id("https://youtu.be/bad!id$1234") is None


def test_youtube_ssrf_and_redirect_dns_validation():
    for bad_url in [
        "http://127.0.0.1/watch?v=dQw4w9WgXcQ",
        "https://localhost/watch?v=dQw4w9WgXcQ",
        "https://user:pass@www.youtube.com/watch?v=dQw4w9WgXcQ",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "https://www.youtube.com:8443/watch?v=dQw4w9WgXcQ",
        "https://youtube.com.evil.com/watch?v=dQw4w9WgXcQ",
    ]:
        with pytest.raises(ytp.YouTubeFetchError):
            ytp.validate_safe_youtube_url(bad_url)

    def _private_dns(*_args, **_kwargs):
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("169.254.169.254", 443))]

    with patch.object(ytp.socket, "getaddrinfo", side_effect=_private_dns):
        with pytest.raises(ytp.YouTubeFetchError):
            ytp.validate_safe_youtube_url("https://www.youtube.com/watch?v=dQw4w9WgXcQ")


def test_youtube_html_extraction_and_redos_speed_on_large_payload():
    big_junk = ("a\"b'c<>d " * 70000)  # ~630 KB junk payload
    player_json = {
        "playabilityStatus": {"status": "OK"},
        "videoDetails": {
            "videoId": "dQw4w9WgXcQ",
            "title": "Orzo Hähnchen Pfanne | Teil 4",
            "author": "Kochkanal",
            "shortDescription": "Zutaten 4 Personen:\n✳️2 Zwiebeln\n✳️500g Hähnchen\nZubereitung:\nBraten.",
            "thumbnail": {"thumbnails": [{"url": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"}]},
        },
    }
    html_with_player = (
        "<!doctype html><html><head>"
        '<meta property="og:title" content="Fallback Meta Title">'
        '<meta property="og:description" content="Truncated...">'
        '<link rel="canonical" href="https://www.youtube.com/watch?v=dQw4w9WgXcQ">'
        "</head><body>"
        f"<script>var filler = '{big_junk}';</script>"
        f"<script>var ytInitialPlayerResponse = {json.dumps(player_json)};</script>"
        "</body></html>"
    )
    assert len(html_with_player.encode("utf-8")) >= 500 * 1024

    t0 = time.perf_counter()
    meta = ytp.extract_metadata_from_youtube_html(html_with_player)
    elapsed = time.perf_counter() - t0
    assert elapsed < 0.2, f"Extraction took too long ({elapsed:.3f}s) on >500KB HTML"
    assert meta["title"] == "Orzo Hähnchen Pfanne | Teil 4"
    assert "500g Hähnchen" in meta["description"]
    assert meta["author"] == "Kochkanal"
    assert meta["image"] == "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg"
    assert meta["canonical_url"] == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"

    # Pathological malformed meta + >500KB quotes must also stay O(N) linear (<0.2s)
    malformed_big = (
        '<meta name="x" content="' + ('"' * 2000) + "> "
        '<meta property="og:description" content="Nur Kurztext">'
        + "<script>var blob = \"" + ('x"y\\"' * 105000) + '";</script>'
    )
    assert len(malformed_big.encode("utf-8")) >= 500 * 1024
    t1 = time.perf_counter()
    meta2 = ytp.extract_metadata_from_youtube_html(malformed_big)
    elapsed2 = time.perf_counter() - t1
    assert elapsed2 < 0.2, f"Malformed >500KB HTML took too long ({elapsed2:.3f}s)"
    assert meta2["description"] == "Nur Kurztext"


def test_youtube_initial_data_attributed_description_fallback():
    initial_data = {
        "contents": {
            "twoColumnWatchNextResults": {
                "results": {
                    "results": {
                        "contents": [
                            {
                                "videoSecondaryInfoRenderer": {
                                    "attributedDescription": {
                                        "content": "Zutaten:\n- 400 g Pasta\n- 200 ml Sahne"
                                    }
                                }
                            }
                        ]
                    }
                }
            }
        }
    }
    html_text = (
        '<html><head><meta property="og:title" content="Pasta Rezept"></head>'
        f"<script>var ytInitialData = {json.dumps(initial_data)};</script></html>"
    )
    meta = ytp.extract_metadata_from_youtube_html(html_text)
    assert meta["title"] == "Pasta Rezept"
    assert "400 g Pasta" in meta["description"]


def test_youtube_cascade_consent_cookie_and_innertube_fallback():
    seen_gets = []
    seen_posts = []

    def fake_get(url, headers=None, **_kwargs):
        seen_gets.append((url, dict(headers or {})))
        if "www.youtube.com/watch" in url:
            # Simulate EU consent gate redirect on Stage 1 HTML
            return _FakeResponse(
                status_code=302,
                headers={"Location": "https://consent.youtube.com/m?continue=https://www.youtube.com/"},
            )
        if "youtube.com/oembed" in url:
            return _FakeResponse(
                status_code=200,
                json_data={
                    "title": "Blitz Pasta",
                    "author_name": "Chef Shorts",
                    "thumbnail_url": "https://i.ytimg.com/vi/AbCdEfGhIjK/hqdefault.jpg",
                },
            )
        return _FakeResponse(status_code=404, text="")

    def fake_post(url, json=None, headers=None, **_kwargs):
        seen_posts.append((url, json, dict(headers or {})))
        return _FakeResponse(
            status_code=200,
            json_data={
                "playabilityStatus": {"status": "OK"},
                "videoDetails": {
                    "videoId": "AbCdEfGhIjK",
                    "author": "Chef Shorts",
                    "shortDescription": "Zutaten für 2 Pers.:\n- 250 g Spaghetti\n- 2 Knoblauchzehen\n- Olivenöl",
                },
            },
        )

    with (
        patch.object(ytp.socket, "getaddrinfo", side_effect=_public_dns_addrinfo),
        patch.object(ytp, "_youtube_get", side_effect=fake_get),
        patch.object(ytp, "_youtube_post", side_effect=fake_post),
    ):
        result = ytp.fetch_youtube_description_cascade("https://www.youtube.com/shorts/AbCdEfGhIjK?feature=share")

    assert result["source_url"] == "https://www.youtube.com/shorts/AbCdEfGhIjK"
    assert "250 g Spaghetti" in result["raw_description"]
    assert result["title"] == "Blitz Pasta"
    assert result["image"] == "https://i.ytimg.com/vi/AbCdEfGhIjK/hqdefault.jpg"
    # Verify EU SOCS/CONSENT cookies were sent on desktop watch GET and InnerTube POST
    assert seen_gets and "SOCS=" in seen_gets[0][1].get("Cookie", "")
    assert "CONSENT=YES" in seen_gets[0][1].get("Cookie", "")
    assert seen_posts and seen_posts[0][1]["context"]["client"]["clientName"] == "WEB"


def test_youtube_blocks_media_streams_and_unavailable_videos():
    def fake_media_get(_url, **_kwargs):
        return _FakeResponse(status_code=200, headers={"Content-Type": "video/mp4"}, text="binary")

    with (
        patch.object(ytp.socket, "getaddrinfo", side_effect=_public_dns_addrinfo),
        patch.object(ytp, "_youtube_get", side_effect=fake_media_get),
        patch.object(ytp, "_youtube_post", return_value=_FakeResponse(status_code=403, json_data={})),
    ):
        with pytest.raises(ytp.YouTubeFetchError) as exc_info:
            ytp.fetch_youtube_description_cascade("https://youtu.be/dQw4w9WgXcQ")
        assert exc_info.value.code == "blocked_or_unavailable"

    def fake_private_get(_url, **_kwargs):
        return _FakeResponse(
            status_code=200,
            text='<script>var ytInitialPlayerResponse = {"playabilityStatus": {"status": "LOGIN_REQUIRED"}};</script>',
        )

    def fake_private_post(_url, **_kwargs):
        return _FakeResponse(
            status_code=200,
            json_data={"playabilityStatus": {"status": "LOGIN_REQUIRED"}},
        )

    with (
        patch.object(ytp.socket, "getaddrinfo", side_effect=_public_dns_addrinfo),
        patch.object(ytp, "_youtube_get", side_effect=fake_private_get),
        patch.object(ytp, "_youtube_post", side_effect=fake_private_post),
    ):
        with pytest.raises(recipe_service.RecipeImportError) as exc_info2:
            recipe_service.parse_youtube_recipe("https://www.youtube.com/watch?v=dQw4w9WgXcQ")
        assert exc_info2.value.code == "blocked_or_unavailable"


def test_orzo_haehnchen_pfanne_youtube_and_text_acceptance():
    orzo_description = """Teil 4 | Kinderrezepte

Anzeige - eigene Gewürze

Orzo Hähnchen Pfanne #kinderrezepte #onepot

Zutaten 4 Personen:
✳️2 Zwiebeln
✳️2 Knoblauchzehen
✳️500g Hähnchen
✳️etwas Öl zum Anbraten
✳️Joe’s Wingman Buddy
✳️Joe’s Paprika Buddy
✳️Salz
alternativ: Hähnchengewürz, Paprikapulver und Salz
✳️3 EL Tomatenmark
✳️500 ml Rinderbrühe
✳️200 ml Schlagsahne
✳️350 g Orzo (Reisnudeln)
✳️Parmesan
✳️Blattspinat

Zubereitung:
Hähnchen anbraten, Zwiebeln und Knoblauch kurz mitbraten, anschließend Orzo und Brühe dazugeben."""

    mock_fetch = {
        "source_url": "https://www.youtube.com/shorts/OrzoVid1234",
        "title": "Orzo Hähnchen Pfanne | Teil 4 #kinderrezepte",
        "raw_description": orzo_description,
        "author": "Familienkueche",
        "image": "https://i.ytimg.com/vi/OrzoVid1234/maxresdefault.jpg",
    }

    with patch.object(recipe_service, "fetch_youtube_description_cascade", return_value=mock_fetch):
        yt_res = recipe_service.parse_youtube_recipe("Schau mal: https://www.youtube.com/shorts/OrzoVid1234?si=abc")

    text_res = recipe_service.parse_recipe_text(orzo_description)

    for res in (yt_res, text_res):
        assert res["status"] == "ok"
        assert res["title"] == "Orzo Hähnchen Pfanne"
        assert res["servings"] == 4.0

        ings = res["ingredients"]
        regular = [i for i in ings if not i.get("is_alternative")]
        alternatives = [i for i in ings if i.get("is_alternative")]

        reg_by_name = {i["name"].lower(): i for i in regular}
        alt_by_name = {i["name"].lower(): i for i in alternatives}

        # Exact expected regular items
        assert reg_by_name["zwiebeln"]["recipe_quantity"] == 2
        assert reg_by_name["knoblauch"]["recipe_quantity"] == 2
        assert reg_by_name["hähnchen"]["recipe_quantity"] == 500
        assert reg_by_name["hähnchen"]["unit"] == "g"
        assert "öl" in reg_by_name
        assert reg_by_name["joe’s wingman buddy"]["category"] == "Öle, Saucen & Gewürze"
        assert reg_by_name["joe’s paprika buddy"]["category"] == "Öle, Saucen & Gewürze"
        assert "paprika" not in reg_by_name  # Branded blend must NOT collapse into fresh Paprika
        assert reg_by_name["salz"]["selected"] is False  # Regular pantry staple
        assert reg_by_name["tomatenmark"]["recipe_quantity"] == 3
        assert reg_by_name["tomatenmark"]["unit"] == "EL"
        assert reg_by_name["rinderbrühe"]["recipe_quantity"] == 500
        assert reg_by_name["rinderbrühe"]["unit"] == "ml"
        assert reg_by_name["rinderbrühe"]["category"] == "Öle, Saucen & Gewürze"
        assert reg_by_name["schlagsahne"]["recipe_quantity"] == 200
        assert reg_by_name["schlagsahne"]["category"] == "Kühlregal & Molkerei"
        assert "parmesan" in reg_by_name
        assert "spinat" in reg_by_name or "blattspinat" in reg_by_name
        orzo_or_nudel = [i for i in regular if "orzo" in i["name"].lower() or "nudel" in i["name"].lower()]
        assert orzo_or_nudel and orzo_or_nudel[0]["recipe_quantity"] == 350

        # Alternatives must be split, deselected by default, tagged 'Alternative', and separate from regular Salz
        assert {"hähnchengewürz", "paprikapulver", "salz"}.issubset(set(alt_by_name.keys()))
        for alt_item in alternatives:
            assert alt_item["selected"] is False
            assert "Alternative" in (alt_item.get("tags") or [])
            assert alt_item["is_alternative"] is True

        # No false leaks from servings header, promo lines, or prep steps
        all_names = " | ".join(i["name"].lower() for i in ings)
        for forbidden in ["4 personen", "teil 4", "kinderrezepte", "anzeige", "eigene gewürze", "zubereitung", "anbraten"]:
            assert forbidden not in all_names, f"Unexpected leak '{forbidden}' in {all_names}"
        assert all(i["name"].strip() != "4" for i in ings)

    assert yt_res["source_type"] == "youtube"
    assert yt_res["source_url"] == "https://www.youtube.com/shorts/OrzoVid1234"


def test_servings_variants_and_alternative_headers():
    samples = [
        ("Pasta Bake\nZutaten für 3 Portionen:\n- 300 g Nudeln\n- 200 g Gouda\noder alternativ: Mozzarella & Cheddar", 3.0),
        ("Suppe\nZutaten (2 Pers.):\n- 1 kg Kürbis\n- 500 ml Gemüsebrühe\nAlternativ: Kokosmilch", 2.0),
    ]
    for txt, expected_servings in samples:
        res = recipe_service.parse_recipe_text(txt)
        assert res["servings"] == expected_servings
        alts = [i for i in res["ingredients"] if i.get("is_alternative")]
        assert len(alts) >= 1
        assert all(a["selected"] is False and "Alternative" in a["tags"] for a in alts)


def test_api_recipes_parse_endpoint_youtube_routes():
    class _DummyQuery:
        def filter(self, *_args, **_kwargs):
            return self

        def all(self):
            return []

    class _DummyDB:
        def query(self, *_args, **_kwargs):
            return _DummyQuery()

    main.app.dependency_overrides[auth.get_current_user] = lambda: SimpleNamespace(id=1, username="tester")
    main.app.dependency_overrides[main.get_db] = lambda: _DummyDB()
    client = TestClient(main.app)
    try:
        ok_payload = {
            "title": "Schnelle Nudeln",
            "image": "https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg",
            "servings": 2.0,
            "source": "youtube.com",
            "source_type": "youtube",
            "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "source_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
            "raw_description": "Zutaten:\n- 250 g Spaghetti",
            "ingredients": [],
            "status": "ok",
            "failure_reason": None,
        }
        with patch.object(recipe_service, "parse_recipe_url", return_value=ok_payload):
            resp = client.post("/api/recipes/parse", json={"url": "https://youtu.be/dQw4w9WgXcQ?si=1"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["source_type"] == "youtube"
        assert body["status"] == "ok"

        with patch.object(
            recipe_service,
            "parse_recipe_url",
            side_effect=recipe_service.RecipeImportError("blocked_or_unavailable", "Video privat.", status_code=403),
        ):
            blocked = client.post("/api/recipes/parse", json={"url": "https://www.youtube.com/shorts/AbCdEfGhIjK"})
        assert blocked.status_code == 403
        blocked_detail = blocked.json()["detail"]
        assert blocked_detail["status"] == "blocked_or_unavailable"
        assert blocked_detail["source_type"] == "youtube"
        assert "privat" in blocked_detail["message"].lower()
    finally:
        main.app.dependency_overrides.pop(auth.get_current_user, None)
        main.app.dependency_overrides.pop(main.get_db, None)
