import json
import re
import time
import os
from urllib.request import Request, urlopen
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC

URL = "https://rugby365.com/results/"
OUT = Path(__file__).with_name("data.json")
SA = ZoneInfo("Africa/Johannesburg")
EVENT_NAMES = {"try":"TRY","con":"CONVERSION","pg":"PENALTY GOAL","dg":"DROP GOAL","yc":"YELLOW CARD","rc":"RED CARD","sub":"SUBSTITUTION"}

def send_notification(title, body):
    api_key = os.environ.get("ONESIGNAL_API_KEY")
    app_id = os.environ.get("ONESIGNAL_APP_ID")

    if not api_key:
        print("ONESIGNAL ERROR: API key missing")
        return

    if not app_id:
        print("ONESIGNAL ERROR: App ID missing")
        return

    payload = {
        "app_id": app_id,
        "target_channel": "push",
        "include_subscription_ids": [
            "ef80ae9b-40f5-4d25-b9d5-11b1013dea81"
        ],
        "headings": {
            "en": title
        },
        "contents": {
            "en": body
        },
        "url": "https://hennieblue.github.io/RUGBY/"
    }

    request = Request(
        "https://api.onesignal.com/notifications",
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Authorization": f"Key {api_key}",
            "Content-Type": "application/json"
        },
        method="POST"
    )

    try:
        with urlopen(request, timeout=20) as response:
            result = response.read().decode("utf-8")
            print("ONESIGNAL RESPONSE:", result)

    except Exception as e:
        print(
            "ONESIGNAL ERROR:",
            str(e)
        )
def load_previous_data():
    # Lees die vorige gepubliseerde data van GitHub Pages.
    # Dit gee vir ons die vorige run se status, selfs wanneer
    # GitHub Actions met 'n vars checkout begin.
    previous_url = "https://hennieblue.github.io/RUGBY/data.json"

    try:
        with urlopen(previous_url, timeout=20) as response:
            data = json.loads(response.read().decode("utf-8"))

        print("PREVIOUS DATA: loaded from GitHub Pages")
        return data.get("matches", [])

    except Exception as e:
        print("PREVIOUS DATA WEB ERROR:", str(e))

    # Plaaslike data.json is 'n fallback vir handmatige/local runs.
    if not OUT.exists():
        return []

    try:
        data = json.loads(OUT.read_text(encoding="utf-8"))
        print("PREVIOUS DATA: loaded from local data.json")
        return data.get("matches", [])
    except Exception as e:
        print("PREVIOUS DATA ERROR:", str(e))
        return []
def check_finished_matches(previous_matches, current_matches):
    previous = {}

    for match in previous_matches:
        key = (
            match["home"].lower(),
            match["away"].lower()
        )
        previous[key] = match

    for match in current_matches:
        if match["status"] != "FINISHED":
            continue

        key = (
            match["home"].lower(),
            match["away"].lower()
        )

        old = previous.get(key)

        if old is None:
            continue

        if old.get("status") == "FINISHED":
            continue

        title = "FINAL"

        body = (
            f'{match["home"]} {match["score"]} '
            f'{match["away"]}'
        )

        print(
            "SENDING FINISHED:",
            body
        )

        send_notification(
            title,
            body
        )
def clean(value): return re.sub(r"\s+", " ", value or "").strip()

def first_text(parent, selector, default=""):
    found = parent.find_elements(By.CSS_SELECTOR, selector)
    return clean(found[0].text) if found else default

def make_driver():
    o = webdriver.ChromeOptions()
    for arg in ("--headless=new","--window-size=1920,1080","--disable-gpu","--no-sandbox","--disable-dev-shm-usage","--lang=en-ZA"):
        o.add_argument(arg)
    d = webdriver.Chrome(options=o)
    d.set_page_load_timeout(60)
    return d

def future_kickoff(kickoff):
    m = re.match(r"^(\d{1,2}):(\d{2})\s*(am|pm)?$", kickoff.strip(), re.I)
    if not m: return None
    hour, minute, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
    if ap == "pm" and hour != 12: hour += 12
    if ap == "am" and hour == 12: hour = 0
    now = datetime.now(SA)
    return now.replace(hour=hour, minute=minute, second=0, microsecond=0) > now

def parse_card(text):
    tm = re.search(r"\b(\d{1,2}:\d{2}\s*(?:am|pm)?)(?:\s*SAST)?\b", clean(text), re.I)
    kickoff = clean(tm.group(1)) if tm else ""
    status = "FINISHED" if re.search(r"\bFT\b", text, re.I) else "LIVE" if re.search(r"\bLIVE\b", text, re.I) else "UPCOMING"
    if status != "FINISHED" and future_kickoff(kickoff) is True: status = "UPCOMING"
    return kickoff, status

