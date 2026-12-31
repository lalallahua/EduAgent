import asyncio
from html.parser import HTMLParser
from ipaddress import ip_address
from socket import SOCK_STREAM
from urllib.parse import urlsplit
from uuid import uuid4

import httpx
from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class WebSearchSettings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")
    brave_search_api_key: SecretStr = SecretStr("")


class ArticleText(HTMLParser):
    ignored = frozenset(("script", "style", "nav", "header", "footer", "noscript", "svg"))

    def __init__(self):
        super().__init__()
        self.skipped = []
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in self.ignored:
            self.skipped.append(tag)

    def handle_endtag(self, tag):
        if self.skipped and self.skipped[-1] == tag:
            self.skipped.pop()

    def handle_data(self, data):
        text = " ".join(data.split())
        if text and not self.skipped:
            self.parts.append(text)


async def read_public_excerpt(client, url, topic):
    try:
        parsed = urlsplit(url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            return None
        port = 443 if parsed.scheme == "https" else 80
        if parsed.port not in {None, port}:
            return None
        matches = await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(
            parsed.hostname, port, type=SOCK_STREAM,
        ), timeout=3)
        addresses = [ip_address(item[4][0]) for item in matches]
        if not addresses or any(not address.is_global for address in addresses):
            return None
        target = httpx.URL(url).copy_with(host=str(addresses[0]), port=port)
        async with client.stream("GET", target, headers={"Host": parsed.hostname, "Accept-Encoding": "identity"},
                                 extensions={"sni_hostname": parsed.hostname}) as response:
            content_type = response.headers.get("content-type", "")
            if (response.status_code != 200 or response.headers.get("content-encoding") not in (None, "identity")
                    or not content_type.startswith(("text/html", "text/plain"))):
                return None
            raw = bytearray()
            async for chunk in response.aiter_bytes(chunk_size=8192):
                raw.extend(chunk[:256_000 - len(raw)])
                if len(raw) >= 256_000:
                    break
        body = raw.decode(response.encoding or "utf-8", errors="replace")
        if content_type.startswith("text/html"):
            reader = ArticleText()
            reader.feed(body)
            body = " ".join(reader.parts)
        else:
            body = " ".join(body.split())
        if len(body) < 200:
            return None
        chunks = [body[index:index + 1100] for index in range(0, min(len(body), 140_000), 1000)]
        words = [word.casefold() for word in topic.split() if 1 < len(word) < 20]
        scored = sorted(enumerate(chunks), key=lambda row: (
            -sum(row[1].casefold().count(word) for word in words), row[0],
        ))
        return "\n".join(chunks[index] for index in sorted(index for index, _ in scored[:2]))
    except (ValueError, OSError, TimeoutError, httpx.HTTPError, LookupError):
        return None


async def find_web_sources(topic: str, locale: str | None):
    key = WebSearchSettings().brave_search_api_key.get_secret_value()
    if not key:
        raise ValueError("Web search is unavailable. Turn it off to generate from the topic.")
    try:
        async with httpx.AsyncClient(timeout=15) as client:
            response = await client.get("https://api.search.brave.com/res/v1/web/search",
                headers={"X-Subscription-Token": key},
                params={"q": topic[:400], "count": 6, "search_lang": "zh-hans" if locale == "zh-CN" else "en",
                        "text_decorations": "false", "safesearch": "moderate"})
            response.raise_for_status()
    except httpx.HTTPError as exc:
        raise ValueError("Web search is temporarily unavailable") from exc
    rows = [row for row in response.json().get("web", {}).get("results", [])
            if row.get("description") and urlsplit(row["url"]).scheme in {"http", "https"}]
    async with httpx.AsyncClient(timeout=7, trust_env=False, follow_redirects=False,
                                 limits=httpx.Limits(max_keepalive_connections=0)) as reader:
        full = await asyncio.gather(*(read_public_excerpt(reader, row["url"], topic) for row in rows[:4]))
    return [
        {"evidence_id": uuid4(), "source_filename": row["title"], "source_url": row["url"],
         "text": (full[index] if index < len(full) else None) or "[Search snippet] " + row["description"][:1400],
         "page_no": None}
        for index, row in enumerate(rows)
    ]
