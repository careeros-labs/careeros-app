"""Fictional job-search mail: vendor requirements, consultant hotlists and board alert digests.
Every name, company, address and link here is made up."""

import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Any
from urllib.parse import quote

from careeros_api.mailjobs import Message

T0 = datetime(2026, 12, 9, 14, 0, tzinfo=UTC)


def mail(sender: str, subject: str, text: str = "", html: str = "", minutes: int = 0) -> Message:
    return Message(sender, subject, T0 + timedelta(minutes=minutes), text, html)


@dataclass(frozen=True)
class Labelled:
    name: str
    message: Message
    title: str
    pay: tuple[Decimal | None, Decimal | None, str] | None
    location: str | None
    extra: dict[str, Any]


D = Decimal

VENDOR: list[Labelled] = [
    Labelled(
        "pipe line",
        mail(
            "Arjun Rao <arjun@talentbridge.example>",
            "Java Developer | Remote | C2C",
            "Hi,\nRole: Java Developer | Location: Remote | Rate: $65/hr C2C | Duration: 12 months"
            " | Visa: USC/GC\nThanks,\nArjun",
        ),
        "Java Developer",
        (D(65), None, "hour"),
        "Remote",
        {"duration": "12 months", "visa": "USC/GC", "workplace": "remote", "tax": ["c2c"]},
    ),
    Labelled(
        "job title block",
        mail(
            "Meera Shah <meera@bluepeak-staffing.example>",
            "Requirement: Senior Python Developer - Charlotte, NC",
            "Hello,\n\nPlease find the requirement below.\n\nJob Title: Senior Python Developer\n"
            "Location: Charlotte, NC (Hybrid)\nDuration: 6+ Months\nRate: $70/hr on C2C\n"
            "End Client: Example Bank\nVisa: USC, GC, H4-EAD\n\nRegards,\nMeera",
        ),
        "Senior Python Developer",
        (D(70), None, "hour"),
        "Charlotte, NC (Hybrid)",
        {"company": "Example Bank", "workplace": "hybrid", "duration": "6+ Months"},
    ),
    Labelled(
        "html table",
        mail(
            "Lina Park <lina@northstar-it.example>",
            "Data Engineer - Dallas, TX",
            html="<html><body><p>Hi,</p><table border=1>"
            "<tr><td><b>Job Title</b></td><td>Data Engineer</td></tr>"
            "<tr><td>Location</td><td>Dallas, TX - Onsite</td></tr>"
            "<tr><td>Rate</td><td>$60/hr W2</td></tr>"
            "<tr><td>Duration</td><td>12 Months</td></tr>"
            "<tr><td>Client</td><td>Lakeside Health</td></tr>"
            "</table><p>Thanks</p></body></html>",
        ),
        "Data Engineer",
        (D(60), None, "hour"),
        "Dallas, TX - Onsite",
        {"company": "Lakeside Health", "workplace": "onsite", "tax": ["w2"]},
    ),
    Labelled(
        "forwarded chain",
        mail(
            "Sam Lee <sam@quickhire.example>",
            "Fwd: Requirement: DevOps Engineer",
            "Please see below and let me know if you are interested.\n\n"
            "---------- Forwarded message ---------\nFrom: Priya Nair <priya@primevendor.example>\n"
            "Date: Wed, Dec 9, 2026 at 8:05 AM\nSubject: Requirement: DevOps Engineer\n"
            "To: Sam Lee <sam@quickhire.example>\n\nPosition: DevOps Engineer\n"
            "Location: Austin, TX\n"
            "Pay Rate: $75/hr C2C\nDuration: Long term\n",
        ),
        "DevOps Engineer",
        (D(75), None, "hour"),
        "Austin, TX",
        {"duration": "Long term"},
    ),
    Labelled(
        "title only in subject",
        mail(
            "Ravi Kumar <ravi@urgentreqs.example>",
            "Urgent need: Salesforce Administrator - Remote - C2C",
            "Hi, we have an urgent need for a Salesforce Administrator. Location: Remote. "
            "Rate: $55/hr C2C. Duration: 6 months.",
        ),
        "Salesforce Administrator",
        (D(55), None, "hour"),
        "Remote",
        {"duration": "6 months"},
    ),
    Labelled(
        "bullets",
        mail(
            "Priya Nair <priya@primevendor.example>",
            "QA Automation Engineer (Remote)",
            "• Role: QA Automation Engineer\n• Location: Remote (EST hours)\n"
            "• Rate: $50-55/hr C2C\n• Duration: 12 months\n",
        ),
        "QA Automation Engineer",
        (D(50), D(55), "hour"),
        "Remote (EST hours)",
        {},
    ),
    Labelled(
        "dash separators",
        mail(
            "Arjun Rao <arjun@talentbridge.example>",
            "Java Full Stack Developer - Jersey City, NJ",
            "Job Title - Java Full Stack Developer\nLocation - Jersey City, NJ (Onsite)\n"
            "Rate - $68/hr C2C\nDuration - 18 months\n",
        ),
        "Java Full Stack Developer",
        (D(68), None, "hour"),
        "Jersey City, NJ (Onsite)",
        {"workplace": "onsite"},
    ),
    Labelled(
        "plain text table",
        mail(
            "Meera Shah <meera@bluepeak-staffing.example>",
            "Network Engineer",
            "Job Title\nNetwork Engineer\nLocation\nPhoenix, AZ\nRate\n$62/hr C2C\nDuration\n"
            "12 months\n",
        ),
        "Network Engineer",
        (D(62), None, "hour"),
        "Phoenix, AZ",
        {},
    ),
    Labelled(
        "direct client is not a company",
        mail(
            "Sam Lee <sam@quickhire.example>",
            "Requirement for ETL Developer",
            "Job Title: ETL Developer\nClient: Direct client\nLocation: Columbus, OH\n"
            "Rate: $58/hr C2C\nDuration: 9 months\n",
        ),
        "ETL Developer",
        (D(58), None, "hour"),
        "Columbus, OH",
        {"company": None},
    ),
    Labelled(
        "salary per year",
        mail(
            "Lina Park <lina@northstar-it.example>",
            "Full-time: Cloud Architect",
            "Position: Cloud Architect\nLocation: Boston, MA (Hybrid)\n"
            "Salary: $120,000 - $135,000 per year\nType: Full-time W2\n",
        ),
        "Cloud Architect",
        (D(120000), D(135000), "year"),
        "Boston, MA (Hybrid)",
        {},
    ),
    Labelled(
        "rate not stated",
        mail(
            "Ravi Kumar <ravi@urgentreqs.example>",
            "Mainframe Developer",
            "Job Title: Mainframe Developer\nLocation: Atlanta, GA\nRate: DOE\n"
            "Duration: 12 months\n",
        ),
        "Mainframe Developer",
        None,
        "Atlanta, GA",
        {},
    ),
    Labelled(
        "tabs after labels",
        mail(
            "Priya Nair <priya@primevendor.example>",
            "Business Analyst - Chicago",
            "Position:\tBusiness Analyst\nLocation:\tChicago, IL (Hybrid 3 days)\n"
            "Rate:\t$58/hr C2C\nDuration:\t6 months\n",
        ),
        "Business Analyst",
        (D(58), None, "hour"),
        "Chicago, IL (Hybrid 3 days)",
        {"workplace": "hybrid"},
    ),
    Labelled(
        "no location line",
        mail(
            "Arjun Rao <arjun@talentbridge.example>",
            "Scrum Master - Denver, CO",
            "Need a Scrum Master for a long project. Rate: $60/hr C2C, Duration: 6 months.",
        ),
        "Scrum Master",
        (D(60), None, "hour"),
        None,
        {},
    ),
    Labelled(
        "html paragraphs with style",
        mail(
            "Lina Park <lina@northstar-it.example>",
            "React Developer",
            html="<html><head><style>p { color: #333 } .role:before{content:'x'}</style></head>"
            "<body><p><b>Role:</b> React Developer</p><p><b>Location:</b> Remote</p>"
            "<p><b>Rate:</b> $60/hr C2C</p><p><b>Duration:</b> 12 months</p></body></html>",
        ),
        "React Developer",
        (D(60), None, "hour"),
        "Remote",
        {"workplace": "remote"},
    ),
    Labelled(
        "reply quoting the requirement",
        mail(
            "Meera Shah <meera@bluepeak-staffing.example>",
            "Re: Golang Developer",
            "Hi Ravi, any update on this one?\n\n> Role: Golang Developer\n"
            "> Location: Seattle, WA\n"
            "> Rate: $72/hr C2C\n> Duration: 12 months\n",
        ),
        "Golang Developer",
        (D(72), None, "hour"),
        "Seattle, WA",
        {},
    ),
    Labelled(
        "requisition number",
        mail(
            "Sam Lee <sam@quickhire.example>",
            "Req# 4521 - Java Developer - Example Bank",
            "Req ID: 4521\nJob Title: Java Developer\nEnd Client: Example Bank\n"
            "Location: Plano, TX\n"
            "Rate: $66/hr C2C\nDuration: 12 months\n",
        ),
        "Java Developer",
        (D(66), None, "hour"),
        "Plano, TX",
        {"company": "Example Bank"},
    ),
    Labelled(
        "dotnet title",
        mail(
            "Ravi Kumar <ravi@urgentreqs.example>",
            ".NET Developer needed",
            "Role: .NET Developer\nLocation: Remote\nRate: $63/hr C2C\nDuration: 12 months\n",
        ),
        ".NET Developer",
        (D(63), None, "hour"),
        "Remote",
        {},
    ),
    Labelled(
        "w2 only in the title",
        mail(
            "Priya Nair <priya@primevendor.example>",
            "Java Developer (W2 Only)",
            "Job Title: Java Developer (W2 Only)\nLocation: Irving, TX\nRate: $55/hr W2\n"
            "Visa: USC/GC only\nDuration: 12 months\n",
        ),
        "Java Developer (W2 Only)",
        (D(55), None, "hour"),
        "Irving, TX",
        {"tax": ["w2_only"]},
    ),
    Labelled(
        "several pairs on one line",
        mail(
            "Arjun Rao <arjun@talentbridge.example>",
            "SRE opening",
            "Role: Site Reliability Engineer Location: San Jose, CA Rate: $80/hr C2C",
        ),
        "Site Reliability Engineer",
        (D(80), None, "hour"),
        "San Jose, CA",
        {},
    ),
    Labelled(
        "per hour words and contract to hire",
        mail(
            "Lina Park <lina@northstar-it.example>",
            "Contract to hire: Machine Learning Engineer",
            "Hi,\n\nJob Title: Machine Learning Engineer\nLocation: Remote\n"
            "Rate: $85 per hour on C2C\nDuration: 6 months contract to hire\n",
        ),
        "Machine Learning Engineer",
        (D(85), None, "hour"),
        "Remote",
        {},
    ),
    Labelled(
        "label with colon in its own table cell",
        mail(
            "Sam Lee <sam@quickhire.example>",
            "Tableau Developer",
            html="<table><tr><th>Job Title:</th><td>Tableau Developer</td></tr>"
            "<tr><th>Location:</th><td>Remote</td></tr>"
            "<tr><th>Rate:</th><td>$57/hr C2C</td></tr></table>",
        ),
        "Tableau Developer",
        (D(57), None, "hour"),
        "Remote",
        {},
    ),
]