def containers(driver):
    result = []
    seen = set()

    links = driver.find_elements(
        By.CSS_SELECTOR,
        'a[href*="/live/"]'
    )

    print("LIVE LINKS FOUND:", len(links))

    for link in links:
        try:
            href = link.get_attribute("href") or ""

            # Slegs werklike wedstryd-skakels.
            match = re.search(
                r"/live/([^/?#]+)-vs-([^/?#]+)",
                href,
                re.I
            )

            if not match:
                continue

            key = href.split("?")[0].lower()

            if key in seen:
                continue

            seen.add(key)

            # Kry die naaste element wat die wedstryd se
            # inligting bevat.
            el = link

            for _ in range(12):
                el = el.find_element(
                    By.XPATH,
                    ".."
                )

                text = clean(el.text)

                if text:
                    alts = []

                    for img in el.find_elements(
                        By.CSS_SELECTOR,
                        "img[alt]"
                    ):
                        a = clean(
                            img.get_attribute("alt")
                        )

                        if (
                            a
                            and a.lower()
                            not in {
                                "image",
                                "logo",
                                "company logo",
                                "powered by onetrust"
                            }
                            and a not in alts
                        ):
                            alts.append(a)

                    # 'n Kaart met minstens twee spanname-prente
                    # is die een wat ons wil hê.
                    if len(alts) >= 2:
                        result.append(
                            (el, href, alts[:2])
                        )
                        break

            else:
                # As die spanname-prente nie beskikbaar is nie,
                # gebruik steeds die live-link.
                result.append(
                    (link, href, [])
                )

        except Exception as e:
            print(
                "CONTAINER ERROR:",
                str(e)[:150]
            )

    print(
        "MATCH CONTAINERS FOUND:",
        len(result)
    )

    return result
def read_matches(driver):
    driver.get(URL)

    WebDriverWait(driver, 30).until(
        EC.presence_of_element_located(
            (By.TAG_NAME, "body")
        )
    )

    time.sleep(3)

    driver.execute_script(
        "window.scrollTo(0,document.body.scrollHeight)"
    )

    time.sleep(2)

    driver.execute_script(
        "window.scrollTo(0,0)"
    )

    time.sleep(1)

    # Rugby365 wys die gekose wedstryddatum bo-aan die wedstrydlys,
    # byvoorbeeld: Saturday, 19 December 2026.
    page_text = clean(driver.find_element(By.TAG_NAME, "body").text)
    fixture_date = ""
    date_match = re.search(
        r"\b(?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday),?\s+"
        r"\d{1,2}\s+"
        r"(?:January|February|March|April|May|June|July|August|September|October|November|December)"
        r"\s+\d{4}\b",
        page_text,
        re.I
    )
    if date_match:
        try:
            fixture_date = datetime.strptime(
                date_match.group(0).replace(",", ""),
                "%A %d %B %Y"
            ).date().isoformat()
        except ValueError:
            fixture_date = ""

    print("FIXTURES PAGE DATE:", fixture_date or "NOT FOUND")

    matches = []
    seen = set()

    for el, href, alts in containers(driver):
        try:
            slug = re.search(
                r"/live/([^/?#]+)",
                href,
                re.I
            )

            if not slug:
                continue

            slug_text = slug.group(1)

            parts = re.split(
                r"-vs-",
                slug_text,
                flags=re.I
            )

            if len(parts) != 2:
                continue

            # Rugby365 se URL-volgorde is nie altyd die wedstryd se
            # werklike home/away volgorde nie. Gebruik die spanname
            # uit die wedstrydkaart wanneer dit beskikbaar is.
            if len(alts) >= 2:
                home = clean(alts[0])
                away = clean(alts[1])
            else:
                home = clean(
                    parts[0].replace("-", " ")
                )
                away = clean(
                    parts[1].replace("-", " ")
                )

            if not home or not away:
                continue

            key = (
                home.lower(),
                away.lower()
            )

            if key in seen:
                continue

            seen.add(key)

            text = clean(el.text)

            kickoff, status = parse_card(text)

            hs = first_text(
                el,
                ".score.home"
            )

            aws = first_text(
                el,
                ".score.away"
            )

            if (
                hs.isdigit()
                and aws.isdigit()
            ):
                score = (
                    f"{int(hs)} - "
                    f"{int(aws)}"
                )
            else:
                # Probeer 'n gewone score uit die
                # kaart se teks te kry.
                score_match = re.search(
                    r"\b(\d+)\s*-\s*(\d+)\b",
                    text
                )

                if score_match:
                    score = (
                        f"{int(score_match.group(1))} - "
                        f"{int(score_match.group(2))}"
                    )
                else:
                    score = "0 - 0"

            if status == "UPCOMING":
                score = "0 - 0"

            matches.append({
                "home": home,
                "away": away,
                "kickoff": kickoff,
                "date": fixture_date,
                "status": status,
                "score": score,
                "url": href,
                "commentary": []
            })

        except Exception as e:
            print(
                "MATCH ERROR:",
                str(e)[:150]
            )

    return matches


