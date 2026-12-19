"""Freeze browser-rendered document graphics without exporting executable SVG."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from urllib.parse import urlsplit

from bs4 import BeautifulSoup
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import sync_playwright


class DiagramCaptureError(RuntimeError):
    """Declared document graphics could not be captured."""


_MARKERS = ".mermaid, [data-mermaid], [data-diagram]"
_COMPONENT = re.compile(r"\bMermaid\s*,\s*\{\s*chart\s*:")
_MAX_DIAGRAMS = 32
_MAX_PIXELS = 16_000_000
_MAX_IMAGE_BYTES = 16 * 1024 * 1024
_MAX_IMAGE_TOTAL = 64 * 1024 * 1024
_MAX_RESPONSE = 8 * 1024 * 1024
_WAIT_MS = 20_000
_RESOURCE_TYPES = {"script", "stylesheet", "image", "font", "xhr", "fetch"}


@dataclass(frozen=True)
class RenderedDocument:
    html: str
    images: dict[str, bytes]


def diagram_expectation(html: str) -> int:
    # Some documentation systems serialize named Mermaid components outside the
    # server-rendered body. Count those declarations, not generic mentions in prose.
    soup = BeautifulSoup(html, "lxml")
    explicit = sum(node.find_parent(lambda parent: (
        "mermaid" in parent.get("class", []) or parent.has_attr("data-mermaid")
        or parent.has_attr("data-diagram")
    )) is None for node in soup.select(_MARKERS))
    compiled = sum(len(_COMPONENT.findall(node.decode_contents())) for node in soup.find_all(["script", "template"]))
    return max(explicit, compiled)


_READY = """({markers,minimum}) => {
    const roots = [...document.querySelectorAll('main,article,[role=main]')];
    const scope = roots.length ? roots : [document.body];
    const visual = 'svg,canvas';
    const semantic = '[role=img],[role~="graphics-document"],[aria-roledescription],figure,' + markers;
    const nodes = [...new Set(scope.flatMap(root => [...root.querySelectorAll(visual)]))].filter(el => {
        const box = el.getBoundingClientRect();
        return !el.closest('[aria-hidden=true],[hidden]') && !!el.closest(semantic)
            && !!box.width && !!box.height && getComputedStyle(el).visibility === 'visible'
            && el.outerHTML.length <= 2_000_000
            && (el.localName !== 'svg' || !!el.querySelector('path,rect,line,circle,polygon,polyline,text,foreignObject,use'));
    });
    const advertised = [...new Set(scope.flatMap(root => [...root.querySelectorAll(markers)]))].filter(
        el => !el.closest('[aria-hidden=true],[hidden]') && !el.parentElement?.closest(markers)
    );
    if (nodes.length < minimum || advertised.some(el => !nodes.some(node => el === node || el.contains(node)))) return false;
    return nodes;
}"""


def freeze_diagrams(
    html: str,
    url: str,
    minimum: int,
    fetch: Callable[[str, int, str], tuple],
    make_path: Callable[[int, bytes], str],
) -> RenderedDocument:
    """Use the caller's bounded public HTTP transport for every browser request."""
    if minimum > _MAX_DIAGRAMS:
        raise DiagramCaptureError("rendered diagram count exceeds the capture limit")
    images: dict[str, bytes] = {}
    document_served = False
    missing_scripts: set[str] = set()
    fields = {"content-type", "access-control-allow-origin", "cross-origin-resource-policy"}
    try:
        with sync_playwright() as pw:
            # Routes are fulfilled by the validated HTTP client, not Chromium.
            # Deny direct browser connections as well (including loopback bypass).
            browser = pw.chromium.launch(chromium_sandbox=True, args=[
                "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=<-loopback>",
                "--disable-background-networking", "--disable-quic",
                "--force-webrtc-ip-handling-policy=disable_non_proxied_udp",
            ])
            with browser.new_context(
                viewport={"width": 1440, "height": 1100}, device_scale_factor=2,
                service_workers="block", accept_downloads=False,
            ) as context:
                page = context.new_page()

                def route_request(route):
                    nonlocal document_served
                    request = route.request
                    if request.method != "GET":
                        route.abort()
                    elif request.resource_type == "document":
                        if document_served or request.frame != page.main_frame or request.url != url:
                            route.abort()
                            return
                        document_served = True
                        route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
                    elif request.resource_type in _RESOURCE_TYPES:
                        try:
                            response, payload = fetch(request.url, _MAX_RESPONSE, "diagram rendering resource")
                        except RuntimeError:
                            if request.resource_type == "script":
                                missing_scripts.add(urlsplit(request.url).path.rsplit("/", 1)[-1][:80])
                            route.abort()
                            return
                        # This is decoded response content: never replay encoding, cookies,
                        # redirects, or user request headers from the browser.
                        headers = {name: value for name, value in response.headers.items() if name in fields}
                        route.fulfill(status=response.status_code, headers=headers, body=payload)
                    else:
                        route.abort()

                context.route("**/*", route_request)
                if hasattr(context, "route_web_socket"):
                    context.route_web_socket("**/*", lambda socket: socket.close())
                page.goto(url, wait_until="domcontentloaded", timeout=_WAIT_MS)
                options = {"markers": _MARKERS, "minimum": minimum}
                page.wait_for_function(
                    f"options => Boolean(({_READY})(options))",
                    arg=options, timeout=_WAIT_MS,
                )
                page.evaluate("() => Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 1000))])")
                count = page.evaluate(f"options => ({_READY})(options).length", options)
                if not 0 < count <= _MAX_DIAGRAMS or count < minimum:
                    raise DiagramCaptureError("declared diagram count is missing or exceeds the capture limit")
                replacements = []
                emitted = 0
                get_node = f"([options, index]) => ({_READY})(options)?.[index - 1] || null"
                for index in range(1, count + 1):
                    # A framework can replace the SVG when an earlier screenshot
                    # scrolls the chart into view. Re-resolve its position each time.
                    for attempt in range(3):
                        node = page.evaluate_handle(get_node, [options, index]).as_element()
                        box = node.bounding_box() if node else None
                        if box is not None:
                            break
                        page.wait_for_function(get_node, arg=[options, index], timeout=3000)
                    else:
                        raise DiagramCaptureError(f"rendered diagram {index} did not stay visible")
                    if max(box["width"], box["height"]) > 6000 or box["width"] * box["height"] > _MAX_PIXELS / 4:
                        raise DiagramCaptureError(f"rendered diagram {index} is outside the capture size limit")
                    signature = node.evaluate("el => [el.getAttribute('viewBox'), el.textContent.slice(-2000)]")
                    node.evaluate("el => el.setAttribute('data-st-diagram-focus', '')")
                    png = node.screenshot(animations="disabled", timeout=_WAIT_MS, style="""
                        body * { visibility: hidden !important; }
                        body [data-st-diagram-focus], body [data-st-diagram-focus] * {
                            visibility: visible !important;
                        }
                    """)
                    node.evaluate("el => el.removeAttribute('data-st-diagram-focus')")
                    emitted += len(png)
                    if len(png) > _MAX_IMAGE_BYTES or emitted > _MAX_IMAGE_TOTAL:
                        raise DiagramCaptureError("rendered diagrams exceed the capture byte limit")
                    path = make_path(index, png)
                    images[path] = png
                    replacements.append({"signature": signature, "path": path, "width": round(box["width"]),
                                         "height": round(box["height"]), "index": index})
                snapshot = page.evaluate("""([replacements, options]) => {
                      const nodes = (""" + _READY + """)(options);
                      if (!nodes || nodes.length !== replacements.length) return null;
                      for (const {signature,path,width,height,index} of replacements) {
                        const el = nodes[index - 1];
                        if (el.getAttribute('viewBox') !== signature[0] ||
                            el.textContent.slice(-2000) !== signature[1]) return null;
                        const container = el.closest('[role=img],[data-diagram],[data-mermaid],.mermaid');
                        const name = el.getAttribute('aria-label') || container?.getAttribute('aria-label')
                            || el.querySelector('title')?.textContent || el.getAttribute('aria-roledescription')
                            || 'Diagram ' + index;
                        const image = document.createElement('img');
                        image.setAttribute('data-st-frozen-image', path);
                        image.alt = name.trim().slice(0, 400) || 'Diagram ' + index;
                        image.width = width;
                        image.height = height;
                        if (el.id) image.id = el.id;
                        image.style.cssText = 'max-width:100%;height:auto';
                        el.replaceWith(image);
                      }
                      return document.documentElement.outerHTML;
                    }""", [replacements, options])
                if snapshot is None:
                    raise DiagramCaptureError("rendered diagrams changed during acquisition")
            browser.close()
    except BrowserError as error:
        summary = str(error).splitlines()[0]
        if missing_scripts:
            summary += "; missing script resources: " + ", ".join(sorted(missing_scripts)[:5])
        raise DiagramCaptureError(f"declared diagram did not render safely: {summary}") from error
    soup = BeautifulSoup(snapshot, "lxml")
    used = set()
    for tag in soup.select("img[data-st-frozen-image]"):
        path = tag.attrs.pop("data-st-frozen-image")
        if path not in images or path in used:
            raise DiagramCaptureError("rendered diagram placement did not match the captured images")
        used.add(path)
        tag["src"] = path
    if used != images.keys():
        raise DiagramCaptureError("rendered diagram placement did not include every captured image")
    for tag in soup.find_all(["script", "template"]):
        tag.decompose()
    return RenderedDocument("<!doctype html>\n" + str(soup), images)
