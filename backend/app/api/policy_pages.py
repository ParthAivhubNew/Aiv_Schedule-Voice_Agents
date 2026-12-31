"""The public privacy, terms and data deletion pages. App reviewers and customers read them, so every line must match what the product does."""
from __future__ import annotations

import html
import logging

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from app.config import settings
from app.core.tenancy import system_scope
from app.database import AsyncSessionLocal
from app.services.optouts import load_notice

logger = logging.getLogger("policy_pages")
router = APIRouter(tags=["Legal"])

COMPANY = "AIVHUB LTD"
SUPPORT = "support@aivhub.com"
UPDATED = "28 December 2026"
MAIL = f'<a href="mailto:{SUPPORT}">{SUPPORT}</a>'

_PAGE = """<!doctype html>
<html lang="en-GB"><head><title>{title} - Outreach by Aivhub</title><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{{font-family:system-ui,-apple-system,"Segoe UI",Roboto,Arial,sans-serif;max-width:760px;margin:40px auto;line-height:1.6;padding:0 20px;color:#1b1d24}}
h1{{font-size:28px;margin-bottom:4px}}h2{{font-size:19px;margin-top:30px}}li{{margin:6px 0}}.note{{color:#5b6472;font-size:14px}}</style></head>
<body>{body}
<p class="note" style="margin-top:36px"><a href="/privacy">Privacy</a> · <a href="/terms">Terms</a> · <a href="/data-deletion">Data deletion</a></p>
</body></html>"""


def _page(title: str, body: str) -> HTMLResponse:
    return HTMLResponse(_PAGE.format(title=title, body=f'<h1>{title}</h1><p class="note">Last updated: {UPDATED}</p>{body}'))


async def _company_details() -> str:
    """The postal address and ICO number staff saved in the owner portal; nothing when they are not filled in."""
    try:
        with system_scope():
            async with AsyncSessionLocal() as db:
                notice = await load_notice(db)
    except Exception as err:
        logger.warning(f"[policy] company details not read: {err}")
        return ""
    out = f"<p>Address: {html.escape(notice['address'])}</p>" if notice["address"] else ""
    if notice["ico_number"]:
        out += f"<p>Registered with the Information Commissioner's Office, number {html.escape(notice['ico_number'])}.</p>"
    return out