def requirement(
    sender: str,
    layout: str,
    title: str = "Java Developer",
    client: str = "Example Bank",
    rate: str = "$65/hr C2C",
    place: str = "Charlotte, NC",
    duration: str = "12 months",
    minutes: int = 0,
) -> Message:
    """The same requirement written in the layouts different vendors use."""
    if layout == "pipe":
        text = (
            f"Role: {title} | Client: {client} | Location: {place} | Rate: {rate}"
            f" | Duration: {duration}"
        )
        return mail(sender, f"{title} | {place}", text, minutes=minutes)
    if layout == "block":
        text = (
            f"Hello,\n\nJob Title: {title}\nEnd Client: {client}\nLocation: {place} (Hybrid)\n"
            f"Rate: {rate}\nDuration: {duration}+\n"
        )
        return mail(sender, f"Requirement: {title}", text, minutes=minutes)
    cells = (("Job Title", title), ("Client", client), ("Location", place), ("Rate", rate))
    rows = "".join(f"<tr><td>{a}</td><td>{b}</td></tr>" for a, b in cells)
    html = f"<table>{rows}<tr><td>Duration</td><td>{duration}</td></tr></table>"
    return mail(sender, title.upper(), html=html, minutes=minutes)


SAME_REQUIREMENT = [
    requirement("Arjun Rao <arjun@talentbridge.example>", "pipe", minutes=7),
    requirement("Meera Shah <meera@bluepeak-staffing.example>", "block", minutes=2),
    requirement(
        "Lina Park <lina@northstar-it.example>",
        "table",
        title="JAVA  DEVELOPER",
        client="EXAMPLE BANK",
        rate="$65 per hour on C2C",
        minutes=31,
    ),
]

