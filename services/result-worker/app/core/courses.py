"""Which of RGPV's result pages a student's result is on.

RGPV's portal has one result page per course: B.E./B.Tech. on ``BErslt.aspx``,
B.Pharmacy on ``BPHYrslt.aspx``, MCA on ``MCArslt.aspx`` and so on. Each is
reached by picking the course on ``ProgramSelect.aspx``, and an enrollment
number looked up on the wrong course's page comes back "not found" even when
the result is declared. Until December 2026 every lookup went to the B.Tech.
page, so B.Pharmacy and MCA students were told their result was not declared.

The course is read from the enrollment number's two-letter branch code
(``0137PY251014`` is B.Pharmacy, ``0103CA251042`` is MCA). A code not listed
here is B.E./B.Tech., as before. Add a course here only once its branch code is
known from a real enrollment number: a wrong guess turns a found result into a
"not found".

The pages' forms are the same apart from the address, the viewstate generator
and whether a Grading / Non-Grading choice is shown (read from RGPV's pages on
10 December 2026).
"""

from __future__ import annotations

from dataclasses import dataclass

from app.core.enrollment import parse_enrollment


@dataclass(frozen=True)
class Course:
    """One of RGPV's result pages."""

    #: How the course is named in logs and errors.
    name: str
    #: The course's radio-button value on ``ProgramSelect.aspx``.
    program: str
    #: The result page that choosing the course leads to.
    page: str
    #: The page's ``__VIEWSTATEGENERATOR``, used if the page does not carry one.
    viewstate_generator: str
    #: Whether the page asks for Grading or Non-Grading (``rbtnlstSType``).
    grading_choice: bool = True


BTECH = Course(name="B.Tech.", program="24", page="BErslt.aspx", viewstate_generator="56D9EF13")
BPHARMACY = Course(
    name="B.Pharmacy", program="2", page="BPHYrslt.aspx", viewstate_generator="0E9B82D7"
)
MCA = Course(name="MCA", program="5", page="MCArslt.aspx", viewstate_generator="9699F6AE")

#: Branch codes of courses that are not on the B.E./B.Tech. page.
COURSE_BY_BRANCH: dict[str, Course] = {
    "PY": BPHARMACY,
    "CA": MCA,
}


def course_for(enrollment: str) -> Course:
    """The result page an enrollment number's result is on."""
    parsed = parse_enrollment(enrollment)
    if parsed is None:
        return BTECH
    return COURSE_BY_BRANCH.get(parsed.branch_code, BTECH)
