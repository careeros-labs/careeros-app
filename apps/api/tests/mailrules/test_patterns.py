"""Known miss patterns of the mail sorter, in fresh made-up mail (not the blind set's mail):
plain or non-native rejections, vendor rejections, short offers, receipts that list future steps,
a vendor's "I submitted your profile" note, vendor ads written in the body, one-time codes
and follow-ups (a status with no new step, or the person's own "following up on my application")."""

import time

import pytest

from careeros_api.mail import signals
from careeros_api.mailrules import Message, classify, hide_codes, may_draft, worth_reading

PATTERNS = [
    # Rejections in non-native English: a "next round" mention is not an interview.
    (
        "not shortlisted",
        "Status of your profile",
        "Dear Candidate, sorry to inform that you are not shortlisted for the next round."
        " We wish you all the best.",
        "rejection",
    ),
    (
        "not considered further",
        "Application update - Data Engineer",
        "Hello Ravi, after review your profile is not considered for further process."
        " Thanks for your interest.",
        "rejection",
    ),
    (
        "candidature",
        "Regarding your candidature",
        "Dear Ms. Iyer, we will not proceed with your candidature for the QA Lead post.",
        "rejection",
    ),
    (
        "not been shortlisted",
        "Interview process update",
        "Kindly note that you have not been shortlisted for the next round of interview.",
        "rejection",
    ),
    (
        "profile not moved further",
        "Feedback - Java Developer",
        "Hi, the panel reviewed the technical round. Your profile will not be taken further."
        " Regards, HR",
        "rejection",
    ),
    # A staffing vendor passes on the client's no.
    (
        "client rejected after interview",
        "Update - Sr Java Developer",
        "Hi Arjun, the client rejected the profile after the client interview. I will look"
        " for other roles for you.",
        "rejection",
    ),
    (
        "end client went with another consultant",
        "Re: Python Developer - Phoenix AZ",
        "Hello Meera, sadly the end client went with another consultant for this position.",
        "rejection",
    ),
    (
        "client feedback not a fit",
        "Client feedback",
        "Hi Sam, client feedback: not a fit, they need more Kafka and Spark streaming.",
        "rejection",
    ),
    (
        "profile rejected by client",
        "Status - .NET Developer",
        "Hi, unfortunately your profile got rejected by the client. Rate was $60/hr C2C.",
        "rejection",
    ),
    # The offer went to someone else: a rejection, even with a future opening.
    (
        "offer to another candidate",
        "Your application for Analytics Engineer",
        "Thank you for interviewing with us. We decided to extend the offer to another"
        " candidate. We would like to keep you in mind for a future opening.",
        "rejection",
    ),
    (
        "offer to a candidate with more experience",
        "Platform Engineer - update",
        "After much thought the team decided to extend the offer to a candidate with more"
        " Kubernetes experience. Are you open to hearing about future roles?",
        "rejection",
    ),
    (
        "decided not to extend an offer",
        "Final round outcome",
        "Thanks for the final round. The team has decided not to extend an offer at this time.",
        "rejection",
    ),
    # Staffing vendor ads written in the body: a role, two job terms and an ask.
    (
        "ad on W2 with my client",
        "Java Developer opportunity",
        "Hi, my client is hiring a Java developer in Dallas. Rate $70/hr W2, 12 months."
        " Interested? Send your resume.",
        "vendor_requirement",
    ),
    (
        "short ad on 1099",
        "Need Python Developer",
        "Hi, Need Python Developer for 6 months contract, remote. Pay $60-65/hr on 1099."
        " Kindly share your resume asap.",
        "vendor_requirement",
    ),
    (
        "ad without a rate or tax term",
        "QA Analyst - quick question",
        "Hi Meera, my client is looking for a QA Analyst in Phoenix, AZ. 9 months contract."
        " Interested?",
        "vendor_requirement",
    ),
    (
        "very short ad",
        "Opening",
        "Hi, Scrum Master needed. W2, $58/hr, 12 months, Remote. Interested?",
        "vendor_requirement",
    ),
    (
        "non-native ad asks for rate confirmation",
        "Urgent need",
        "Greetings of the day! We are having urgent need for Oracle DBA at Columbus, OH onsite."
        " It is 6+ months project on W2. Kindly revert with updated resume and rate"
        " confirmation.",
        "vendor_requirement",
    ),
    (
        "ad on W2 with a place",
        "Role for you",
        "Hi Arjun, I have a Business Analyst role on W2 at $55 per hour, onsite in Plano, TX."
        " Interested? Please share your resume.",
        "vendor_requirement",
    ),
    (
        "ad with a rate range on 1099",
        "Salesforce Admin",
        "Hello Lina, Salesforce Admin, long term contract, hybrid in Atlanta, GA, $60-65/hr on"
        " 1099. Send me your updated resume if interested.",
        "vendor_requirement",
    ),
    (
        "ad with an end client",
        "Data Engineer position",
        "Hello Ravi, we have a Data Engineer position with our end client in Charlotte, NC"
        " (hybrid). $65 per hour on W2, long term. Please send your updated resume.",
        "vendor_requirement",
    ),
    # Short or plain offers.
    (
        "we want you",
        "Great news!",
        "Hi Priya, we want you. Offer coming from HR tomorrow, $150k base plus bonus.",
        "offer",
    ),
    (
        "client selected you",
        "Selected!",
        "Hi Ravi, the client selected you — $64/hr W2, 6 months. Reply 'I accept' and I"
        " will start the paperwork.",
        "offer",
    ),
    (
        "they're offering",
        "Re: Data Engineer - Denver",
        "Good news Meera, they're offering $88/hr on 1099 for 9 months. Let me know today.",
        "offer",
    ),
    (
        "client is offering you",
        "Good news",
        "Hello Arjun, the client is offering you $72/hr C2C for 12 months, start Monday."
        " Shall I confirm?",
        "offer",
    ),
    # Receipts that only list future steps: nothing is scheduled yet.
    (
        "receipt with what to expect",
        "We received your application",
        "Thank you for applying to Northwind Labs. Here's what to expect:\n1. Our team reviews"
        " your application\n2. If selected: recruiter call\n3. Technical interview\n4. Final"
        " interview with the hiring manager",
        "confirmation",
    ),
    (
        "receipt with our process",
        "Application received - Backend Engineer",
        "Hi Lina, your application has been received. Our process: a phone screen, then a"
        " coding interview, then an onsite interview. We usually reply within two weeks.",
        "confirmation",
    ),
    # A vendor says it submitted the profile to the client.
    (
        "submitted to the client",
        "Java Developer - Example Bank",
        "Hi Sam, I have submitted your profile to the client (Example Bank) at $68/hr C2C."
        " Will update you once I hear back.",
        "confirmation",
    ),
    (
        "profile submitted to end client",
        "Submission done",
        "Hello Meera, your profile has been submitted to the end client for the Data Analyst"
        " role, rate $55/hr W2. I will keep you posted.",
        "confirmation",
    ),
]