NEAR_MISSES = [
    requirement("Sam Lee <sam@quickhire.example>", "pipe", rate="$70/hr C2C"),
    requirement("Sam Lee <sam@quickhire.example>", "block", client="Harbor Bank"),
    requirement("Sam Lee <sam@quickhire.example>", "table", title="Senior Java Developer"),
    requirement("Sam Lee <sam@quickhire.example>", "pipe", duration="6 months"),
]

HOTLISTS = [
    mail(
        "Bench Sales <sales@benchvendor.example>",
        "Updated Hotlist - Available C2C consultants",
        "Hi, please find our hotlist of available consultants. Java, .NET, Python. "
        "Rate: $60/hr C2C. Reach out with requirements.",
    ),
    mail(
        "Ravi Kumar <ravi@benchvendor.example>",
        "Bench sales: Java consultants",
        "Name | Skill | Location | Visa | Rate\n"
        "Arjun | Java Developer | Dallas, TX | H1B | $55/hr\n"
        "Role: Java Developer | Location: Dallas, TX | Rate: $55/hr C2C",
    ),
    mail(
        "Sales <sales@consultpro.example>",
        "Data Engineers ready for your projects",
        "Our consultants are available immediately.\nRole: Data Engineer | Location: Open to "
        "relocate | Rate: $55/hr C2C | Duration: any",
    ),
    mail(
        "Sales <sales@consultpro.example>",
        "Hot list of our consultants",
        "Job Title: Python Developer\nLocation: Remote\nRate: $50/hr C2C",
    ),
    mail(
        "Meera <meera@benchvendor.example>",
        "Please find our bench profiles",
        "Position: Salesforce Developer\nLocation: Anywhere in US\nRate: $58/hr C2C",
    ),
    mail(
        "Arjun <arjun@benchvendor.example>",
        "Consultant available: Sr. Java Developer (H1B) - open for C2C",
        "Role: Sr. Java Developer\nLocation: Open\nRate: $60/hr C2C",
    ),
    mail(
        "Lina <lina@benchvendor.example>",
        "Consultants for C2C",
        "We have the following consultants on our bench:\nRole: React Developer | Location: "
        "Remote | Rate: $50/hr C2C",
    ),
    mail(
        "Sam <sam@benchvendor.example>",
        "Weekly update",
        html="<h2>HOTLIST</h2><table><tr><td>Job Title</td><td>DevOps Engineer</td></tr>"
        "<tr><td>Rate</td><td>$65/hr C2C</td></tr></table>",
    ),
]


