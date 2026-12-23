"""``/api/docs`` runs with the admin's login: only the Swagger UI files Filmarr names, unchanged."""

import re

import httpx


async def test_the_docs_page_pins_and_checks_every_file_from_outside(
    client: httpx.AsyncClient,
) -> None:
    page = (await client.get("/api/docs")).text

    files = re.findall(r'(?:src|href)="(https?://[^"]+)"', page)
    assert [file.rsplit("/", 1)[1] for file in files] == ["swagger-ui.css", "swagger-ui-bundle.js"]
    assert all(re.search(r"/swagger-ui-dist@\d+\.\d+\.\d+/", file) for file in files)
    assert len(re.findall(r'integrity="sha384-[A-Za-z0-9+/=]{64}"', page)) == len(files)
    assert 'url: "/api/openapi.json"' in page