# Mail close to the patterns above that must keep its category.
NEAR_MISSES = [
    (
        "shortlisted for the next round",
        "Good news",
        "You are shortlisted for the next round. Please share your availability for Thursday.",
        "interview",
    ),
    (
        "receipt then invite",
        "Thanks for applying",
        "Thank you for applying. We would like to invite you to a phone screen; please pick"
        " a time on the link below.",
        "interview",
    ),
    (
        "client selected you for an interview",
        "Re: Java Developer",
        "Good news, the client selected you for the client interview on Tuesday at 11 am.",
        "interview",
    ),
    (
        "receipt with a set interview",
        "Thanks for applying",
        "Thank you for applying. Our process is short: your phone interview is set for"
        " Monday at 10 am.",
        "interview",
    ),
    (
        "vendor ad says they're offering",
        "Java Developer - Dallas, TX",
        "Hi, my client is hiring a Java developer in Dallas. They're offering $70/hr C2C for"
        " 12 months. Interested? Send your resume.",
        "vendor_requirement",
    ),
    (
        "vendor ad asks if interested",
        "Re: Data Engineer",
        "Good news, they're offering $72/hr on W2 for 6 months for this Data Engineer role."
        " Interested?",
        "recruiter_outreach",
    ),
    (
        "client selected you for a test",
        "Next step",
        "Hi Ravi, the client selected you for the next step: a 60-minute coding test on"
        " HackerRank.",
        "assessment",
    ),
    (
        "reply I accept to a time",
        "Technical interview",
        "We have a slot on Tuesday at 2 pm for your technical interview. Reply 'I accept' to"
        " confirm the time.",
        "interview",
    ),
    (
        "we want you to know",
        "Thanks for applying",
        "We want you to know we received your application for the Data Engineer role.",
        "confirmation",
    ),
    (
        "requirement with a rate",
        "Java Developer - Austin, TX",
        "We have a contract role. Rate: $65/hr C2C, 12 months. Are you open to it?",
        "vendor_requirement",
    ),
    # Vendor-ad words in mail that is not an ad.
    (
        "hotlist with rates",
        "Available consultants",
        "Hi, our bench consultants are ready: Java Developer, $70/hr W2, Dallas, TX, 12 months."
        " Interested? Send your requirements.",
        "hotlist",
    ),
    (
        "offer with a rate on 1099",
        "Great news!",
        "Great news! The client is offering you the role at $88/hr on 1099 for 9 months."
        " Please confirm today.",
        "offer",
    ),
    (
        "receipt with a rate on W2",
        "Java Developer - submitted",
        "Hi Sam, I have submitted your profile to the client at $68/hr W2 for the Java"
        " Developer role, 12 months, remote. Send your updated resume for more roles.",
        "confirmation",
    ),
    (
        "interview with a rate",
        "Java Developer - next step",
        "Hi Ravi, the client wants to schedule a technical interview for the Java Developer"
        " role ($70/hr W2, 12 months, Dallas, TX). Interested? Share your availability.",
        "interview",
    ),
    (
        "job alert newsletter",
        "New jobs for you",
        "Are you open to new roles? Java Developer - Dallas, TX - $70/hr W2 - 12 months"
        " contract. Send your updated resume. Unsubscribe from this weekly digest.",
        "recruiter_outreach",
    ),
    (
        "submit needs papers",
        "Details for submission",
        "To submit your profile to the client please share your visa copy and the last 4 of"
        " your SSN.",
        "document_request",
    ),
]


