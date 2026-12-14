#!/usr/bin/env python3
"""Read-only public channel snapshot via YouTube Data API v3; never edits catalog."""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import sys
import tempfile
from urllib.parse import urlencode
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CHANNEL_RE = re.compile(r"UC[A-Za-z0-9_-]{22}")
VIDEO_RE = re.compile(r"[A-Za-z0-9_-]{11}")
API = "https://www.googleapis.com/youtube/v3/"


def request_json(endpoint, params, api_key):
    if endpoint not in {"channels", "playlistItems", "videos"}:
        raise ValueError("Endpoint no permitido")
    query = urlencode({**params, "key": api_key})
    try:
        req = Request(API + endpoint + "?" + query, headers={"Accept": "application/json"})
        with urlopen(req, timeout=30) as response:
            result = json.load(response)
    except (OSError, ValueError):
        # HTTP errors may contain the query string with the key. Never log it.
        raise RuntimeError("YouTube Data API: consulta fallida en " + endpoint) from None
    if not isinstance(result, dict) or not isinstance(result.get("items"), list):
        raise RuntimeError("YouTube Data API: respuesta inválida en " + endpoint)
    return result


def timestamp(value):
    if not isinstance(value, str):
        raise ValueError("Fecha de publicación ausente")
    stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if stamp.tzinfo is None:
        raise ValueError("Fecha de publicación sin zona horaria")
    return stamp.astimezone(timezone.utc)


def snapshot(channel_id, api_key):
    result = request_json("channels", {"part": "contentDetails", "id": channel_id}, api_key)
    channels = result["items"]
    if len(channels) != 1 or channels[0].get("id") != channel_id:
        raise RuntimeError("Canal oficial no verificable")
    uploads = channels[0]["contentDetails"]["relatedPlaylists"]["uploads"]
    if not isinstance(uploads, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", uploads):
        raise ValueError("Playlist de uploads inválida")
    ids = []
    seen = set()
    tokens = set()
    params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
    for _ in range(500):
        page = request_json("playlistItems", params, api_key)
        for item in page["items"]:
            ident = item.get("contentDetails", {}).get("videoId")
            if not isinstance(ident, str) or not VIDEO_RE.fullmatch(ident) or ident in seen:
                raise RuntimeError("Playlist incompleta o duplicada; no se certifica el snapshot")
            ids.append(ident)
            seen.add(ident)
        next_token = page.get("nextPageToken")
        if not next_token:
            break
        if not isinstance(next_token, str) or next_token in tokens:
            raise RuntimeError("Paginación inconsistente")
        tokens.add(next_token)
        params["pageToken"] = next_token
    else:
        raise RuntimeError("Límite de paginación alcanzado; no se certifica el snapshot")
    if not ids:
        raise RuntimeError("Canal sin vídeos verificables; no se sustituye el snapshot")

    videos = []
    omitted = []
    for offset in range(0, len(ids), 50):
        batch = ids[offset:offset+50]
        result = request_json("videos", {"part": "snippet,status,contentDetails",
                                         "id": ",".join(batch), "maxResults": 50}, api_key)
        mapped = {}
        for item in result["items"]:
            ident = item.get("id")
            if ident not in batch or ident in mapped:
                raise RuntimeError("Respuesta de vídeos inconsistente")
            mapped[ident] = item
        for ident in batch:
            item = mapped.get(ident)
            if item is None:
                omitted.append({"id": ident, "reason": "not_returned_by_api"})
                continue
            status = item.get("status", {})
            snippet = item.get("snippet", {})
            if status.get("privacyStatus") != "public":
                omitted.append({"id": ident, "reason": "not_public"})
                continue
            if snippet.get("channelId") != channel_id:
                omitted.append({"id": ident, "reason": "channel_mismatch"})
                continue
            try:
                published = timestamp(snippet.get("publishedAt"))
                if not isinstance(snippet.get("title"), str) or not isinstance(snippet.get("description"), str):
                    raise ValueError("Metadatos ausentes")
            except ValueError:
                omitted.append({"id": ident, "reason": "invalid_metadata"})
                continue
            videos.append({
                "id": ident, "title": snippet["title"], "description": snippet["description"],
                # Public publication timestamp is not necessarily the original upload date.
                "upload_date": None, "published_at": published.isoformat().replace("+00:00", "Z"),
                "published_at_source": "YouTube Data API v3: snippet.publishedAt",
                "duration_iso8601": item.get("contentDetails", {}).get("duration"),
                "live_broadcast_content": snippet.get("liveBroadcastContent"),
                "embeddable": status.get("embeddable"),
            })
    videos.sort(key=lambda row: (row["published_at"], row["id"]), reverse=True)
    return {
        "schema_version": 2, "provider": "youtube-data-api-v3",
        "source": "https://www.youtube.com/channel/" + channel_id,
        "channel_id": channel_id, "uploads_playlist_id": uploads,
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "status": "complete" if videos and not omitted else "partial",
        "count": len(videos), "playlist_count": len(ids),
        "omitted": omitted, "videos": videos,
    }


def write_isolated(target, result):
    target = target.resolve()
    # Do not let a caller target any curated or source directory in the web repo.
    if target.is_relative_to(ROOT) and not target.is_relative_to(ROOT / ".cache"):
        raise ValueError("El snapshot solo puede guardarse fuera del repositorio o en .cache")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         prefix=".youtube-snapshot-", delete=False) as handle:
            temp = Path(handle.name)
            json.dump(result, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
        os.replace(temp, target)
    finally:
        if temp is not None and temp.exists():
            temp.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / ".cache/youtube-snapshot.json")
    args = parser.parse_args(argv)
    key = os.environ.get("AFACES_YOUTUBE_API_KEY")
    channel = os.environ.get("AFACES_YOUTUBE_CHANNEL_ID", "")
    if not key or not CHANNEL_RE.fullmatch(channel):
        print("BLOCKED: configurar AFACES_YOUTUBE_API_KEY y AFACES_YOUTUBE_CHANNEL_ID", file=sys.stderr)
        return 2
    try:
        if args.output.resolve().is_relative_to(ROOT) and not args.output.resolve().is_relative_to(ROOT / ".cache"):
            raise ValueError("Ruta de snapshot no permitida")
        result = snapshot(channel, key)
        write_isolated(args.output, result)
        print(f"Snapshot {result['status']}: {result['count']}/{result['playlist_count']} vídeos")
        return 0 if result["status"] == "complete" else 3
    except (OSError, ValueError, RuntimeError, TypeError, KeyError):
        print("ERROR: snapshot no certificado; no se altera el catálogo", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