def add_upcoming_kickoff(driver, match):
    """Lees die afskoptyd van die wedstryd se eie Rugby365-blad."""
    try:
        driver.get(match["url"])
        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located((By.TAG_NAME, "body"))
        )
        time.sleep(1.5)
        page_text = clean(driver.find_element(By.TAG_NAME, "body").text)

        found = re.search(
            r"\bKick[- ]?off\s*:\s*(\d{1,2}:\d{2}\s*(?:am|pm)?)\b",
            page_text,
            re.I
        )
        if found:
            match["kickoff"] = clean(found.group(1))
            print(
                "UPCOMING KICKOFF FOUND:",
                match["home"],
                "vs",
                match["away"],
                "-",
                match["kickoff"]
            )
        else:
            print(
                "UPCOMING KICKOFF NOT FOUND:",
                match["home"],
                "vs",
                match["away"]
            )

    except Exception as e:
        print(
            "UPCOMING KICKOFF ERROR:",
            match.get("home", ""),
            "vs",
            match.get("away", ""),
            str(e)[:150]
        )

def test_kickoff_alerts(matches):
    """Bereken 60-minuut-waarskuwings; stuur geen push-kennisgewings."""
    now = datetime.now(SA)
    window_end = now.timestamp() + 60 * 60

    print("KICKOFF ALERT DRY-RUN: ON - NO PUSH NOTIFICATIONS SENT")

    for match in matches:
        if match.get("status") != "UPCOMING":
            continue

        date_text = match.get("date", "")
        kickoff = clean(match.get("kickoff", ""))

        if not date_text or not kickoff:
            print(
                "DRY-RUN SKIPPED (DATE OR KICKOFF MISSING):",
                match.get("home", ""), "vs", match.get("away", ""),
                "| date:", date_text or "missing",
                "| kickoff:", kickoff or "missing"
            )
            continue

        parsed_time = None
        for fmt in ("%I:%M%p", "%I:%M %p", "%H:%M"):
            try:
                candidate = kickoff.upper()
                if fmt == "%I:%M%p":
                    candidate = re.sub(r"\s+", "", candidate)
                elif fmt == "%I:%M %p":
                    candidate = re.sub(r"(?i)(am|pm)$", r" \1", candidate)
                parsed_time = datetime.strptime(candidate, fmt).time()
                break
            except ValueError:
                continue

        if parsed_time is None:
            print(
                "DRY-RUN SKIPPED (TIME FORMAT NOT RECOGNIZED):",
                match.get("home", ""), "vs", match.get("away", ""),
                "|", kickoff
            )
            continue

        try:
            match_day = datetime.strptime(date_text, "%Y-%m-%d").date()
        except ValueError:
            print(
                "DRY-RUN SKIPPED (DATE FORMAT NOT RECOGNIZED):",
                match.get("home", ""), "vs", match.get("away", ""),
                "|", date_text
            )
            continue

        kickoff_dt = datetime.combine(match_day, parsed_time, tzinfo=SA)
        seconds_left = (kickoff_dt - now).total_seconds()

        if 0 < seconds_left <= 60 * 60:
            print(
                "DRY-RUN WOULD NOTIFY:",
                match.get("home", ""), "vs", match.get("away", ""),
                "| kickoff:", kickoff_dt.strftime("%Y-%m-%d %H:%M SAST"),
                "| minutes remaining:", int(seconds_left // 60)
            )

def add_commentary(driver, match):
    try:
        driver.get(match["url"])

        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located(
                (By.TAG_NAME, "body")
            )
        )

        time.sleep(2)

        def get_live_box():
            return driver.execute_script("""
                return [...document.querySelectorAll(".stat-box")]
                    .find(el => /Live Updates/i.test(el.innerText)) || null;
            """)

        def get_comment_count():
            return driver.execute_script("""
                const box = [...document.querySelectorAll(".stat-box")]
                    .find(el => /Live Updates/i.test(el.innerText));

                return box
                    ? box.querySelectorAll(".comment").length
                    : 0;
            """)

        # Wag vir Live Updates of Key Events.
        try:
            WebDriverWait(driver, 15).until(
                lambda d: d.execute_script("""
                    return [...document.querySelectorAll(".stat-box")]
                        .some(el => /Live Updates/i.test(el.innerText))
                        || !!document.querySelector(
                            ".mc-key-events .events .event"
                        );
                """)
            )
        except Exception:
            pass

        # Druk Show More net EEN keer.
        # Die knoppie laai al die ouer kommentaar.
        box = get_live_box()

        if box is not None:

            before = get_comment_count()

            button = driver.execute_script("""
                const box = [...document.querySelectorAll(".stat-box")]
                    .find(el => /Live Updates/i.test(el.innerText));

                return box
                    ? box.querySelector(".more-button .button")
                    : null;
            """)

            if button is not None:

                driver.execute_script(
                    "arguments[0].click();",
                    button
                )

                after = before

                # Wag vir die volledige kommentaar om te laai.
                for _ in range(20):
                    time.sleep(0.5)
                    after = get_comment_count()

                    if after > before:
                        break

                print(
                    "LIVE UPDATES EXPANDED:",
                    before,
                    "->",
                    after
                )

        # Lees alle Live Updates nadat dit oopgemaak is.
        rows = driver.execute_script("""
            const box = [...document.querySelectorAll(".stat-box")]
                .find(el => /Live Updates/i.test(el.innerText));

            if (!box) return [];

            return [...box.querySelectorAll(".comment")].map(c => ({
                minute: c.querySelector(".time")?.textContent.trim() || "",
                text: c.querySelector(".copy")?.textContent.trim() || ""
            }));
        """) or []

        lines = []
        seen = set()

        # Rugby365 wys nuutste inskrywings eerste.
        # Omkeer gee afskop tot Full Time.
        for row in reversed(rows):

            minute = clean(row.get("minute", ""))
            text = clean(row.get("text", ""))

            if not text:
                continue

            key = (minute, text)

            if key in seen:
                continue

            seen.add(key)

            line = (
                (minute + " " if minute else "")
                + text
            )

            lines.append(line)

        # Key Events as rugsteun.
        if not lines:

            events = driver.find_elements(
                By.CSS_SELECTOR,
                ".mc-key-events .events .event"
            )

            for event in reversed(events):

                text = clean(
                    event.get_attribute("textContent")
                )

                if text:
                    lines.append(text)

        match["commentary"] = lines

        print(
            "COMMENTARY FOUND:",
            match["home"],
            "vs",
            match["away"],
            len(lines)
        )

        print(
            "LIVE UPDATES TOTAL:",
            len(rows)
        )

        if lines:
            print("COMMENTARY FIRST:", lines[0])
            print("COMMENTARY LAST:", lines[-1])

    except Exception as e:

        print("COMMENTARY ERROR:", str(e))

        match["commentary_note"] = (
            "Commentary is not available yet."
        )

