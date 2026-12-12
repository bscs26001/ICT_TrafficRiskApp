"""Public KartaView photo lookup for nearby street imagery."""
import math
from urllib.parse import urlparse

import requests


KARTAVIEW_PHOTO_API = "https://api.kartaview.org/2.0/photo/"
EARTH_RADIUS_M = 6_371_008.8
MAX_IMAGE_BYTES = 12 * 1024 * 1024


def _field(item, *names, default=None):
    lowered = {str(key).casefold(): value for key, value in item.items()}
    return next((lowered[name.casefold()] for name in names if lowered.get(name.casefold()) is not None), default)


def _safe_image_url(url):
    if not url:
        return None
    url = str(url).strip()
    if url.startswith("//"):
        url = "https:" + url
    parsed = urlparse(str(url))
    host = (parsed.hostname or "").casefold()
    allowed_host = host in ("kartaview.org", "openstreetcam.org") or host.endswith((".openstreetcam.org", ".kartaview.org"))
    if parsed.scheme not in ("https", "http") or not allowed_host:
        return None
    # Some older public KartaView records still publish HTTP photo URLs. Upgrade
    # only allow-listed KartaView storage hosts to HTTPS before requesting them.
    return parsed._replace(scheme="https").geturl()


def _image_urls(item):
    """Return current KartaView CDN URLs first, followed by storage URL fallbacks."""
    candidates = []
    for field in ("imageProcUrl", "imageThUrl", "imageLthUrl", "fileurlProc", "fileurlTh", "fileurlLTh"):
        safe = _safe_image_url(_field(item, field))
        if safe:
            candidates.append(safe)
    raw = _field(item, "fileurl")
    if raw:
        for size in ("proc", "th", "lth", "wrapped_proc"):
            safe = _safe_image_url(
                str(raw).replace("[[sizeprefix]]", size).replace("{{sizeprefix}}", size)
            )
            if safe:
                candidates.append(safe)
    return list(dict.fromkeys(candidates))


def find_nearby_photos(latitude, longitude, radius_m=500, limit=30, timeout=15):
    """Find nearby public photos and rank them by distance to the hotspot."""
    response = requests.get(
        KARTAVIEW_PHOTO_API,
        params={
            "lat": float(latitude), "lng": float(longitude),
            "radius": int(max(1, min(500, radius_m))), "zoomLevel": 18,
            "itemsPerPage": int(max(1, min(100, limit))),
            "join": "sequence", "orderBy": "id", "orderDirection": "desc",
        },
        timeout=timeout,
    )
    response.raise_for_status()
    payload = response.json()
    photos = payload.get("result", {}).get("data", [])
    normalized = []
    for photo in photos if isinstance(photos, list) else []:
        try:
            lat = float(_field(photo, "lat", "latitude"))
            lon = float(_field(photo, "lng", "lon", "longitude"))
        except (TypeError, ValueError):
            continue
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            continue
        image_urls = _image_urls(photo)
        if not image_urls:
            continue
        lat1, lon1, lat2, lon2 = map(math.radians, (float(latitude), float(longitude), lat, lon))
        dlat, dlon = lat2 - lat1, lon2 - lon1
        a = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
        distance = 2 * EARTH_RADIUS_M * math.asin(math.sqrt(min(1.0, a)))
        normalized.append({
            "id": str(_field(photo, "id", "photoId", default="")),
            "latitude": lat, "longitude": lon,
            "distance_m": int(round(distance)),
            "heading": _field(photo, "heading", default="0"),
            "captured": str(_field(photo, "shotDate", "dateAdded", "date", default="") or "").strip(),
            "sequence_id": str(_field(photo, "sequenceId", default="")),
            "view_url": image_urls[0],
            "thumbnail_url": image_urls[1] if len(image_urls) > 1 else image_urls[0],
            "image_urls": image_urls,
            "source_url": f"https://kartaview.org/map/@{lat:.6f},{lon:.6f},18z",
        })
    return sorted(normalized, key=lambda photo: photo["distance_m"])