# A mail whose main content is a one-time code or a sign-in / verify link.
CODES = [
    (
        "sign-in code",
        "Your sign-in code",
        "Hi Priya, your sign-in code for the Example Bank careers site is 48213. It expires in"
        " 10 minutes.",
        "otp",
    ),
    (
        "verification code is",
        "Verify it's you",
        "Your verification code is 482913. Enter it to continue.",
        "otp",
    ),
    (
        "code to continue the application",
        "Finish your application to Northwind",
        "Use this code to continue your application: 731044. Do not share it with anyone.",
        "otp",
    ),
    (
        "verify email for a new candidate account",
        "Confirm your email",
        "Welcome Sam! Click the link below to verify your email address and finish creating"
        " your candidate account.",
        "otp",
    ),
    (
        "one-time sign-in link",
        "Your sign-in link",
        "Hi Lina, here is your one-time sign-in link for the Juniper careers portal. It works"
        " once and expires in 15 minutes.",
        "otp",
    ),
    (
        "otp in the subject",
        "OTP: 5521",
        "Valid for 5 minutes.",
        "otp",
    ),
    (
        "number before the words",
        "Applyfast",
        "551902 is your Applyfast code.",
        "otp",
    ),
]
# Numbers and codes in mail that is about something else.
CODE_NEAR_MISSES = [
    (
        "interview with a meeting passcode",
        "Interview invitation - Data Engineer",
        "Hi Ravi, we would like to invite you to a video interview on Tuesday at 10 AM."
        " Zoom: https://zoom.example/j/812 Meeting ID: 812 3345 9012. Passcode: 1234.",
        "interview",
    ),
    (
        "receipt with an application id",
        "Thank you for applying",
        "Thank you for applying to Example Bank. Your application ID is 482913. Our team will"
        " review your profile.",
        "confirmation",
    ),
    (
        "vendor ad with a job id",
        "Java Developer needed",
        "Hi, my client needs a Java Developer in Dallas, TX. Job ID: 77812. $70/hr C2C,"
        " 12 months. Interested? Send your resume.",
        "vendor_requirement",
    ),
    (
        "assessment with an access code",
        "Next step: assessment",
        "Please complete the online assessment by Friday. Use access code 4417 to start.",
        "assessment",
    ),
    (
        "offer letter behind an access code",
        "Your offer",
        "We are pleased to extend an offer for the QA Lead role. The offer letter is in"
        " DocuSign; your access code is 7720.",
        "offer",
    ),
    (
        "rejection that points to the account",
        "Your application",
        "We will not move forward with your application. You can sign in to your candidate"
        " account to see other roles.",
        "rejection",
    ),
]
# Chasing or giving a status with no new step: the person's own note, or a recruiter's.
FOLLOW_UPS = [
    (
        "own follow-up on an application",
        "Following up on my application - Data Engineer",
        "Hi Dana, I am following up on my application for the Data Engineer role I submitted"
        " on March 3. I am still very interested. Best, Ravi",
        "follow_up",
    ),
    (
        "own follow-up after an interview",
        "QA Lead",
        "Hi Mark, I wanted to follow up on my interview last Tuesday for the QA Lead position."
        " Is there any update on the decision? Thanks, Meera",
        "follow_up",
    ),
    (
        "no update yet from the client",
        "Re: Java Developer submission",
        "Hi Arjun, no update yet from the client on your submission. I will update you by Friday.",
        "follow_up",
    ),
    (
        "still waiting on feedback",
        "Status",
        "Hi Sam, still waiting on feedback from the hiring manager. Will keep you posted.",
        "follow_up",
    ),
    (
        "any update",
        "Any update?",
        "Hi Kiran, any update on the Java role? Thanks, Lina",
        "follow_up",
    ),
    (
        "just checking in",
        "Platform Engineer",
        "Hi Priya, just checking in on the Platform Engineer role. The team is still reviewing"
        " candidates and we expect news next week.",
        "follow_up",
    ),
]
FOLLOW_UP_NEAR_MISSES = [
    (
        "follow-up that is a rejection",
        "Following up",
        "Hi Ravi, following up on your interview: the team decided to move forward with other"
        " candidates.",
        "rejection",
    ),
    (
        "follow-up that schedules an interview",
        "Following up",
        "Following up on our chat: the client wants to schedule a technical interview. Please"
        " share your availability for Thursday.",
        "interview",
    ),
    (
        "first outreach that promises a follow-up",
        "Data Analyst at Example Bank",
        "Hi Meera, I came across your profile and I am hiring for a Data Analyst role. I will"
        " follow up next week if I do not hear back.",
        "recruiter_outreach",
    ),
    (
        "follow-up that asks for a call",
        "Checking in",
        "Just checking in: do you have time for a quick call tomorrow about the role?",
        "interview",
    ),
    (
        "follow-up that makes an offer",
        "Following up on our call",
        "Following up on our call: we are pleased to extend an offer for the role.",
        "offer",
    ),
    (
        "first contact that will be in touch",
        "Java Developer",
        "Hi, I came across your profile for a Java Developer role. I will be in touch.",
        "recruiter_outreach",
    ),
    (
        "checking in about new roles",
        "Senior Java role",
        "Hi Ravi, checking in to see if you are open to new opportunities. I have a Senior Java"
        " role in Austin.",
        "recruiter_outreach",
    ),
    (
        "follow-up on a call with a time",
        "Following up",
        "Following up on the call tomorrow at 3 PM about the Data Engineer role. Talk soon.",
        "interview",
    ),
    (
        "no update on the req",
        "Status",
        "No update yet on the Data Engineer req. Will keep you posted.",
        "follow_up",
    ),
    (
        "receipt that promises news",
        "Application received",
        "Thank you for applying. We will be in touch if your profile matches the role.",
        "confirmation",
    ),
]