@router.get("/privacy", response_class=HTMLResponse)
@router.get("/privacy-policy", response_class=HTMLResponse)
async def privacy() -> HTMLResponse:
    notice_url = f"{settings.API_PREFIX}/legal/business-data"
    return _page("Privacy Policy", f"""
<p>Outreach by Aivhub ("Outreach") is a service run by <b>{COMPANY}</b> ("we", "us"). Businesses use it to find customers, make calls, send emails and messages, and publish social media posts. This page explains what personal data we handle and why.</p>
{await _company_details()}
<p>Contact us about privacy at {MAIL}.</p>

<h2>Our role</h2>
<p>We are responsible for the data about our own users, such as their account details. For the contacts, messages, calls and posts a business handles in Outreach, that business decides how the data is used and we process it on its behalf.</p>

<h2>What we collect</h2>
<ul>
<li><b>Account details:</b> your name, email address, company, sign-in and security records, and billing records.</li>
<li><b>What you put in or create:</b> contacts, lists, emails, posts, pictures, files, call scripts and messages to the assistant.</li>
<li><b>Calls and messages:</b> phone numbers, call records, and recordings and transcripts where recording is used.</li>
<li><b>Accounts you connect:</b> what the social, WhatsApp, email and calendar accounts you connect share with us, as described below.</li>
</ul>

<h2>Social accounts you connect</h2>
<p>You can connect Facebook Pages, Instagram business accounts, Threads, LinkedIn, X, Reddit and Telegram channels. Each network shows you what you are agreeing to before you connect. We never see your password for that network. We receive and use:</p>
<ul>
<li><b>Account information:</b> the name, picture and ID of the profile, Page or channel, and on some networks your email address, so you can choose the right one and see what is connected.</li>
<li><b>An access token:</b> a key from the network that lets us act for you. We store it encrypted and use it only for the features you use.</li>
<li><b>Your posts:</b> we publish the posts, pictures, videos and first comments that you wrote or approved in Outreach.</li>
<li><b>Results:</b> figures such as reach, views, likes, comments and clicks on those posts, and follower numbers, shown in your reports.</li>
<li><b>Comments and replies:</b> where the network allows it, the public comments on your posts, with the commenter's name or username. They are shown to you, and on networks other than Facebook and Instagram you can choose to save a commenter as a contact in your own Outreach account.</li>
</ul>
<p>We do not post anything you have not approved, or set up to be approved automatically. We do not sell data from these networks or use it for advertising.</p>

<h2 id="extension">The Outreach browser extension</h2>
<p>The extension shows you who is behind the page you have open, so you can save them to Outreach and follow up. It reads nothing until you agree in its side panel. After that, it reads these details from pages you open yourself:</p>
<ul>
<li><b>Company websites:</b> the site's address, page title and main heading, the company's name and registered number, and any text you select.</li>
<li><b>LinkedIn:</b> on profile, search and staff pages, people's names, headlines, job titles, companies, locations and profile addresses. On company pages, the company's details. The About text, work history and education on a profile are shown in the panel and are not sent to us.</li>
<li><b>Gmail:</b> the name and email address of the person who sent the email you have open, and its subject. We do not read the message, and the subject is not sent to us.</li>
<li><b>Google Calendar:</b> the title and time of the meeting you have open, and its guests' names and email addresses.</li>
<li><b>Your CRM:</b> the name, email address and website on the contact or company record you have open.</li>
</ul>
<p>The details are read in your browser and sent to us while the side panel is open, to find the matching company or person. The extension also keeps your settings and sign-in in your browser. If you have desktop notices on, it checks once a minute for replies to your emails and visits to your site from them.</p>
<p><b>LinkedIn details are shared between our customers.</b> We keep people's names, headlines, job titles, companies, locations and profile addresses in one database that all Outreach customers can use, so a person is recognised when another customer opens their profile. We delete a profile that no customer has opened for two years. Anyone can ask to be removed: see <a href="{notice_url}">how we use business contact details</a>.</p>
<p>You can turn off Gmail, Calendar and CRM reading, or leave out any site, in the extension's settings. "Stop reading pages" there withdraws your agreement, and removing the extension stops it completely.</p>
<h3>Limited use</h3>
<p>Our use of information received from the extension follows the <a href="https://developer.chrome.com/docs/webstore/program-policies/user-data-faq">Chrome Web Store User Data Policy</a>, including the Limited Use requirements:</p>
<ul>
<li>We use it only to provide and improve the features described above.</li>
<li>We pass it on only as described above, to suppliers who need it to run those features, to keep the service secure, or where the law requires it.</li>
<li>We never use it for advertising, or to judge anyone's creditworthiness, and we never pass it to advertisers or data brokers.</li>
<li>Our staff read it only with your agreement, to keep the service secure or investigate abuse, or where the law requires it.</li>
</ul>

<h2>WhatsApp</h2>
<p>If you turn on WhatsApp for your number, we handle your WhatsApp business account and phone number details, the phone numbers and names of the people you message, the messages themselves, and message templates. We use them to send, receive and show your conversations.</p>

<h2>How we use data, and our legal basis</h2>
<ul>
<li>To provide the service you signed up for, including support and billing (our contract with you).</li>
<li>To keep the service secure, fix problems and improve it (our legitimate interests).</li>
<li>To meet legal duties, such as keeping tax records (legal obligation).</li>
<li>Where we ask for your consent, you can withdraw it at any time.</li>
</ul>

<h2>Artificial intelligence</h2>
<p>Outreach uses AI services to write and check text, make pictures, hold phone conversations and answer questions in the assistant. When you use these features, we send the AI service what it needs for the task. For example, if you ask how your posts did, that can include the text and results of your posts.</p>

<h2>Who we share data with</h2>
<p>We do not sell personal data. We share it only with:</p>
<ul>
<li>suppliers that work for us: hosting, AI services, phone and messaging networks, email delivery, business data and payment companies;</li>
<li>the networks and accounts you connect, when you publish or send something through them;</li>
<li>people in your own organisation, and software partners you have allowed to access your account;</li>
<li>public authorities, where the law requires it.</li>
</ul>
<p>Write to {MAIL} for the current list of suppliers. Some are outside the UK. When personal data goes to them, we use the safeguards that UK data protection law requires.</p>

<h2>How long we keep it</h2>
<ul>
<li>Access tokens: until you disconnect the account.</li>
<li>Your posts, results, contacts and messages: while your organisation has an account, unless you delete them sooner or ask us to.</li>
<li>Billing and legal records: as long as the law requires.</li>
</ul>
<p>See <a href="/data-deletion">how to delete your data</a>.</p>

<h2>Your rights</h2>
<p>You can ask for a copy of your data, ask us to correct or delete it, object to or limit how we use it, or ask for it in a form you can take elsewhere. Write to {MAIL} and we will reply within one month. You can also complain to the Information Commissioner's Office at <a href="https://ico.org.uk">ico.org.uk</a>.</p>

<h2>If a business found your details through Outreach</h2>
<p>Read <a href="{notice_url}">how we use business contact details</a>, which explains where they come from and how to opt out.</p>

<h2>Changes</h2>
<p>If we change this policy we will update this page and its date.</p>""")


