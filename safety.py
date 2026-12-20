"""Opens pages safely: public addresses only, GET requests only, no forms sent."""
import asyncio
import ipaddress
import re
import socket
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from playwright.async_api import async_playwright

NAT64 = ipaddress.ip_network("64:ff9b::/96")
VIEWPORT = {"width": 1280, "height": 800}

# Some forms send with GET, so blocking other methods would not stop them.
BLOCK_FORMS = """(() => {
  const blocked = () => { window.__formBlocked = true; };
  window.addEventListener('submit', event => {
    event.preventDefault();
    event.stopImmediatePropagation();
    blocked();
  }, true);
  HTMLFormElement.prototype.submit = blocked;
  delete window.SharedWorker;
})()"""


class SiteError(Exception):
    """A problem with the chosen website, worded for the person using the page."""


def is_public(address):
    ip = ipaddress.ip_address(address.split("%")[0])
    if ip.version == 6:
        ip = ip.ipv4_mapped or ip
    if ip.version == 6 and (ip.sixtofour or ip.teredo or ip in NAT64):
        return False  # these can wrap a private IPv4 address
    return ip.is_global and not ip.is_multicast


def public_addresses(host, port):
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        raise SiteError("We couldn’t find that website. Please check the spelling of the link.") from None
    addresses = list(dict.fromkeys(entry[4][0] for entry in found))
    if not all(is_public(address) for address in addresses):
        raise SiteError("That address is private or internal, so Open Door won’t open it.")
    return addresses


def check_link(link):
    """Return a full, safe link, or raise SiteError."""
    link = link.strip()
    if not re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*://", link):
        link = "https://" + link
    try:
        parts = urlsplit(link)
        host, port = parts.hostname, parts.port
    except ValueError:
        host = port = None
    if host and parts.scheme not in ("http", "https"):
        raise SiteError("Only http and https links can be tested.")
    if not host or parts.username is not None or re.search(r"\s", link):
        raise SiteError("That doesn’t look like a website link. Try something like https://example.org")
    public_addresses(host, port or (443 if parts.scheme == "https" else 80))
    return link


# The browser reaches real sites only through this small proxy. It checks the
# address of every connection, which also covers redirects and DNS changes.
async def _proxy(reader, writer):
    upstream = None
    try:
        head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 15)
        first, *headers = head.decode("latin-1").rstrip("\r\n").split("\r\n")
        method, target, _ = first.split(" ")
        parts = urlsplit("//" + target if method == "CONNECT" else target)
        if method not in ("CONNECT", "GET"):
            raise SiteError("Only GET is allowed.")
        port = parts.port or 80
        addresses = await asyncio.to_thread(public_addresses, parts.hostname, port)
        source, upstream = await _connect(addresses, port)
        if method == "CONNECT":
            writer.write(b"HTTP/1.1 200 OK\r\n\r\n")
        else:
            path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
            kept = [h for h in headers if not h.lower().startswith(("connection:", "proxy-"))]
            request = [f"GET {path} HTTP/1.1", *kept, "Connection: close", "", ""]
            upstream.write("\r\n".join(request).encode("latin-1"))
        copies = [asyncio.create_task(_copy(reader, upstream)), asyncio.create_task(_copy(source, writer))]
        await asyncio.wait(copies, return_when=asyncio.FIRST_COMPLETED)
        for copy in copies:
            copy.cancel()
    except (SiteError, ValueError, OSError, asyncio.IncompleteReadError, asyncio.LimitOverrunError):
        if not upstream:
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
    finally:
        for stream in (writer, upstream):
            if stream:
                stream.close()


async def _connect(addresses, port):
    for address in addresses:
        try:
            return await asyncio.wait_for(asyncio.open_connection(address, port), 8)
        except OSError:
            continue
    raise OSError("No address answered")


async def _copy(source, target):
    try:
        while data := await source.read(65536):
            target.write(data)
            await target.drain()
    except OSError:
        pass


async def _only_get(route):
    allowed = route.request.method == "GET" and route.request.url.startswith(("http://", "https://"))
    await (route.continue_() if allowed else route.abort("blockedbyclient"))


async def finish_first(work):
    """Run work to its end even if the test is stopped meanwhile, then stop."""
    task = asyncio.ensure_future(work)
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await asyncio.wait([task])
        raise


@asynccontextmanager
async def _launch(**options):
    # Interrupting Playwright while it starts or closes makes it hang.
    opened = []

    async def start():
        opened.append(await async_playwright().start())
        opened.append(await opened[0].chromium.launch(**options))

    async def close():
        if len(opened) == 2:
            await opened[1].close()
        if opened:
            await opened[0].stop()

    try:
        await finish_first(start())
        yield opened[1]
    finally:
        await finish_first(close())


@asynccontextmanager
async def open_browser(real_site=False, show=False, bypass_csp=False):
    """Yield a fresh browser context, locked down when the site is not ours."""
    options = {"headless": not show, "slow_mo": 300 if show else 0}
    if not real_site:
        async with _launch(**options) as browser:
            yield await browser.new_context(viewport=VIEWPORT)
        return

    proxy = await asyncio.start_server(_proxy, "127.0.0.1", 0)
    port = proxy.sockets[0].getsockname()[1]
    try:
        async with _launch(
            **options,
            # <-loopback> stops Chrome skipping the proxy for local addresses.
            proxy={"server": f"http://127.0.0.1:{port}", "bypass": "<-loopback>"},
            args=["--force-webrtc-ip-handling-policy=disable_non_proxied_udp"],
        ) as browser:
            context = await browser.new_context(
                viewport=VIEWPORT, service_workers="block", accept_downloads=False, bypass_csp=bypass_csp
            )
            await context.add_init_script(BLOCK_FORMS)
            await context.route("**/*", _only_get)
            await context.route_web_socket("**/*", lambda socket: socket.close())
            yield context
            await context.unroute_all(behavior="ignoreErrors")
    finally:
        proxy.close()


async def open_page(context, address):
    """Open an address in a new tab, or raise SiteError with a friendly reason."""
    page = await context.new_page()
    try:
        reply = await page.goto(address, wait_until="domcontentloaded", timeout=25000)
    except Exception as error:
        print("Could not open the site:", str(error).splitlines()[0])
        raise SiteError("We couldn’t open that website. It may be down, slow, or blocking "
                        "automated visitors. Please try another link.") from None
    if reply and reply.status >= 400:
        raise SiteError(f"That website answered with an error ({reply.status}). It may be blocking "
                        "automated visitors. Please try another link.")
    try:
        await page.wait_for_load_state("load", timeout=6000)
    except Exception:
        pass  # slow adverts or trackers should not stop the test
    return page