# Board alert digests. Each builder takes (title, company, location) rows and returns html.
Row = tuple[str, str, str]


def linkedin(rows: list[Row], first_id: int = 4100000001) -> str:
    parts = []
    for n, (title, company, place) in enumerate(rows):
        link = (
            f"https://www.linkedin.com/comm/jobs/view/{first_id + n}/?trackingId=Ab%2Bc{n}"
            f"&refId=Xyz{n}&trk=eml-email_job_alert_digest_01-job_card-0-jobcard_body"
            f"&midToken=AQ{n}"
        )
        parts.append(f'<a href="{link}">{title}</a><p>{company} · {place}</p>')
        if n % 2 == 0:
            parts.append(f'<a href="{link}&lipi=2">View job</a>')
    return "<html><body>" + "".join(parts) + "<p>Unsubscribe</p></body></html>"


def indeed(rows: list[Row]) -> str:
    parts = []
    for n, (title, company, place) in enumerate(rows):
        link = f"https://www.indeed.com/rc/clk/dl?jk={n:016x}&from=ja&tk=1hs{n}&qd=abc&alid=7"
        parts.append(
            f'<table><tr><td><a href="{link}">{title}</a></td></tr><tr><td>{company}</td></tr>'
            f"<tr><td>{place}</td></tr><tr><td>Just posted</td></tr></table>"
        )
    return "<html><body>" + "".join(parts) + "</body></html>"