@router.get("/terms", response_class=HTMLResponse)
@router.get("/terms-of-service", response_class=HTMLResponse)
async def terms() -> HTMLResponse:
    return _page("Terms of Service", f"""
<p>These terms are between you and <b>{COMPANY}</b> ("we", "us"), which runs Outreach by Aivhub ("Outreach"). By creating an account or using Outreach you agree to them. If you use it for a company, you confirm that you may agree for that company.</p>
{await _company_details()}

<h2>The service</h2>
<p>Outreach helps businesses find customers, make calls, send emails and messages, and plan and publish social media posts. Features change over time, and some depend on other companies' services.</p>

<h2>Your account</h2>
<p>Give correct details, keep your sign-in safe and tell us if you think someone else has used it. You are responsible for what people in your organisation do with your account.</p>

<h2>Your content</h2>
<p>You keep ownership of what you put into Outreach. You allow us to store, process and send it as needed to run the service. You must have the right to use the text, pictures and contact details you add.</p>

<h2>Accounts you connect</h2>
<p>You can connect Facebook, Instagram, Threads, LinkedIn, X, Reddit, Telegram and WhatsApp, as well as email and calendar accounts. Connect only accounts you are allowed to manage. You must also follow each network's own rules, including the Meta terms and policies for Facebook, Instagram, Threads and WhatsApp. A network can limit or remove access at any time, and we do not control that.</p>

<h2>AI features</h2>
<p>AI can make mistakes. Check posts, emails, pictures and answers before you use them. You are responsible for what you approve and send.</p>

<h2>Fair use</h2>
<p>You must not use Outreach to:</p>
<ul>
<li>send spam, or contact people who have opted out or whom the law does not let you contact;</li>
<li>break privacy, marketing, call recording or other laws;</li>
<li>mislead people, pretend to be someone else, or publish harmful or illegal content;</li>
<li>break into, overload or copy the service.</li>
</ul>

<h2>Paying</h2>
<p>Some features need a paid plan or credits. Prices are shown before you buy.</p>

<h2>Stopping</h2>
<p>You can stop using Outreach at any time and ask us to close your account at {MAIL}. We may suspend an account that breaks these terms, puts others at risk or is not paid for. See <a href="/data-deletion">how to delete your data</a>.</p>

<h2>Privacy</h2>
<p>Our <a href="/privacy">Privacy Policy</a> explains how we handle personal data.</p>

<h2>Changes and contact</h2>
<p>If we change these terms we will update this page and its date. Questions: {MAIL}.</p>""")


@router.get("/data-deletion", response_class=HTMLResponse)
async def data_deletion() -> HTMLResponse:
    return _page("How to delete your data", f"""
<p>This page is for people who use Outreach by Aivhub, a service run by <b>{COMPANY}</b>.</p>

<h2>Disconnect one social account</h2>
<p>This works for Facebook, Instagram, Threads, LinkedIn, X, Reddit and Telegram.</p>
<ol>
<li>Sign in to Outreach and open <b>Social</b>, then <b>Social accounts</b>.</li>
<li>Press <b>Disconnect</b> next to the account.</li>
</ol>
<p>The connection and its access token are deleted straight away, and Outreach can no longer post to that account. Posts you made in Outreach, their results and saved comments stay in your Outreach account until you ask us to delete them. Posts already published stay on the network until you delete them there.</p>

<h2>Remove Outreach from the network's side</h2>
<ul>
<li><b>Facebook and Instagram:</b> in Facebook, open Settings, then <b>Business Integrations</b>, and remove Outreach by Aivhub. This stops our access. Also disconnect the account in Outreach, or write to us, to delete what we stored.</li>
<li><b>Threads:</b> in Threads, open Settings, then <b>Account</b>, then <b>Website permissions</b>, and remove Outreach. Threads tells us, and we delete the access token.</li>
<li><b>Other networks:</b> remove Outreach from the connected apps in that network's settings.</li>
</ul>

<h2>WhatsApp</h2>
<p>To turn WhatsApp off for your number and delete its conversations, write to {MAIL} with the phone number.</p>

<h2>Delete everything</h2>
<p>Write to {MAIL} from the email address you sign in with. Tell us your organisation's name and whether you want one connected account's data or your whole Outreach account deleted. We will check that the request is yours, delete the data within 30 days and confirm by email. We keep only what the law requires, such as billing records.</p>

<h2>If you do not use Outreach</h2>
<p>If a business found or contacted you through Outreach, use the <a href="{settings.API_PREFIX}/legal/opt-out">opt-out form</a> to have your details removed.</p>""")