def refresh_kartaview_photo(photo, timeout=12):
    """Re-query KartaView for the selected photo's current processed URLs."""
    photo_id = str(photo.get("id", "")).strip()
    if not photo_id:
        return photo
    response = requests.get(f"{KARTAVIEW_PHOTO_API}{photo_id}", timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    details = payload.get("result", {}).get("data", {})
    if isinstance(details, list):
        details = details[0] if details else {}
    if not isinstance(details, dict):
        return photo
    fresh_urls = _image_urls(details)
    if not fresh_urls:
        return photo
    refreshed = dict(photo)
    refreshed["image_urls"] = list(dict.fromkeys(fresh_urls + list(photo.get("image_urls", []))))
    refreshed["view_url"] = refreshed["image_urls"][0]
    refreshed["thumbnail_url"] = next(
        (url for url in refreshed["image_urls"] if "th" in url.casefold()),
        refreshed["image_urls"][-1],
    )
    refreshed["captured"] = str(_field(details, "shotDate", "dateAdded", "date", default=photo.get("captured", "")) or "").strip()
    return refreshed


def download_kartaview_image(photo, timeout=20):
    """Fetch a public KartaView image, retrying the thumbnail URL if needed."""
    urls = list(dict.fromkeys(filter(None, list(photo.get("image_urls", [])) + [
        _safe_image_url(photo.get("view_url")),
        _safe_image_url(photo.get("thumbnail_url")),
    ])))
    # Current KartaView CDN URLs proxy these source files. When they are
    # present, do not wait on their retired storage13 origins after a CDN
    # failure; KartaView's API detail refresh supplies the current variants.
    cdn_urls = [url for url in urls if (urlparse(url).hostname or "").casefold() == "cdn.kartaview.org"]
    if cdn_urls:
        urls = cdn_urls
    if not urls:
        raise ValueError("KartaView returned an unsupported image URL.")
    errors = []
    for url_index, url in enumerate(urls):
        # Retry the primary current CDN URL once, then move through its
        # alternate processed and thumbnail variants.
        for attempt in range(2 if url_index == 0 else 1):
            try:
                with requests.get(
                    url, timeout=(5, min(int(timeout), 12)), stream=True,
                    headers={
                        "User-Agent": "Mozilla/5.0 (compatible; RoadSafetyMaps/1.0)",
                        "Referer": "https://kartaview.org/",
                        "Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8",
                    },
                ) as response:
                    response.raise_for_status()
                    content_type = response.headers.get("Content-Type", "").casefold()
                    chunks, size = [], 0
                    too_large = False
                    for chunk in response.iter_content(chunk_size=64 * 1024):
                        if not chunk:
                            continue
                        size += len(chunk)
                        if size > MAX_IMAGE_BYTES:
                            errors.append("The photo is larger than the display limit.")
                            too_large = True
                            break
                        chunks.append(chunk)
                    if too_large:
                        break
                    image_bytes = b"".join(chunks)
                    if image_bytes:
                        if image_bytes.startswith(b"\xff\xd8\xff"):
                            content_type = "image/jpeg"
                        elif image_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
                            content_type = "image/png"
                        elif image_bytes[:4] == b"RIFF" and image_bytes[8:12] == b"WEBP":
                            content_type = "image/webp"
                        elif image_bytes[:6] in (b"GIF87a", b"GIF89a"):
                            content_type = "image/gif"
                        elif not content_type.startswith("image/"):
                            errors.append("The photo link did not return a supported image.")
                            break
                        return image_bytes, content_type
                    errors.append("The photo link returned an empty image.")
            except requests.RequestException as exc:
                errors.append(str(exc))
    raise ValueError("KartaView could not return this photo. " + (errors[-1] if errors else ""))