def dice(rows: list[Row]) -> str:
    parts = []
    for n, (title, company, place) in enumerate(rows):
        uid = f"3f2a9c1e-7b4d-4e8a-9c0f-{n:012x}"
        scheme = "http" if title.startswith("Insecure") else "https"
        link = f"{scheme}://www.dice.com/job-detail/{uid}?utm_source=jobalert&utm_medium=email"
        parts.append(f'<div><a href="{link}">{title}</a><p>{company}</p><p>{place}</p></div>')
    return "".join(parts)


def glassdoor(rows: list[Row]) -> str:
    parts = []
    for n, (title, company, place) in enumerate(rows):
        link = (
            "https://www.glassdoor.com/partner/jobListing.htm?pos=10"
            f"{n}&ao=1136043&jobListingId={1009500000001 + n}&guid=00a1&src=GD_JOB_AD"
        )
        parts.append(f'<p>{company}</p><a href="{link}">{title}</a><p>{place}</p><p>24h</p>')
    return "".join(parts)


def ziprecruiter(rows: list[Row]) -> str:
    parts = []
    for n, (title, company, place) in enumerate(rows):
        inner = (
            f"https%3A%2F%2Fwww.ziprecruiter.com%2Fc%2F{company.replace(' ', '-')}%2FJob%2F"
            f"{title.replace(' ', '-')}%2F-in-{place.replace(' ', '')}%3Fjid%3D{n:016x}"
            "%26utm_campaign%3Djobalert%26tsid%3D99"
        )
        link = f"https://click.ziprecruiter.com/ekm/abc{n}?url={inner}"
        parts.append(f'<a href="{link}">{title}</a><p>{company}</p><p>{place}</p>')
    return "".join(parts)


def wellfound(rows: list[Row]) -> str:
    return "".join(
        f'<a href="https://wellfound.com/jobs/{3051234 + n}-role?utm_source=alert">{t}</a>'
        f"<p>{c}</p><p>{p}</p>"
        for n, (t, c, p) in enumerate(rows)
    )


def hiringcafe(rows: list[Row]) -> str:
    return "".join(
        f'<a href="https://hiring.cafe/viewjob/k3x9q2m7p{n}?ref=email">{t}</a><p>{c}</p><p>{p}</p>'
        for n, (t, c, p) in enumerate(rows)
    )


# The tracker host and its "u" parameter are made up; real Monster mail may wrap links differently.
MONSTER_PAY = ("$60 - $70 Per Hour", "$95,000 - $120,000 Per Year")


