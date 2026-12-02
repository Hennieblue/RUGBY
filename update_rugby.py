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
            "77a05081-70d1-4eaf-a3b4-5094d1cf829f"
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



def normalize_match_minute(value):
    """Convert Rugby365 minutes such as 80+6' to elapsed minute 86."""
    value = clean(value).replace("’", "'")
    m = re.search(r"(\d{1,3})(?:\+(\d{1,2}))?", value)
    if not m:
        return None
    return int(m.group(1)) + int(m.group(2) or 0)


def read_key_event_scores(driver):
    """
    Read the real score snapshots shown in Rugby365 Key Events.
    Each snapshot records the score after an event for the home/away side.
    """
    try:
        raw_events = driver.execute_script("""
            const root = document.querySelector(".mc-key-events");
            if (!root) return [];

            return [...root.querySelectorAll(".events .event")]
                .filter(ev => !ev.classList.contains("line")
                           && !ev.classList.contains("interval"))
                .map(ev => {
                    const result = [];
                    for (const sideName of ["home", "away"]) {
                        const side = ev.querySelector(".side." + sideName);
                        if (!side) continue;

                        for (const entry of [...side.children]) {
                            const nameEl = entry.querySelector(".name");
                            const name = nameEl?.textContent.trim() || "";
                            const detailEl = nameEl?.nextElementSibling || entry.children[1];
                            const minute = detailEl?.querySelector("span")?.textContent.trim() || "";

                            // Read the score separately from the minute.
                            // Rugby365 places the minute before or after the score
                            // depending on the home/away layout. Removing the
                            // minute span prevents values such as 5-39' being
                            // misread as a score of 5-39.
                            const scoreClone = detailEl ? detailEl.cloneNode(true) : null;
                            if (scoreClone) {
                                scoreClone.querySelectorAll("span").forEach(span => span.remove());
                            }
                            const scoreText = scoreClone ? scoreClone.textContent.trim() : "";

                            result.push({
                                side: sideName,
                                name,
                                scoreText,
                                minute,
                                eventClasses: [...ev.classList],
                                iconClasses: [...ev.querySelectorAll(".icons .icon")]
                                    .flatMap(icon => [...icon.classList])
                                    .filter(c => c !== "icon")
                            });
                        }
                    }
                    return result;
                }).flat();
        """) or []

        points = []
        for item in raw_events:
            # scoreText is already separated from the minute in JavaScript.
            # Require the whole value to be a score; never search combined text.
            score_text = clean(item.get("scoreText", ""))
            score_match = re.fullmatch(r"(\d{1,3})\s*-\s*(\d{1,3})", score_text)
            if not score_match:
                continue

            minute_text = item.get("minute") or ""
            if not minute_text:
                # No reliable minute was supplied for this DOM entry;
                # skip it rather than guessing from combined text.
                continue

            elapsed = normalize_match_minute(minute_text)
            if elapsed is None:
                continue

            points.append({
                "minute": elapsed,
                "minute_text": clean(minute_text),
                "home_score": int(score_match.group(1)),
                "away_score": int(score_match.group(2)),
                "side": item.get("side", ""),
                "player": clean(item.get("name", "")),
                "event_classes": item.get("eventClasses", []),
                "icon_classes": item.get("iconClasses", [])
            })

        # Rugby365 places newest events first. Sorting by minute and then
        # total score puts same-minute try/conversion snapshots in score order.
        points.sort(key=lambda p: (p["minute"],
                                   p["home_score"] + p["away_score"]))
        return points

    except Exception as e:
        print("KEY EVENT SCORE ERROR:", str(e))
        return []


def attach_running_scores(lines, score_points):
    """Append the latest verified score to each commentary line."""
    if not lines or not score_points:
        return lines

    result = []
    for line in lines:
        minute_match = re.match(r"^\s*(\d{1,3}(?:\+\d{1,2})?['’]?)\s*(.*)$", line)
        if not minute_match:
            result.append(line)
            continue

        commentary_minute = normalize_match_minute(minute_match.group(1))
        if commentary_minute is None:
            result.append(line)
            continue

        eligible = [p for p in score_points if p["minute"] <= commentary_minute]
        if not eligible:
            result.append(line)
            continue

        # When several scoring events share a minute, prefer the player
        # mentioned in the commentary. Otherwise use the latest score
        # snapshot available at that minute.
        same_minute = [p for p in eligible if p["minute"] == commentary_minute]
        selected = None
        if same_minute:
            comment_text = (minute_match.group(2) or "").lower()
            for point in same_minute:
                player = point.get("player", "").lower()
                if player and player in comment_text:
                    selected = point
                    break
        if selected is None:
            selected = eligible[-1]

        result.append(
            f"{line} [Score: {selected['home_score']} - {selected['away_score']}]"
        )

    return result


def add_commentary(driver, match):
    try:
        driver.get(match["url"])

        WebDriverWait(driver, 20).until(
            EC.presence_of_element_located(
                (By.TAG_NAME, "body")
            )
        )

        time.sleep(2)

        # Open all Rugby365 Key Events so their score snapshots are available.
        try:
            for _ in range(10):
                key_button = driver.execute_script("""
                    const root = document.querySelector(".mc-key-events");
                    if (!root) return null;
                    const button = root.querySelector(".more-button .button");
                    return button && /show more/i.test(button.innerText)
                        ? button : null;
                """)
                if key_button is None:
                    break
                driver.execute_script("arguments[0].click();", key_button)
                time.sleep(0.8)
        except Exception as e:
            print("KEY EVENTS EXPAND ERROR:", str(e))

        score_points = read_key_event_scores(driver)
        print("KEY EVENT SCORE SNAPSHOTS:", len(score_points))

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

        # Add a verified running score to each commentary item where
        # Rugby365 provides a score snapshot for that point in the match.
        lines = attach_running_scores(lines, score_points)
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

        # Lees Rugby365 se Key Events vir LIVE en FINISHED wedstryde.
        # Upcoming wedstryde word nie besoek nie.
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
