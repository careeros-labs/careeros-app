"""Known miss patterns of the mail sorter, in fresh made-up mail (not the blind set's mail):
plain or non-native rejections, vendor rejections, short offers, receipts that list future steps
and a vendor's "I submitted your profile" note."""

import pytest

from careeros_api.mailrules import Message, classify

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
    (
        "submit needs papers",
        "Details for submission",
        "To submit your profile to the client please share your visa copy and the last 4 of"
        " your SSN.",
        "document_request",
    ),
]


@pytest.mark.parametrize(
    ("subject", "text", "want"),
    [case[1:] for case in PATTERNS + NEAR_MISSES],
    ids=[case[0] for case in PATTERNS + NEAR_MISSES],
)
def test_e2_known_miss_patterns_get_the_right_category(subject: str, text: str, want: str) -> None:
    m = Message(sender="Kiran <kiran@peakvendor.example>", subject=subject, text=text)
    assert classify(m).category == want, classify(m)