ALL = PATTERNS + NEAR_MISSES + CODES + CODE_NEAR_MISSES + FOLLOW_UPS + FOLLOW_UP_NEAR_MISSES


@pytest.mark.parametrize(
    ("subject", "text", "want"),
    [case[1:] for case in ALL],
    ids=[case[0] for case in ALL],
)
def test_e2_known_miss_patterns_get_the_right_category(subject: str, text: str, want: str) -> None:
    m = Message(sender="Kiran <kiran@peakvendor.example>", subject=subject, text=text)
    assert classify(m).category == want, classify(m)


def test_co_mail_03_a_code_mail_never_quotes_the_code() -> None:
    m = Message(sender="Careers <no-reply@ats.example>", subject="Code", text="Your code is 5523.")
    found = classify(m)
    assert found.category == "otp"
    assert found.evidence is not None
    assert "5523" not in found.evidence.quote


def test_co_mail_03_a_follow_up_needs_a_job_word() -> None:
    m = Message(
        sender="Mom <mom@family.example>", subject="Any update?", text="Any update on the house?"
    )
    assert classify(m).category == "unknown"


def test_h9_a_code_subject_alone_is_not_read_in_full() -> None:
    assert not worth_reading("Example Bank <alerts@examplebank.example>", "Your verification code")