def main():
    driver = make_driver()

    try:
        previous_matches = load_previous_data()

        matches = read_matches(driver)

        # FASE 1: Lees die afskoptyd van komende wedstryde se eie bladsye.
        # Geen nuwe 60-minute-kennisgewing word in hierdie toetsfase gestuur nie.
        for match in matches:
            if match["status"] == "UPCOMING":
                add_upcoming_kickoff(driver, match)

        # FASE 2 TOETS: bereken waarskuwings met wedstryddatum + afskoptyd.
        # DRY-RUN: geen nuwe iPhone-kennisgewings word gestuur nie.
        test_kickoff_alerts(matches)

        # Bestaande kommentaar vir LIVE en FINISHED wedstryde bly onveranderd.
        for match in matches:
            if match["status"] in ("LIVE", "FINISHED"):
                add_commentary(driver, match)

        for match in matches:
            print(
                "FOUND:",
                match["home"],
                "vs",
                match["away"],
                "-",
                match["status"],
                "-",
                match["score"],
            )

        print("CHECKING FINISHED MATCHES")

        check_finished_matches(
            previous_matches,
            matches
        )

        payload = {
            "updated": datetime.now(SA).strftime(
                "%Y-%m-%d %H:%M:%S SAST"
            ),
            "matches": matches
        }

        OUT.write_text(
            json.dumps(
                payload,
                ensure_ascii=False,
                indent=2
            ),
            encoding="utf-8"
        )

        print(
            f"Saved {len(matches)} matches"
        )

    finally:
        driver.quit()


if __name__ == "__main__":
    main()
