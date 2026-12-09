"""RGPV portal session establishment.

Encapsulates the ASP.NET handshake: load ProgramSelect, extract the
``__VIEWSTATE`` / ``__EVENTVALIDATION`` tokens, post the course's program
selection (B.Tech. unless told otherwise, see ``courses.py``), and capture the
``ASP.NET_SessionId`` cookie. The course's result page then exposes the captcha
image.

This replaces the duplicated ``rgpv_html`` / ``get_captcha_url`` functions that
existed in all three legacy workers.
"""

from __future__ import annotations

import re
import time
from dataclasses import dataclass, field

import requests
from requests_html import HTML

from app.config import get_settings
from app.core.constants import VIEWSTATE_GENERATOR_PROGRAM
from app.core.courses import BTECH, Course
from app.core.exceptions import SessionUnavailable
from app.logging_config import get_logger

logger = get_logger(__name__)


@dataclass
class RGPVSession:
    """A live RGPV portal session ready to submit a result query.

    Bundles the per-request state (the ASP.NET tokens, the session cookie and
    the captcha image URL) that the legacy code passed around as globals.
    """

    session: requests.Session
    viewstate: str
    eventvalidation: str
    cookie: str
    captcha_url: str
    #: Wall-clock time the handshake completed. RGPV rejects a result POST that
    #: arrives too soon after the session was created (see
    #: ``Settings.min_session_age_seconds``), so callers wait out the remainder
    #: before submitting. Pooled sessions carry their original value and are
    #: therefore usually old enough to submit immediately.
    established_at: float = field(default_factory=time.time)
    #: The course whose result page this session is on. Pooled sessions are
    #: always B.Tech. (the pool only warms that page).
    course: Course = BTECH
    #: The result page's ``__VIEWSTATEGENERATOR``; the course's known value
    #: when the page did not carry one.
    viewstate_generator: str = ""

    def __post_init__(self) -> None:
        if not self.viewstate_generator:
            self.viewstate_generator = self.course.viewstate_generator


def _base_url() -> str:
    return get_settings().rgpv_base_url.rstrip("/")


def _extract_token(html: HTML, selector: str) -> str:
    elements = html.find(selector)
    if not elements:
        raise SessionUnavailable(f"Token {selector} not present on RGPV page")
    return str(elements[0].attrs["value"])


def _captcha_url(html: HTML) -> str:
    """Locate the captcha <img> in the second gridtable and absolutise its URL."""
    tables = html.find("table.gridtable")
    if len(tables) < 2:
        raise SessionUnavailable("Captcha table not found on RGPV page")
    img = tables[1].find("tr")[0].find("td")[0].find("div")[0].find("img")[0]
    return f"{_base_url()}/{img.attrs['src']}"


def _program_event_target(landing_text: str, program: str) -> str:
    """The ``__EVENTTARGET`` of the course's radio button, e.g. ``radlstProgram$1``.

    The buttons are numbered by their place on the page, not by their value, so
    the number is read from the page rather than assumed.
    """
    pattern = (
        r'id="radlstProgram_(\d+)"[^>]*name="radlstProgram"[^>]*'
        + f'value="{re.escape(program)}"'
    )
    match = re.search(pattern, landing_text)
    if not match:
        raise SessionUnavailable(f"Program {program} not offered on RGPV's ProgramSelect page")
    return f"radlstProgram${match.group(1)}"


def establish_session(course: Course = BTECH, *, timeout: int = 20) -> RGPVSession:
    """Perform the full ASP.NET handshake for a course and return a ready session.

    :raises SessionUnavailable: if any step of the handshake fails.
    """
    base = _base_url()
    session = requests.Session()

    try:
        landing = session.get(f"{base}/ProgramSelect.aspx", timeout=timeout)
        landing.raise_for_status()
        landing_html = HTML(html=landing.text)

        payload = {
            "__EVENTTARGET": _program_event_target(landing.text, course.program),
            "__EVENTARGUMENT": "",
            "__LASTFOCUS": "",
            "__VIEWSTATE": _extract_token(landing_html, "#__VIEWSTATE"),
            "__VIEWSTATEGENERATOR": VIEWSTATE_GENERATOR_PROGRAM,
            "__EVENTVALIDATION": _extract_token(landing_html, "#__EVENTVALIDATION"),
            "radlstProgram": course.program,
        }
        selected = session.post(f"{base}/ProgramSelect.aspx", data=payload, timeout=timeout)
        selected.raise_for_status()
    except requests.RequestException as exc:
        raise SessionUnavailable(f"RGPV handshake failed: {exc}") from exc

    if not selected.history:
        raise SessionUnavailable("Expected a redirect carrying the session cookie")
    if not selected.url.lower().endswith(course.page.lower()):
        raise SessionUnavailable(f"Choosing {course.name} led to {selected.url}, not {course.page}")

    cookie = selected.history[0].headers["Set-Cookie"].replace("; path=/; HttpOnly", "")
    session.cookies.set("ASP.NET_SessionId", cookie.split("=")[1], domain="result.rgpv.ac.in")

    result_html = HTML(html=selected.text)
    generator = result_html.find("#__VIEWSTATEGENERATOR")
    return RGPVSession(
        session=session,
        viewstate=_extract_token(result_html, "#__VIEWSTATE"),
        eventvalidation=_extract_token(result_html, "#__EVENTVALIDATION"),
        cookie=cookie,
        captcha_url=_captcha_url(result_html),
        course=course,
        viewstate_generator=str(generator[0].attrs.get("value", "")) if generator else "",
    )