def test_co_mail_03_codes_and_follow_ups_keep_their_product_names() -> None:
    assert signals.CATEGORY["otp"] == "otp"
    assert signals.CATEGORY["follow_up"] == "follow_up"


@pytest.mark.parametrize(
    "text",
    [
        "Hi, still waiting on the catering contract for the client lunch. Haven't heard back.",
        "Following up on the office lease offer. We will get back to you once the landlord signs.",
    ],
    ids=["catering", "office lease"],
)
def test_co_mail_03_a_status_note_outside_hiring_is_not_a_follow_up(text: str) -> None:
    m = Message(sender="Sam <sam@facilities.example>", subject="Status", text=text)
    assert classify(m).category != "follow_up"


def test_co_mail_05_a_follow_up_from_someone_else_may_get_a_draft() -> None:
    m = Message(
        sender="Kiran <kiran@peakvendor.example>",
        subject="Re: Java Developer",
        text="Hi Arjun, no update yet from the client on your submission. Any update from you?",
    )
    assert classify(m).category == "follow_up"
    assert may_draft(m)[0] is True


@pytest.mark.parametrize(
    ("text", "hidden"),
    [
        ("Your code is 482913", "Your code is [code]"),
        ("Code: 731 004.", "Code: [code]."),
        ("Your backup code AB12-CD34 works once", "Your backup code [code] works once"),
        ("Your code is ABCDEF", "Your code is [code]"),
        ("Sign-in code: X7K2P9", "Sign-in code: [code]"),
    ],
)
def test_co_mail_13_codes_are_hidden_in_any_form(text: str, hidden: str) -> None:
    assert hide_codes(text) == hidden


def test_co_mail_13_hiding_codes_keeps_work_words() -> None:
    text = "H-1B or W2 or C2C at $70/hr, I-140 done. Call at 10:30."
    assert hide_codes(text) == text


@pytest.mark.parametrize("chunk", ["a-", "1-", "a1-", "-a", "ab12 ", "1a", "Ab"])
def test_co_mail_13_hiding_codes_in_hostile_text_is_fast(chunk: str) -> None:
    text = "access code 4411 " + chunk * (50_000 // len(chunk))
    # CPU time, best of 3: a busy machine slows one run, never all three; backtracking slows all.
    best = float("inf")
    for _ in range(3):
        start = time.process_time()
        hide_codes(text)
        best = min(best, time.process_time() - start)
    assert best < 0.5