def monster_link(n: int, title: str, place: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", f"{title} {place}".lower()).strip("-")
    return f"https://www.monster.com/job-openings/{slug}--5c1e7a20-9b3d-4f6a-8e2c-{n:012x}"


def monster(rows: list[Row]) -> str:
    """Even rows state pay, between company and place; odd rows go through a click tracker."""
    parts = ["<p>Your Monster job alert: new jobs that match Python Developer</p>"]
    for n, (title, company, place) in enumerate(rows):
        link = monster_link(n, title, place) + f"?mstr_dist=true&utm_source=jobalert&tk=ja{n}"
        if n % 2:
            link = f"https://click.monster.com/c?u={quote(link, safe='')}&s=ja{n}"
        pay = f"<tr><td>{MONSTER_PAY[n // 2 % 2]}</td></tr>" if n % 2 == 0 else ""
        parts.append(
            f'<table><tr><td><a href="{link}">{title}</a></td></tr><tr><td>{company}</td></tr>'
            f"{pay}<tr><td>{place}</td></tr><tr><td>Posted 2 days ago</td></tr>"
            f'<tr><td><a href="{link}">Apply now</a></td></tr></table>'
        )
    parts.append('<a href="https://www.monster.com/jobs/search?q=python&utm_source=ja">See all</a>')
    return "<html><body>" + "".join(parts) + "<p>Unsubscribe</p></body></html>"


def monster_text(rows: list[Row]) -> str:
    return "\n\n".join(
        f"{title}\n{company}\n{place}\n{monster_link(n, title, place)}"
        for n, (title, company, place) in enumerate(rows)
    )


TITLES = [
    "Backend Engineer (Python)",
    "Senior Software Engineer, Platform",
    "Python Developer",
    "Data Engineer",
    "Staff Machine Learning Engineer",
    "Junior QA Analyst",
    "Site Reliability Engineer",
    "Full Stack Developer",
    "Cloud Architect",
    "DevOps Engineer",
]
COMPANIES = ["Northwind Analytics", "Bluestem Health", "Prairie Fintech", "Cottonwood Data"]
PLACES = ["Kansas City, MO (Remote)", "Overland Park, KS", "Remote", "Austin, TX"]


def rows(count: int) -> list[Row]:
    return [
        (TITLES[n % len(TITLES)], COMPANIES[n % len(COMPANIES)], PLACES[n % len(PLACES)])
        for n in range(count)
    ]


ALERTS: list[tuple[str, Message, int]] = [
    (
        "linkedin",
        mail("LinkedIn <jobalerts-noreply@linkedin.com>", "3 new jobs", html=linkedin(rows(3))),
        3,
    ),
    (
        "linkedin",
        mail(
            "LinkedIn Job Alerts <jobs-listings@linkedin.com>", "20 jobs", html=linkedin(rows(20))
        ),
        20,
    ),
    ("indeed", mail("Indeed <alert@indeed.com>", "Python Developer jobs", html=indeed(rows(5))), 5),
    ("indeed", mail("Indeed <donotreply@match.indeed.com>", "1 new job", html=indeed(rows(1))), 1),
    ("dice", mail("Dice <jobalerts@connect.dice.com>", "Dice jobs", html=dice(rows(4))), 4),
    (
        "glassdoor",
        mail("Glassdoor Jobs <noreply@glassdoor.com>", "Jobs", html=glassdoor(rows(3))),
        3,
    ),
    (
        "ziprecruiter",
        mail("ZipRecruiter <alerts@ziprecruiter.com>", "Jobs", html=ziprecruiter(rows(6))),
        6,
    ),
    (
        "wellfound",
        mail("Wellfound <talent@wellfound.com>", "New startup jobs", html=wellfound(rows(2))),
        2,
    ),
    (
        "hiringcafe",
        mail("HiringCafe <alerts@mail.hiring.cafe>", "Jobs", html=hiringcafe(rows(12))),
        12,
    ),
    (
        "monster",
        mail(
            "Monster <jobalerts@monster.com>",
            "1 new job for Python Developer",
            monster_text(rows(1)),
            monster(rows(1)),
        ),
        1,
    ),
    (
        "monster",
        mail(
            "Monster Job Alerts <alerts@email.monster.com>",
            "8 new jobs for Python Developer",
            monster_text(rows(8)),
            monster(rows(8)),
        ),
        8,
    ),
]


# Monster mail that must not become jobs: its own newsletter, and look-alike senders.
MONSTER_NOT_ALERTS = [
    mail(
        "Monster <newsletter@monster.com>",
        "5 resume tips for 2027",
        "Role: Java Developer | Rate: $60/hr C2C",
        '<p>Make your resume stand out.</p><a href="https://www.monster.com/career-advice/article/'
        'resume-tips?utm_source=nl">Resume tips</a><p>Example Bank</p><p>Austin, TX</p>'
        '<a href="https://www.monster.com/salary/q-software-engineer">Software Engineer</a>'
        "<p>Example Bank</p><p>$95,000 - $120,000 Per Year</p>"
        '<a href="https://www.monster.com/company/example-bank">Example Bank</a><p>Remote</p>',
    ),
    mail("Monster <alerts@monster-jobs.example>", "8 new jobs", html=monster(rows(8))),
    mail("Monster <alerts@monster.com.mail-example.net>", "8 new jobs", html=monster(rows(8))),
    mail("Monster <alerts@notmonster.com>", "8 new jobs", html=monster(rows(8))),
]
