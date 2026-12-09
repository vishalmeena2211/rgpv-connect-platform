"""Lookups go to the course's own RGPV result page (B.Pharmacy, MCA, B.Tech.)."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
import requests

from app.core.courses import BPHARMACY, BTECH, MCA, Course, course_for
from app.core.exceptions import SessionUnavailable
from app.core.fetch import fetch_result_html
from app.core.session import RGPVSession, _program_event_target
from app.services.result_service import acquire_session

# Shaped like RGPV's ProgramSelect.aspx radio list (10 December 2026): buttons are
# numbered by place on the page, not by value.
LANDING = "\n".join(
    f'<input id="radlstProgram_{place}" type="radio" name="radlstProgram" value="{value}" />'
    f'<label for="radlstProgram_{place}">{label}</label>'
    for place, value, label in [
        (0, "1", "B.E."),
        (1, "24", "B.Tech."),
        (2, "5", "M.C.A."),
        (3, "2", "B.Pharmacy"),
    ]
)


@pytest.mark.parametrize(
    ("enrollment", "course"),
    [
        ("0137PY251014", BPHARMACY),
        ("0103CA251042", MCA),
        ("0198CS231019", BTECH),
        ("0751BT16012", BTECH),
        ("0198cs231019", BTECH),
        ("not a number", BTECH),
    ],
)
def test_course_comes_from_the_branch_code(enrollment: str, course: Course) -> None:
    assert course_for(enrollment) == course


@pytest.mark.parametrize(
    ("program", "target"),
    [("24", "radlstProgram$1"), ("5", "radlstProgram$2"), ("2", "radlstProgram$3")],
)
def test_program_button_is_found_by_value(program: str, target: str) -> None:
    assert _program_event_target(LANDING, program) == target


def test_a_course_the_portal_no_longer_offers_fails_the_handshake() -> None:
    with pytest.raises(SessionUnavailable):
        _program_event_target(LANDING, "99")


def _session(course: Course) -> RGPVSession:
    http = MagicMock(spec=requests.Session)
    http.post.return_value = MagicMock(text="<html></html>", raise_for_status=lambda: None)
    return RGPVSession(
        session=http,
        viewstate="vs",
        eventvalidation="ev",
        cookie="ASP.NET_SessionId=abc",
        captcha_url="https://result.rgpv.ac.in/Result/captcha.jpg",
        course=course,
    )


def test_the_form_is_posted_to_the_course_page_with_its_generator() -> None:
    rgpv = _session(MCA)
    fetch_result_html(rgpv, "0103CA251042", 2, "ABCDE")
    url = rgpv.session.post.call_args.args[0]
    data = rgpv.session.post.call_args.kwargs["data"]
    assert url.endswith("/MCArslt.aspx")
    assert data["__VIEWSTATEGENERATOR"] == MCA.viewstate_generator
    assert data["ctl00$ContentPlaceHolder1$rbtnlstSType"] == "G"


def test_a_page_without_a_grading_choice_is_not_sent_one() -> None:
    diploma = Course(
        name="Diploma",
        program="3",
        page="Diplomarslt.aspx",
        viewstate_generator="FFD99046",
        grading_choice=False,
    )
    rgpv = _session(diploma)
    fetch_result_html(rgpv, "0101DP251001", 1, "ABCDE")
    data = rgpv.session.post.call_args.kwargs["data"]
    assert "ctl00$ContentPlaceHolder1$rbtnlstSType" not in data


def test_btech_posts_as_before() -> None:
    rgpv = _session(BTECH)
    fetch_result_html(rgpv, "0198CS231019", 4, "ABCDE")
    assert rgpv.session.post.call_args.args[0].endswith("/BErslt.aspx")
    assert rgpv.session.post.call_args.kwargs["data"]["__VIEWSTATEGENERATOR"] == "56D9EF13"


@patch("app.services.result_service.establish_session")
@patch("app.services.result_service.get_session_pool")
def test_other_courses_skip_the_btech_pool(get_pool: MagicMock, establish: MagicMock) -> None:
    fresh = MagicMock()
    establish.return_value = fresh
    assert acquire_session(BPHARMACY) is fresh
    get_pool.return_value.pop.assert_not_called()
    establish.assert_called_once_with(BPHARMACY)
